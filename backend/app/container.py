"""
Composition root: satu-satunya tempat objek-objek aplikasi dirakit.
Tidak meng-import FastAPI — dipakai oleh lifespan, scheduler, dan tes.
"""

from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.db import check_connection, create_engine, create_sessionmaker
from app.repositories.order_repo import OrderRepository
from app.repositories.product_repo import ProductRepository
from app.services.order_service import OrderService
from app.services.product_service import ProductService


@dataclass(frozen=True, slots=True)
class AppContainer:
    """
    Satu-satunya pemegang state app-scoped.

    ATURAN: tidak ada objek request-scoped di sini. Tidak ada AsyncSession,
    tidak ada user, tidak ada request. frozen=True menegakkannya.
    """

    settings: Settings
    engine: AsyncEngine
    sessionmaker: async_sessionmaker[AsyncSession]
    # Phase 03 menambahkan: payment, notification_channels
    # Phase 06 menambahkan: scheduler


@asynccontextmanager
async def build_container(settings: Settings) -> AsyncIterator[AppContainer]:
    async with AsyncExitStack() as stack:
        engine = create_engine(settings)
        stack.push_async_callback(engine.dispose)
        await check_connection(engine)
        # TODO(phase-01 task 4-5): await verify_migrations(engine, ALEMBIC_INI)
        yield AppContainer(
            settings=settings,
            engine=engine,
            sessionmaker=create_sessionmaker(engine),
        )


# --- Factory service: titik temu scope process (container) dan request/task (session).
# Dipakai oleh dependency HTTP (api/deps.py) DAN oleh job scheduler, jadi menambah
# dependency baru ke OrderService (Phase 03: payment=container.payment) cukup di sini.


def build_order_service(session: AsyncSession, container: AppContainer) -> OrderService:
    return OrderService(
        session=session,
        orders=OrderRepository(session),
        products=ProductRepository(session),
        settings=container.settings,
    )


def build_product_service(session: AsyncSession) -> ProductService:
    return ProductService(session=session, products=ProductRepository(session))
