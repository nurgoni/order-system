from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings


class Base(DeclarativeBase):
    """
    Base class untuk semua model.
    Semua table akan inherit dari sini.
    """
    pass


# Engine adalah "connection pool manager"
# Dia mengelola koneksi ke database supaya tidak setiap query bikin koneksi baru.
engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DATABASE_ECHO,     # True: print semua SQL query (berguna saat development)
    pool_size=10,       # berapa koneksi yang di maintain di pool
    max_overflow=20     # koneksi tambahan jika pool habis
)


# SessionMaker: factory untuk bikin session.
# setiap request HTTP biasanya pakai 1 session sendiri (di-inject via Depends).
AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False  # biar object masih bisa diakses setelah commit
)


async def get_db():
    """
    Dependency injection untuk FastAPI.
    Setiap request akan dapat session sendiri yang otomatis di-close di akhir.

    Pattern ini disebut "Unit of Work" - semua operasi dalam 1 request
    dibungkus dalam 1 transaction yang konsisten.
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
