# Phase 08 — Observability & testing

**Branch:** `feat/phase-08-observability` · **Estimasi:** 3 hari
**Utang yang dibayar:** D12, D17

---

## Tujuan

Membuat sistem bisa **dijelaskan saat rusak**, dan membuktikan bahwa klaim
konkurensi yang dibuat sejak Phase 02 benar-benar berlaku.

Phase ini bukan tempat menumpuk utang tes dari delapan phase sebelumnya — tes
unit dan integrasi ditulis di phase masing-masing. Yang dikerjakan di sini
adalah **infrastruktur** tes dan **tes yang sulit**: tes yang butuh konkurensi
nyata.

## Prasyarat

Phase 07 selesai.

## Konsep

Structured logging · korelasi lewat request id · tes konkurensi dengan
testcontainers · piramida tes · CI

---

## Task

### Task 1 — Structured logging (D17)

```python
# app/core/logging.py
request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")

class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "request_id": request_id_ctx.get(),
        }
        if record.exc_info:
            data["exc"] = self.formatException(record.exc_info)
        data.update(getattr(record, "extra_fields", {}))
        return json.dumps(data, default=str)
```

Kenapa JSON dan bukan teks: begitu log masuk ke sistem agregasi, pertanyaan
seperti "semua error untuk order X" menjadi query, bukan `grep` dengan regex
yang rapuh. Di dev, pakai formatter teks biasa — JSON tidak enak dibaca manusia:

```python
def configure_logging(settings: Settings) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(
        JsonFormatter() if settings.ENV != "dev"
        else logging.Formatter("%(asctime)s %(levelname)-7s %(name)s | %(message)s")
    )
    logging.basicConfig(level=settings.LOG_LEVEL, handlers=[handler], force=True)
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
```

`force=True` penting: tanpa itu, `basicConfig` tidak melakukan apa pun kalau
sudah ada handler terpasang (yang bisa terjadi karena uvicorn atau pytest), dan
konfigurasi kita akan diam-diam diabaikan.

### Task 2 — Middleware request id

```python
@app.middleware("http")
async def request_context(request: Request, call_next):
    rid = request.headers.get("X-Request-ID") or uuid4().hex[:16]
    request.state.request_id = rid
    token = request_id_ctx.set(rid)
    mulai = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("request gagal", extra={"extra_fields": {
            "method": request.method, "path": request.url.path,
            "durasi_ms": round((time.perf_counter() - mulai) * 1000, 1)}})
        raise
    finally:
        request_id_ctx.reset(token)          # WAJIB — lihat concepts/state 5.2
    response.headers["X-Request-ID"] = rid
    return response
```

Menerima `X-Request-ID` dari luar membuat id bisa diteruskan dari frontend atau
load balancer, sehingga satu id menghubungkan log di semua lapisan. Kembalikan
juga di response header agar user bisa melaporkan satu id yang bisa langsung
dicari.

Teruskan id ke pesan outbox supaya notifikasi yang terkirim beberapa menit
kemudian masih bisa dilacak ke request yang memicunya. Korelasi yang menembus
batas asinkron adalah yang membuat outbox bisa di-debug.

### Task 3 — Infrastruktur tes

```python
# tests/conftest.py
@pytest.fixture(scope="session")
def postgres():
    with PostgresContainer("postgres:16-alpine") as pg:
        yield pg

@pytest.fixture(scope="session")
def test_settings(postgres) -> Settings:
    return Settings(
        ENV="test",
        POSTGRES_HOST=postgres.get_container_host_ip(),
        POSTGRES_PORT=postgres.get_exposed_port(5432),
        ...
        NOTIFICATION_CHANNELS=["null"],
        PAYMENT_PROVIDER="fake",
    )

@pytest.fixture(scope="session", autouse=True)
async def migrasi(test_settings):
    """Alembic, bukan create_all — agar migrasi ikut teruji."""
    await jalankan_alembic_upgrade(test_settings)

@pytest.fixture
async def container(test_settings):
    async with build_container(test_settings) as c:
        yield c

@pytest.fixture(autouse=True)
async def db_bersih(container):
    """TRUNCATE antar tes — lebih cepat dan lebih jujur daripada rollback."""
    yield
    async with container.engine.begin() as conn:
        await conn.execute(text(
            "TRUNCATE orders, order_items, order_events, products, "
            "processed_webhook, outbox_messages RESTART IDENTITY CASCADE"
        ))
```

Dua keputusan dan alasannya:

- **Testcontainers, bukan SQLite.** Kita menguji `FOR UPDATE`, `skip_locked`,
  advisory lock, dan CHECK constraint. SQLite tidak punya semantik itu, jadi tes
  di atas SQLite akan lulus sambil tidak menguji apa pun yang penting (ADR-01).
- **TRUNCATE, bukan transaksi yang di-rollback.** Pola "bungkus tes dalam
  transaksi lalu rollback" tidak bisa dipakai di sini: kode yang diuji memanggil
  `commit()` sendiri, dan tes konkurensi butuh transaksi yang benar-benar
  terpisah. TRUNCATE lebih jujur.

### Task 4 — Tes konkurensi (bagian yang paling berharga)

Ini tes yang membuktikan klaim-klaim yang dibuat sejak Phase 02. Tidak bisa
ditulis di phase-phase itu karena butuh infrastruktur dari Task 3.

```python
async def test_tidak_oversell_saat_10_order_bersamaan(container):
    """Stok 5, 10 order @1 unit bersamaan → tepat 5 sukses, 5 gagal."""
    produk = await buat_produk(stock=5)

    async def satu_order(i: int):
        async with container.sessionmaker() as s:    # session SENDIRI per task
            svc = bangun_order_service(s, container)
            try:
                await svc.create_order(order_data(produk.id, 1), idempotency_key=f"k{i}")
                return "ok"
            except InsufficientStockError:
                return "habis"

    hasil = await asyncio.gather(*(satu_order(i) for i in range(10)))

    assert hasil.count("ok") == 5
    assert hasil.count("habis") == 5
    produk = await muat_ulang(produk)
    assert produk.reserved_stock == 5
    assert produk.available_stock == 0
```

Tes ini adalah pembuktian bahwa `FOR UPDATE` di Phase 02 bekerja. Hapus
`.with_for_update()` dari `lock_by_ids` dan tes ini akan gagal dengan
`ok == 8` atau angka tak menentu lainnya — itulah overselling yang sedang
dicegah, terlihat sebagai angka.

```python
async def test_idempotency_key_sama_bersamaan_hanya_satu_order(container):
    produk = await buat_produk(stock=100)
    hasil = await asyncio.gather(*(
        buat_order_dengan_key(container, produk.id, key="sama") for _ in range(5)
    ))
    assert len({o.order_number for o in hasil}) == 1     # semua order yang sama

async def test_dua_transaksi_urutan_lock_berbeda_tidak_deadlock(container):
    """Membuktikan order_by(Product.id) di lock_by_ids. Timeout = gagal."""
    a, b = await buat_produk(stock=10), await buat_produk(stock=10)
    async with asyncio.timeout(10):
        await asyncio.gather(
            buat_order(container, [(a.id, 1), (b.id, 1)]),
            buat_order(container, [(b.id, 1), (a.id, 1)]),   # urutan dibalik
        )

async def test_optimistic_locking_menolak_update_basi(container):
    produk = await buat_produk(stock=10)
    async with container.sessionmaker() as s1, container.sessionmaker() as s2:
        p1 = await s1.get(Product, produk.id)
        p2 = await s2.get(Product, produk.id)
        p1.name = "A"; await s1.commit()
        p2.name = "B"
        with pytest.raises(StaleDataError):
            await s2.commit()
```

Tes deadlock itu bernilai khusus: dia menguji sesuatu yang **tidak** terjadi.
Jalankan sekali dengan `order_by` dihapus dari `lock_by_ids` untuk melihatnya
timeout — itu cara meyakinkan diri bahwa tesnya memang menguji sesuatu, bukan
lulus karena kebetulan.

### Task 5 — Piramida tes

```
tests/
├── unit/           ~60%  domain murni, tanpa DB, < 1 detik total
│   ├── test_state_machine.py      36 kombinasi transisi
│   ├── test_pricing.py            Decimal, pembulatan
│   ├── test_guards.py
│   └── test_registry.py
├── integration/    ~35%  dengan Postgres asli
│   ├── test_order_flow.py
│   ├── test_concurrency.py        ← Task 4
│   ├── test_webhook.py
│   └── test_outbox.py
└── e2e/            ~5%   lewat HTTP, alur penuh
    └── test_happy_path.py         buat → bayar → kirim → sampai
```

Dua marker agar tes cepat bisa dijalankan terpisah:

```python
# pyproject.toml
markers = ["slow: butuh container", "concurrency: butuh transaksi paralel"]
```

```bash
pytest tests/unit                 # < 1 detik, dijalankan setiap simpan file
pytest -m "not slow"              # saat iterasi
pytest                            # sebelum push
```

Tes unit yang berjalan di bawah satu detik adalah alasan pemisahan `domain/` di
Phase 04 terbayar. Kalau setiap tes butuh Docker, tidak ada yang akan
menjalankannya saat menulis kode.

### Task 6 — CI

```yaml
# .github/workflows/ci.yml
name: CI
on: { push: { branches: [main, dev] }, pull_request: }

jobs:
  backend:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - run: pip install -e "backend[dev]"
      - run: ruff check backend/
      - run: ruff format --check backend/
      - run: mypy backend/app
      - run: pytest backend/tests --cov=backend/app --cov-report=term-missing
  frontend:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with: { node-version: "22", cache: npm, cache-dependency-path: frontend/package-lock.json }
      - run: npm ci --prefix frontend
      - run: npm run lint --prefix frontend
      - run: npx tsc -b --noEmit --project frontend
      - run: npm run build --prefix frontend
```

Testcontainers jalan di GitHub Actions tanpa konfigurasi tambahan — Docker sudah
tersedia di runner `ubuntu-latest`.

### Task 7 — Metrik minimal

```python
@router.get("/admin/metrics")
async def metrics(session: Session) -> dict[str, Any]:
    return {
        "orders_per_status": await hitung_per_status(session),
        "outbox": await hitung_outbox(session),
        "orders_butuh_refund": await hitung_butuh_refund(session),
        "pending_melewati_deadline": await hitung_pending_telat(session),
    }
```

Empat angka ini dipilih karena masing-masing menunjukkan satu jenis kerusakan
yang **tidak terlihat dari log**:

| Metrik | Kalau abnormal berarti |
|---|---|
| `outbox.pending` naik terus | worker mati atau macet |
| `outbox.failed` bertambah | ada channel notifikasi rusak |
| `orders_butuh_refund` > 0 | ada pembayaran terlambat yang perlu tindakan manusia |
| `pending_melewati_deadline` > 0 | job expire tidak jalan (leader hilang?) |

Baris terakhir adalah contoh **metrik yang memantau pemantaunya sendiri** — dan
itu yang akan menangkap kegagalan leader election yang kalau tidak, hanya akan
terlihat sebagai "kok order lama masih pending".

---

## Exit criteria

- [ ] Log berbentuk JSON di non-dev, teks terbaca di dev.
- [ ] Setiap baris log punya `request_id`; satu request bisa ditelusuri utuh.
- [ ] `X-Request-ID` diterima dari client dan dikembalikan di response.
- [ ] Request id ikut ke pesan outbox dan muncul di log pengiriman.
- [ ] Tes unit < 1 detik dan tidak butuh Docker.
- [ ] Tes integrasi memakai testcontainers + migrasi Alembic (bukan `create_all`).
- [ ] Tes oversell lewat, dan **gagal** saat `with_for_update` dihapus
      (buktikan sekali, lalu kembalikan).
- [ ] Tes deadlock lewat, dan timeout saat `order_by` dihapus.
- [ ] Tes idempotency bersamaan lewat.
- [ ] CI hijau untuk backend dan frontend.
- [ ] Coverage `app/domain/` dan `app/services/` di atas 85%.

Dua exit criterion "buktikan dengan merusaknya" itu disengaja. Tes yang belum
pernah dilihat gagal adalah tes yang belum terbukti menguji apa pun.

## Git

```bash
git checkout dev && git pull origin dev
git checkout -b feat/phase-08-observability

git add backend/app/core/logging.py backend/app/main.py
git commit -m "feat(obs): structured logging JSON + korelasi request id

force=True pada basicConfig karena uvicorn/pytest sudah memasang handler,
dan tanpa itu konfigurasi kita diabaikan diam-diam.

Request id diterima dari header agar bisa diteruskan dari frontend atau
load balancer, dan ikut ke pesan outbox supaya notifikasi yang terkirim
beberapa menit kemudian masih bisa dilacak ke request pemicunya."

git add backend/tests/conftest.py backend/pyproject.toml
git commit -m "test: infrastruktur tes dengan testcontainers + migrasi Alembic

TRUNCATE antar tes, bukan transaksi yang di-rollback: kode yang diuji
memanggil commit sendiri, dan tes konkurensi butuh transaksi yang
benar-benar terpisah."

git add backend/tests/integration/test_concurrency.py
git commit -m "test: tes konkurensi untuk oversell, idempotensi, dan deadlock

Tes oversell gagal (ok==8, tidak menentu) kalau with_for_update dihapus;
tes deadlock timeout kalau order_by(Product.id) dihapus dari lock_by_ids.
Keduanya sudah diverifikasi dengan merusaknya sekali."

git add .github/workflows/ci.yml
git commit -m "ci: lint, type check, dan tes untuk backend dan frontend"

git add backend/app/api/v1/admin.py
git commit -m "feat(obs): endpoint metrik untuk kerusakan yang tak terlihat di log

pending_melewati_deadline memantau job expire itu sendiri: kalau leader
election gagal, kegagalannya hanya akan terlihat sebagai 'order lama
masih pending'."

git push -u origin feat/phase-08-observability
gh pr create --base dev --title "Phase 08 — observability & testing" --fill
```

## Refleksi

1. Kenapa log JSON di produksi tapi teks di dev?
2. Kenapa `ContextVar` untuk request id, bukan argumen fungsi? Dan kenapa
   `reset(token)` wajib?
3. Kenapa tes konkurensi tidak bisa pakai SQLite?
4. Kenapa tes memakai TRUNCATE, bukan transaksi yang di-rollback?
5. Tes oversell gagal kalau `with_for_update` dihapus. Jelaskan interleaving dua
   transaksi yang menyebabkan `ok == 8`.
6. Kenapa penting pernah melihat sebuah tes gagal?
7. Dari empat metrik, mana yang paling sulit ditangkap tanpa metrik? Kenapa?

## Berikutnya

[Phase 09 — Transfer ke AI Agent](phase-09-ai-agent-transfer.md)
