import logging
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI

from app.container import build_container
from app.core.config import Settings
from app.core.logging import configure_logging
from app.workers.scheduler import setup_scheduler


@asynccontextmanager
async def lifespan(app: FastAPI, settings: Settings) -> AsyncIterator[None]:
    """
    Adaptor tipis antara ASGI dan composition root (build_container).

    Settings diterima sebagai argumen (diikat lewat functools.partial di create_app),
    BUKAN dipanggil ulang lewat get_settings() di sini. Kalau dipanggil ulang,
    Settings yang disuntikkan tes ke create_app() akan diabaikan diam-diam.
    """
    configure_logging(settings)
    log = logging.getLogger(__name__)
    log.info("startup dimulai", extra={"env": settings.ENV})

    async with AsyncExitStack() as stack:
        container = await stack.enter_async_context(build_container(settings))
        log.info("container siap")

        # TODO(phase-06): scheduler pindah ke proses worker terpisah (D4) dan
        # menjadi field AppContainer. Sementara tetap di sini, BUKAN di
        # build_container — kalau di sana, setiap tes yang membangun container
        # ikut menyalakan job expire.
        scheduler = setup_scheduler(container)
        scheduler.start()
        # Didaftarkan SETELAH container → dimatikan SEBELUM engine.dispose (LIFO).
        stack.callback(scheduler.shutdown)
        log.info("scheduler berjalan")

        app.state.container = container
        log.info("startup selesai")
        yield
        log.info("shutdown dimulai")

    log.info("shutdown selesai")
