# Phase 01 — Fondasi: config, lifespan, migrasi

**Branch:** `feat/phase-01-foundation` · **Estimasi:** 2–3 hari
**Utang yang dibayar:** D1, D2, D3, D15

---

## Tujuan

Memindahkan **semua** pembuatan resource dari waktu import ke waktu startup.
Setelah phase ini, meng-`import` modul apa pun di `app/` tidak lagi membuka
koneksi, membaca `.env`, atau menyentuh dunia luar.

Ini phase paling fundamental. Semua phase lain bergantung padanya.

## Prasyarat

- Baca [concepts/lifespan-and-lifecycle.md](../concepts/lifespan-and-lifecycle.md) sampai habis.
- Baseline bisa dijalankan (`docker compose up -d` lalu `python main.py` berhasil).

## Konsep

Protokol lifespan ASGI · `AsyncExitStack` · app factory · fail fast ·
pemisahan readiness vs liveness · migrasi sebagai sumber skema tunggal

Baca juga [concepts/migrations-with-alembic.md](../concepts/migrations-with-alembic.md)
sebelum Task 4 — delapan skenario di sana menjelaskan kenapa `create_all` harus
pergi, dan enam di antaranya pasti Anda temui di roadmap ini.

## Masalah yang sedang dirasakan

Jalankan ini di baseline untuk merasakan masalahnya sendiri:

```bash
cd backend
mv .env .env.bak
python -c "import app.models"      # ✗ ValidationError — padahal cuma mau lihat model
mv .env.bak .env
```

Modul `app.models` tidak punya urusan apa pun dengan `.env`. Tapi rantai
import-nya — `models` → `core.database` → `core.config` → `Settings()` —
membuatnya tidak bisa di-import. Inilah D2, dan inilah yang diperbaiki.

---

## Task

### Task 1 — Pin dependency, pindah ke `pyproject.toml` (D15)

`requirements.txt` tanpa versi berarti `pip install` hari ini dan bulan depan
bisa menghasilkan environment yang berbeda — dan bug yang tidak bisa direproduksi.

```toml
# backend/pyproject.toml
[project]
name = "order-system-backend"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
    "fastapi==0.115.6",
    "uvicorn[standard]==0.34.0",
    "sqlalchemy[asyncio]==2.0.36",
    "asyncpg==0.30.0",
    "alembic==1.14.0",
    "pydantic[email]==2.10.4",
    "pydantic-settings==2.7.0",
    "apscheduler==3.11.0",
    "httpx==0.28.1",
]

[project.optional-dependencies]
dev = [
    "pytest==8.3.4",
    "pytest-asyncio==0.25.0",
    "asgi-lifespan==2.1.0",
    "testcontainers[postgresql]==4.9.0",
    "ruff==0.8.4",
    "mypy==1.14.0",
]

[tool.ruff]
line-length = 100
target-version = "py312"

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B", "ASYNC", "SIM"]

[tool.mypy]
python_version = "3.12"
plugins = ["pydantic.mypy"]
disallow_untyped_defs = true
warn_return_any = true

[tool.pytest.ini_options]
asyncio_mode = "auto"
```

Versi di atas adalah titik awal — sesuaikan dengan yang terbaru saat
mengerjakan, lalu **pin hasilnya**. Hapus `requirements.txt`.

> Catatan soal `ASYNC` di aturan ruff: aturan ini menangkap kesalahan khas
> async seperti memanggil fungsi blocking di dalam `async def`. Layak diaktifkan
> sejak awal di repo yang async sepenuhnya.

### Task 2 — `Settings` tidak lagi dibuat saat import (D2)

```python
# app/core/config.py
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="forbid"
    )

    APP_NAME: str = "order-system"
    ENV: Literal["dev", "test", "prod"] = "dev"
    DEBUG: bool = False

    # database — nama field diselaraskan dengan konvensi POSTGRES_*
    POSTGRES_USER: str
    POSTGRES_PASSWORD: str
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str
    DB_ECHO: bool = False
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20

    ORDER_PAYMENT_TIMEOUT_MINUTES: int = 15
    CORS_ORIGINS: list[str] = ["http://localhost:5173"]

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

@lru_cache
def get_settings() -> Settings:
    """Dipanggil saat lifespan / dependency — TIDAK saat import."""
    return Settings()
```

Dua hal yang berubah dan alasannya:

- **`settings = Settings()` di level modul dihapus.** Diganti `get_settings()`.
  `lru_cache` membuatnya tetap dibaca sekali saja, tapi pembacaannya terjadi
  saat **dipanggil**, bukan saat di-import.
- **`extra="forbid"`** — variabel environment yang salah tulis jadi error saat
  startup, bukan diam-diam diabaikan. Ini salah satu perubahan satu-kata dengan
  rasio manfaat tertinggi di seluruh roadmap.

Ganti semua `from app.core.config import settings` menjadi pemanggilan
`get_settings()` di titik yang tepat. Jumlah tempat yang harus diubah adalah
ukuran seberapa dalam masalah ini sudah menyebar — perhatikan angkanya.

### Task 3 — Engine dibuat di lifespan (D1)

```python
# app/core/db.py  — hanya FACTORY, tidak ada objek global
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine, async_sessionmaker

class Base(DeclarativeBase):
    pass

def create_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(
        settings.database_url,
        echo=settings.DB_ECHO,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_pre_ping=True,     # deteksi koneksi mati sebelum dipakai
    )

def create_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
```

`pool_pre_ping=True` ditambahkan karena koneksi bisa mati tanpa pemberitahuan
(Postgres restart, idle timeout di proxy). Tanpa ini, request pertama setelah
koneksi mati akan gagal dengan error yang membingungkan.

`autoflush=False` dipilih supaya flush terjadi hanya di tempat yang kita
tentukan secara eksplisit. Autoflush implisit membuat urutan SQL sulit
diprediksi, dan itu menyakitkan saat berurusan dengan `FOR UPDATE`.

### Task 4 — Alembic sebagai satu-satunya sumber skema (D3)

```bash
cd backend
alembic init -t async alembic
```

Konfigurasi `alembic/env.py` agar mengambil URL dari `get_settings()` dan
`target_metadata` dari `Base.metadata`. Lalu:

```bash
alembic revision --autogenerate -m "baseline: products, orders, order_items, events"
alembic upgrade head
```

Setelah ini:

- Hapus `Base.metadata.create_all` dari lifespan.
- `init.sql` turun pangkat: isinya hanya seed data produk, dan tidak lagi
  membuat tabel. Pindahkan ke `scripts/seed.py` atau biarkan sebagai `init.sql`
  khusus data, tapi hapus semua `CREATE TABLE`.

> **Periksa autogenerate-nya.** Alembic autogenerate tidak sempurna — dia sering
> melewatkan perubahan tipe dan tidak mendeteksi penggantian nama. Baca migrasi
> yang dihasilkan baris per baris sebelum `upgrade`. Kebiasaan ini akan
> menyelamatkan kita di Phase 04 saat tipe uang berubah dari float ke Numeric.

### Task 5 — Verifikasi migrasi saat startup

```python
# app/core/db.py
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory

async def verify_migrations(engine: AsyncEngine, alembic_ini: Path) -> None:
    """Gagal keras kalau skema DB lebih tua dari kode."""
    cfg = Config(str(alembic_ini))
    expected = ScriptDirectory.from_config(cfg).get_current_head()
    async with engine.connect() as conn:
        actual = await conn.run_sync(
            lambda sync_conn: MigrationContext.configure(sync_conn).get_current_revision()
        )
    if actual != expected:
        raise RuntimeError(
            f"migrasi tertinggal: DB di '{actual}', kode butuh '{expected}'. "
            f"Jalankan: alembic upgrade head"
        )
```

Kenapa ini layak ditulis: "kolom tidak ditemukan" di tengah trafik adalah salah
satu kegagalan paling membingungkan untuk di-diagnosis. Error di atas mengubahnya
menjadi pesan yang menyebutkan perbaikannya.

### Task 6 — Lifespan dengan `AsyncExitStack`

```python
# app/lifespan.py
from contextlib import AsyncExitStack, asynccontextmanager

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings)
    log = logging.getLogger(__name__)
    log.info("startup dimulai", extra={"env": settings.ENV})

    async with AsyncExitStack() as stack:
        engine = create_engine(settings)
        stack.push_async_callback(engine.dispose)

        async with engine.connect() as conn:          # fail fast
            await conn.scalar(text("SELECT 1"))
        log.info("database terhubung")

        await verify_migrations(engine, ALEMBIC_INI)   # fail fast
        log.info("versi migrasi sesuai")

        app.state.engine = engine
        app.state.sessionmaker = create_sessionmaker(engine)
        app.state.settings = settings
        # Phase 02 mengganti tiga baris ini dengan AppContainer

        log.info("startup selesai")
        yield
        log.info("shutdown dimulai")

    log.info("shutdown selesai")
```

Perhatikan bahwa ketiga `app.state.*` di atas **sengaja** ditulis mentah dulu.
Phase 02 menggantinya dengan container ber-type — dan rasa tidak nyaman menulis
tiga baris tanpa tipe itu adalah motivasi untuk Phase 02. Jangan lompat ke depan.

### Task 7 — App factory (ADR-03)

```python
# app/main.py
def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(
        title=settings.APP_NAME,
        version="0.1.0",
        lifespan=lifespan,
        debug=settings.DEBUG,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    app.include_router(products.router)
    app.include_router(orders.router)
    register_health_routes(app)
    return app
```

Jalankan dengan:

```bash
uvicorn app.main:create_app --factory --reload
```

Hapus blok `if __name__ == "__main__"` dari `main.py`. Menjalankan server lewat
`python main.py` menyembunyikan konfigurasi uvicorn dari pandangan dan membuat
perilaku dev berbeda dari produksi.

### Task 8 — Pisahkan liveness dan readiness

```python
@app.get("/health/live", tags=["health"])
async def live() -> dict[str, str]:
    return {"status": "alive"}          # tidak menyentuh dependency apa pun

@app.get("/health/ready", tags=["health"])
async def ready(request: Request) -> dict[str, str]:
    async with request.app.state.engine.connect() as conn:
        await conn.scalar(text("SELECT 1"))
    return {"status": "ready"}
```

Alasan pemisahannya ada di
[concepts/lifespan-and-lifecycle.md bagian 7](../concepts/lifespan-and-lifecycle.md#7-health-check-readiness-vs-liveness).

### Task 9 — Tes pertama: membuktikan nol I/O saat import

```python
# tests/test_import_purity.py
def test_import_models_tanpa_env(monkeypatch):
    """Modul harus bisa di-import tanpa environment apa pun."""
    for key in list(os.environ):
        if key.startswith(("POSTGRES_", "APP_")):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(
        "pydantic_settings.BaseSettings.model_config",
        {"env_file": None}, raising=False,
    )
    importlib.import_module("app.models")      # tidak boleh melempar

async def test_lifespan_gagal_kalau_db_mati():
    """Startup harus gagal keras, bukan start dengan DB yang tidak ada."""
    app = create_app(Settings(POSTGRES_HOST="host-tidak-ada", ...))
    with pytest.raises(Exception):
        async with LifespanManager(app):
            pass
```

Tes kedua itu penting secara konseptual: dia mengubah perilaku fail-fast dari
"kebetulan" menjadi "dijamin dan diuji".

---

## Exit criteria

- [ ] `python -c "import app.models"` berhasil **tanpa** `.env`.
- [ ] `grep -rn "^settings = \|^engine = " backend/app/` tidak ada hasil.
- [ ] `alembic upgrade head` membangun skema dari nol di database kosong.
- [ ] `init.sql` tidak lagi punya `CREATE TABLE`.
- [ ] Startup gagal (proses keluar) kalau DB mati atau migrasi tertinggal.
- [ ] `uvicorn app.main:create_app --factory` jalan; frontend tetap berfungsi.
- [ ] `/health/live` jalan walau DB mati; `/health/ready` mengembalikan 500.
- [ ] `ruff check` dan `mypy app/` bersih.
- [ ] Dua tes di Task 9 lewat.

## Git

```bash
git checkout dev && git pull origin dev
git checkout -b feat/phase-01-foundation

git add backend/pyproject.toml && git rm backend/requirements.txt
git commit -m "chore(deps): pindah ke pyproject.toml dengan versi ter-pin"

git add backend/app/core/config.py
git commit -m "refactor(config): hapus instansiasi Settings saat import

Rantai import models -> database -> config membuat Settings() dibaca
saat import, sehingga 'import app.models' gagal tanpa .env. Diganti
get_settings() ber-lru_cache yang dipanggil di lifespan.

Tambah extra='forbid' agar env var salah tulis gagal saat startup."

git add backend/app/core/db.py
git commit -m "refactor(db): ubah engine global menjadi factory"

git add backend/alembic backend/alembic.ini init.sql
git commit -m "feat(db): alembic sebagai sumber skema tunggal

Menghapus create_all dari lifespan. init.sql tidak lagi membuat tabel
(hanya seed) sehingga tidak ada dua sumber kebenaran skema."

git add backend/app/lifespan.py backend/app/main.py
git commit -m "feat(lifespan): komposisi resource via AsyncExitStack + fail fast"

git add backend/tests/
git commit -m "test: buktikan import murni dan startup yang fail-fast"

git push -u origin feat/phase-01-foundation
gh pr create --base dev --title "Phase 01 — fondasi: config, lifespan, migrasi" --fill
```

## Refleksi

1. Sebutkan empat konsekuensi konkret dari membuat engine saat import.
2. Kenapa `AsyncExitStack` lebih baik dari `try/finally` bertingkat? Beri satu
   skenario di mana `try/finally` bocor dan `AsyncExitStack` tidak.
3. Kalau `verify_migrations` dihapus, bug apa yang akan terjadi, dan di titik
   mana ia akan terlihat?
4. `lru_cache` pada `get_settings()` membuatnya tetap singleton. Apa bedanya
   dengan `settings = Settings()` di level modul? (Petunjuk: *kapan*, bukan
   *berapa kali*.)
5. Kenapa liveness tidak boleh mengecek database?

## Berikutnya

[Phase 02 — Container, DI, repository](phase-02-container-di.md)
