from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Product


class ProductRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def lock_by_ids(self, ids: Sequence[int]) -> dict[int, Product]:
        """
        SELECT ... FOR UPDATE. Urut berdasarkan id untuk mencegah deadlock:
        dua transaksi yang mengunci produk yang sama selalu mengunci dengan
        urutan yang sama, jadi siklus saling-tunggu tidak bisa terbentuk.
        """
        rows = (
            (
                await self._session.execute(
                    select(Product)
                    .where(Product.id.in_(ids))
                    .order_by(Product.id)  # ← penting, lihat docstring
                    .with_for_update()
                )
            )
            .scalars()
            .all()
        )
        return {p.id: p for p in rows}

    async def get(self, product_id: int) -> Product | None:
        return await self._session.get(Product, product_id)

    async def list_all(self) -> list[Product]:
        return list((await self._session.execute(select(Product))).scalars().all())

    def add(self, product: Product) -> None:
        self._session.add(product)
