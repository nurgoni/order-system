from collections.abc import Callable
from datetime import datetime
from types import SimpleNamespace
from typing import Any

from httpx import AsyncClient

from app.core.errors import InsufficientStockError, NotFoundError
from app.models import OrderStatus


class FakeOrderService:
    """Dobel: hanya method yang dipakai tes. Tidak butuh session, repo, atau DB."""

    def __init__(self, *, raises: Exception | None = None) -> None:
        self._raises = raises

    async def get_by_order_number(self, order_number: str) -> Any:
        if self._raises:
            raise self._raises
        return SimpleNamespace(
            order_number=order_number,
            customer_email="a@b.com",
            status=OrderStatus.PENDING,
            total_amount=10.0,
            items=[],
            created_at=datetime(2026, 1, 1),
            payment_deadline=datetime(2026, 1, 1, 0, 15),
            paid_at=None,
            shipped_at=None,
            delivered_at=None,
            cancelled_at=None,
        )

    async def create_order(self, *args: Any, **kwargs: Any) -> Any:
        assert self._raises is not None
        raise self._raises


async def test_handler_memakai_service_dari_override(
    client: AsyncClient, override_order_service: Callable[[Any], Any]
) -> None:
    override_order_service(FakeOrderService())

    resp = await client.get("/orders/ORD-1")

    assert resp.status_code == 200
    assert resp.json()["order_number"] == "ORD-1"


async def test_not_found_jadi_404_dengan_bentuk_error_seragam(
    client: AsyncClient, override_order_service: Callable[[Any], Any]
) -> None:
    override_order_service(FakeOrderService(raises=NotFoundError("order ORD-X not found")))

    resp = await client.get("/orders/ORD-X")

    assert resp.status_code == 404
    assert resp.json()["error"] == {
        "code": "not_found",
        "message": "order ORD-X not found",
        "request_id": None,
    }
    # kompatibilitas frontend baseline (dihapus di Phase 07)
    assert resp.json()["detail"] == "order ORD-X not found"


async def test_stok_kurang_jadi_409(
    client: AsyncClient, override_order_service: Callable[[Any], Any]
) -> None:
    override_order_service(FakeOrderService(raises=InsufficientStockError("stok habis")))

    resp = await client.post(
        "/orders", json={"customer_email": "a@b.com", "items": [{"product_id": 1, "quantity": 1}]}
    )

    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "insufficient_stock"
