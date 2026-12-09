"""
Factory engine & sessionmaker. Modul ini TIDAK memegang objek global apa pun:
mengimport-nya tidak membuka koneksi dan tidak membaca .env.
"""

from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import Settings


class Base(DeclarativeBase):
    """
    Base class untuk semua model.
    Semua table akan inherit dari sini.
    """

    pass


def create_engine(settings: Settings) -> AsyncEngine:
    """
    Engine = connection pool manager. Dipanggil dari lifespan, sekali per proses.
    """
    return create_async_engine(
        settings.database_url,
        echo=settings.DB_ECHO,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_pre_ping=True,  # deteksi koneksi mati sebelum dipakai
    )


def create_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(
        engine,
        expire_on_commit=False,  # objek tetap bisa dibaca setelah commit
        # Flush hanya di tempat yang kita tulis eksplisit (lihat create_order).
        # Autoflush implisit membuat urutan SQL sulit diprediksi di sekitar FOR UPDATE.
        autoflush=False,
    )


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    """
    Dependency request-scoped: satu request = satu session.

    Sessionmaker-nya process-scoped, diambil dari app.state yang diisi lifespan.
    Hanya session-nya yang dibuat per request.
    """
    # TODO(phase-02): pindah ke app/api/deps.py sebagai get_session(Container),
    # dan app.state hanya disentuh oleh get_container().
    sessionmaker: async_sessionmaker[AsyncSession] = request.app.state.sessionmaker
    async with sessionmaker() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
