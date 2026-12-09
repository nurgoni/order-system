import os
import subprocess
import sys
from pathlib import Path

import pytest
from asgi_lifespan import LifespanManager

from app.core.config import Settings
from app.main import create_app

BACKEND_DIR = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("module", ["app.models", "app.main"])
def test_import_tanpa_env(module: str, tmp_path: Path) -> None:
    """
    Modul harus bisa di-import tanpa environment apa pun.

    Dijalankan di SUBPROCESS, bukan importlib.import_module di proses tes:
    di proses tes modulnya sudah ter-cache di sys.modules (lihat import di atas),
    sehingga import ulang tidak menjalankan apa pun dan tes lulus tanpa membuktikan
    apa-apa. cwd=tmp_path memastikan tidak ada .env yang bisa terbaca.
    """
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("POSTGRES_", "DB_", "APP_"))
    }
    env["PYTHONPATH"] = str(BACKEND_DIR)

    result = subprocess.run(
        [sys.executable, "-c", f"import {module}"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


async def test_lifespan_gagal_kalau_db_mati() -> None:
    """Startup harus gagal keras, bukan start dengan DB yang tidak ada."""
    settings = Settings(
        _env_file=None,  # jangan baca .env pemilik; tes ini harus deterministik
        POSTGRES_USER="x",
        POSTGRES_PASSWORD="x",
        POSTGRES_DB="x",
        POSTGRES_HOST="127.0.0.1",
        POSTGRES_PORT=1,  # port yang pasti tidak ada Postgres-nya
    )
    app = create_app(settings)
    # OSError: connection refused dari asyncpg. Lebih sempit dari `Exception`,
    # supaya tes tidak ikut lulus karena bug lain (mis. NameError di lifespan).
    with pytest.raises(OSError):
        async with LifespanManager(app):
            pass
