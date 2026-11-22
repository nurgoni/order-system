# Phase 05 — Webhook pembayaran & idempotensi

**Branch:** `feat/phase-05-webhook` · **Estimasi:** 2 hari
**Utang yang dibayar:** D11

---

## Tujuan

Mengimplementasikan jalur masuk dari **sistem lain**, bukan dari user. Ini
melengkapi jawaban pertanyaan #1: ada perubahan state yang tidak berasal dari
klik siapa pun.

Model `ProcessedWebhook` sudah ada di baseline tapi tidak pernah dipakai (D11).
Phase ini memberinya pekerjaan.

## Prasyarat

Phase 04 selesai (butuh guard dan transition handler).

## Konsep

Idempotensi di sisi penerima · verifikasi signature HMAC · perbandingan
constant-time · at-least-once delivery · event terlambat dan di luar urutan

## Kenapa webhook berbeda dari request biasa

Lima asumsi yang berlaku untuk request user tapi **tidak** untuk webhook:

| Asumsi | Request user | Webhook |
|---|---|---|
| Dikirim sekali | ya | **tidak** — retry sampai dapat 2xx |
| Datang berurutan | biasanya | **tidak ada jaminan** |
| Pengirim bisa dipercaya | sudah terautentikasi | **harus diverifikasi sendiri** |
| Ada yang menunggu respons | user | tidak ada; tapi timeout memicu retry |
| Bisa gagal dan user retry manual | ya | gagal permanen = uang hilang |

Semua desain di phase ini adalah konsekuensi dari lima baris itu.

---

## Task

### Task 1 — Endpoint webhook

```python
# app/api/v1/webhooks.py
router = APIRouter(prefix="/webhooks", tags=["webhooks"])

@router.post("/payment", status_code=200)
async def payment_webhook(
    request: Request,
    svc: WebhookServiceDep,
    signature: Annotated[str | None, Header(alias="X-Signature")] = None,
) -> dict[str, str]:
    body = await request.body()          # raw bytes — WAJIB, lihat Task 2
    result = await svc.handle_payment_webhook(body, signature or "")
    return {"status": result.value}
```

Dua keputusan penting:

**Selalu kembalikan 200 untuk event yang valid tapi tidak bisa diproses.**
Mengembalikan 4xx/5xx untuk event yang *sudah* kita proses, atau untuk order
yang tidak kita kenal, akan membuat gateway retry selamanya. Yang pantas 4xx
hanyalah signature yang tidak valid; yang pantas 5xx hanyalah kegagalan kita
sendiri yang memang layak di-retry (DB down).

```python
class WebhookResult(StrEnum):
    PROCESSED = "processed"
    DUPLICATE = "duplicate"           # 200 — sudah pernah, tidak diproses lagi
    IGNORED = "ignored"               # 200 — event type yang tidak kita urus
    ORDER_NOT_FOUND = "order_not_found"   # 200 — jangan retry, tapi WARN di log
```

**Baca `await request.body()`, bukan `data: WebhookPayload`.** Verifikasi
signature dihitung atas byte mentah. Begitu Pydantic mem-parse lalu kita
men-serialisasi ulang untuk memverifikasi, urutan key atau spasi bisa berbeda
dan signature-nya **tidak akan pernah cocok**. Ini jam-jam debugging yang
dihemat oleh satu baris.

### Task 2 — Verifikasi signature

```python
# app/providers/payment/midtrans.py
def verify_webhook(self, body: bytes, signature: str) -> bool:
    expected = hmac.new(self._server_key.encode(), body, hashlib.sha512).hexdigest()
    return hmac.compare_digest(expected, signature)
```

`hmac.compare_digest`, bukan `==`. Perbandingan string biasa keluar lebih awal
pada byte pertama yang berbeda, sehingga waktu eksekusinya membocorkan berapa
banyak prefix yang benar. Dengan cukup banyak percobaan, signature valid bisa
ditebak byte demi byte. Ini bukan ancaman hipotetis — ini kelas serangan yang
sudah dipakai di dunia nyata.

Verifikasi adalah tanggung jawab **provider**, bukan router: setiap gateway
punya algoritma dan nama header yang berbeda. Jadi method ini bagian dari
Protocol `PaymentProvider` yang dibuat di Phase 03 — contoh konkret kenapa
registry berguna.

### Task 3 — Dedup lewat constraint database

```python
async def handle_payment_webhook(self, body: bytes, signature: str) -> WebhookResult:
    if not self._payment.verify_webhook(body, signature):
        raise UnauthorizedError("signature webhook tidak valid")   # → 401

    event = self._payment.parse_webhook(body)

    # Klaim event lewat unique constraint, bukan lewat SELECT-lalu-INSERT.
    self._session.add(ProcessedWebhook(
        event_id=event.id, event_type=event.type, provider=self._payment.name,
    ))
    try:
        await self._session.flush()
    except IntegrityError:
        await self._session.rollback()
        return WebhookResult.DUPLICATE
    ...
```

Kenapa bukan `SELECT ... IF NOT EXISTS ... INSERT`: dua webhook kembar yang
datang bersamaan akan **sama-sama** lolos SELECT, lalu sama-sama memproses
pembayaran. Unique constraint memindahkan keputusan ke satu tempat yang punya
jaminan atomik. Pola yang sama persis dengan idempotency key pada order — dan
baseline sudah benar di sana, jadi ini penerapan prinsip yang sama secara
konsisten.

`provider` ditambahkan ke tabel karena `event_id` hanya unik di dalam satu
gateway. Unique constraint-nya menjadi `(provider, event_id)`.

### Task 4 — Proses event

```python
    if event.type != "payment.settled":
        return WebhookResult.IGNORED

    order = await self._orders.get_by_order_number(event.order_number, with_items=True)
    if order is None:
        logger.warning("webhook untuk order tak dikenal",
                       extra={"order_number": event.order_number, "event_id": event.id})
        await self._session.commit()        # tetap commit klaimnya
        return WebhookResult.ORDER_NOT_FOUND

    if order.status == OrderStatus.PAID:
        await self._session.commit()
        return WebhookResult.DUPLICATE      # event beda, hasil sama

    try:
        await self._orders_svc.transition(
            order, OrderStatus.PAID,
            triggered_by="webhook",
            metadata={"event_id": event.id, "amount": str(event.amount)},
        )
    except (InvalidStateTransitionError, GuardFailedError) as exc:
        # Kasus nyata: order sudah EXPIRED oleh scheduler sebelum webhook tiba.
        # Uangnya sudah masuk. Ini butuh refund, bukan butuh di-PAID.
        logger.error("pembayaran untuk order yang tidak bisa dibayar",
                     extra={"order_number": order.order_number,
                            "status": order.status.value, "reason": str(exc)})
        self._session.add(OrderEvent(
            order_id=order.id, from_status=order.status, to_status=order.status,
            triggered_by="webhook", metadata_json={
                "needs_refund": True, "event_id": event.id, "reason": str(exc),
            },
        ))
        await self._session.commit()
        return WebhookResult.PROCESSED      # jangan minta gateway retry

    await self._session.commit()
    return WebhookResult.PROCESSED
```

Blok `except` itu adalah bagian paling penting dari phase ini. Ini **race
condition nyata**: order kedaluwarsa pada detik 900, webhook pembayaran tiba
pada detik 901. Dua pilihan desain:

| Pilihan | Konsekuensi |
|---|---|
| Paksa `PAID` | Reservasi stok sudah dilepas → bisa oversell. Order dibayar tanpa barang. |
| **Catat untuk refund** (dipilih) | Butuh proses refund, tapi data tetap konsisten. |

Tidak ada pilihan yang bebas rasa sakit, dan itulah pelajarannya: desain sistem
yang benar sering bukan soal menghindari masalah, tapi soal **memilih kegagalan
yang bisa dipulihkan**. Yang penting adalah masalahnya tercatat dan terlihat,
bukan hilang diam-diam.

### Task 5 — Endpoint pemicu untuk dev

Agar alur bisa dicoba tanpa gateway sungguhan:

```python
@router.post("/payment/simulate", include_in_schema=False)
async def simulate(order_number: str, request: Request, c: Container) -> dict:
    if c.settings.ENV == "prod":
        raise NotFoundError("endpoint tidak tersedia")   # 404, bukan 403
    body = json.dumps({
        "id": f"evt_{uuid4().hex[:12]}", "type": "payment.settled",
        "order_number": order_number,
    }).encode()
    signature = c.payment.sign_for_testing(body)
    ...
```

404, bukan 403: 403 mengonfirmasi bahwa endpoint-nya ada. Jangan beri tahu
informasi yang tidak perlu.

Penjagaan `ENV == "prod"` wajib. Endpoint seperti ini, kalau lolos ke produksi,
adalah cara gratis untuk menandai order apa pun sebagai dibayar.

### Task 6 — Tes

```python
async def test_signature_tidak_valid_ditolak(client):
    r = await client.post("/webhooks/payment", content=b"{}",
                          headers={"X-Signature": "salah"})
    assert r.status_code == 401

async def test_webhook_kembar_hanya_diproses_sekali(client, order, signed):
    body, sig = signed({"id": "evt_1", "type": "payment.settled",
                        "order_number": order.order_number})
    r1 = await client.post("/webhooks/payment", content=body,
                           headers={"X-Signature": sig})
    r2 = await client.post("/webhooks/payment", content=body,
                           headers={"X-Signature": sig})
    assert r1.json()["status"] == "processed"
    assert r2.json()["status"] == "duplicate"
    assert r2.status_code == 200          # bukan 409 — gateway tidak boleh retry
    assert await count_events(order, to_status=OrderStatus.PAID) == 1

async def test_webhook_kembar_bersamaan_tetap_sekali(app, order, signed):
    """Dua webhook identik, benar-benar paralel. Hanya satu boleh lolos."""
    body, sig = signed({...})
    async with AsyncClient(transport=ASGITransport(app), base_url="http://t") as c:
        r1, r2 = await asyncio.gather(
            c.post("/webhooks/payment", content=body, headers={"X-Signature": sig}),
            c.post("/webhooks/payment", content=body, headers={"X-Signature": sig}),
        )
    statuses = sorted([r1.json()["status"], r2.json()["status"]])
    assert statuses == ["duplicate", "processed"]

async def test_webhook_untuk_order_kedaluwarsa_ditandai_refund(client, expired_order, signed):
    body, sig = signed({...})
    r = await client.post("/webhooks/payment", content=body,
                          headers={"X-Signature": sig})
    assert r.status_code == 200
    assert expired_order.status == OrderStatus.EXPIRED       # tidak dipaksa PAID
    assert await has_event_flag(expired_order, "needs_refund")
```

Tes ketiga adalah yang membuktikan bahwa dedup-nya benar-benar atomik.
Implementasi `SELECT`-lalu-`INSERT` akan **lewat** tes kedua dan **gagal** tes
ketiga — itulah kenapa tes ketiga harus ada.

---

## Exit criteria

- [ ] `POST /webhooks/payment` memverifikasi signature dengan `compare_digest`.
- [ ] Signature tidak valid → 401. Semua kasus valid lainnya → 200.
- [ ] Dedup lewat unique constraint `(provider, event_id)`, bukan SELECT-lalu-INSERT.
- [ ] Dua webhook identik **paralel** → tepat satu yang diproses.
- [ ] Webhook untuk order EXPIRED → ditandai `needs_refund`, tidak dipaksa PAID.
- [ ] Endpoint simulasi 404 saat `ENV=prod`.
- [ ] `verify_webhook` ada di Protocol `PaymentProvider`, bukan di router.
- [ ] Alur penuh bisa dicoba manual: buat order → simulate → status jadi PAID.

## Git

```bash
git checkout dev && git pull origin dev
git checkout -b feat/phase-05-webhook

git add backend/app/api/v1/webhooks.py backend/app/services/webhook_service.py
git commit -m "feat(webhook): endpoint webhook pembayaran dengan verifikasi signature

Membaca body sebagai bytes mentah, bukan lewat model Pydantic: signature
dihitung atas byte asli, dan serialisasi ulang mengubah urutan key
sehingga signature tidak akan pernah cocok.

Memakai hmac.compare_digest, bukan ==, agar waktu perbandingan tidak
membocorkan berapa banyak prefix signature yang sudah benar."

git add backend/app/models/event.py backend/alembic/versions/
git commit -m "feat(webhook): dedup lewat unique constraint (provider, event_id)

Mengaktifkan model ProcessedWebhook yang sudah ada tapi belum terpakai.
SELECT-lalu-INSERT tidak cukup: dua webhook kembar yang bersamaan akan
sama-sama lolos SELECT. Unique constraint memindahkan keputusan ke
tempat yang punya jaminan atomik."

git add backend/app/services/webhook_service.py
git commit -m "feat(webhook): tandai needs_refund untuk pembayaran yang terlambat

Order bisa EXPIRED oleh scheduler sebelum webhook tiba. Memaksa PAID
akan oversell karena reservasi stok sudah dilepas, jadi kasus ini
dicatat sebagai butuh refund dan tetap mengembalikan 200 agar gateway
tidak retry."

git add backend/tests/integration/test_webhook.py
git commit -m "test(webhook): dedup, dedup paralel, dan pembayaran terlambat"

git push -u origin feat/phase-05-webhook
gh pr create --base dev --title "Phase 05 — webhook & idempotensi" --fill
```

## Refleksi

1. Kenapa webhook yang duplikat dijawab 200, bukan 409?
2. Kenapa body harus dibaca sebagai bytes mentah untuk verifikasi signature?
3. Kenapa `hmac.compare_digest` dan bukan `==`? Jelaskan serangannya.
4. Kenapa dedup pakai unique constraint, bukan `SELECT` lalu `INSERT`? Tulis
   interleaving dua request yang membuktikan versi `SELECT` rusak.
5. Order EXPIRED lalu pembayaran masuk. Bandingkan tiga pilihan desain
   (paksa PAID / tolak diam-diam / tandai refund) dari sisi konsistensi data.
6. Idempotency key pada order dan dedup webhook memakai mekanisme yang sama.
   Apa prinsip umumnya, dan di mana lagi prinsip itu berlaku?

## Berikutnya

[Phase 06 — Outbox & worker](phase-06-outbox-worker.md)
