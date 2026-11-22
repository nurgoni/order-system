# Lifespan & lifecycle

> `lifespan` adalah **composition root** aplikasi: satu-satunya tempat di mana
> dependency nyata dirakit, dan satu-satunya tempat di mana mereka dibongkar.
>
> Kalau hanya satu hal yang diingat dari dokumen ini: **modul di-import, resource
> dibuat di lifespan.** Jangan campur keduanya.

---

## 1. Apa itu lifespan secara teknis

Lifespan adalah bagian dari **protokol ASGI**, bukan fitur FastAPI. Sebelum
request pertama, server (uvicorn) mengirim event `lifespan.startup` ke aplikasi
dan menunggu. Setelah request terakhir, dia mengirim `lifespan.shutdown`.

FastAPI membungkusnya menjadi satu async generator:

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── semua sebelum yield = startup
    yield                       # ── aplikasi melayani request di sini
    # ── semua setelah yield = shutdown

app = FastAPI(lifespan=lifespan)
```

Lima konsekuensi dari fakta bahwa ini adalah context manager:

1. Startup berjalan **sekali per proses**, bukan per request.
2. Kalau startup melempar exception, server **tidak mau start**. Ini fitur.
3. Kode setelah `yield` berjalan di event loop yang sama.
4. `yield` boleh mengembalikan dict → isinya masuk ke `request.state`.
5. Kalau proses dibunuh `SIGKILL`, kode setelah `yield` **tidak jalan**. Jangan
   taruh hal yang krusial-untuk-konsistensi di shutdown.

> **Catatan:** `@app.on_event("startup")` sudah deprecated. Alasan utamanya
> bukan gaya — dengan `on_event`, variabel dari startup tidak punya cara alami
> untuk sampai ke shutdown, sehingga semua orang memakai global. Context manager
> menyelesaikannya dengan closure.

---

## 2. Apa yang pantas hidup di lifespan

Kriterianya satu: **mahal untuk dibuat, dan aman untuk dibagi antar request.**

| Pantas di lifespan | Tidak pantas |
|---|---|
| Engine SQLAlchemy (punya connection pool) | `AsyncSession` (request-scoped, tidak boleh dibagi) |
| `httpx.AsyncClient` (punya pool + keep-alive) | Data user yang login |
| Klien Redis / message broker | Objek request / response |
| Registry yang sudah ter-resolve | Apa pun yang berubah per request |
| Scheduler | Transaksi database |
| Model ML yang di-load ke memori | Konteks percakapan satu user |
| Config yang sudah tervalidasi | |

Tes lakmus: **"kalau dua request bersamaan memakai objek ini, apakah mereka bisa
saling merusak?"** Kalau ya, objek itu tidak boleh di lifespan.

`AsyncSession` gagal tes ini dengan sangat jelas: dia memegang transaksi dan
identity map. Dibagi dua request → commit request A ikut meng-commit perubahan
request B yang setengah jalan. Engine lulus tes ini: dia memang dirancang
sebagai pool yang dibagi.

---

## 3. Lima pola, dari buruk ke baik

### Pola 0 — global saat import (kondisi repo ini sekarang)

```python
# app/core/database.py  — ini kondisi baseline, D1
engine = create_async_engine(settings.DATABASE_URL, pool_size=10)
AsyncSessionLocal = async_sessionmaker(engine)
```

Jalan, dan jalan lama. Yang dibayar:

- Modul **tidak bisa di-import** tanpa `.env` yang valid. Termasuk oleh
  `pytest --collect-only`, termasuk oleh script yang cuma butuh satu fungsi utilitas.
- Pool terbuka cuma karena ada yang meng-`import`.
- Tes tidak bisa memakai database berbeda tanpa `monkeypatch` variabel environment
  **sebelum** import pertama — urutan yang rapuh dan menular.
- Tidak bisa `await` apa pun saat konstruksi (tidak ada event loop saat import).
- Tidak ada tempat untuk memanggil `engine.dispose()`.

### Pola 1 — lifespan + `app.state`

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.engine = create_async_engine(settings.DATABASE_URL)
    yield
    await app.state.engine.dispose()
```

Perbaikan besar: resource punya awal dan akhir yang jelas. Tapi `app.state`
adalah `SimpleNamespace` — `app.state.engin` (typo) adalah `AttributeError`
saat runtime, tanpa peringatan dari type checker.

### Pola 2 — lifespan + container ber-type

```python
@dataclass(frozen=True, slots=True)
class AppContainer:
    settings: Settings
    engine: AsyncEngine
    sessionmaker: async_sessionmaker[AsyncSession]
    http_client: httpx.AsyncClient
    payment: PaymentProvider
    notification_channels: Mapping[str, NotificationChannel]

@asynccontextmanager
async def lifespan(app: FastAPI):
    async with build_container() as container:
        app.state.container = container
        yield
```

`frozen=True` mencegah ada kode yang menempelkan state request-scoped ke
container di tengah jalan — satu kelas bug dimatikan oleh satu argumen.
`slots=True` sekadar penghematan memori dan proteksi typo.

### Pola 3 — `AsyncExitStack` untuk komposisi

```python
@asynccontextmanager
async def build_container() -> AsyncIterator[AppContainer]:
    settings = Settings()
    async with AsyncExitStack() as stack:
        engine = create_async_engine(settings.DATABASE_URL)
        stack.push_async_callback(engine.dispose)

        http_client = await stack.enter_async_context(
            httpx.AsyncClient(timeout=10.0)
        )

        await _check_db_connection(engine)         # fail fast
        await _check_migrations(engine)            # fail fast

        yield AppContainer(
            settings=settings, engine=engine,
            sessionmaker=async_sessionmaker(engine, expire_on_commit=False),
            http_client=http_client,
            payment=_resolve_payment(settings, http_client),
            notification_channels=_resolve_channels(settings),
        )
```

Dua alat, dua kegunaan berbeda:

- `enter_async_context(cm)` — untuk objek yang **sudah** async context manager.
- `push_async_callback(fn)` — untuk objek yang hanya punya method cleanup.

Keduanya mendaftarkan cleanup ke stack yang dibongkar LIFO. Keuntungan
sesungguhnya bukan keindahan, tapi **safety saat startup gagal di tengah**:
kalau `_check_migrations` melempar, `http_client` dan `engine` tetap ditutup.
Dengan `try/finally` manual, kasus inilah yang selalu bocor.

### Pola 4 — yield state (opsional, Starlette ≥ 0.27)

```python
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[dict]:
    async with build_container() as container:
        yield {"container": container}     # → request.state.container
```

Berguna karena `request.state` tersedia di middleware yang tidak punya akses ke
`app`. Repo ini memakai `app.state` + dependency; tahu saja bahwa opsi ini ada.

---

## 4. Request-scoped: pasangan dari lifespan

Lifespan mengurus yang hidup selama proses. Dependency mengurus yang hidup
selama request. Keduanya memakai mekanisme yang sama — generator dengan `yield`
— dan itu bukan kebetulan.

```python
# app/api/deps.py
def get_container(request: Request) -> AppContainer:
    return request.app.state.container

Container = Annotated[AppContainer, Depends(get_container)]

async def get_session(c: Container) -> AsyncIterator[AsyncSession]:
    async with c.sessionmaker() as session:       # dibuat per request
        yield session                              # dipakai oleh handler
                                                   # ditutup setelah response
Session = Annotated[AsyncSession, Depends(get_session)]

def get_order_service(session: Session, c: Container) -> OrderService:
    return OrderService(session=session, payment=c.payment)   # process + request digabung
```

`get_order_service` adalah titik di mana kedua scope bertemu: session yang
request-scoped dan payment provider yang process-scoped dirakit menjadi satu
service. Service itu sendiri jadi request-scoped, karena memegang session.

Satu detail penting soal urutan: kode setelah `yield` di dependency berjalan
**setelah response dikirim**. Jadi jangan mengandalkannya untuk memodifikasi
response, dan sadari bahwa `BackgroundTasks` berjalan setelah session ditutup —
background task yang butuh DB harus membuat session sendiri.

---

## 5. Lifecycle penuh satu request

Melihat kedua scope bersamaan membuat pembagiannya jelas:

```
PROSES START
  └─ lifespan startup ─ Settings, engine, http_client, registry, container
       │
       ├─ REQUEST 1 ──────────────────────────────────────────┐
       │    middleware (request_id)                            │
       │    Depends(get_container)   → ambil dari app.state    │ request
       │    Depends(get_session)     → session BARU            │ scope
       │    handler → service → repository                     │
       │    response dikirim                                   │
       │    session ditutup, transaksi selesai  ◄──────────────┘
       │    BackgroundTasks jalan (session sudah tutup!)
       │
       ├─ REQUEST 2 ─ container yang SAMA, session yang BARU
       │
       ├─ SCHEDULER JOB ─ container yang SAMA, session sendiri
       │
  └─ lifespan shutdown ─ scheduler → http_client → engine (LIFO)
PROSES STOP
```

Garis vertikal panjang (container) vs kotak-kotak pendek (session) adalah inti
dari seluruh dokumen ini.

---

## 6. Jebakan

### 6.1 Multiple worker — jebakan terbesar

```bash
uvicorn app.main:app --workers 4
```

**Lifespan berjalan 4 kali, di 4 proses berbeda.** Konsekuensinya:

| Resource | Efek dengan 4 worker | Benar? |
|---|---|---|
| Engine (pool_size=10) | 40 koneksi ke Postgres | perlu dihitung ulang |
| HTTP client | 4 pool | baik-baik saja |
| Scheduler | **job expire jalan 4×/menit** | **bug** (D4) |
| Cache in-memory | 4 cache tidak sinkron | bug tersembunyi |

Scheduler adalah yang paling berbahaya karena gejalanya halus: job-nya
*idempoten-ish*, jadi tidak ada yang langsung rusak — hanya 4× beban DB dan
log berlipat, sampai suatu hari ada job yang tidak idempoten.

Tiga perbaikan:

```python
# (a) Proses terpisah — paling bersih, dipakai repo ini (ADR-09)
#     python -m app.workers.main

# (b) Advisory lock Postgres — satu worker jadi leader
async with engine.connect() as conn:
    got = await conn.scalar(select(func.pg_try_advisory_lock(SCHEDULER_LOCK_ID)))
    if got:
        scheduler.start()

# (c) Flag environment — rapuh, tapi dipahami semua orang
if settings.ENABLE_SCHEDULER:
    scheduler.start()
```

### 6.2 `--reload` menjalankan lifespan berulang

Setiap kali file disimpan, proses di-restart: shutdown + startup lagi. Kalau
startup butuh 8 detik (load model ML), development jadi menyakitkan. Solusinya:
lazy-load yang mahal di dev, atau pisahkan ke proses sendiri.

### 6.3 Exception saat startup

```python
async def lifespan(app):
    await engine.connect()        # DB belum siap → exception
    yield
```

Uvicorn mencatat error dan keluar. **Ini yang kita inginkan** — lebih baik
container tidak start daripada start lalu melayani 500 untuk semua request.
Di Kubernetes, crash loop dengan log yang jelas jauh lebih mudah di-diagnosis
daripada pod "Running" yang tidak berguna.

Yang **tidak** boleh dilakukan:

```python
try:
    await engine.connect()
except Exception:
    logger.warning("DB tidak tersedia, lanjut saja")   # ✗ menyembunyikan masalah
```

### 6.4 Shutdown tidak dijamin jalan

`SIGKILL`, OOM kill, atau kabel listrik tercabut → kode setelah `yield` tidak
jalan. Karena itu:

- Shutdown hanya untuk *melepas* resource (tutup socket, flush log), bukan untuk
  *menjaga konsistensi data*.
- Konsistensi data dijaga oleh transaksi database, bukan oleh shutdown hook.
- Pekerjaan yang harus selesai harus durable (tabel outbox), bukan di memori.

Dan atur `terminationGracePeriodSeconds` / `--timeout-graceful-shutdown` agar
request yang sedang jalan punya waktu menyelesaikan diri.

### 6.5 Lifespan tidak jalan di `TestClient` tanpa context manager

```python
client = TestClient(app)
client.get("/products")         # ✗ lifespan TIDAK jalan → container tidak ada

with TestClient(app) as client:  # ✓ lifespan jalan
    client.get("/products")
```

Untuk `httpx.AsyncClient`, pakai `asgi-lifespan`:

```python
async with LifespanManager(app):
    async with AsyncClient(transport=ASGITransport(app)) as client:
        ...
```

Gejala kalau lupa: `AttributeError: 'State' object has no attribute 'container'`.
Kalau pernah melihat error ini, hampir pasti ini penyebabnya.

---

## 7. Health check: readiness vs liveness

Lifespan menentukan jawaban yang benar untuk dua pertanyaan berbeda:

```python
@app.get("/health/live")           # "proses hidup?"
async def live():
    return {"status": "ok"}        # tidak menyentuh dependency apa pun

@app.get("/health/ready")          # "siap menerima trafik?"
async def ready(c: Container):
    await c.engine.scalar(text("SELECT 1"))     # cek dependency sungguhan
    return {"status": "ready", "payment": c.payment.name}
```

Membedakan keduanya itu penting: kalau liveness ikut mengecek database, maka
database yang sejenak down akan membuat orchestrator **membunuh** aplikasi yang
sebenarnya sehat — persis saat kita paling butuh dia tetap hidup untuk recovery.

Repo ini sekarang hanya punya `/health` yang mengembalikan `{"status":"ok"}`
tanpa memeriksa apa pun. Itu liveness, dan pelabelannya harus diperjelas
(Phase 01).

---

## 8. Checklist review

- [ ] Tidak ada I/O, tidak ada pembacaan config, tidak ada koneksi saat import.
- [ ] Semua resource process-scoped dibuat di lifespan.
- [ ] Semua resource punya cleanup terdaftar di `AsyncExitStack`.
- [ ] Startup memvalidasi dependency dan gagal keras kalau tidak valid.
- [ ] Tidak ada objek request-scoped (session, user, request) di container.
- [ ] Container di-type (dataclass), bukan `app.state` mentah.
- [ ] Scheduler/pekerjaan terjadwal aman terhadap multi-worker.
- [ ] Tes membungkus app dengan lifespan manager.
- [ ] `/health/live` tidak menyentuh dependency; `/health/ready` menyentuhnya.
