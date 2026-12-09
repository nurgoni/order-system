"""
Router untuk Product. Sederhana — basically CRUD untuk seed data.
"""

from fastapi import APIRouter, status

from app.api.deps import ProductServiceDep
from app.models import Product
from app.schemas.product import ProductCreate, ProductResponse

router = APIRouter(prefix="/products", tags=["products"])


@router.post("", response_model=ProductResponse, status_code=status.HTTP_201_CREATED)
async def create_product(data: ProductCreate, svc: ProductServiceDep) -> Product:
    return await svc.create(data)


@router.get("", response_model=list[ProductResponse])
async def list_products(svc: ProductServiceDep) -> list[Product]:
    return await svc.list_all()


@router.get("/{product_id}", response_model=ProductResponse)
async def get_product(product_id: int, svc: ProductServiceDep) -> Product:
    return await svc.get(product_id)
