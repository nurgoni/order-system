# Kapan class, kapan fungsi — dan Zen of Python yang relevan

> **Aturan repo ini:** kode yang memegang **state**, **dependency**, atau
> **lifecycle** ditulis sebagai class. Sisanya fungsi.
>
> Zen of Python dipakai sebagai alat putus, bukan hiasan. Dokumen ini memetakan
> barisnya ke keputusan konkret di repo ini.

---

## 1. Aturan putus

Tiga pertanyaan, berurutan. Berhenti di "ya" yang pertama.

```
1. Apakah dia memegang dependency yang disuntik sekali lalu dipakai berulang?
   ya → CLASS   (OrderService, OrderRepository, MidtransProvider)

2. Apakah dia memegang resource yang harus dibuka lalu ditutup?
   ya → CLASS + protokol async context manager (atau aclose())

3. Apakah dia harus bisa ditukar implementasinya saat runtime?
   ya → CLASS yang memenuhi Protocol  (lihat registry-pattern.md)

tidak semua di atas → FUNGSI
```

Terapkan ke repo ini:

| Kode | Pertanyaan yang kena | Bentuk |
|---|---|---|
| `OrderService` | #1 — memegang session, repo, settings | class |
| `OrderRepository` | #1 — memegang session | class |
| `MidtransProvider` | #1, #2, #3 — HTTP client + ditukar lewat registry | class |
| `Registry[T]` | #1 — memegang peta factory | class |
| `AppContainer` | #1 — memegang semua resource app-scoped | `frozen` dataclass |
| `Clock` / `FrozenClock` | #3 — ditukar saat tes | class |
| `line_subtotal()` | tidak ada | fungsi |
| `can_transition()` | tidak ada | fungsi |
| `order_total()` | tidak ada | fungsi |
| `verify_migrations()` | tidak ada — dependency datang per-pemanggilan | fungsi |
| `on_shipped()` handler | tidak ada — stateless, terima `ctx` | fungsi |

Dua baris terakhir layak diperhatikan. `verify_migrations(engine, path)` menerima
dependency-nya sebagai **argumen**, bukan menyimpannya — dipanggil sekali saat
startup, jadi tidak ada yang perlu dipegang. Transition handler menerima
`TransitionContext` per pemanggilan. Keduanya **tidak** menyimpan apa pun, jadi
keduanya fungsi.

## 2. Bentuk class untuk tiga kebutuhan berbeda

### (a) Memegang dependency → class biasa

```python
class OrderService:
    """Dependency disuntik di konstruktor, dipakai banyak method."""

    def __init__(
        self,
        session: AsyncSession,
        orders: OrderRepository,
        products: ProductRepository,
        settings: Settings,
        clock: Clock,
    ) -> None:
        self._session = session
        self._orders = orders
        self._products = products
        self._settings = settings
        self._clock = clock
```

Konvensi: atribut yang bukan bagian dari API publik diberi awalan `_`. Ini satu
baris disiplin yang membuat pembaca tahu mana yang boleh disentuh dari luar
tanpa harus membaca seluruh class.

### (b) Memegang resource → protokol async context manager

```python
class MidtransProvider:
    """
    Memegang HTTP client, jadi punya awal dan akhir yang eksplisit.
    Dipakai: async with MidtransProvider(settings) as p: ...
    atau lewat stack.enter_async_context() di build_container.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "MidtransProvider":
        self._client = httpx.AsyncClient(base_url=self._settings.MIDTRANS_BASE_URL)
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None
```

Class yang memegang resource **wajib** punya cara menutupnya. Kalau tidak, dia
bukan class yang memegang resource — dia kebocoran yang belum terdeteksi.

Catatan: provider yang menerima `http_client` dari luar (pola yang dipakai
Phase 03) **tidak** butuh `__aenter__`, karena dia bukan pemilik client-nya.
Pemilik adalah `build_container`. Hanya pemilik yang menutup.

### (c) Sekadar wadah data → `frozen` dataclass, bukan class ber-method

```python
@dataclass(frozen=True, slots=True)
class AppContainer:
    settings: Settings
    engine: AsyncEngine
    ...
```

Begitu wadah data punya method, dia mulai menarik tanggung jawab dan berubah
menjadi God Object. `AppContainer` sengaja tanpa method.

## 3. Anti-pattern: class yang seharusnya fungsi

Gejala paling umum: class tanpa state, isinya method yang tidak menyentuh `self`.

```python
# ✗ class sebagai namespace — ini modul yang menyamar
class PriceCalculator:
    @staticmethod
    def line_subtotal(price: Decimal, qty: int) -> Decimal:
        return (price * qty).quantize(TWO_PLACES)

    @staticmethod
    def order_total(subs: Iterable[Decimal]) -> Decimal:
        return sum(subs, Decimal("0")).quantize(TWO_PLACES)

# ✓ modul sudah namespace — itu gunanya
# domain/order/pricing.py
def line_subtotal(price: Decimal, qty: int) -> Decimal: ...
def order_total(subs: Iterable[Decimal]) -> Decimal: ...
```

Pemakaiannya sama-sama ber-namespace: `pricing.line_subtotal(...)`. Class di atas
menambahkan satu lapisan tanpa menambahkan apa pun. *Namespaces are one honking
great idea* — dan di Python, modul **sudah** namespace.

Gejala kedua: class yang `__init__`-nya menyimpan argumen lalu punya tepat satu
method yang dipanggil sekali.

```python
# ✗ ini fungsi yang dipakaikan kostum
class OrderExpirer:
    def __init__(self, session, clock): ...
    async def run(self) -> int: ...

OrderExpirer(session, clock).run()

# ✓
async def expire_pending_orders(session: AsyncSession, clock: Clock) -> int: ...
```

Tes lakmusnya: kalau pola pemakaiannya selalu `X(a, b).run()` — konstruksi dan
pemanggilan selalu berdampingan — maka tidak ada state yang bertahan di antara
keduanya, dan class-nya tidak membeli apa pun.

Gejala ketiga: pewarisan untuk berbagi kode.

```python
# ✗ pewarisan untuk reuse — pemanggil jadi terikat pada base class kita
class BaseProvider:
    async def _post_with_retry(self, url, body): ...
class MidtransProvider(BaseProvider): ...

# ✓ komposisi + Protocol
class RetryingHttpClient: ...                       # satu tanggung jawab
class MidtransProvider:
    def __init__(self, http: RetryingHttpClient): ...
```

Pakai pewarisan untuk menyatakan "adalah sejenis", bukan untuk "butuh kode ini".
Dan karena registry kita memakai `Protocol` (structural typing), implementasi
tidak perlu mewarisi apa pun untuk memenuhi kontrak.

---

## 4. Zen of Python, dipetakan ke keputusan nyata

Setiap baris di bawah ini sudah dipakai sebagai alasan di roadmap. Ini bukan
daftar kutipan — ini daftar putusan.

### *Explicit is better than implicit*

| Keputusan | Phase |
|---|---|
| Dependency lewat konstruktor, bukan `ContextVar` atau global | 02 |
| `resolve()` hanya di composition root — dependency terlihat di signature | 03 |
| `# noqa: F401` pada side-effect import agar niatnya terbaca | 03 |
| `Clock` disuntik, bukan `freezegun` yang mem-patch global | 04 |
| `extra="forbid"` — env var tak dikenal tidak diabaikan diam-diam | 01 |

### *Errors should never pass silently. Unless explicitly silenced.*

| Keputusan | Phase |
|---|---|
| Startup gagal keras kalau DB mati, migrasi tertinggal, atau provider tak dikenal | 01, 03 |
| `raise` kosong di `except IntegrityError`, bukan membungkus jadi string | 04 |
| CHECK constraint di DB sebagai garis pertahanan terakhir | 04 |
| `return_exceptions=True` pada `gather` **wajib** disertai logging per channel | 03 |

Baris terakhir adalah contoh "explicitly silenced": menelan exception boleh,
tapi harus ada jejaknya. Outbox `last_error` dan dead letter adalah bentuk
lengkapnya.

### *In the face of ambiguity, refuse the temptation to guess*

| Keputusan | Phase |
|---|---|
| `NotRegisteredError` menyebut key yang tersedia, tidak jatuh ke provider default | 03 |
| Pembayaran untuk order EXPIRED ditandai `needs_refund`, tidak ditebak maunya apa | 05 |
| Isi `localStorage` divalidasi, bentuk tak dikenal dibuang, bukan dipaksa dipakai | 07 |
| Nama tool halusinasi → pesan ke LLM, bukan menebak tool terdekat | 09 |

### *Simple is better than complex. Complex is better than complicated.*

`Registry[T]` 40 baris itu **complex** — dan dibenarkan oleh masalah yang
nyata (lihat registry-pattern.md bagian 1). Memakai framework DI penuh akan
**complicated**: kompleksitas yang tidak kita pahami dan tidak kita butuhkan.
Rantai `if/elif` memang **simple**, tapi tidak menyelesaikan masalahnya.

Urutan putusnya: coba simple dulu; naik ke complex hanya setelah ada rasa sakit
yang bisa ditunjuk; jangan pernah ke complicated.

### *Flat is better than nested*

`container.payment`, bukan `container.providers.payment.instance`.
`AsyncExitStack`, bukan `async with` bertingkat lima.

### *There should be one -- and preferably only one -- obvious way to do it*

| Aturan | Phase |
|---|---|
| Satu fungsi yang menyentuh `app.state` (`get_container`) | 02 |
| Commit **hanya** di service, tidak juga di dependency | 02 |
| SQL **hanya** di `repositories/` | 02 |
| Alembic sebagai satu-satunya sumber skema | 01 |
| Satu cara sinkronisasi state order (SSE), bukan SSE *dan* polling | 07 |

"Satu cara" bukan soal selera. Dua cara berarti satu di antaranya kurang
teruji, dan itu yang akan rusak.

### *Special cases aren't special enough to break the rules*

Webhook pembayaran yang datang setelah order EXPIRED **tidak** mendapat jalur
khusus yang memaksa `PAID`. Dia tetap melewati state machine, lalu ditolak,
lalu dicatat. Aturan I1 tidak dilubangi untuk satu kasus.

### *Now is better than never. Although never is often better than right now.*

`BackgroundTasks` di Phase 03 adalah "now" — jalan, dengan keterbatasan yang
dicatat lewat `# TODO(phase-06)`. Outbox di Phase 06 adalah waktunya yang tepat.
Membangun outbox di Phase 03 akan "right now": infrastruktur sebelum ada rasa
sakit yang bisa dihubungkan dengannya.

### *If the implementation is hard to explain, it's a bad idea*

Ini kriteria merge di repo ini, dan sudah tertulis di
[roadmap.md](../roadmap.md): kalau tidak bisa menjelaskan kenapa, jangan merge.
Pertanyaan refleksi di setiap phase adalah penegakannya.

### *Readability counts*

Komentar menjelaskan **kenapa**; diff sudah menjelaskan **apa**. Pesan commit
yang mencatat keputusan yang sempat salah lebih berharga daripada riwayat bersih
tanpa cerita (lihat [git-workflow.md](../git-workflow.md) bagian 5).

---

## 5. Checklist review

- [ ] Setiap class memegang state, dependency, atau lifecycle. Kalau tidak —
      jadikan fungsi di modul.
- [ ] Tidak ada class yang isinya hanya `@staticmethod`.
- [ ] Tidak ada class yang pola pemakaiannya selalu `X(a, b).run()`.
- [ ] Class yang **memiliki** resource punya `__aenter__`/`__aexit__` atau
      `aclose()`. Yang hanya menerima resource dari luar, tidak.
- [ ] Wadah data berupa `frozen` dataclass tanpa method.
- [ ] Atribut internal diberi awalan `_`.
- [ ] Pewarisan dipakai untuk "adalah sejenis", bukan untuk berbagi kode.
- [ ] Kontrak dinyatakan dengan `Protocol`, bukan base class, kecuali ada
      perilaku bersama yang nyata.
