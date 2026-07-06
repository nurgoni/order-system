import logging
import uvicorn
from contextlib import asynccontextmanager
from fastapi import FastAPI
# FIX BUG 7 (CORS): import CORSMiddleware
# Tanpa ini, browser akan BLOCK semua request dari frontend (port 5173)
# ke backend (port 8000) karena dianggap cross-origin yang tidak diizinkan.
# Error di browser: "Access to XMLHttpRequest blocked by CORS policy"
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.database import engine, Base
from app.routers import orders, products
from app.workers.scheduler import setup_scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("starting up...")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("database tables ready")

    scheduler = setup_scheduler()
    scheduler.start()
    app.state.scheduler = scheduler
    logger.info("scheduler started")

    yield

    logger.info("shutting down...")
    scheduler.shutdown()
    await engine.dispose()
    logger.info("cleanup done")


app = FastAPI(
    title=settings.APP_NAME,
    description="order processing system",
    version="1.0.0",
    lifespan=lifespan
)

# FIX BUG 7: Tambah CORS middleware
# Kenapa perlu CORS?
# Browser enforces "Same-Origin Policy": halaman dari origin A tidak boleh
# request ke origin B tanpa izin eksplisit dari B.
# Frontend kita jalan di http://localhost:5173 (origin A)
# Backend jalan di http://localhost:8000 (origin B)
# → Berbeda port = berbeda origin → browser block request
#
# CORSMiddleware memberitahu browser bahwa backend mengizinkan request
# dari frontend dengan menambahkan header:
# Access-Control-Allow-Origin: http://localhost:5173
app.add_middleware(
    CORSMiddleware,
    # Origins yang diizinkan — di production ganti dengan domain asli
    allow_origins=[
        "http://localhost:5173",   # Vite dev server
        "http://localhost:4173",   # Vite preview server
        "http://127.0.0.1:5173",
    ],
    # Izinkan cookies / auth headers dikirim bersama request
    allow_credentials=True,
    # HTTP methods yang diizinkan
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    # Headers yang diizinkan — termasuk Idempotency-Key yang kita pakai
    allow_headers=["*"],
)

app.include_router(products.router)
app.include_router(orders.router)


@app.get("/")
async def root():
    return {
        "app": settings.APP_NAME,
        "docs": "/docs",
        "endpoints": {
            "products": "/products",
            "orders": "/orders",
        },
    }


@app.get("/health")
async def health():
    return {"status": "ok"}


if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host="localhost",
        port=8000,
        reload=True
    )