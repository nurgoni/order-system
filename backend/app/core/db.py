"""
Factory engine & sessionmaker. Modul ini TIDAK memegang objek global apa pun:
mengimport-nya tidak membuka koneksi dan tidak membaca .env.
"""

from sqlalchemy import text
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


async def check_connection(engine: AsyncEngine) -> None:
    """Fail fast: kalau DB tidak terjangkau, exception di sini mematikan startup."""
    async with engine.connect() as conn:
        await conn.scalar(text("SELECT 1"))
