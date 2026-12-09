"""
Liveness vs readiness — lihat docs/concepts/lifespan-and-lifecycle.md bagian 7.
"""

from fastapi import APIRouter, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
async def live() -> dict[str, str]:
    """Proses hidup? Sengaja tidak menyentuh dependency apa pun."""
    return {"status": "alive"}


@router.get("/ready")
async def ready(request: Request) -> dict[str, str]:
    """Siap menerima trafik? Kalau DB tidak terjangkau, exception → 500."""
    engine: AsyncEngine = request.app.state.engine
    async with engine.connect() as conn:
        await conn.scalar(text("SELECT 1"))
    return {"status": "ready"}
