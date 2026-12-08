import logging
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import text

from app.core.config import Settings
from app.core.db import create_engine, create_sessionmaker
from app.core.logging import configure_logging
from app.workers.scheduler import setup_scheduler


@asynccontextmanager
async def lifespan(app: FastAPI, settings: Settings) -> AsyncIterator[None]:
    """
    Settings diterima sebagai argumen (diikat lewat functools.partial di create_app),
    BUKAN dipanggil ulang lewat get_settings() di sini. Kalau dipanggil ulang,
    Settings yang disuntikkan tes ke create_app() akan diabaikan diam-diam.
    """
    configure_logging(settings)
    log = logging.getLogger(__name__)
    log.info("startup dimulai", extra={"env": settings.ENV})

    async with AsyncExitStack() as stack:
        engine = create_engine(settings)
        stack.push_async_callback(engine.dispose)

        async with engine.connect() as conn:  # fail fast: DB mati = proses mati
            await conn.scalar(text("SELECT 1"))
        log.info("database terhubung")

        # TODO(phase-01 task 4-5): setelah Alembic dipasang, panggil
        # `await verify_migrations(engine, ALEMBIC_INI)` di sini. Sampai saat itu
        # skema masih dibuat oleh init.sql (create_all sudah dihapus).

        sessionmaker = create_sessionmaker(engine)

        # TODO(phase-06): scheduler pindah ke proses worker terpisah (D4).
        # Sementara tetap di sini supaya order PENDING tetap bisa EXPIRED.
        scheduler = setup_scheduler(sessionmaker)
        scheduler.start()
        # Didaftarkan SETELAH engine → di-shutdown SEBELUM engine.dispose (LIFO),
        # jadi tidak ada job yang memakai pool yang sudah ditutup.
        stack.callback(scheduler.shutdown)
        log.info("scheduler berjalan")

        app.state.engine = engine
        app.state.sessionmaker = sessionmaker
        app.state.settings = settings
        # Phase 02 mengganti tiga baris ini dengan AppContainer

        log.info("startup selesai")
        yield
        log.info("shutdown dimulai")

    log.info("shutdown selesai")
