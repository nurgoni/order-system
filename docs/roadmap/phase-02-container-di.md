# Phase 02 — Container, DI, dan lapisan repository

**Branch:** `feat/phase-02-container-di` · **Estimasi:** 2–3 hari
**Utang yang dibayar:** D1 (sisanya), D9, D16

---

## Tujuan

Memberi **tempat tinggal yang ber-tipe** untuk state app-scoped, dan menegakkan
batas antar lapisan. Setelah phase ini, setiap objek stateful di sistem bisa
ditunjuk scope-nya, dan router tidak lagi tahu apa pun tentang SQL.

Ini phase yang menjawab pertanyaan #4 secara langsung.

## Prasyarat

Phase 01 selesai. Baca
[concepts/state-management-patterns.md](../concepts/state-management-patterns.md).

## Konsep

Scope state · composition root · dependency injection dengan `Annotated` ·
layering satu arah · unit of work · `dependency_overrides`

## Masalah yang sedang dirasakan

Setelah Phase 01, lifespan berakhir dengan ini:

```python
app.state.engine = engine
app.state.sessionmaker = create_sessionmaker(engine)
app.state.settings = settings
```

Tiga masalah yang akan makin terasa seiring bertambahnya resource:

1. `app.state` adalah `SimpleNamespace`. `app.state.sessionmaker` vs
   `app.state.session_maker` — satu typo, `AttributeError` saat runtime, nol
   peringatan dari mypy.
2. Tidak ada satu tempat untuk melihat "apa saja yang hidup selama proses".
   Jawabannya harus dikumpulkan dengan `grep app.state`.
3. Phase 03 akan menambah payment provider dan channel notifikasi. Pola
   `app.state.x = y` tidak akan terskala.

Dan di router:

```python
async def create_order(data: OrderCreate, db: AsyncSession = Depends(get_db)):
    service = OrderService(db)      # ← setiap handler merakit ulang service
```

Setiap handler menjadi composition root kecil. Begitu `OrderService` butuh
argumen kedua (Phase 03: payment provider), **setiap** handler harus diubah.

---

## Task

### Task 1 — `AppContainer`

```python
# app/container.py
@dataclass(frozen=True, slots=True)
class AppContainer:
    """
    Satu-satunya pemegang state app-scoped.

    ATURAN: tidak ada objek request-scoped di sini. Tidak ada AsyncSession,
    tidak ada user, tidak ada request. frozen=True menegakkannya.
    """
    settings: Settings
    engine: AsyncEngine
    sessionmaker: async_sessionmaker[AsyncSession]
    # Phase 03 menambahkan: payment, notification_channels
    # Phase 06 menambahkan: scheduler
```

Lalu pindahkan komposisinya keluar dari `lifespan`:

```python
# app/container.py
@asynccontextmanager
async def build_container(settings: Settings) -> AsyncIterator[AppContainer]:
    async with AsyncExitStack() as stack:
        engine = create_engine(settings)
        stack.push_async_callback(engine.dispose)
        await check_connection(engine)
        await verify_migrations(engine, ALEMBIC_INI)
        yield AppContainer(
            settings=settings,
            engine=engine,
            sessionmaker=create_sessionmaker(engine),
        )

# app/lifespan.py — sekarang tinggal tipis
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings)
    async with build_container(settings) as container:
        app.state.container = container
        yield
```

Pemisahan ini bukan kosmetik: `build_container` bisa dipakai di tes dan di
proses worker (Phase 06) **tanpa** FastAPI sama sekali. Lifespan menjadi adaptor
tipis antara ASGI dan komposisi aplikasi.

### Task 2 — Dependency

```python
# app/api/deps.py
def get_container(request: Request) -> AppContainer:
    """Satu-satunya fungsi di seluruh codebase yang menyentuh app.state."""
    return request.app.state.container

Container = Annotated[AppContainer, Depends(get_container)]

def get_settings_dep(c: Container) -> Settings:
    return c.settings

SettingsDep = Annotated[Settings, Depends(get_settings_dep)]

async def get_session(c: Container) -> AsyncIterator[AsyncSession]:
    """
    Request-scoped. Satu request = satu session.
    Commit dilakukan oleh service (lihat concepts/state-management 4.1),
    di sini hanya rollback saat exception dan penutupan.
    """
    async with c.sessionmaker() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise

Session = Annotated[AsyncSession, Depends(get_session)]
```

### Task 3 — Lapisan repository

Semua query SQL pindah ke sini. Ini satu-satunya lapisan yang boleh meng-import
`select`, `update`, atau menyentuh `session.execute`.

```python
# app/repositories/order_repo.py
class OrderRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_order_number(
        self, order_number: str, *, with_items: bool = False
    ) -> Order | None:
        stmt = select(Order).where(Order.order_number == order_number)
        if with_items:
            stmt = stmt.options(selectinload(Order.items))
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_by_idempotency_key(self, key: str) -> Order | None:
        return (await self._session.execute(
            select(Order).where(Order.idempotency_key == key)
            .options(selectinload(Order.items))
        )).scalar_one_or_none()

    async def find_expired_pending(self, now: datetime, limit: int = 100) -> list[Order]:
        return list((await self._session.execute(
            select(Order)
            .where(Order.status == OrderStatus.PENDING, Order.payment_deadline < now)
            .options(selectinload(Order.items))
            .order_by(Order.payment_deadline)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )).scalars().all())

    def add(self, order: Order) -> None:
        self._session.add(order)
```

```python
# app/repositories/product_repo.py
class ProductRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def lock_by_ids(self, ids: Sequence[int]) -> dict[int, Product]:
        """SELECT ... FOR UPDATE. Urut berdasarkan id untuk mencegah deadlock."""
        rows = (await self._session.execute(
            select(Product).where(Product.id.in_(ids))
            .order_by(Product.id)           # ← penting, lihat catatan
            .with_for_update()
        )).scalars().all()
        return {p.id: p for p in rows}
```

> **`order_by(Product.id)` di dalam query yang mengambil lock bukan detail
> kosmetik — itu pencegahan deadlock.** Kalau transaksi A me-lock produk
> `[1, 2]` dan transaksi B me-lock `[2, 1]` dalam urutan itu, keduanya bisa
> saling menunggu. Dengan selalu mengunci dalam urutan id yang sama, siklus
> tunggu tidak mungkin terbentuk. Baseline tidak melakukan ini; ini bug laten
> yang hanya muncul di bawah beban bersamaan. Phase 08 akan menulis tes yang
> membuktikannya.

Perhatikan juga `limit(100)` di `find_expired_pending`. Baseline mengambil
**semua** order kedaluwarsa dalam satu transaksi. Kalau sistem mati 3 hari dan
ada 50.000 order kedaluwarsa, job pertama setelah hidup akan mencoba memproses
semuanya dalam satu transaksi raksasa. Batasi, lalu ulangi.

### Task 4 — Service menerima dependency lewat konstruktor

```python
# app/services/order_service.py
class OrderService:
    def __init__(
        self,
        session: AsyncSession,
        orders: OrderRepository,
        products: ProductRepository,
        settings: Settings,
    ) -> None:
        self._session = session
        self._orders = orders
        self._products = products
        self._settings = settings
```

Service memegang `session` karena dialah pemilik batas transaksi — dia yang
memanggil `commit()`. Repository hanya membangun dan menjalankan query.

Pembagian tanggung jawab yang harus dijaga:

| Lapisan | Boleh | Tidak boleh |
|---|---|---|
| Router | HTTPException, status code, parsing header | SQL, aturan bisnis |
| Service | orkestrasi, commit, exception domain | `HTTPException`, SQL mentah |
| Repository | query, locking, eager loading | commit, aturan bisnis |
| Domain (Phase 04) | perhitungan murni | apa pun yang ber-I/O |

Baris "Service tidak boleh `HTTPException`" itu yang paling mudah dilanggar dan
paling berdampak: begitu service melempar `HTTPException`, dia tidak bisa
dipakai dari job scheduler atau dari CLI tanpa terasa aneh.

### Task 5 — Service factory sebagai dependency

```python
# app/api/deps.py
def get_order_service(session: Session, c: Container) -> OrderService:
    return OrderService(
        session=session,
        orders=OrderRepository(session),
        products=ProductRepository(session),
        settings=c.settings,
    )

OrderServiceDep = Annotated[OrderService, Depends(get_order_service)]
```

Inilah titik di mana kedua scope bertemu: `session` request-scoped dan
`c.settings` process-scoped dirakit menjadi satu objek request-scoped. Mulai
Phase 03, satu baris `payment=c.payment` masuk ke sini — dan **tidak ada**
handler yang perlu berubah. Itu hasil yang dibeli oleh phase ini.

### Task 6 — Exception handler terpusat

```python
# app/core/errors.py
class DomainError(Exception):
    """Akar semua error bisnis."""
    status_code = 400
    code = "domain_error"

class NotFoundError(DomainError):
    status_code = 404
    code = "not_found"

class ConflictError(DomainError):
    status_code = 409
    code = "conflict"

class InsufficientStockError(ConflictError):
    code = "insufficient_stock"

class InvalidStateTransitionError(ConflictError):
    code = "invalid_state_transition"
```

```python
# app/main.py
def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def handle_domain_error(request: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": str(exc),
                    "request_id": getattr(request.state, "request_id", None),
                }
            },
        )
```

Router menjadi sangat tipis:

```python
@router.post("", response_model=OrderResponse, status_code=201)
async def create_order(
    data: OrderCreate,
    svc: OrderServiceDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> Order:
    return await svc.create_order(data, idempotency_key=idempotency_key)
```

Bandingkan dengan baseline yang punya lima blok `try/except` yang
menerjemahkan exception ke `HTTPException` di setiap handler. Penerjemahan itu
sekarang terjadi sekali, di satu tempat, dengan bentuk respons error yang
konsisten untuk seluruh API — yang juga berarti frontend punya satu bentuk
error untuk ditangani.

### Task 7 — Pecah schema per domain (D16)

```
app/schemas/
├── common.py      ErrorResponse, PaginatedResponse
├── product.py     ProductCreate, ProductResponse
└── order.py       OrderCreate, OrderResponse, OrderItemResponse
```

Alasannya bukan estetika: `schemas/order.py` yang berisi schema product
memaksa siapa pun yang butuh `ProductResponse` meng-import modul order,
menciptakan ketergantungan antar domain yang tidak perlu dan menyiapkan jalan
untuk circular import.

### Task 8 — Tes dengan `dependency_overrides`

```python
# tests/conftest.py
@pytest.fixture
async def app(test_settings):
    app = create_app(test_settings)
    async with LifespanManager(app):
        yield app

@pytest.fixture
async def client(app):
    async with AsyncClient(transport=ASGITransport(app), base_url="http://t") as c:
        yield c

@pytest.fixture
def override_order_service(app):
    """Ganti service dengan dobel untuk satu tes."""
    def _override(service):
        app.dependency_overrides[get_order_service] = lambda: service
        return service
    yield _override
    app.dependency_overrides.clear()
```

Baris `app.dependency_overrides.clear()` setelah `yield` adalah hal yang mudah
dilupakan dan menyebabkan tes saling bocor dengan gejala yang sangat
membingungkan — tes lewat sendirian, gagal saat dijalankan bersama yang lain.

---

## Exit criteria

- [ ] `grep -rn "app.state" backend/app/` hanya muncul di `lifespan.py` dan
      `deps.py` (sekali masing-masing).
- [ ] `AppContainer` adalah `frozen` dataclass dan tidak punya field request-scoped.
- [ ] Tidak ada `select(`, `session.execute`, atau `session.add` di luar
      `repositories/`.
- [ ] Tidak ada `HTTPException` di luar `routers/` (idealnya hilang total).
- [ ] Semua handler memakai `Annotated[...]`, bukan `= Depends(...)`.
- [ ] Setiap error API punya bentuk `{"error": {"code", "message", "request_id"}}`.
- [ ] `ProductRepository.lock_by_ids` mengunci dalam urutan id.
- [ ] `mypy app/` bersih tanpa `# type: ignore` baru.
- [ ] Ada tes yang mengganti service lewat `dependency_overrides`.
- [ ] Frontend baseline tetap berfungsi tanpa perubahan apa pun.

Exit criterion terakhir itu penting: refactor internal tidak boleh mengubah
kontrak API. Kalau frontend rusak, berarti ini bukan refactor.

## Git

```bash
git checkout dev && git pull origin dev
git checkout -b feat/phase-02-container-di

git add backend/app/container.py backend/app/lifespan.py
git commit -m "feat(container): AppContainer ber-type untuk state app-scoped

Mengganti app.state.* mentah. frozen=True mencegah penempelan state
request-scoped yang akan bocor antar request. build_container dipisah
dari lifespan agar bisa dipakai worker dan tes tanpa FastAPI."

git add backend/app/api/deps.py
git commit -m "feat(api): dependency ber-Annotated dan session request-scoped"

git add backend/app/repositories/
git commit -m "refactor(db): ekstrak lapisan repository dari service

lock_by_ids mengunci dalam urutan id untuk mencegah deadkock saat dua
transaksi mengunci produk yang sama dalam urutan berbeda.
find_expired_pending dibatasi 100 baris per batch."

git add backend/app/services/ backend/app/routers/ backend/app/core/errors.py
git commit -m "refactor(api): service via DI + exception handler terpusat"

git add backend/app/schemas/
git commit -m "refactor(schemas): pecah per domain"

git add backend/tests/
git commit -m "test: fixture app/client/container + contoh dependency_overrides"

git push -u origin feat/phase-02-container-di
gh pr create --base dev --title "Phase 02 — container, DI, repository" --fill
```

## Refleksi

1. Kenapa `AsyncSession` tidak boleh disimpan di `AppContainer`? Jelaskan bug
   konkretnya dengan dua request bersamaan.
2. `frozen=True` mencegah bug apa secara spesifik?
3. Kenapa commit dilakukan di service, bukan di dependency `get_session`? Kapan
   pilihan sebaliknya lebih baik?
4. Apa yang terjadi kalau `ProductRepository.lock_by_ids` tidak mengurutkan
   berdasarkan id? Tulis skenario dua transaksi yang saling menunggu.
5. Service dilarang melempar `HTTPException`. Apa yang hilang kalau larangan ini
   tidak ada? (Petunjuk: pikirkan job scheduler di Phase 06.)
6. Hitung: berapa file yang harus diubah untuk menambah satu dependency baru ke
   `OrderService` — sebelum dan sesudah phase ini?

## Berikutnya

[Phase 03 — Registry](phase-03-registry.md)
