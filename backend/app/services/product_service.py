from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.models import Product
from app.repositories.product_repo import ProductRepository
from app.schemas.product import ProductCreate


class ProductService:
    """
    Tipis, tapi tetap ada: tanpa service ini router products harus commit
    sendiri, padahal aturannya commit hanya di service.
    """

    def __init__(self, session: AsyncSession, products: ProductRepository) -> None:
        self._session = session
        self._products = products

    async def create(self, data: ProductCreate) -> Product:
        product = Product(name=data.name, price=data.price, stock=data.stock)
        self._products.add(product)
        await self._session.commit()
        return product

    async def list_all(self) -> list[Product]:
        return await self._products.list_all()

    async def get(self, product_id: int) -> Product:
        product = await self._products.get(product_id)
        if product is None:
            raise NotFoundError("Product not found")
        return product
