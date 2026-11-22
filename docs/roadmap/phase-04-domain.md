# Phase 04 — Domain: state machine, uang, konkurensi

**Branch:** `feat/phase-04-domain` · **Estimasi:** 3–4 hari
**Utang yang dibayar:** D5, D6, D7, D8

---

## Tujuan

Memisahkan logika bisnis murni dari infrastruktur, lalu memperbaiki tiga kelas
bug yang sudah ada di baseline dan belum pernah terlihat: uang berbasis float,
waktu tanpa timezone, dan invariant yang hanya dijaga kode aplikasi.

## Prasyarat

Phase 03 selesai. Baca
[concepts/state-management-patterns.md bagian 6](../concepts/state-management-patterns.md#6-state-machine-sebagai-pola-state).

## Konsep

Domain murni vs infrastruktur · Decimal untuk uang · datetime aware ·
guard pada transisi · pessimistic vs optimistic locking · invariant di DB

---

## Task

### Task 1 — Lapisan `domain/` yang tidak tahu apa pun soal I/O

```
app/domain/order/
├── status.py         OrderStatus, VALID_TRANSITION, can_transition
├── guards.py         aturan tambahan di luar status asal
├── pricing.py        perhitungan total dengan Decimal
└── transitions.py    handler efek samping (dari Phase 03)
```

Aturannya keras: file di `domain/` **tidak boleh** meng-import `sqlalchemy`,
`fastapi`, atau apa pun dari `app.core`. Tegakkan dengan tes:

```python
def test_domain_tidak_bergantung_pada_infrastruktur():
    for path in Path("app/domain").rglob("*.py"):
        src = path.read_text()
        for terlarang in ("sqlalchemy", "fastapi", "app.core", "app.repositories"):
            assert terlarang not in src, f"{path} mengimpor {terlarang}"
```

Tes seperti ini terlihat pedantic, tapi dialah yang mencegah lapisan domain
perlahan menjadi lapisan service biasa. Tanpa penegakan otomatis, batas
arsitektur selalu luntur.

Hasilnya: `can_transition` dan `calculate_total` bisa dites dengan ribuan kasus
tanpa Postgres sama sekali, dan tesnya selesai dalam milidetik.

### Task 2 — Uang pakai `Decimal` (D6)

Masalah di baseline: `Mapped[float] = mapped_column(Numeric(10, 2))`. Kolom DB
benar (`NUMERIC`), tapi SQLAlchemy mengkonversinya ke `float` di Python.

```python
>>> 0.1 + 0.2 == 0.3
False
>>> float(Decimal("19.99")) * 3
59.97000000000001
```

Dengan 10.000 order, selisih pembulatan menjadi angka yang bisa dilihat di
laporan keuangan — dan tidak bisa dijelaskan.

```python
# models/order.py
total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
unit_price:   Mapped[Decimal] = mapped_column(Numeric(12, 2))
subtotal:     Mapped[Decimal] = mapped_column(Numeric(12, 2))
```

```python
# domain/order/pricing.py
TWO_PLACES = Decimal("0.01")

def line_subtotal(unit_price: Decimal, quantity: int) -> Decimal:
    return (unit_price * quantity).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

def order_total(subtotals: Iterable[Decimal]) -> Decimal:
    return sum(subtotals, Decimal("0")).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
```

Pembulatan dilakukan **per baris, lalu dijumlahkan** — bukan dijumlahkan lalu
dibulatkan. Dua urutan itu menghasilkan angka berbeda, dan yang pertama adalah
yang cocok dengan apa yang dilihat user di struk per-baris.

Di batas Pydantic, serialisasi sebagai string agar presisinya tidak hilang di
JSON (`number` di JSON adalah float ganda di banyak parser JS):

```python
class OrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    total_amount: Annotated[Decimal, PlainSerializer(str, return_type=str)]
```

Konsekuensinya frontend harus memperlakukannya sebagai string dan memformat
dengan `Intl.NumberFormat` — ditangani di Phase 07. Ini trade-off yang sadar:
sedikit kerja di frontend untuk menghilangkan satu kelas bug uang sepenuhnya.

### Task 3 — Datetime yang aware (D5)

Baseline memakai `datetime.now()` (naive, zona waktu server) dan kolom
`DateTime` tanpa timezone. Dua bug yang mengintai: deadline bergeser kalau
server pindah zona, dan perbandingan naive-vs-aware melempar `TypeError` begitu
ada satu nilai aware masuk.

```python
# app/core/clock.py
def utcnow() -> datetime:
    return datetime.now(UTC)

class Clock(Protocol):
    def now(self) -> datetime: ...

class FrozenClock:                      # untuk tes
    def __init__(self, at: datetime) -> None: self._at = at
    def now(self) -> datetime: return self._at
```

```python
created_at: Mapped[datetime] = mapped_column(
    DateTime(timezone=True), server_default=func.now()
)
payment_deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True))
```

Migrasi Alembic untuk ini perlu ditulis manual — autogenerate tidak selalu
mendeteksi perubahan `DateTime` → `DateTime(timezone=True)`:

```python
op.execute(
    "ALTER TABLE orders ALTER COLUMN payment_deadline "
    "TYPE TIMESTAMPTZ USING payment_deadline AT TIME ZONE 'UTC'"
)
```

`Clock` sebagai Protocol bukan over-engineering: menguji logika kedaluwarsa
memerlukan kontrol atas waktu. Alternatifnya `freezegun`, yang mem-patch secara
global dan punya interaksi yang tidak menyenangkan dengan asyncio. Satu
Protocol tiga baris lebih murah.

### Task 4 — Guard pada transisi

Status asal saja tidak cukup untuk memutuskan sebagian transisi:

```python
# app/domain/order/guards.py
class Guard(Protocol):
    def __call__(self, order: OrderSnapshot, now: datetime) -> None:
        """Melempar GuardFailedError kalau transisi tidak boleh."""

def deadline_belum_lewat(order: OrderSnapshot, now: datetime) -> None:
    if order.payment_deadline < now:
        raise GuardFailedError(
            f"deadline pembayaran sudah lewat pada {order.payment_deadline.isoformat()}"
        )

GUARDS: Mapping[tuple[OrderStatus, OrderStatus], tuple[Guard, ...]] = {
    (OrderStatus.PENDING, OrderStatus.PAID): (deadline_belum_lewat,),
}
```

Kasus nyata yang ditangkapnya: webhook pembayaran datang terlambat, setelah job
expire sudah menjalankan `PENDING → EXPIRED`. Tanpa guard, urutan event yang
tidak terduga bisa menghasilkan order `PAID` yang reservasi stoknya sudah
dilepas — order yang dibayar tanpa barang. Tangani eksplisit di Phase 05
(perlu refund, bukan perlu di-`PAID`).

`OrderSnapshot` adalah dataclass biasa, bukan model SQLAlchemy — itulah cara
guard tetap bebas dari infrastruktur.

### Task 5 — Invariant ditegakkan di database (D8)

Sampai sekarang I2 (`stock ≥ reserved_stock ≥ 0`) hanya dijaga kode Python.
Artinya satu bug, satu migrasi data yang salah, atau satu `UPDATE` manual di
psql cukup untuk merusaknya secara permanen tanpa ada yang tahu.

```python
# migrasi Alembic
op.create_check_constraint("ck_products_stock_nonneg", "products", "stock >= 0")
op.create_check_constraint(
    "ck_products_reserved_valid", "products",
    "reserved_stock >= 0 AND reserved_stock <= stock",
)
op.create_check_constraint("ck_orders_total_positive", "orders", "total_amount > 0")
op.create_check_constraint("ck_order_items_qty_positive", "order_items", "quantity > 0")
```

Database adalah garis pertahanan terakhir, dan satu-satunya yang tidak bisa
dilewati oleh bug aplikasi. Setelah ini, bug yang akan merusak data berubah
menjadi `IntegrityError` yang keras dan terlihat di log.

Tulis tes yang membuktikan constraint-nya aktif:

```python
async def test_db_menolak_reserved_melebihi_stock(session):
    session.add(Product(name="x", price=Decimal("1"), stock=5, reserved_stock=10))
    with pytest.raises(IntegrityError):
        await session.commit()
```

Catatan: `reserved_stock <= stock` memaksa urutan operasi tertentu saat
pengiriman. Mengurangi `stock` sebelum `reserved_stock` akan melanggar constraint
di tengah transaksi. Postgres mengevaluasi CHECK per-statement, jadi kurangi
`reserved_stock` lebih dulu. Ini akan terasa saat mengerjakannya — dan itu
pelajaran yang bagus tentang bagaimana constraint DB membentuk kode.

### Task 6 — Optimistic locking yang benar-benar dipakai (D7)

Kolom `version` ada di baseline tapi tidak pernah dipakai. Aktifkan:

```python
class Product(Base):
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    __mapper_args__ = {"version_id_col": version}
```

Dengan ini SQLAlchemy menambahkan `WHERE version = :lama` di setiap `UPDATE` dan
melempar `StaleDataError` kalau tidak ada baris yang terpengaruh.

Dua model konkurensi hidup bersama di sistem ini, sengaja (ADR-06):

| | Pessimistic (`FOR UPDATE`) | Optimistic (`version`) |
|---|---|---|
| Dipakai untuk | pengurangan stok saat order | update produk oleh admin |
| Cara kerja | transaksi lain **menunggu** | transaksi kedua **gagal**, lalu retry |
| Cocok saat | konflik sering, harus serial | konflik jarang, gagal boleh |
| Biaya | lock contention, risiko deadlock | perlu logika retry |

Punya keduanya dalam satu codebase membuat perbedaannya bisa dibandingkan
langsung, bukan dihafal.

### Task 7 — Rapikan `create_order` dengan domain

```python
async def create_order(self, data: OrderCreate, *, idempotency_key: str | None) -> Order:
    if idempotency_key:
        if existing := await self._orders.get_by_idempotency_key(idempotency_key):
            return existing

    products = await self._products.lock_by_ids([i.product_id for i in data.items])

    if missing := {i.product_id for i in data.items} - products.keys():
        raise NotFoundError(f"produk tidak ditemukan: {sorted(missing)}")

    # validasi stok — murni domain, tanpa I/O
    for item in data.items:
        p = products[item.product_id]
        if p.available_stock < item.quantity:
            raise InsufficientStockError(
                f"'{p.name}' tersisa {p.available_stock}, diminta {item.quantity}"
            )

    lines = [
        OrderLine(
            product_id=p.id, product_name=p.name, unit_price=p.price,
            quantity=item.quantity,
            subtotal=line_subtotal(p.price, item.quantity),
        )
        for item in data.items
        if (p := products[item.product_id])
    ]
    now = self._clock.now()
    order = Order(
        customer_email=data.customer_email,
        total_amount=order_total(l.subtotal for l in lines),
        idempotency_key=idempotency_key,
        payment_deadline=now + timedelta(
            minutes=self._settings.ORDER_PAYMENT_TIMEOUT_MINUTES
        ),
        status=OrderStatus.PENDING,
        items=[OrderItem(**asdict(l)) for l in lines],
    )
    for item in data.items:
        products[item.product_id].reserved_stock += item.quantity

    self._orders.add(order)
    self._session.add(OrderEvent(
        order=order, from_status=None, to_status=OrderStatus.PENDING,
        triggered_by="customer", metadata_json={"email": data.customer_email},
    ))
    try:
        await self._session.commit()
    except IntegrityError:
        await self._session.rollback()
        if idempotency_key:
            if existing := await self._orders.get_by_idempotency_key(idempotency_key):
                return existing          # race: request kembar, yang ini kalah
        raise
    return order

```

Dua perbaikan dibanding baseline, selain Decimal dan Clock:

- `items=[...]` di konstruktor menggantikan `flush()` lalu loop `add()`. Cascade
  relationship menangani foreign key-nya, jadi satu flush ekstra hilang.
- `raise` kosong di `except IntegrityError` mempertahankan exception asli alih-alih
  membungkusnya jadi `OrderServiceError(str(e))`. Baseline menelan informasi
  constraint mana yang dilanggar — yang persis informasi yang dibutuhkan saat
  men-debug.

### Task 8 — Tes domain yang menyeluruh

```python
@pytest.mark.parametrize("dari", list(OrderStatus))
@pytest.mark.parametrize("ke", list(OrderStatus))
def test_hanya_transisi_di_tabel_yang_sah(dari, ke):
    assert can_transition(dari, ke) == (ke in VALID_TRANSITION[dari])

@pytest.mark.parametrize("status", [OrderStatus.DELIVERED, OrderStatus.CANCELLED,
                                    OrderStatus.EXPIRED])
def test_status_terminal_tidak_punya_jalan_keluar(status):
    assert not any(can_transition(status, ke) for ke in OrderStatus)

def test_pembulatan_per_baris_bukan_per_total():
    # 3 × 19.99 = 59.97, bukan 59.97000000000001
    assert line_subtotal(Decimal("19.99"), 3) == Decimal("59.97")

def test_guard_menolak_pembayaran_setelah_deadline():
    order = OrderSnapshot(status=OrderStatus.PENDING,
                          payment_deadline=datetime(2026, 1, 1, tzinfo=UTC))
    with pytest.raises(GuardFailedError):
        check_guards(OrderStatus.PENDING, OrderStatus.PAID, order,
                     now=datetime(2026, 1, 2, tzinfo=UTC))
```

Tes pertama adalah contoh keuntungan transition table: 36 kombinasi diuji
otomatis dari tabelnya sendiri. Dengan `if/elif`, cakupan tes bergantung pada
imajinasi penulisnya.

---

## Exit criteria

- [ ] `app/domain/` tidak meng-import sqlalchemy/fastapi/app.core — ditegakkan tes.
- [ ] Tidak ada `float` untuk uang di seluruh backend; `Mapped[Decimal]` di model.
- [ ] Tidak ada `datetime.now()` tanpa timezone; semua lewat `Clock`.
- [ ] Kolom waktu bertipe `TIMESTAMPTZ` di Postgres (cek lewat `\d orders`).
- [ ] Empat CHECK constraint aktif, dan ada tes yang membuktikan penolakannya.
- [ ] `version_id_col` aktif; ada tes `StaleDataError` pada update bersamaan.
- [ ] Tes transisi parametrized atas semua kombinasi status lewat.
- [ ] Tes domain berjalan **tanpa** database (< 1 detik).

## Git

```bash
git checkout dev && git pull origin dev
git checkout -b feat/phase-04-domain

git add backend/app/domain/ backend/tests/unit/
git commit -m "refactor(domain): ekstrak logika murni ke app/domain

State machine, guard, dan pricing dipisah dari persistence sehingga
bisa dites tanpa Postgres. Ada tes yang menegakkan bahwa domain tidak
mengimpor sqlalchemy/fastapi."

git add backend/app/models/ backend/alembic/versions/
git commit -m "fix(order): uang pakai Decimal, bukan float

Mapped[float] di atas Numeric membuat SQLAlchemy mengonversi ke float,
sehingga 19.99 * 3 menghasilkan 59.97000000000001. Pembulatan dilakukan
per baris lalu dijumlahkan, cocok dengan struk per-baris yang dilihat user."

git add backend/app/core/clock.py
git commit -m "fix(order): datetime aware + Clock yang bisa disuntik

datetime.now() naive membuat deadline bergeser kalau zona server berubah,
dan perbandingan naive-vs-aware melempar TypeError begitu ada satu nilai
aware masuk. Clock sebagai Protocol dipilih daripada freezegun karena
freezegun mem-patch global dan berinteraksi buruk dengan asyncio."

git add backend/alembic/versions/
git commit -m "feat(db): CHECK constraint untuk invariant stok dan total

Invariant I2 sebelumnya hanya dijaga kode Python, jadi satu UPDATE manual
di psql cukup untuk merusak data secara permanen tanpa terdeteksi."

git add backend/app/models/product.py
git commit -m "feat(product): aktifkan optimistic locking lewat version_id_col"

git push -u origin feat/phase-04-domain
gh pr create --base dev --title "Phase 04 — domain, uang, konkurensi" --fill
```

## Refleksi

1. Kenapa `float` tidak boleh untuk uang? Tunjukkan satu contoh numerik.
2. Kenapa pembulatan per baris berbeda hasilnya dari pembulatan total? Kapan
   perbedaan itu jadi masalah nyata?
3. Apa bedanya `DateTime` dan `DateTime(timezone=True)` di level penyimpanan
   Postgres?
4. Kenapa CHECK constraint di DB perlu padahal kode Python sudah memvalidasi?
5. Kapan pessimistic locking, kapan optimistic? Berikan satu kasus di mana
   memilih yang salah menyebabkan masalah nyata.
6. Kenapa `reserved_stock` harus dikurangi sebelum `stock` saat pengiriman?
7. Guard menolak `PENDING → PAID` setelah deadline. Lalu uang yang sudah masuk
   ke gateway bagaimana? Siapa yang bertanggung jawab menyelesaikannya?

## Berikutnya

[Phase 05 — Webhook & idempotensi](phase-05-webhook.md)
