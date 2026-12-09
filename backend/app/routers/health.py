"""
Liveness vs readiness — lihat docs/concepts/lifespan-and-lifecycle.md bagian 7.
"""

from fastapi import APIRouter
from sqlalchemy import text

from app.api.deps import Container

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
async def live() -> dict[str, str]:
    """Proses hidup? Sengaja tidak menyentuh dependency apa pun."""
    return {"status": "alive"}


@router.get("/ready")
async def ready(c: Container) -> dict[str, str]:
    """Siap menerima trafik? Kalau DB tidak terjangkau, exception → 500."""
    async with c.engine.connect() as conn:
        await conn.scalar(text("SELECT 1"))
    return {"status": "ready"}
