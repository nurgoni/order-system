# Phase 03 — Registry: register → registry → resolve

**Branch:** `feat/phase-03-registry` · **Estimasi:** 3–4 hari
**Utang yang dibayar:** D10

---

## Tujuan

Mengimplementasikan registry **tiga kali**, dengan tiga scope lifecycle yang
berbeda, sehingga perbedaan antara "cara membuat" dan "berapa lama hidup"
menjadi pengalaman langsung, bukan teori.

Ini phase yang menjawab pertanyaan #2, dan ini phase inti dari seluruh roadmap.

## Prasyarat

Phase 02 selesai (registry butuh container sebagai tempat tinggal hasil resolve).
Baca [concepts/registry-pattern.md](../concepts/registry-pattern.md) sampai habis
— termasuk bagian 7 tentang anti-pattern.

## Konsep

`Protocol` vs ABC · dekorator sebagai registrasi · discovery dan masalah import ·
scope resolusi · validasi startup · composition root vs service locator

## Tiga registry yang dibangun

| # | Registry | Key | Scope hasil | Alasan scope-nya |
|---|---|---|---|---|
| 1 | notification channel | `"console"`, `"email"` | process | memegang SMTP/HTTP client |
| 2 | payment provider | `"fake"`, `"midtrans"` | process | memegang HTTP client |
| 3 | transition handler | `(from, to)` | call | stateless, konstruksi gratis |

Urutannya sengaja: nomor 1 paling sederhana (D10 — ada file service notifikasi
yang kosong dan `add_task` yang dikomentari), nomor 3 paling halus.

---

## Task

### Task 1 — `Registry[T]` generik

Implementasi lengkap ada di
[concepts/registry-pattern.md bagian 3](../concepts/registry-pattern.md#langkah-2--registry-generik).
Tulis sendiri dari pemahaman, jangan salin — lalu bandingkan.

Yang wajib ada:

- `register(key, *, override=False)` sebagai dekorator yang **mengembalikan**
  objek yang didekorasi.
- `resolve(key, **kwargs)` yang melempar `NotRegisteredError` berisi daftar key
  yang tersedia.
- Registrasi ganda → `AlreadyRegisteredError`, kecuali `override=True`.
- `keys()` dan `__contains__`.
- Generik atas `T` sehingga mypy tahu tipe hasil `resolve`.

Tambahkan juga `freeze()`:

```python
def freeze(self) -> None:
    """Dipanggil setelah lifespan selesai resolve. Registrasi setelah ini error."""
    self._frozen = True
```

Alasannya: registrasi yang terjadi **setelah** startup hampir selalu bug —
biasanya berarti ada modul yang di-import secara lazy di jalur request, dan
provider baru itu tidak akan pernah tervalidasi. `freeze()` mengubah bug halus
itu menjadi error yang jelas.

### Task 2 — Registry notifikasi (yang paling sederhana)

```python
# app/providers/notification/base.py
class NotificationEvent(StrEnum):
    ORDER_CREATED = "order_created"
    ORDER_PAID = "order_paid"
    ORDER_SHIPPED = "order_shipped"
    ORDER_EXPIRED = "order_expired"

@runtime_checkable
class NotificationChannel(Protocol):
    name: str
    async def send(
        self, event: NotificationEvent, recipient: str, payload: Mapping[str, Any]
    ) -> None: ...

notification_registry: Registry[NotificationChannel] = Registry("notification channel")
```

Tiga implementasi:

```python
# app/providers/notification/console.py  — default untuk dev
@notification_registry.register("console")
class ConsoleChannel:
    name = "console"
    async def send(self, event, recipient, payload) -> None:
        logger.info("notifikasi", extra={"event": event, "to": recipient, **payload})

# app/providers/notification/email.py
@notification_registry.register("email")
def make_email_channel(settings: Settings, **_: Any) -> NotificationChannel:
    if not settings.SMTP_HOST:
        raise ConfigError("SMTP_HOST wajib diisi kalau channel 'email' aktif")
    return EmailChannel(host=settings.SMTP_HOST, port=settings.SMTP_PORT)

# app/providers/notification/null.py  — untuk tes
@notification_registry.register("null")
class NullChannel:
    name = "null"
    async def send(self, event, recipient, payload) -> None:
        return None
```

Perhatikan perbedaan bentuk: `console` mendaftarkan **kelas**, `email`
mendaftarkan **fungsi factory** karena butuh validasi config. Keduanya sah, dan
registry tidak peduli bedanya — yang penting hasilnya memenuhi Protocol.

`ConfigError` yang dilempar factory akan muncul **saat startup** (karena resolve
terjadi di lifespan), bukan saat ada order pertama yang perlu dikirimi email.
Ini manfaat utama fail-fast yang dibahas di Phase 01.

### Task 3 — Discovery

```python
# app/providers/notification/__init__.py
"""
Side-effect import: dekorator @register hanya jalan kalau modulnya di-import.
JANGAN hapus baris ini — `# noqa: F401` menandai bahwa ini disengaja.
"""
from app.providers.notification import console, email, null  # noqa: F401
```

**Lakukan eksperimen ini sebelum menulis `__init__.py` di atas.** Hapus/komentari
import-nya, start aplikasi dengan `NOTIFICATION_CHANNELS=["console"]`, dan lihat
errornya. Rasa bingung selama 30 detik itu adalah pelajaran yang tidak bisa
disampaikan dokumen. Lihat
[concepts/registry-pattern.md bagian 5](../concepts/registry-pattern.md#5-discovery-kenapa-registry-saya-kosong).

### Task 4 — Resolve di `build_container` + validasi startup

```python
# app/container.py
def _resolve_channels(settings: Settings) -> Mapping[str, NotificationChannel]:
    import app.providers.notification  # noqa: F401  — discovery

    unknown = set(settings.NOTIFICATION_CHANNELS) - set(notification_registry.keys())
    if unknown:
        raise ConfigError(
            f"channel notifikasi tidak dikenal: {sorted(unknown)}. "
            f"Tersedia: {notification_registry.keys()}"
        )
    return {
        key: notification_registry.resolve(key, settings=settings)
        for key in settings.NOTIFICATION_CHANNELS
    }
```

Tambahkan ke `AppContainer`:

```python
@dataclass(frozen=True, slots=True)
class AppContainer:
    settings: Settings
    engine: AsyncEngine
    sessionmaker: async_sessionmaker[AsyncSession]
    notification_channels: Mapping[str, NotificationChannel]   # baru
    payment: PaymentProvider                                   # Task 5
```

### Task 5 — Registry payment (provider yang punya resource)

```python
# app/providers/payment/base.py
class PaymentResult(BaseModel):
    reference: str
    redirect_url: str | None = None

class PaymentError(DomainError): ...
class PaymentDeclinedError(PaymentError):
    status_code, code = 402, "payment_declined"

@runtime_checkable
class PaymentProvider(Protocol):
    name: str
    async def create_charge(
        self, order_number: str, amount: Decimal, email: str
    ) -> PaymentResult: ...
    def verify_webhook(self, body: bytes, signature: str) -> bool: ...
    def parse_webhook(self, body: bytes) -> WebhookEvent: ...

payment_registry: Registry[PaymentProvider] = Registry("payment provider")
```

Dua implementasi: `fake` (auto-approve, untuk dev dan tes) dan `midtrans`
(butuh HTTP client — boleh distub dulu, yang penting bentuk lifecycle-nya benar).

Di sinilah pelajaran scope terjadi. **Lakukan kesalahannya dulu dengan sengaja:**

```python
# app/api/deps.py — SENGAJA SALAH, untuk dirasakan
def get_payment(c: Container) -> PaymentProvider:
    return payment_registry.resolve(                     # resolve per request!
        c.settings.PAYMENT_PROVIDER,
        settings=c.settings,
        http_client=httpx.AsyncClient(),                 # client baru per request!
    )
```

Lalu buktikan kerusakannya:

```bash
# 200 request, lalu lihat jumlah file descriptor naik dan tidak turun
for i in $(seq 200); do curl -s localhost:8000/products > /dev/null; done
ls /proc/$(pgrep -f uvicorn | head -1)/fd | wc -l
```

Python juga akan mencetak `ResourceWarning: unclosed <socket ...>`. **Ini**
jawaban untuk "kenapa lifecycle penting". Setelah merasakannya, perbaiki:
resolve sekali di `build_container`, HTTP client masuk `AsyncExitStack`.

```python
# app/container.py — yang benar
http_client = await stack.enter_async_context(httpx.AsyncClient(timeout=10.0))
payment = payment_registry.resolve(
    settings.PAYMENT_PROVIDER, settings=settings, http_client=http_client
)
```

### Task 6 — Registry transition handler (scope call)

Registry ketiga, dengan key berupa tuple. Ini menyelesaikan duplikasi yang ada
di baseline: logika pembebasan `reserved_stock` muncul tiga kali di
`ship_order`, `cancel_order`, dan `expire_pending_orders` — dengan bentuk yang
mirip tapi tidak identik.

```python
# app/domain/order/transitions.py
class TransitionContext(NamedTuple):
    order: Order
    products: Mapping[int, Product]
    triggered_by: str
    metadata: Mapping[str, Any]

TransitionHandler = Callable[[TransitionContext], Awaitable[None]]

transition_registry: Registry[TransitionHandler] = Registry("transition handler")

@transition_registry.register("pending->paid")
async def on_paid(ctx: TransitionContext) -> None:
    ctx.order.paid_at = utcnow()

@transition_registry.register("paid->shipped")
async def on_shipped(ctx: TransitionContext) -> None:
    """Stok fisik berkurang, reservasi dilepas."""
    for item in ctx.order.items:
        product = ctx.products[item.product_id]
        product.stock -= item.quantity
        product.reserved_stock -= item.quantity
    ctx.order.shipped_at = utcnow()

@transition_registry.register("pending->expired")
@transition_registry.register("pending->cancelled")
async def release_reservation(ctx: TransitionContext) -> None:
    """Reservasi dilepas, stok fisik tidak berubah."""
    for item in ctx.order.items:
        ctx.products[item.product_id].reserved_stock -= item.quantity
    ctx.order.cancelled_at = utcnow()
```

Perhatikan dekorator bertumpuk pada `release_reservation`: satu handler untuk
dua transisi yang efeknya identik. Itu bisa karena dekorator `register`
mengembalikan fungsi aslinya — kalau lupa `return factory` di Task 1, tumpukan
ini akan gagal, dan errornya sangat membingungkan. Ini tes praktis bahwa
`Registry` ditulis dengan benar.

Service memakainya:

```python
async def transition(self, order, new_status, *, triggered_by, metadata=None):
    if not can_transition(order.status, new_status):
        raise InvalidStateTransitionError(
            f"tidak bisa dari {order.status.value} ke {new_status.value}"
        )
    key = f"{order.status.value}->{new_status.value}"
    products = await self._products.lock_by_ids(
        [i.product_id for i in order.items]
    ) if key in transition_registry else {}

    old = order.status
    order.status = new_status
    if key in transition_registry:
        handler = transition_registry.resolve(key)
        await handler(TransitionContext(order, products, triggered_by, metadata or {}))

    self._session.add(OrderEvent(
        order_id=order.id, from_status=old, to_status=new_status,
        triggered_by=triggered_by, metadata_json=dict(metadata or {}),
    ))
```

Sekarang `ship_order`, `cancel_order`, dan `expire_pending_orders` semuanya
memanggil satu fungsi `transition` yang sama. Invariant I2 dan I5 dijaga di satu
tempat, bukan tiga.

### Task 7 — Notifikasi dipanggil lewat `BackgroundTasks` (D10)

Aktifkan kembali `add_task` yang dikomentari di baseline:

```python
@router.post("", response_model=OrderResponse, status_code=201)
async def create_order(
    data: OrderCreate, svc: OrderServiceDep, bg: BackgroundTasks, c: Container,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> Order:
    order = await svc.create_order(data, idempotency_key=idempotency_key)
    bg.add_task(
        notify_all, c.notification_channels, NotificationEvent.ORDER_CREATED,
        order.customer_email, {"order_number": order.order_number},
    )
    return order
```

```python
async def notify_all(channels, event, recipient, payload) -> None:
    results = await asyncio.gather(
        *(ch.send(event, recipient, payload) for ch in channels.values()),
        return_exceptions=True,
    )
    for ch, result in zip(channels.values(), results, strict=True):
        if isinstance(result, Exception):
            logger.error("channel gagal", extra={"channel": ch.name, "error": str(result)})
```

`return_exceptions=True` penting: tanpa itu, satu channel yang gagal akan
membatalkan pengiriman ke channel lain.

> **Catat keterbatasannya sekarang, jangan diperbaiki di phase ini.**
> `BackgroundTasks` berjalan di proses yang sama dan **hilang kalau proses
> mati**. Order sudah ter-commit, tapi notifikasinya tidak pernah terkirim, dan
> tidak ada jejak bahwa itu terjadi. Ini masalah nyata, dan ini yang
> diselesaikan Phase 06 dengan outbox pattern. Tulis komentar `# TODO(phase-06)`
> di kode agar kaitannya terlihat.

### Task 8 — Tes

```python
async def test_resolve_key_tidak_dikenal_menyebut_pilihan():
    with pytest.raises(NotRegisteredError, match="Tersedia:"):
        notification_registry.resolve("tidak-ada")

async def test_startup_gagal_kalau_channel_tidak_dikenal():
    with pytest.raises(ConfigError, match="tidak dikenal"):
        async with build_container(Settings(NOTIFICATION_CHANNELS=["telepati"], ...)):
            pass

async def test_registrasi_ganda_ditolak():
    r: Registry[object] = Registry("x")
    r.register("a")(object)
    with pytest.raises(AlreadyRegisteredError):
        r.register("a")(object)
    r.register("a", override=True)(object)       # ini harus boleh

async def test_dekorator_mengembalikan_objek_asli():
    r: Registry[object] = Registry("x")
    @r.register("a")
    def f() -> str: return "halo"
    assert f() == "halo"                         # bukan None

async def test_ganti_payment_provider_lewat_registry(client):
    @payment_registry.register("selalu-gagal", override=True)
    def _make(**kw): raise PaymentDeclinedError("kartu ditolak")
    # ... assert API mengembalikan 402
```

Tes keempat terlihat sepele tapi menangkap kesalahan `return factory` yang
paling sering terjadi. Tes kedua adalah bukti bahwa fail-fast benar-benar
bekerja.

**Isolasi registry di tes.** Registry adalah state global, jadi registrasi di
dalam tes akan bocor ke tes lain. Tambahkan fixture:

```python
@pytest.fixture(autouse=True)
def isolate_registries():
    snapshots = {r: dict(r._factories) for r in ALL_REGISTRIES}
    yield
    for r, snap in snapshots.items():
        r._factories.clear()
        r._factories.update(snap)
```

---

## Exit criteria

- [ ] `Registry[T]` generik, dengan `register`/`resolve`/`keys`/`freeze`,
      dan mypy tahu tipe hasil `resolve`.
- [ ] Tiga registry jalan: notification (process), payment (process),
      transition (call).
- [ ] `NOTIFICATION_CHANNELS=["salah"]` → proses **tidak mau start**, dengan
      pesan yang menyebutkan pilihan yang ada.
- [ ] `grep -rn "registry.resolve" backend/app/` hanya muncul di `container.py`
      dan `services/order_service.py` (untuk transition handler).
- [ ] Tidak ada `httpx.AsyncClient()` dibuat di luar `build_container`.
- [ ] `ship`/`cancel`/`expire` semuanya lewat satu fungsi `transition`.
- [ ] Mengganti provider pembayaran = mengubah satu baris di `.env`.
- [ ] Semua tes di Task 8 lewat, dan fixture isolasi registry aktif.
- [ ] Checklist di [registry-pattern.md bagian 10](../concepts/registry-pattern.md#10-checklist-review) tercentang.

## Git

```bash
git checkout dev && git pull origin dev
git checkout -b feat/phase-03-registry

git add backend/app/core/registry.py backend/tests/unit/test_registry.py
git commit -m "feat(registry): Registry[T] generik dengan register/resolve/freeze

Menyimpan factory, bukan instance, sehingga scope hasil resolve
ditentukan oleh pemanggil, bukan oleh registry. freeze() menolak
registrasi setelah startup karena provider yang didaftarkan setelah
itu tidak akan pernah tervalidasi."

git add backend/app/providers/notification/
git commit -m "feat(notification): channel notifikasi lewat registry

Mengisi services/notification_serice.py yang kosong (dan salah ketik).
Channel email memvalidasi SMTP_HOST di factory, jadi config yang salah
menggagalkan startup, bukan menggagalkan order pertama."

git add backend/app/container.py
git commit -m "feat(container): resolve provider di startup + validasi key"

git add backend/app/providers/payment/
git commit -m "feat(payment): payment provider lewat registry

Implementasi pertama resolve per-request dan membuat httpx.AsyncClient
baru setiap kali; terlihat dari ResourceWarning dan jumlah FD yang naik
terus di bawah 200 request. Sekarang di-resolve sekali di lifespan dan
client-nya masuk AsyncExitStack.

Pelajaran: registry menentukan CARA MEMBUAT; scope ditentukan terpisah
oleh siapa yang memanggil resolve."

git add backend/app/domain/order/transitions.py backend/app/services/
git commit -m "refactor(order): efek samping transisi lewat registry

Pembebasan reserved_stock sebelumnya diduplikasi di ship_order,
cancel_order, dan expire_pending_orders dengan bentuk yang mirip tapi
tidak identik. Sekarang satu handler per transisi, dan invariant I2/I5
dijaga di satu tempat."

git add backend/app/routers/orders.py
git commit -m "feat(order): kirim notifikasi via BackgroundTasks

Keterbatasan yang diterima untuk sekarang: BackgroundTasks hilang kalau
proses mati, tanpa jejak. Diselesaikan Phase 06 dengan outbox."

git push -u origin feat/phase-03-registry
gh pr create --base dev --title "Phase 03 — registry: register, resolve, lifecycle" --fill
```

## Refleksi

Jawab tanpa melihat catatan. Ini phase inti.

1. Kenapa registry menyimpan factory, bukan instance? Sebutkan dua hal yang
   menjadi mustahil kalau dia menyimpan instance.
2. Tulis skenario lengkap "registry saya kosong": kenapa terjadi, dan empat cara
   memperbaikinya beserta trade-off masing-masing.
3. Payment provider process-scoped, transition handler call-scoped. Apa yang
   menentukan perbedaannya? Berikan aturan umum yang bisa dipakai untuk provider
   baru yang belum ada.
4. Apa yang **sebenarnya** terjadi pada file descriptor saat provider di-resolve
   per request? Jelaskan sampai ke level socket.
5. Kenapa `resolve()` tidak boleh dipanggil dari dalam business logic? Apa nama
   anti-pattern-nya, dan apa gejalanya saat membaca kode?
6. Kenapa dekorator `register` **wajib** mengembalikan objek yang didekorasi?
   Apa gejalanya kalau lupa, dan kenapa gejalanya muncul jauh dari penyebabnya?
7. Kenapa `freeze()` ada? Bug macam apa yang ditangkapnya?
8. `Protocol` dipilih, bukan ABC. Kapan ABC justru lebih tepat?

## Berikutnya

[Phase 04 — Domain & konkurensi](phase-04-domain.md)
