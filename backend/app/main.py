"""
App factory. Jalankan dengan:

    uvicorn app.main:create_app --factory --reload

Tidak ada `app = FastAPI()` di level modul: mengimport file ini tidak membaca
.env dan tidak membuat apa pun.
"""

from functools import partial

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import Settings, get_settings
from app.core.errors import DomainError
from app.lifespan import lifespan
from app.routers import health, orders, products
from app.schemas.common import ErrorBody, ErrorResponse


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def handle_domain_error(request: Request, exc: DomainError) -> JSONResponse:
        body = ErrorResponse(
            error=ErrorBody(
                code=exc.code,
                message=str(exc),
                # Diisi middleware request id di Phase 08; sampai itu selalu None.
                request_id=getattr(request.state, "request_id", None),
            ),
            detail=str(exc),
        )
        return JSONResponse(status_code=exc.status_code, content=body.model_dump())


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(
        title=settings.APP_NAME,
        version="0.1.0",
        # Settings yang SAMA dipakai untuk CORS di bawah dan untuk resource di lifespan.
        lifespan=partial(lifespan, settings=settings),
        debug=settings.DEBUG,
    )
    # TODO(phase-07): CORS redundan dengan proxy Vite (D13).
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    register_error_handlers(app)
    app.include_router(products.router)
    app.include_router(orders.router)
    app.include_router(health.router)
    return app
