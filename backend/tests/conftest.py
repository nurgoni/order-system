from collections.abc import AsyncIterator, Callable, Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_order_service
from app.core.config import Settings
from app.main import create_app


@pytest.fixture
def test_settings() -> Settings:
    # _env_file=None: tes tidak boleh bergantung pada .env milik pemilik repo.
    return Settings(
        _env_file=None,
        ENV="test",
        POSTGRES_USER="test",
        POSTGRES_PASSWORD="test",
        POSTGRES_DB="test",
    )


@pytest.fixture
def app(test_settings: Settings) -> FastAPI:
    """
    App TANPA lifespan: tidak ada container, tidak ada DB. Cukup untuk tes yang
    mengganti service lewat dependency_overrides, karena dependency yang
    di-override (beserta sub-dependency-nya: session, container) tidak dipanggil.

    Versi dengan LifespanManager + Postgres asli (testcontainers) datang di Phase 08.
    """
    return create_app(test_settings)


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        yield c


@pytest.fixture
def override_order_service(app: FastAPI) -> Iterator[Callable[[Any], Any]]:
    """Ganti service dengan dobel untuk satu tes."""

    def _override(service: Any) -> Any:
        app.dependency_overrides[get_order_service] = lambda: service
        return service

    yield _override
    # Tanpa ini override bocor ke tes berikutnya yang memakai app yang sama:
    # tes lulus sendirian, gagal saat dijalankan bersama.
    app.dependency_overrides.clear()
