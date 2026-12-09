"""
Dependency FastAPI. Adaptor tipis antara HTTP dan composition root (container.py).
"""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.container import AppContainer, build_order_service, build_product_service
from app.core.config import Settings
from app.services.order_service import OrderService
from app.services.product_service import ProductService


def get_container(request: Request) -> AppContainer:
    """Satu-satunya fungsi di seluruh codebase yang menyentuh app.state."""
    container: AppContainer = request.app.state.container
    return container


Container = Annotated[AppContainer, Depends(get_container)]


def get_settings_dep(c: Container) -> Settings:
    return c.settings


SettingsDep = Annotated[Settings, Depends(get_settings_dep)]


async def get_session(c: Container) -> AsyncIterator[AsyncSession]:
    """
    Request-scoped. Satu request = satu session.
    Commit dilakukan oleh service (lihat concepts/state-management 4.1),
    di sini hanya rollback saat exception dan penutupan.
    """
    async with c.sessionmaker() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


Session = Annotated[AsyncSession, Depends(get_session)]


def get_order_service(session: Session, c: Container) -> OrderService:
    return build_order_service(session, c)


OrderServiceDep = Annotated[OrderService, Depends(get_order_service)]


def get_product_service(session: Session) -> ProductService:
    return build_product_service(session)


ProductServiceDep = Annotated[ProductService, Depends(get_product_service)]
