# Registry: register → registry → resolve

> Registry adalah **peta dari key ke cara-membuat-sesuatu**, plus keputusan
> terpisah tentang **siapa yang memegang hasilnya dan berapa lama**.
>
> Kebanyakan kebingungan soal registry berasal dari mencampur dua hal itu.

---

## 1. Masalah yang diselesaikan

Mulai dari kode yang jujur dan jelek:

```python
async def charge(provider: str, order: Order):
    if provider == "midtrans":
        return await charge_midtrans(order)
    elif provider == "xendit":
        return await charge_xendit(order)
    elif provider == "fake":
        return await charge_fake(order)
    raise ValueError(f"unknown provider: {provider}")
```

Apa yang salah? Bukan "if-nya banyak" — itu gejala. Masalah sebenarnya:

1. **Fungsi ini harus meng-import semua provider.** Tambah provider ke-empat =
   mengedit file ini. Modul yang stabil berubah karena alasan yang bukan urusannya.
2. **Tidak bisa diperluas dari luar.** Paket lain (atau plugin) tidak bisa
   menambah provider tanpa mengedit file ini.
3. **Siklus hidup tidak terwakili.** Kalau `charge_midtrans` butuh HTTP client,
   dia bikin di mana? Setiap panggilan? Itu kebocoran socket.
4. **Kesalahan ketahuan terlambat.** `provider="midtranss"` di config baru
   meledak saat ada user benar-benar checkout, bukan saat boot.

Registry membalik arah ketergantungan: alih-alih *pemanggil* tahu semua
implementasi, setiap *implementasi* mendaftarkan dirinya.

---

## 2. Lima bagian yang harus dipisahkan

Istilah "registry" sering dipakai untuk kelima hal ini sekaligus. Pisahkan dulu:

| Bagian | Peran | Analogi |
|---|---|---|
| **Contract** | `Protocol`/ABC yang mendefinisikan bentuk | "colokan harus 2 kaki" |
| **Registry** | dict key → factory | buku telepon |
| **Register** | aksi menambah entri ke peta | mendaftarkan nomor |
| **Discovery** | memastikan kode `register` benar-benar ikut dijalankan | memastikan buku telepon tidak kosong |
| **Resolve** | key → instance siap pakai | menelepon nomornya |

Bagian **Discovery** adalah yang paling sering terlupakan dan menghasilkan bug
"registry saya kosong". Dibahas di bagian 5.

---

## 3. Implementasi bertahap

### Langkah 1 — Contract

```python
# app/providers/payment/base.py
from typing import Protocol, runtime_checkable
from decimal import Decimal

class PaymentResult(BaseModel):
    reference: str
    redirect_url: str | None = None

@runtime_checkable
class PaymentProvider(Protocol):
    """Kontrak yang harus dipenuhi semua provider pembayaran."""

    name: str

    async def create_charge(
        self, order_number: str, amount: Decimal, email: str
    ) -> PaymentResult: ...

    def verify_webhook(self, body: bytes, signature: str) -> bool: ...
```

`Protocol` dipilih, bukan ABC, karena **structural typing**: implementasi tidak
perlu meng-import `PaymentProvider` untuk memenuhinya. Ketergantungannya satu
arah — kode kita bergantung pada bentuk, bukan implementasi pada base class kita.
Ini penting kalau provider datang dari paket lain.

Pakai ABC kalau butuh mewarisi perilaku bersama (misal retry/logging yang sama).
Pakai Protocol kalau cuma butuh mendefinisikan bentuk. Di repo ini: Protocol.

### Langkah 2 — Registry generik

```python
# app/core/registry.py
from typing import Callable, Generic, TypeVar

T = TypeVar("T")

class RegistryError(LookupError): ...
class AlreadyRegisteredError(RegistryError): ...
class NotRegisteredError(RegistryError): ...


class Registry(Generic[T]):
    """
    Peta dari key ke factory.

    Catatan penting: yang disimpan adalah FACTORY, bukan instance.
    Registry tidak tahu dan tidak peduli berapa lama hasilnya hidup —
    itu urusan pemanggil `resolve()`.
    """

    def __init__(self, kind: str) -> None:
        self._kind = kind                      # untuk pesan error yang enak dibaca
        self._factories: dict[str, Callable[..., T]] = {}

    def register(self, key: str, *, override: bool = False):
        """Dipakai sebagai decorator: @registry.register("midtrans")"""
        def decorator(factory: Callable[..., T]) -> Callable[..., T]:
            if key in self._factories and not override:
                raise AlreadyRegisteredError(
                    f"{self._kind} '{key}' sudah terdaftar oleh "
                    f"{self._factories[key].__module__}"
                )
            self._factories[key] = factory
            return factory          # WAJIB return — kalau tidak, nama jadi None
        return decorator

    def resolve(self, key: str, **kwargs) -> T:
        try:
            factory = self._factories[key]
        except KeyError:
            raise NotRegisteredError(
                f"{self._kind} '{key}' tidak dikenal. "
                f"Tersedia: {sorted(self._factories)}"
            ) from None
        return factory(**kwargs)

    def keys(self) -> list[str]:
        return sorted(self._factories)

    def __contains__(self, key: str) -> bool:
        return key in self._factories


payment_registry: Registry[PaymentProvider] = Registry("payment provider")
```

Tiga detail yang mudah salah:

- `return factory` di dalam decorator. Lupa ini → `MidtransProvider` menjadi
  `None` setelah dekorasi. Gejalanya membingungkan karena errornya muncul di
  tempat lain.
- `raise ... from None` menyembunyikan `KeyError` internal sehingga traceback
  menunjukkan pesan domain kita, bukan detail implementasi dict.
- Pesan error mencantumkan **daftar key yang tersedia**. Ini satu baris kode yang
  menghemat berjam-jam debugging orang lain (termasuk diri sendiri 3 bulan lagi).

### Langkah 3 — Register

```python
# app/providers/payment/fake.py
from app.core.registry import payment_registry

@payment_registry.register("fake")
class FakePaymentProvider:
    name = "fake"

    def __init__(self, auto_approve_after_seconds: int = 3) -> None:
        self._delay = auto_approve_after_seconds

    async def create_charge(self, order_number, amount, email) -> PaymentResult:
        return PaymentResult(reference=f"FAKE-{order_number}")

    def verify_webhook(self, body: bytes, signature: str) -> bool:
        return True
```

Perhatikan: kelas ini **tidak meng-import `PaymentProvider`**. Dia memenuhi
Protocol secara struktural. Dan karena didekorasi, dia mendaftarkan dirinya
sendiri saat modulnya di-import — yang membawa kita ke masalah berikutnya.

### Langkah 4 — Resolve

```python
# di dalam lifespan
provider = payment_registry.resolve(
    settings.PAYMENT_PROVIDER,
    http_client=http_client,     # dependency disuntik di titik resolve
)
```

Dependency (HTTP client) disuntik **saat resolve**, bukan di-import oleh
provider. Dengan begitu provider tidak tahu dari mana client-nya datang, dan
tes bisa menyuntik client palsu.

---

## 4. Variasi: apa yang disimpan di registry

Keputusan ini menentukan apa yang terjadi saat `resolve()` dipanggil.

### (a) Simpan kelas — instance baru setiap resolve

```python
@registry.register("midtrans")
class MidtransProvider: ...

registry.resolve("midtrans", http_client=c)   # → MidtransProvider(http_client=c)
```

Paling sederhana. Cocok kalau konstruksi murah dan objeknya stateless.

### (b) Simpan fungsi factory — konstruksi butuh logika

```python
@registry.register("midtrans")
def make_midtrans(settings: Settings, http_client: AsyncClient) -> PaymentProvider:
    if not settings.MIDTRANS_SERVER_KEY:
        raise ConfigError("MIDTRANS_SERVER_KEY wajib diisi")
    return MidtransProvider(
        http_client=http_client,
        server_key=settings.MIDTRANS_SERVER_KEY,
        base_url=settings.MIDTRANS_BASE_URL,
    )
```

Lebih disukai ketika konstruksi perlu validasi atau menerjemahkan config.
Validasi di sini berjalan **saat startup**, jadi config yang salah = boot gagal.

### (c) Simpan async context manager — objek punya resource

```python
@registry.register("midtrans")
@asynccontextmanager
async def make_midtrans(settings, stack):
    client = httpx.AsyncClient(base_url=settings.MIDTRANS_BASE_URL)
    try:
        yield MidtransProvider(client, settings.MIDTRANS_SERVER_KEY)
    finally:
        await client.aclose()
```

Ini jembatan ke `lifespan`. Lihat bagian 6.

---

## 5. Discovery: kenapa registry saya kosong?

Bug paling umum, dan paling membingungkan karena tidak ada error — hanya
`NotRegisteredError` yang tampak mustahil.

```python
# app/providers/payment/midtrans.py
@payment_registry.register("midtrans")   # ← baris ini TIDAK PERNAH JALAN
class MidtransProvider: ...              #   kalau modulnya tidak di-import
```

Dekorator adalah kode yang dieksekusi saat modul di-import. Tidak ada yang
meng-import `midtrans.py` → dekorator tidak jalan → registry kosong.

Empat solusi, dari paling eksplisit ke paling ajaib:

### (a) Import eksplisit di `__init__.py` — **pilihan repo ini**

```python
# app/providers/payment/__init__.py
from app.providers.payment import fake, midtrans  # noqa: F401  (side-effect import)
```

Jelek dilihat, tapi eksplisit, bisa dilacak type checker, dan urutannya
deterministik. `# noqa: F401` wajib, kalau tidak linter akan menghapusnya dan
sistem rusak secara misterius.

### (b) Auto-discovery dengan `pkgutil`

```python
import importlib, pkgutil

def load_plugins(package) -> None:
    for mod in pkgutil.iter_modules(package.__path__, package.__name__ + "."):
        importlib.import_module(mod.name)
```

Praktis kalau providernya banyak. Harganya: urutan import jadi tergantung
urutan filesystem, dan error di satu modul jadi lebih sulit dilacak.

### (c) Entry points (`importlib.metadata`)

Untuk plugin yang datang dari paket pip terpisah. Ini mekanisme yang dipakai
pytest untuk plugin-nya. Berlebihan untuk repo ini, tapi penting diketahui
kalau nanti membuat framework agent yang bisa di-extend orang lain.

### (d) `__init_subclass__` — registrasi otomatis via pewarisan

```python
class BaseProvider:
    def __init_subclass__(cls, *, key: str, **kw):
        super().__init_subclass__(**kw)
        payment_registry._factories[key] = cls

class MidtransProvider(BaseProvider, key="midtrans"): ...
```

Paling sedikit boilerplate, tapi memaksa pewarisan (jadi Protocol tidak terpakai)
dan tetap tidak menyelesaikan masalah import. Masalahnya sama, hanya pindah tempat.

> **Tetap butuh import.** Tidak ada mekanisme registrasi yang bisa menghindari
> kenyataan bahwa kode harus dieksekusi untuk berpengaruh. Discovery selalu
> berarti "pastikan modulnya di-import".

---

## 6. Lifecycle: bagian yang sering terlewat

Registry memberi tahu *cara membuat*. Lifecycle menjawab *berapa lama hidupnya*
dan *siapa yang membersihkannya*. Dua pertanyaan berbeda.

### Empat scope, dan pilih yang mana

| Scope | Resolve kapan | Cocok untuk | Contoh di repo |
|---|---|---|---|
| **Process** | sekali di `lifespan` | objek dengan connection pool / resource mahal | payment provider, notification channel |
| **Request** | per request, via `Depends` | butuh konteks request (user, tenant, trace id) | provider multi-tenant |
| **Call** | setiap pemanggilan | stateless, konstruksi murah | transition handler |
| **Lazy singleton** | saat pertama dipakai, lalu di-cache | mahal tapi jarang dipakai | klien layanan opsional |

Memilih yang salah punya gejala yang khas:

- Process padahal seharusnya request → kebocoran data antar tenant/user.
- Request padahal seharusnya process → socket/koneksi bocor, pool habis,
  latensi naik karena TLS handshake berulang.
- Lazy singleton tanpa lock → race saat concurrent, dua instance terbuat.

### Resolve di lifespan dengan cleanup yang benar

```python
# app/lifespan.py
from contextlib import AsyncExitStack, asynccontextmanager

@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings()                       # dibaca di sini, bukan di import
    async with AsyncExitStack() as stack:
        http_client = await stack.enter_async_context(httpx.AsyncClient())

        engine = create_async_engine(settings.DATABASE_URL)
        stack.push_async_callback(engine.dispose)

        # discovery: pastikan modul provider ter-import
        import app.providers.payment      # noqa: F401
        import app.providers.notification # noqa: F401

        # resolve + validasi — gagal di sini = proses mati saat boot
        payment = payment_registry.resolve(
            settings.PAYMENT_PROVIDER, settings=settings, http_client=http_client
        )
        channels = {
            key: notification_registry.resolve(key, settings=settings)
            for key in settings.NOTIFICATION_CHANNELS
        }

        # provider yang punya resource sendiri ikut masuk ke stack
        if isinstance(payment, AsyncContextManager):
            payment = await stack.enter_async_context(payment)

        app.state.container = AppContainer(
            settings=settings, engine=engine, http_client=http_client,
            payment=payment, notification_channels=channels,
        )
        yield
    # keluar dari `async with` → semua cleanup jalan terbalik, otomatis
```

Kenapa `AsyncExitStack` dan bukan serangkaian `try/finally`:

1. **Teardown LIFO otomatis.** Resource ditutup dalam urutan kebalikan dari
   pembuatannya, tanpa kita menuliskan nesting yang dalam.
2. **Startup yang gagal di tengah tetap bersih.** Kalau `resolve()` di baris
   bawah melempar exception, `http_client` dan `engine` yang sudah dibuat **tetap**
   ditutup. Dengan `try/finally` manual, kasus ini hampir selalu bocor.
3. **Jumlah resource bisa dinamis.** Daftar channel notifikasi datang dari
   config; kita tidak bisa menulis nesting statis untuk jumlah yang belum diketahui.

### Validasi saat startup (fail fast)

```python
unknown = set(settings.NOTIFICATION_CHANNELS) - set(notification_registry.keys())
if unknown:
    raise ConfigError(
        f"channel tidak dikenal: {sorted(unknown)}. "
        f"Tersedia: {notification_registry.keys()}"
    )
```

Lima baris ini mengubah "error 500 misterius saat produksi jam 2 pagi" menjadi
"container tidak mau start, dan pesannya jelas". Ini keuntungan terbesar dari
registry yang tidak pernah disebut orang.

---

## 7. Anti-pattern

| Anti-pattern | Kenapa buruk | Perbaikan |
|---|---|---|
| Registry sebagai global yang di-mutasi kapan saja | Urutan import jadi penentu perilaku; tes saling bocor | Registrasi hanya saat import; resolve hanya saat startup; registry jadi read-only setelah lifespan |
| `resolve()` dipanggil di dalam business logic | Service jadi tahu soal registry → sulit dites, dependency tersembunyi | Suntik hasil resolve lewat konstruktor service |
| Registry menyimpan instance, bukan factory | Scope jadi tidak bisa dipilih; instance dibuat saat import | Simpan factory, resolve di lifespan |
| Satu registry untuk segala jenis objek | Kehilangan type safety, key bentrok | Satu `Registry[T]` per jenis |
| Key berupa string bebas tanpa validasi | Typo lolos sampai runtime | `StrEnum` untuk key, atau validasi di startup |
| `resolve()` di setiap request untuk objek ber-HTTP-client | Socket bocor, pool habis | Resolve di process scope |
| Registry jadi Service Locator (dipanggil dari mana-mana) | Dependency jadi tak terlihat di signature | Registry hanya dipakai di *composition root* (lifespan) |

Baris terakhir adalah yang paling penting dan paling halus. Registry adalah alat
untuk **composition root** — tempat tunggal di mana aplikasi dirakit. Begitu
`resolve()` tersebar di seluruh business logic, kita sudah membuat Service
Locator, dan dependency menjadi tidak terlihat dari signature fungsi. Service
yang baik menerima provider-nya:

```python
# BURUK — dependency tersembunyi, tidak terlihat dari luar
class OrderService:
    async def pay(self, order):
        provider = payment_registry.resolve(settings.PAYMENT_PROVIDER)  # ✗

# BAIK — dependency eksplisit di signature, mudah diganti saat tes
class OrderService:
    def __init__(self, session: AsyncSession, payment: PaymentProvider):
        self._payment = payment                                        # ✓
```

---

## 8. Testability

Inilah pembuktian bahwa registry berguna, bukan cuma rapi:

```python
# Ganti provider untuk satu tes, tanpa menyentuh kode produksi
@pytest.fixture
def app_with_failing_payment():
    @payment_registry.register("always-fails", override=True)
    def _make(**kw):
        raise PaymentDeclinedError("kartu ditolak")
    return create_app(settings=Settings(PAYMENT_PROVIDER="always-fails"))
```

Tanpa registry, mensimulasikan pembayaran gagal berarti mem-*monkeypatch* fungsi
internal, yang berarti tes jadi terikat pada struktur kode, bukan pada perilaku.

Hati-hati satu hal: registry adalah **state global**, jadi registrasi di dalam
tes harus dibersihkan, atau tes akan bocor ke tes lain. Dua pilihan: fixture
yang `snapshot`/`restore` isi registry, atau — lebih baik — buat instance
`Registry` baru per tes dan suntikkan lewat `create_app()`.

---

## 9. Peta ke kasus AI Agent

Struktur masalahnya identik; hanya nama bendanya yang berubah:

| Order system | AI Agent service |
|---|---|
| `payment_registry` | `tool_registry` — resolve tool dari nama yang diminta LLM |
| `notification_registry` | `model_registry` — resolve klien LLM per nama model |
| `transition_registry` | `agent_registry` — resolve agent per jenis task |
| `PaymentProvider` Protocol | `Tool` Protocol: `name`, `schema`, `async run(args)` |
| Resolve di startup | **sebagian** resolve di startup (klien model), sebagian per-call (tool) |
| Validasi config saat boot | Validasi JSON schema semua tool saat boot |

Tiga perbedaan yang penting, dan semuanya adalah soal lifecycle:

1. **Key datang dari LLM, bukan dari config.** `NotRegisteredError` berubah dari
   bug config menjadi kondisi runtime yang normal — LLM berhalusinasi nama tool.
   Jadi `resolve` di jalur ini harus menghasilkan pesan error yang **dikembalikan
   ke LLM sebagai hasil tool**, bukan exception yang menjatuhkan request.
2. **Tool butuh konteks per-request** (user mana, izin apa, trace id). Jadi
   scope-nya request, bukan process — sementara klien LLM-nya tetap process
   (connection pool, sama seperti payment provider di sini).
3. **Registry sekaligus jadi sumber dokumentasi.** Daftar tool harus
   diserialisasi menjadi JSON schema untuk dikirim ke LLM. Jadi `Registry`
   butuh method `describe()`, bukan cuma `resolve()`.

Detail lengkap dengan kode: [roadmap/phase-09-ai-agent-transfer.md](../roadmap/phase-09-ai-agent-transfer.md).

---

## 10. Checklist review

Sebelum merge PR yang menyentuh registry:

- [ ] Factory, bukan instance, yang disimpan di registry.
- [ ] Decorator mengembalikan objek yang didekorasi.
- [ ] Registrasi ganda pada key yang sama → error, kecuali `override=True`.
- [ ] Pesan `NotRegisteredError` mencantumkan key yang tersedia.
- [ ] Modul provider dipastikan ter-import (dengan `# noqa: F401`).
- [ ] Validasi key dari config dilakukan saat startup, bukan saat dipakai.
- [ ] Scope setiap objek yang di-resolve sudah dipilih secara sadar dan dicatat.
- [ ] Objek yang punya resource masuk ke `AsyncExitStack`.
- [ ] `resolve()` hanya dipanggil di composition root, tidak di business logic.
- [ ] Ada tes yang mengganti implementasi lewat registry.
