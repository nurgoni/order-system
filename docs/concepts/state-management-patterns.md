# Pola desain state di aplikasi FastAPI

> Hampir setiap bug yang sulit di aplikasi async bermuara pada satu pertanyaan
> yang tidak dijawab: **objek ini hidup berapa lama, dan siapa yang bisa
> melihatnya?**
>
> Dokumen ini menjawabnya secara sistematis untuk backend. Untuk state di
> frontend, lihat [client-vs-server-state.md](client-vs-server-state.md).

---

## 1. Kerangka berpikir: dua pertanyaan

Untuk setiap objek stateful, jawab dua hal — dan tuliskan jawabannya:

1. **Lifetime** — kapan dia dibuat dan kapan dihancurkan?
2. **Visibility** — siapa yang bisa mencapainya?

Masalahnya selalu muncul saat kedua jawaban itu tidak cocok. Objek yang
lifetime-nya pendek tapi visibility-nya luas (session disimpan di global) adalah
sumber bug konkurensi. Objek yang lifetime-nya panjang tapi dibuat ulang terus
(HTTP client per request) adalah sumber kebocoran resource.

---

## 2. Lima scope

| Scope | Lifetime | Dibuat di | Visibility | Contoh |
|---|---|---|---|---|
| **Module/import** | selama proses | saat import | global, semua kode | konstanta, `Registry`, tabel transisi, kelas |
| **Process/app** | selama proses | `lifespan` | lewat container | engine, HTTP client, provider ter-resolve, scheduler |
| **Request** | satu request | dependency | lewat `Depends` | session, `request_id`, user |
| **Task** | satu job | di dalam job | lokal job | session job scheduler |
| **Call** | satu pemanggilan | di dalam fungsi | argumen & return | objek value, DTO |

Aturan tunggal yang mencegah mayoritas bug:

> **Objek dengan lifetime pendek tidak boleh dirujuk oleh objek dengan lifetime
> panjang.**

Konkretnya: `AsyncSession` (request) tidak boleh disimpan di `AppContainer`
(process). Kalau sebuah objek process-scoped butuh session, dia harus **menerima
session sebagai argumen method**, bukan menyimpannya sebagai atribut.

```python
# ✗ provider process-scoped memegang session request-scoped
class NotificationService:
    def __init__(self, session: AsyncSession): ...     # lalu disimpan di container

# ✓ session dilewatkan per pemanggilan
class NotificationService:
    def __init__(self, http_client: httpx.AsyncClient): ...
    async def send(self, session: AsyncSession, order_id: int): ...
```

### Kenapa module scope tidak boleh menyentuh I/O

Module scope itu sah — untuk *definisi*, bukan untuk *resource*. `Registry`,
`VALID_TRANSITION`, dan deklarasi kelas pantas di module scope: mereka immutable
(atau diisi sekali saat import) dan tidak memegang socket.

Yang tidak pantas adalah apa pun yang menyentuh dunia luar, karena waktu import
adalah waktu yang **tidak bisa kita kendalikan**: ada event loop? belum tentu.
Ada `.env`? belum tentu. Ini sudah terasa di repo ini — `settings = Settings()`
dan `engine = create_async_engine(...)` di module scope (D1, D2) membuat
`import app.models` gagal tanpa `.env`, bahkan untuk kebutuhan yang tidak
berhubungan sama sekali dengan database.

---

## 3. Mengelola state app-scoped

### 3.1 Perbandingan lima pendekatan

| Pendekatan | Type safe | Testable | Keterbacaan | Verdict |
|---|---|---|---|---|
| Global module-level | ✗ | ✗ | mudah ditulis | hindari |
| `app.state.x` mentah | ✗ | ~ | typo tidak terdeteksi | langkah awal |
| Container dataclass | ✓ | ✓ | eksplisit | **pilihan repo ini** |
| DI framework (`dependency-injector`) | ✓ | ✓ | butuh belajar framework | berlebihan di sini |
| Context var | ~ | ~ | implisit, sulit dilacak | kasus khusus (lihat 5.2) |

### 3.2 Container ber-type

```python
# app/container.py
@dataclass(frozen=True, slots=True)
class AppContainer:
    settings: Settings
    engine: AsyncEngine
    sessionmaker: async_sessionmaker[AsyncSession]
    http_client: httpx.AsyncClient
    payment: PaymentProvider
    notification_channels: Mapping[str, NotificationChannel]
```

Keputusan dan alasannya:

- **`frozen=True`** — container tidak bisa dimutasi setelah dibuat. Ini bukan
  soal kerapian: ini yang mencegah ada orang menulis
  `container.current_user = user` dan menciptakan bug lintas-request yang hanya
  muncul saat beban tinggi.
- **`Mapping`, bukan `dict`** — isyarat bahwa isinya tidak untuk diubah
  (`dict` punya `.clear()`, `Mapping` tidak).
- **Flat, bukan bersarang** — `container.payment`, bukan
  `container.providers.payment.instance`. Nesting menambah navigasi tanpa
  menambah informasi.
- **Tidak ada method** — container adalah struktur data, bukan objek berperilaku.
  Begitu dia punya method, dia mulai menjadi God Object.

### 3.3 Mengaksesnya

```python
# app/api/deps.py
def get_container(request: Request) -> AppContainer:
    return request.app.state.container

Container = Annotated[AppContainer, Depends(get_container)]
```

Satu-satunya tempat yang menyentuh `app.state` adalah fungsi ini. Semua kode
lain memakai `Container`. Jadi kalau nanti kita pindah dari `app.state` ke
`yield`-state, satu fungsi yang berubah.

Pola `Annotated` ini layak dibiasakan karena membuat signature handler bersih:

```python
# tanpa Annotated — bising, dan default value bikin signature-nya aneh
async def create_order(data: OrderCreate, db: AsyncSession = Depends(get_db)): ...

# dengan Annotated — bisa dipakai ulang, bisa punya argumen tanpa default setelahnya
async def create_order(data: OrderCreate, svc: OrderServiceDep): ...
```

---

## 4. Mengelola state request-scoped

### 4.1 Session sebagai unit of work

Satu request = satu transaksi. Ini keputusan yang menyederhanakan banyak hal:

```python
async def get_session(c: Container) -> AsyncIterator[AsyncSession]:
    async with c.sessionmaker() as session:
        try:
            yield session
            # catatan: TIDAK commit di sini — lihat diskusi di bawah
        except Exception:
            await session.rollback()
            raise
```

**Siapa yang commit?** Dua sekolah:

| | Commit di dependency | Commit di service |
|---|---|---|
| Keuntungan | handler tidak bisa lupa commit | service mengontrol batas transaksi |
| Kerugian | service tidak bisa punya >1 transaksi | mudah lupa commit |
| Cocok untuk | CRUD sederhana | logika yang punya beberapa tahap |

Repo ini memakai **commit di service** (seperti sekarang), karena
`create_order` perlu menangani `IntegrityError` dari idempotency key, lalu
melakukan query lanjutan **setelah** rollback. Dengan commit di dependency,
logika itu tidak punya tempat untuk hidup.

Yang penting: **pilih satu dan konsisten.** Mencampur keduanya menghasilkan
double-commit dan transaksi yang terbuka tanpa disadari.

### 4.2 Request ID dan korelasi

```python
@app.middleware("http")
async def add_request_id(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid4())
    request.state.request_id = request_id
    token = request_id_ctx.set(request_id)          # ContextVar untuk logger
    try:
        response = await call_next(request)
    finally:
        request_id_ctx.reset(token)                # WAJIB di-reset
    response.headers["X-Request-ID"] = request_id
    return response
```

`request.state` cocok untuk ini: lifetime-nya tepat satu request, dan Starlette
menjaminnya terisolasi per request.

---

## 5. Kasus khusus

### 5.1 Objek yang mahal dan jarang dipakai: lazy singleton

```python
class LazyProvider:
    def __init__(self, factory):
        self._factory, self._instance = factory, None
        self._lock = asyncio.Lock()

    async def get(self):
        if self._instance is None:
            async with self._lock:              # double-checked locking
                if self._instance is None:      # cek lagi di dalam lock
                    self._instance = await self._factory()
        return self._instance
```

Cek ganda itu bukan paranoia: tanpa itu, dua coroutine bisa lolos cek pertama
bersamaan, lalu keduanya membuat instance. Yang pertama selesai akan ditimpa,
dan resource-nya bocor tanpa pernah ditutup.

Tapi pertimbangkan dulu: kalau objeknya memang selalu dipakai, lazy hanya
memindahkan latensi dari startup ke request pertama user — dan menghilangkan
manfaat fail-fast. Lazy hanya untuk yang benar-benar opsional.

### 5.2 `ContextVar`: state implisit per-task

```python
request_id_ctx: ContextVar[str] = ContextVar("request_id")
```

`ContextVar` adalah satu-satunya cara punya state "global" yang terisolasi per
asyncio task. Pakai untuk **cross-cutting concern** yang akan mengotori setiap
signature kalau dilewatkan eksplisit: request id untuk logging, locale, trace
context.

Jangan pakai untuk dependency bisnis (session, user, service). Alasannya:
dependency jadi tidak terlihat di signature, sehingga fungsi tidak bisa dipanggil
di luar konteks HTTP — termasuk dari job scheduler dan dari tes. Ini persis
masalah yang dimiliki `flask.g`, dan FastAPI sengaja menyediakan `Depends`
sebagai alternatif.

Satu aturan keras: **selalu `reset(token)`**. Tanpa itu, `ContextVar` bisa
membawa nilai lama ke task berikutnya di worker yang sama.

### 5.3 State yang dibagi antar proses

Begitu ada >1 proses, state in-memory **bukan lagi state aplikasi** — dia
menjadi cache per-proses yang bisa tidak sinkron.

| Kebutuhan | Salah (in-memory) | Benar |
|---|---|---|
| Rate limiting | dict per proses | Redis |
| Dedup idempotency | set per proses | unique constraint DB (sudah benar di repo ini) |
| "Hanya satu yang boleh jalan" | boolean flag | advisory lock Postgres |
| Cache hasil query | dict per proses | Redis, atau terima ketidaksinkronan secara sadar |
| Pekerjaan tertunda | list per proses | tabel outbox |

Repo ini sudah benar untuk idempotency (unique constraint di
`orders.idempotency_key`, bukan cek aplikasi saja). Itu contoh bagus: state
pindah ke tempat yang memang punya jaminan atomik.

---

## 6. State machine sebagai pola state

Order punya state eksplisit, dan itu kesempatan belajar yang terpisah dari semua
di atas. Repo ini sudah memakai pola **transition table**:

```python
VALID_TRANSITION = {
    OrderStatus.PENDING: {OrderStatus.PAID, OrderStatus.CANCELLED, OrderStatus.EXPIRED},
    OrderStatus.PAID:    {OrderStatus.SHIPPED, OrderStatus.CANCELLED},
    OrderStatus.SHIPPED: {OrderStatus.DELIVERED},
    OrderStatus.DELIVERED: set(),   # terminal
    OrderStatus.CANCELLED: set(),
    OrderStatus.EXPIRED:   set(),
}
```

Kenapa ini lebih baik dari `if/elif`: aturannya menjadi **data**, sehingga bisa
diperiksa, divisualisasi, dan diuji secara menyeluruh — tes bisa iterasi semua
kombinasi (status × status) dan memastikan hanya yang ada di tabel yang lolos.
Dengan `if/elif`, cakupan tes bergantung pada ketelitian penulisnya.

Tiga peningkatan yang dikerjakan di Phase 04:

1. **Guard** — transisi yang butuh kondisi tambahan, bukan hanya status asal.
   Contoh: `PENDING → PAID` hanya sah kalau `payment_deadline` belum lewat.
2. **Efek samping sebagai handler yang di-registry** — `(PAID → SHIPPED)` harus
   mengurangi `stock`; `(PENDING → EXPIRED)` harus membebaskan `reserved_stock`.
   Saat ini logika itu tersebar di `ship_order`, `cancel_order`, dan
   `expire_pending_orders`, dengan bentuk yang mirip tapi tidak identik — tanda
   klasik duplikasi yang akan menyimpang.
3. **Pemisahan dari persistence** — tabel transisi dipindah ke `domain/order/`
   sehingga bisa dites tanpa DB sama sekali.

Hubungannya dengan registry: handler efek samping adalah registry ketiga di
sistem ini, dengan key berupa tuple `(from_status, to_status)`. Scope-nya *call*
karena handler-nya stateless.

---

## 7. Peta ke kasus AI Agent

Pembagian scope-nya persis sama; yang berubah hanya isinya:

| Scope | Order system | AI Agent service |
|---|---|---|
| Module | `VALID_TRANSITION`, registry | definisi tool, prompt template |
| Process | engine, HTTP client, payment provider | klien LLM, model yang di-load, tool registry, vector store |
| Request | session, request_id | konteks percakapan, budget token, izin user |
| Task | session job scheduler | satu langkah agent loop |
| Call | DTO | satu pemanggilan tool |

Jebakan paling mahal di layanan AI Agent adalah persis pelanggaran aturan di
bagian 2: **menyimpan state percakapan di objek process-scoped.**

```python
# ✗ BUG: dua user berbagi riwayat percakapan yang sama
class AgentService:
    def __init__(self, llm):
        self.messages = []                       # process-scoped!
    async def chat(self, text):
        self.messages.append(text)               # bocor antar user

# ✓ state percakapan adalah request/session-scoped, dan durable
class AgentService:
    def __init__(self, llm: LLMClient, repo: ConversationRepo):
        self._llm, self._repo = llm, repo        # keduanya process-scoped, stateless
    async def chat(self, conversation_id: str, text: str):
        history = await self._repo.load(conversation_id)   # dimuat per pemanggilan
        ...
```

Bug versi pertama lolos dari semua tes single-user dan baru muncul saat ada dua
user bersamaan — pola yang sama persis dengan `AsyncSession` yang disimpan di
container.

---

## 8. Checklist review

- [ ] Setiap objek stateful punya scope yang diputuskan secara sadar.
- [ ] Tidak ada objek lifetime-pendek yang dirujuk objek lifetime-panjang.
- [ ] Tidak ada I/O atau pembacaan config saat import.
- [ ] Container `frozen`, flat, dan tanpa method.
- [ ] Hanya satu fungsi yang menyentuh `app.state`.
- [ ] Batas transaksi jelas dan konsisten (dependency *atau* service, bukan dua-duanya).
- [ ] `ContextVar` hanya untuk cross-cutting concern, dan selalu di-reset.
- [ ] State yang harus dibagi antar proses tidak disimpan di memori.
- [ ] Aturan state machine berupa data, bukan rantai `if`.
