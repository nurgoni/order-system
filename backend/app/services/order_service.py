from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_
from sqlalchemy.exc import IntegrityError
# FIX BUG 2: selectinload diimport di top-level, bukan di dalam fungsi
# Sebelumnya hanya ada di dalam expire_pending_orders(), tapi dipakai juga
# di get_by_order_number() → NameError saat fungsi itu dipanggil
from sqlalchemy.orm import selectinload

from app.schemas.order import OrderCreate
from app.models import Order, OrderItem, OrderStatus, OrderEvent, Product
# FIX BUG 1 & 6: import settings untuk ORDER_PAYMENT_TIMEOUT_MINUTES
# Sebelumnya tidak ada import ini → NameError saat create_order dipanggil
from app.core.config import settings


class OrderServiceError(Exception):
    """Custom exception untuk error business logic order."""
    pass


class InsufficientStockError(OrderServiceError):
    pass


class InvalidStateTransitionError(OrderServiceError):
    pass


class OrderNotFoundError(OrderServiceError):
    pass


class OrderService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_order(
        self,
        order_data: OrderCreate,
        idempotency_key: Optional[str] = None
    ) -> Order:
        """
        FLOW PEMBUATAN ORDER - paling kompleks di sistem ini.

        Langkah-langkah:
        1. Check idempotency - kalau key sudah pernah dipakai, return order lama
        2. Lock product rows (FOR UPDATE) - mencegah race condition
        3. Validasi stock cukup.
        4. Hitung total amount.
        5. Buat Order + OrderItem
        6. Reserve stock (kurangi reserved stock di product)
        7. Log event
        8. Commit transaction (semua atau tidak sama sekali)
        """

        # === step 1: Idempotency check ===
        if idempotency_key:
            existing = await self.db.execute(
                select(Order).where(Order.idempotency_key == idempotency_key)
            )
            existing_order = existing.scalar_one_or_none()
            if existing_order:
                return existing_order

        # === step 2: Lock product rows ===
        product_ids = [item.product_id for item in order_data.items]
        result = await self.db.execute(
            select(Product)
            .where(Product.id.in_(product_ids))
            .with_for_update()
        )
        products = {p.id: p for p in result.scalars().all()}

        for item in order_data.items:
            if item.product_id not in products:
                raise OrderServiceError(f"product {item.product_id} not found")

        # === step 3: validate stock ===
        for item in order_data.items:
            product = products[item.product_id]
            if product.available_stock < item.quantity:
                raise InsufficientStockError(
                    f"product '{product.name}' only has {product.available_stock} available, "
                    f"but {item.quantity} requested"
                )

        # === step 4: calculate total ===
        total_amount = Decimal("0")
        order_items_data = []
        for item in order_data.items:
            product = products[item.product_id]
            subtotal = Decimal(str(product.price)) * item.quantity
            total_amount += subtotal
            order_items_data.append({
                "product_id": product.id,
                "product_name": product.name,
                "unit_price": product.price,
                "quantity": item.quantity,
                "subtotal": float(subtotal)
            })

        # === step 5 & 6: create order + reserve stock ===
        # FIX BUG 1: settings.ORDER_PAYMENT_TIMEOUT_MINUTES sekarang bisa diakses
        new_order = Order(
            customer_email=order_data.customer_email,
            total_amount=float(total_amount),
            idempotency_key=idempotency_key,
            payment_deadline=datetime.now() + timedelta(
                minutes=settings.ORDER_PAYMENT_TIMEOUT_MINUTES
            ),
            status=OrderStatus.PENDING
        )
        self.db.add(new_order)
        await self.db.flush()

        for item_data in order_items_data:
            order_item = OrderItem(order_id=new_order.id, **item_data)
            self.db.add(order_item)

        for item in order_data.items:
            products[item.product_id].reserved_stock += item.quantity

        # === step 7: log event ===
        event = OrderEvent(
            order_id=new_order.id,
            from_status=None,
            to_status=OrderStatus.PENDING,
            triggered_by="customer",
            metadata_json={"customer_email": order_data.customer_email},
        )
        self.db.add(event)

        # === step 8: commit ===
        try:
            await self.db.commit()
        except IntegrityError as e:
            await self.db.rollback()
            if idempotency_key:
                existing = await self.db.execute(
                    select(Order).where(Order.idempotency_key == idempotency_key)
                )
                existing_order = existing.scalar_one_or_none()
                if existing_order:
                    return existing_order
            raise OrderServiceError(f"failed to create order: {str(e)}")

        await self.db.refresh(new_order, ["items"])
        return new_order

    async def transition_status(
        self,
        order: Order,
        new_status: OrderStatus,
        triggered_by: str,
        metadata: dict = None
    ) -> Order:
        if not order.can_transition_to(new_status):
            raise InvalidStateTransitionError(
                f"can not transition from {order.status.value} to {new_status.value}"
            )

        old_status = order.status
        order.status = new_status

        now = datetime.now()
        if new_status == OrderStatus.PAID:
            order.paid_at = now
        elif new_status == OrderStatus.SHIPPED:
            order.shipped_at = now
        elif new_status == OrderStatus.DELIVERED:
            order.delivered_at = now
        elif new_status in (OrderStatus.CANCELLED, OrderStatus.EXPIRED):
            order.cancelled_at = now

        event = OrderEvent(
            order_id=order.id,
            from_status=old_status,
            to_status=new_status,
            triggered_by=triggered_by,
            metadata_json=metadata or {}
        )
        self.db.add(event)
        return order

    async def get_by_order_number(self, order_number: str) -> Order:
        """
        Ambil order beserta items-nya.
        FIX BUG 2: selectinload sekarang tersedia karena diimport di top-level.
        Sebelumnya fungsi ini crash dengan NameError karena selectinload
        hanya diimport di dalam expire_pending_orders().
        """
        result = await self.db.execute(
            select(Order)
            .where(Order.order_number == order_number)
            .options(selectinload(Order.items))  # ← sekarang bisa jalan
        )
        order = result.scalar_one_or_none()
        if not order:
            raise OrderNotFoundError(f"Order {order_number} not found")
        return order

    async def mark_as_paid(
        self,
        order_number: str,
        triggered_by: str = "webhook"
    ) -> Order:
        order = await self.get_by_order_number(order_number)
        await self.transition_status(order, OrderStatus.PAID, triggered_by)
        await self.db.commit()
        return order

    async def ship_order(self, order_number: str) -> Order:
        order = await self.get_by_order_number(order_number)

        product_ids = [item.product_id for item in order.items]
        result = await self.db.execute(
            select(Product).where(Product.id.in_(product_ids)).with_for_update()
        )
        products = {p.id: p for p in result.scalars().all()}

        for item in order.items:
            product = products[item.product_id]
            product.stock -= item.quantity
            product.reserved_stock -= item.quantity

        await self.transition_status(order, OrderStatus.SHIPPED, "admin")
        await self.db.commit()
        return order

    async def deliver_order(self, order_number: str) -> Order:
        order = await self.get_by_order_number(order_number)
        await self.transition_status(order, OrderStatus.DELIVERED, "admin")
        await self.db.commit()
        return order

    async def cancel_order(self, order_number: str, reason: str = "") -> Order:
        """
        FIX BUG 3: with__for_update → with_for_update (hapus 1 underscore)
        FIX BUG 4: {"reason", reason} → {"reason": reason} (set → dict)
        """
        order = await self.get_by_order_number(order_number)

        if order.status in (OrderStatus.PENDING, OrderStatus.PAID):
            product_ids = [item.product_id for item in order.items]
            result = await self.db.execute(
                # FIX BUG 3: typo with__for_update → with_for_update
                select(Product).where(Product.id.in_(product_ids)).with_for_update()
            )
            products = {p.id: p for p in result.scalars().all()}

            for item in order.items:
                products[item.product_id].reserved_stock -= item.quantity

        await self.transition_status(
            order, OrderStatus.CANCELLED, "customer",
            # FIX BUG 4: {"reason", reason} adalah SET literal (tidak punya key-value)
            # {"reason": reason} adalah DICT yang benar
            metadata={"reason": reason}
        )
        await self.db.commit()
        return order

    async def expire_pending_orders(self) -> int:
        """
        FIX BUG 2: selectinload sudah diimport di top-level, tidak perlu import ulang di sini
        FIX BUG 5: self.db.commit() → await self.db.commit()
        """
        # selectinload sudah tersedia dari import di atas, baris ini bisa dihapus:
        # from sqlalchemy.orm import selectinload  ← tidak perlu lagi

        now = datetime.now()
        result = await self.db.execute(
            select(Order)
            .where(
                and_(
                    Order.status == OrderStatus.PENDING,
                    Order.payment_deadline < now,
                )
            )
            .options(selectinload(Order.items))
            .with_for_update(skip_locked=True)
        )
        expired_orders = result.scalars().all()

        if not expired_orders:
            return 0

        all_product_ids = list({
            item.product_id
            for order in expired_orders
            for item in order.items
        })

        product_result = await self.db.execute(
            select(Product).where(Product.id.in_(all_product_ids)).with_for_update()
        )
        products = {p.id: p for p in product_result.scalars().all()}

        for order in expired_orders:
            for item in order.items:
                products[item.product_id].reserved_stock -= item.quantity
            await self.transition_status(
                order, OrderStatus.EXPIRED, "system",
                metadata={"reason": "payment_timeout"}
            )

        # FIX BUG 5: missing await → coroutine tidak pernah dieksekusi
        # Tanpa await, self.db.commit() hanya membuat coroutine object
        # tapi tidak menjalankannya → data tidak tersimpan ke DB
        await self.db.commit()
        return len(expired_orders)