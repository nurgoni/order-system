from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import (
    DomainError,
    InsufficientStockError,
    InvalidStateTransitionError,
    NotFoundError,
)
from app.models import Order, OrderEvent, OrderItem, OrderStatus
from app.repositories.order_repo import OrderRepository
from app.repositories.product_repo import ProductRepository
from app.schemas.order import OrderCreate


class OrderService:
    """
    Request-scoped (atau task-scoped di scheduler): memegang session, jadi
    umurnya sependek session itu. Memegang session karena service adalah
    pemilik batas transaksi — dia yang memanggil commit(). Repository hanya query.
    """

    def __init__(
        self,
        session: AsyncSession,
        orders: OrderRepository,
        products: ProductRepository,
        settings: Settings,
    ) -> None:
        self._session = session
        self._orders = orders
        self._products = products
        self._settings = settings

    async def create_order(
        self,
        order_data: OrderCreate,
        idempotency_key: str | None = None,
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
            existing = await self._orders.get_by_idempotency_key(idempotency_key)
            if existing:
                return existing

        # === step 2: Lock product rows (urut id, lihat ProductRepository) ===
        product_ids = [item.product_id for item in order_data.items]
        products = await self._products.lock_by_ids(product_ids)

        for item in order_data.items:
            if item.product_id not in products:
                # DomainError (400), bukan NotFoundError (404): sama dengan status
                # baseline, supaya kontrak API tidak berubah dalam refactor ini.
                raise DomainError(f"product {item.product_id} not found")

        # === step 3: validate stock ===
        for item in order_data.items:
            product = products[item.product_id]
            if product.available_stock < item.quantity:
                raise InsufficientStockError(
                    f"product '{product.name}' only has {product.available_stock} available, "
                    f"but {item.quantity} requested"
                )

        # === step 4: calculate total ===
        # TODO(phase-04): float → Decimal penuh (D6).
        total_amount = Decimal("0")
        items: list[OrderItem] = []
        for item in order_data.items:
            product = products[item.product_id]
            subtotal = Decimal(str(product.price)) * item.quantity
            total_amount += subtotal
            items.append(
                OrderItem(
                    product_id=product.id,
                    product_name=product.name,
                    unit_price=product.price,
                    quantity=item.quantity,
                    subtotal=float(subtotal),
                )
            )

        # === step 5 & 6: create order + reserve stock ===
        new_order = Order(
            customer_email=order_data.customer_email,
            total_amount=float(total_amount),
            idempotency_key=idempotency_key,
            payment_deadline=datetime.now()
            + timedelta(minutes=self._settings.ORDER_PAYMENT_TIMEOUT_MINUTES),
            status=OrderStatus.PENDING,
            # Items lewat relationship (cascade), bukan session.add satu per satu:
            # repository cukup menerima satu Order.
            items=items,
        )
        self._orders.add(new_order)
        await self._session.flush()  # butuh new_order.id untuk event

        for item in order_data.items:
            products[item.product_id].reserved_stock += item.quantity

        # === step 7: log event ===
        self._orders.add_event(
            OrderEvent(
                order_id=new_order.id,
                from_status=None,
                to_status=OrderStatus.PENDING,
                triggered_by="customer",
                metadata_json={"customer_email": order_data.customer_email},
            )
        )

        # === step 8: commit ===
        try:
            await self._session.commit()
        except IntegrityError:
            await self._session.rollback()
            # Dua request dengan key sama lolos step 1 bersamaan; constraint DB
            # yang memutuskan pemenangnya (A13). Yang kalah mengembalikan order pemenang.
            if idempotency_key:
                existing = await self._orders.get_by_idempotency_key(idempotency_key)
                if existing:
                    return existing
            raise  # error integritas lain = bug, jangan dibungkus jadi string

        return new_order

    async def transition_status(
        self,
        order: Order,
        new_status: OrderStatus,
        triggered_by: str,
        metadata: dict[str, Any] | None = None,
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

        self._orders.add_event(
            OrderEvent(
                order_id=order.id,
                from_status=old_status,
                to_status=new_status,
                triggered_by=triggered_by,
                metadata_json=metadata or {},
            )
        )
        return order

    async def get_by_order_number(self, order_number: str) -> Order:
        """Ambil order beserta items-nya."""
        order = await self._orders.get_by_order_number(order_number, with_items=True)
        if order is None:
            raise NotFoundError(f"order {order_number} not found")
        return order

    async def mark_as_paid(self, order_number: str, triggered_by: str = "webhook") -> Order:
        order = await self.get_by_order_number(order_number)
        await self.transition_status(order, OrderStatus.PAID, triggered_by)
        await self._session.commit()
        return order

    async def ship_order(self, order_number: str) -> Order:
        order = await self.get_by_order_number(order_number)

        products = await self._products.lock_by_ids([item.product_id for item in order.items])
        for item in order.items:
            product = products[item.product_id]
            product.stock -= item.quantity
            product.reserved_stock -= item.quantity

        await self.transition_status(order, OrderStatus.SHIPPED, "admin")
        await self._session.commit()
        return order

    async def deliver_order(self, order_number: str) -> Order:
        order = await self.get_by_order_number(order_number)
        await self.transition_status(order, OrderStatus.DELIVERED, "admin")
        await self._session.commit()
        return order

    async def cancel_order(self, order_number: str, reason: str = "") -> Order:
        order = await self.get_by_order_number(order_number)

        if order.status in (OrderStatus.PENDING, OrderStatus.PAID):
            products = await self._products.lock_by_ids(
                [item.product_id for item in order.items]
            )
            for item in order.items:
                products[item.product_id].reserved_stock -= item.quantity

        await self.transition_status(
            order, OrderStatus.CANCELLED, "customer", metadata={"reason": reason}
        )
        await self._session.commit()
        return order

    async def expire_pending_orders(self) -> int:
        """
        Satu batch (maks. 100 order) per pemanggilan. Sisanya diproses pada
        eksekusi job berikutnya — lebih baik banyak transaksi kecil daripada
        satu transaksi raksasa setelah sistem lama mati.
        """
        expired_orders = await self._orders.find_expired_pending(datetime.now())
        if not expired_orders:
            return 0

        all_product_ids = list(
            {item.product_id for order in expired_orders for item in order.items}
        )
        products = await self._products.lock_by_ids(all_product_ids)

        for order in expired_orders:
            for item in order.items:
                products[item.product_id].reserved_stock -= item.quantity
            await self.transition_status(
                order, OrderStatus.EXPIRED, "system", metadata={"reason": "payment_timeout"}
            )

        await self._session.commit()
        return len(expired_orders)
