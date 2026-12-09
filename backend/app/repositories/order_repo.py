from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Order, OrderEvent, OrderStatus


class OrderRepository:
    """
    Satu-satunya tempat query untuk Order. Tidak pernah commit: batas transaksi
    milik service. Menerima session dari luar, jadi tidak menutupnya juga.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_order_number(
        self, order_number: str, *, with_items: bool = False
    ) -> Order | None:
        stmt = select(Order).where(Order.order_number == order_number)
        if with_items:
            stmt = stmt.options(selectinload(Order.items))
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_by_idempotency_key(self, key: str) -> Order | None:
        # selectinload: order lama dikembalikan langsung sebagai response,
        # dan response butuh items. Lazy load di async = MissingGreenlet.
        return (
            await self._session.execute(
                select(Order)
                .where(Order.idempotency_key == key)
                .options(selectinload(Order.items))
            )
        ).scalar_one_or_none()

    async def find_expired_pending(self, now: datetime, limit: int = 100) -> list[Order]:
        return list(
            (
                await self._session.execute(
                    select(Order)
                    .where(Order.status == OrderStatus.PENDING, Order.payment_deadline < now)
                    .options(selectinload(Order.items))
                    .order_by(Order.payment_deadline)
                    .limit(limit)
                    .with_for_update(skip_locked=True)
                )
            )
            .scalars()
            .all()
        )

    def add(self, order: Order) -> None:
        """Order baru beserta items-nya (ikut lewat cascade relationship)."""
        self._session.add(order)

    def add_event(self, event: OrderEvent) -> None:
        self._session.add(event)
