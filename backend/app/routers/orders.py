"""
Router tipis: parsing input, memanggil service, mengembalikan hasil.
Tidak ada try/except — DomainError diterjemahkan ke HTTP oleh exception
handler di app/main.py.
"""

from typing import Annotated

from fastapi import APIRouter, Header, status

from app.api.deps import OrderServiceDep
from app.models import Order
from app.schemas.order import OrderCreate, OrderResponse

router = APIRouter(prefix="/orders", tags=["orders"])


@router.post("", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
async def create_order(
    data: OrderCreate,
    svc: OrderServiceDep,
    # Header Idempotency-Key opsional. Kalau client kirim, kita pakai untuk dedup.
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> Order:
    # TODO(phase-03): kirim konfirmasi lewat channel notifikasi dari registry.
    return await svc.create_order(data, idempotency_key=idempotency_key)


@router.get("/{order_number}", response_model=OrderResponse)
async def get_order(order_number: str, svc: OrderServiceDep) -> Order:
    return await svc.get_by_order_number(order_number)


@router.post("/{order_number}/cancel", response_model=OrderResponse)
async def cancel_order(order_number: str, svc: OrderServiceDep, reason: str = "") -> Order:
    return await svc.cancel_order(order_number, reason)


@router.post("/{order_number}/ship", response_model=OrderResponse)
async def ship_order(order_number: str, svc: OrderServiceDep) -> Order:
    """Endpoint untuk admin - mark order as shipped."""
    # TODO(phase-03): notifikasi pengiriman lewat registry channel.
    return await svc.ship_order(order_number)


@router.post("/{order_number}/deliver", response_model=OrderResponse)
async def deliver_order(order_number: str, svc: OrderServiceDep) -> Order:
    return await svc.deliver_order(order_number)
