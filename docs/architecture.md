# Arsitektur — Order System

> Dokumen ini adalah **sumber kebenaran arsitektur** untuk repo ini.
> Isinya: kondisi sekarang (apa adanya), arsitektur target, dan alasan di balik
> setiap keputusan. Kalau kode dan dokumen ini berbeda, salah satu harus diperbaiki
> — jangan dibiarkan.

- **Status:** baseline (Phase 0). Belum ada satu pun phase roadmap yang dieksekusi.
- **Terakhir diperbarui:** 2026-11-21
- **Dokumen terkait:** [roadmap.md](roadmap.md) · [git-workflow.md](git-workflow.md) · [concepts/](concepts/)

---

## 1. Tujuan repo ini

Repo ini **bukan** produk. Ini adalah *learning vehicle* dengan tujuan eksplisit:
memperdalam fullstack engineering dengan FastAPI, memakai domain order system
sebagai kasus yang cukup kaya untuk memunculkan masalah nyata.

Empat pertanyaan yang menjadi alasan repo ini dirombak:

| # | Pertanyaan | Dijawab di |
|---|---|---|
| 1 | Apakah setiap klik tombol di frontend memanggil satu endpoint? | [concepts/client-vs-server-state.md](concepts/client-vs-server-state.md) |
| 2 | Bagaimana implementasi registry (register → registry → resolve) dan lifecycle-nya? | [concepts/registry-pattern.md](concepts/registry-pattern.md) |
| 3 | Apa sebenarnya `lifespan`, dan apa yang pantas hidup di dalamnya? | [concepts/lifespan-and-lifecycle.md](concepts/lifespan-and-lifecycle.md) |
| 4 | Pola desain state apa yang best practice di aplikasi FastAPI? | [concepts/state-management-patterns.md](concepts/state-management-patterns.md) |

Dua dokumen konsep pendukung, yang mengikat aturan kode dan skema:

| Topik | Dokumen |
|---|---|
| Kapan class, kapan fungsi — dan Zen of Python sebagai alat putus | [concepts/class-vs-function.md](concepts/class-vs-function.md) |
| Kapan Alembic benar-benar diperlukan (8 skenario konkret) | [concepts/migrations-with-alembic.md](concepts/migrations-with-alembic.md) |

Domain order system dipilih karena memaksa kita menghadapi: state machine,
konkurensi (overselling), idempotensi, pekerjaan terjadwal, dan sinkronisasi
state client↔server. Semuanya topik yang sama yang muncul saat membungkus AI
Agent dengan service API — lihat
[roadmap/phase-09-ai-agent-transfer.md](roadmap/phase-09-ai-agent-transfer.md).

---

## 2. Domain: order system dalam satu halaman

### 2.1 Entitas

```
Product ──┐
          │  (snapshot harga saat order dibuat)
          ▼
Order ──► OrderItem
  │
  ├──► OrderEvent        (audit trail: setiap transisi status dicatat)
  └──► ProcessedWebhook  (dedup event dari payment gateway)
```

### 2.2 State machine order

```
                 ┌──────────► CANCELLED (terminal)
                 │                 ▲
   (dibuat)      │                 │
      ──────► PENDING ──────────► PAID ──────► SHIPPED ──────► DELIVERED (terminal)
                 │
                 └──────────► EXPIRED (terminal)
                              (deadline bayar terlewat)
```

Aturan yang tidak boleh dilanggar (invariant):

- **I1** — Transisi hanya boleh mengikuti tabel di atas. Status terminal tidak
  punya transisi keluar.
- **I2** — `available_stock = stock − reserved_stock` tidak boleh negatif.
  Ini inti pencegahan *overselling*.
- **I3** — Harga pada `OrderItem` adalah snapshot. Harga produk berubah besok
  tidak boleh mengubah order lama.
- **I4** — Total order dihitung **di server dari harga di DB**, bukan dari angka
  yang dikirim client. Client tidak dipercaya soal uang.
- **I5** — Setiap transisi status menghasilkan tepat satu baris `OrderEvent`.
- **I6** — Request pembuatan order dengan `Idempotency-Key` yang sama
  menghasilkan tepat satu order.

### 2.3 Dua jenis stok, dan kenapa

`stock` adalah barang fisik di gudang. `reserved_stock` adalah yang sudah
di-*hold* order yang belum dibayar. Pemisahan ini membuat user B tidak bisa
membeli barang yang sedang di-hold user A, tanpa kita harus langsung mengurangi
stok fisik untuk order yang mungkin tidak pernah dibayar.

Konsekuensinya: ada **tiga** titik di mana angka ini bergerak, dan ketiganya
harus konsisten — saat order dibuat (`reserved += qty`), saat dikirim
(`stock −= qty; reserved −= qty`), dan saat dibatalkan/kedaluwarsa
(`reserved −= qty`). Satu saja yang lupa, invariant I2 bocor.

---

## 3. Kondisi sekarang (baseline, apa adanya)

Ini potret jujur `main`/`dev` per 2026-11-21. Bukan daftar aib — ini daftar
bahan ajar. Setiap item punya phase yang menanganinya.

### 3.1 Struktur

```
order-system/
├── compose.yaml              PostgreSQL + pgAdmin
├── init.sql                  skema + seed (bersaing dengan create_all)
├── backend/
│   ├── main.py               app, lifespan, CORS, router
│   ├── requirements.txt      tanpa pinning versi
│   └── app/
│       ├── core/
│       │   ├── config.py     Settings + `settings` global di import time
│       │   └── database.py   engine + sessionmaker global di import time
│       ├── models/           Product, Order, OrderItem, OrderEvent, ProcessedWebhook
│       ├── schemas/order.py  semua schema (product + order) dalam satu file
│       ├── routers/          products.py, orders.py
│       ├── services/
│       │   ├── order_service.py       ~315 baris, semua logic order
│       │   └── notification_serice.py KOSONG (dan typo di nama file)
│       └── workers/scheduler.py       APScheduler, job expire
└── frontend/                 React 19 + Vite + axios, state via Context
```

### 3.2 Yang sudah benar dan harus dipertahankan

Penting untuk sadar apa yang **tidak** perlu diubah:

- `SELECT ... FOR UPDATE` sebelum validasi stok — pencegahan race condition yang tepat.
- Idempotency key sebagai unique constraint di DB, bukan cuma cek di aplikasi.
- `OrderItem` menyimpan snapshot harga.
- Tabel transisi (`VALID_TRANSITION`) dideklarasikan sebagai data, bukan rantai `if`.
- `OrderEvent` sebagai audit trail dari awal.
- Total dihitung dari DB, bukan dari payload client.
- Pemisahan `stock` / `reserved_stock`.

Itu fondasi yang bagus. Roadmap membangun di atasnya, tidak membongkarnya.

### 3.3 Daftar utang teknis → phase penanganan

| ID | Temuan | Lokasi | Phase |
|---|---|---|---|
| D1 | `engine` dibuat saat import module, bukan saat startup → tidak bisa dikonfigurasi per-test, tidak bisa `await`, pool terbuka walau cuma `import` | [database.py:17](../backend/app/core/database.py) | 01, 02 |
| D2 | `settings = Settings()` di import time → modul gagal di-import tanpa `.env`, tes tidak bisa menyuntik config | [config.py:35](../backend/app/core/config.py) | 01 |
| D3 | `Base.metadata.create_all` di lifespan **dan** `init.sql` → dua sumber skema yang bisa menyimpang | [main.py:25](../backend/main.py), [init.sql](../init.sql) | 01 |
| D4 | APScheduler distart di lifespan → dengan >1 uvicorn worker, job jalan N kali | [main.py:30](../backend/main.py) | 06 |
| D5 | `datetime.now()` naive (tanpa timezone) dibandingkan dengan kolom `DateTime` tanpa tz → bug deadline saat beda zona/DST | [order_service.py](../backend/app/services/order_service.py) | 04 |
| D6 | Uang dipetakan ke `float` (`Mapped[float]` di atas `Numeric`) → pembulatan uang | [order.py](../backend/app/models/order.py), [product.py](../backend/app/models/product.py) | 04 |
| D7 | Kolom `version` untuk optimistic locking ada tapi tidak pernah dipakai | [product.py:28](../backend/app/models/product.py) | 04 |
| D8 | Tidak ada `CHECK` constraint di DB untuk I2 → invariant hanya dijaga kode aplikasi | [init.sql](../init.sql) | 04 |
| D9 | `OrderService(db)` di-instantiate manual di setiap route handler | [orders.py](../backend/app/routers/orders.py) | 02 |
| D10 | `notification_serice.py` kosong + typo nama; `background_task.add_task(...)` dikomentari | [services/](../backend/app/services/) | 03, 06 |
| D11 | Model `ProcessedWebhook` ada, tapi tidak ada endpoint webhook sama sekali | [event.py](../backend/app/models/event.py) | 05 |
| D12 | Nol tes. Tidak ada pytest, tidak ada CI | — | 08 |
| D13 | CORS middleware **dan** Vite proxy dipakai bersamaan — salah satunya redundan | [main.py](../backend/main.py), [vite.config.ts](../frontend/vite.config.ts) | 07 |
| D14 | Data fetching frontend manual (`useState`+`useEffect`), tanpa cache, tanpa dedup, polling 10s hardcoded | [useApi.ts](../frontend/src/hooks/useApi.ts) | 07 |
| D15 | `requirements.txt` tanpa versi → build tidak reproducible | [requirements.txt](../backend/requirements.txt) | 01 |
| D16 | Semua schema di `schemas/order.py`, termasuk schema product | [schemas/order.py](../backend/app/schemas/order.py) | 02 |
| D17 | Tidak ada structured logging / request id / korelasi antar log | — | 08 |

---

## 4. Arsitektur target

### 4.1 Prinsip

1. **Layering satu arah.** `router → service → repository → model`. Tidak ada
   panah balik. Router tidak tahu SQL; service tidak tahu HTTP.
2. **Nol I/O saat import.** Modul boleh mendefinisikan kelas dan fungsi. Modul
   tidak boleh membuka koneksi, membaca `.env`, atau membaca file saat di-import.
   Semua itu terjadi di `lifespan`.
3. **State punya scope eksplisit.** Setiap objek stateful tahu dia hidup
   selama proses, selama request, atau selama satu task. Tidak ada yang
   "pokoknya global".
4. **Pilihan implementasi runtime lewat registry, bukan `if`.** Provider
   pembayaran, channel notifikasi, dan handler transisi di-*resolve* dari key.
5. **Fail fast saat startup.** Config invalid, provider tidak terdaftar, atau
   migrasi tertinggal → proses mati saat boot, bukan error 500 jam 2 pagi.
6. **Server adalah pemilik kebenaran.** Frontend boleh punya state sendiri, tapi
   untuk uang, stok, dan status order, server yang menentukan.
7. **State, dependency, atau lifecycle → class.** Sisanya fungsi di modul. Zen
   of Python dipakai sebagai alat putus, bukan hiasan — lihat
   [concepts/class-vs-function.md](concepts/class-vs-function.md).
8. **Skema database hanya berubah lewat migrasi.** Satu sumber, bernomor versi,
   bisa direview, bisa di-rollback — lihat
   [concepts/migrations-with-alembic.md](concepts/migrations-with-alembic.md).

### 4.2 Struktur backend target

```
backend/
├── pyproject.toml                 dependency ter-pin + konfigurasi tool
├── alembic/                       migrasi (satu-satunya sumber skema)
├── tests/
│   ├── conftest.py                fixture app/db/container
│   ├── unit/                      service & state machine, tanpa DB
│   └── integration/               dengan Postgres asli (testcontainers)
└── app/
    ├── main.py                    create_app() — factory, bukan modul global
    ├── lifespan.py                komposisi resource via AsyncExitStack
    ├── container.py               AppContainer: state app-scoped yang di-type
    ├── core/
    │   ├── config.py              Settings — DIBACA di lifespan, bukan import
    │   ├── db.py                  factory engine/sessionmaker (fungsi, bukan global)
    │   ├── errors.py              hierarki exception domain + exception handler
    │   ├── logging.py             structured logging + request id
    │   └── registry.py            Registry[T] generik: register/resolve/scope
    ├── domain/                    ← logika murni, tanpa FastAPI, tanpa SQLAlchemy
    │   ├── order/state_machine.py tabel transisi + guard
    │   └── order/pricing.py       perhitungan total (Decimal)
    ├── models/                    SQLAlchemy ORM
    ├── schemas/                   Pydantic per-domain (order.py, product.py, webhook.py)
    ├── repositories/              akses data; satu-satunya tempat ada query
    ├── services/                  orkestrasi use-case; transaksi dimulai di sini
    ├── providers/                 ← implementasi yang di-registry
    │   ├── payment/               base.py (Protocol), fake.py, midtrans.py
    │   └── notification/          base.py, console.py, email.py, webhook.py
    ├── api/
    │   ├── deps.py                dependency: get_container, get_session, get_service
    │   └── v1/                    router ber-versi
    └── workers/                   job terjadwal + leader election
```

Tiga lapisan baru yang paling penting dipahami:

- **`domain/`** — fungsi murni. Diberi input, mengembalikan output. Tidak tahu
  database, tidak tahu HTTP. Di sinilah state machine dan pricing hidup, dan
  karena itu bisa dites tanpa Postgres sama sekali.
- **`providers/`** — hal-hal yang punya lebih dari satu implementasi dan dipilih
  saat runtime. Ini *konsumen* dari registry.
- **`container.py`** — satu objek ber-type yang memegang semua state app-scoped.
  Pengganti `app.state` yang berupa kantong tanpa tipe.

### 4.3 Peta scope state

Ini jawaban langsung untuk pertanyaan #4. Setiap objek di sistem masuk tepat satu baris.

| Scope | Umur | Dibuat di | Diakses lewat | Contoh |
|---|---|---|---|---|
| **Process** | proses hidup | `lifespan` | `AppContainer` | engine, sessionmaker, HTTP client, registry yang sudah ter-resolve, scheduler, cache |
| **Request** | satu request HTTP | dependency | `Depends` | `AsyncSession` / unit of work, `request_id`, user terautentikasi |
| **Task** | satu job/background task | di dalam job | sesi sendiri | sesi untuk `expire_pending_orders`, pengiriman notifikasi |
| **Call** | satu pemanggilan fungsi | di dalam service | argumen | objek value, hasil perhitungan |

Aturan turunannya tunggal dan keras: **objek request-scoped tidak boleh disimpan
di objek process-scoped.** Menyimpan `AsyncSession` di dalam container adalah
bug, bukan optimasi — session itu akan dipakai lintas request, lintas
transaksi, dan akan meledak saat concurrent.

### 4.4 Alur `lifespan` target

```
startup
  ├─ 1. load Settings (sekali, di sini)          ─┐
  ├─ 2. konfigurasi logging                       │ gagal di sini
  ├─ 3. buat engine + cek koneksi (SELECT 1)      │ = proses mati,
  ├─ 4. verifikasi versi migrasi Alembic          │   bukan 500
  ├─ 5. buat HTTP client (dibagi, bukan per-call) │
  ├─ 6. import modul provider → registry terisi   │
  ├─ 7. resolve + validasi provider dari config   │
  ├─ 8. start scheduler (hanya jika leader)      ─┘
  ├─ 9. simpan AppContainer
  └─ yield  ───────────────► aplikasi melayani request
shutdown (urutan terbalik, lewat AsyncExitStack)
  └─ scheduler.shutdown() → http_client.aclose() → engine.dispose()
```

Alasan `AsyncExitStack`: teardown terbalik (LIFO) jadi otomatis dan tetap jalan
walau salah satu langkah startup gagal di tengah. Tanpa itu, startup yang gagal
di langkah 6 akan membocorkan engine dan HTTP client dari langkah 3 dan 5.
Detail di [concepts/lifespan-and-lifecycle.md](concepts/lifespan-and-lifecycle.md).

### 4.5 Registry dalam sistem ini

Tiga registry konkret, dengan scope resolusi yang berbeda — ini yang membuat
materinya tidak abstrak:

| Registry | Key | Yang di-resolve | Scope | Kapan di-resolve |
|---|---|---|---|---|
| Payment provider | `"fake"`, `"midtrans"` | adapter pembayaran | process (punya HTTP client) | startup |
| Notification channel | `"console"`, `"email"` | channel pengiriman | process | startup |
| State transition handler | `(PENDING, PAID)` | efek samping transisi | call (stateless) | saat transisi |

Perhatikan kolom "scope": ini sumber kebingungan paling umum tentang registry.
Registry itu *peta key → cara membuat*. Yang disimpan di peta bukan instance,
melainkan **factory**. Siapa yang memegang instance hasilnya, dan berapa lama,
adalah keputusan terpisah. Membuat provider ber-HTTP-client baru setiap request
adalah kebocoran socket; membuat handler stateless jadi singleton adalah
optimasi yang tidak perlu.

### 4.6 Frontend target

Pembagian tanggung jawab yang menjawab pertanyaan #1:

| Jenis state | Pemilik | Tool | Contoh |
|---|---|---|---|
| **Server state** | backend | TanStack Query | daftar produk, detail order, status |
| **Client state** | browser | Context + reducer, persist ke localStorage | isi keranjang, qty sebelum checkout |
| **URL state** | URL | React Router | halaman, filter, `orderNumber` |
| **Ephemeral UI state** | komponen | `useState` | modal terbuka, input belum submit |

Keranjang **sengaja** tetap client state sampai checkout. Itulah sebabnya "klik
Tambah ke Keranjang" menghasilkan **nol** panggilan API. Tombol yang menghasilkan
panggilan API adalah tombol yang meminta server mengubah state yang dimilikinya.

---

## 5. Alur end-to-end: dari klik sampai order

Diagram ini adalah inti jawaban pertanyaan #1. Perhatikan kolom "API call".

```
LANGKAH                          STATE YANG BERUBAH          API CALL
────────────────────────────────────────────────────────────────────────
buka halaman produk              server → cache query        GET /products
klik "Tambah ke Keranjang"       client (CartContext)         — tidak ada —
ubah qty di keranjang            client                       — tidak ada —
hapus item                       client                       — tidak ada —
buka /checkout                   URL                          — tidak ada —
isi email                        ephemeral UI                 — tidak ada —
klik "Buat Order"  ◄── titik transisi client → server
                                 server (DB transaction)      POST /orders
                                                              + Idempotency-Key
      └─ di server, SATU request memicu BANYAK efek:
            lock baris product → validasi stok → hitung total →
            insert Order + OrderItem → reserved_stock += qty →
            insert OrderEvent → commit → enqueue notifikasi
redirect ke /orders/{n}          URL                          GET /orders/{n}
menunggu pembayaran             server berubah dari luar      polling / SSE
      └─ perubahan dipicu webhook gateway atau job scheduler,
         bukan oleh klik user sama sekali
```

Tiga pelajaran dari diagram ini:

1. Empat klik pertama: **nol** API call. Button ≠ endpoint.
2. Satu klik "Buat Order": **satu** request, tapi ~tujuh perubahan state di
   server. Endpoint memodelkan *transisi bisnis*, bukan widget.
3. Dua baris terakhir: state berubah **tanpa klik apa pun**. Inilah alasan
   frontend butuh strategi sinkronisasi (polling/SSE), bukan sekadar
   "fetch saat mount".

---

## 6. Keputusan arsitektur (ADR ringkas)

Format: keputusan — alasan — konsekuensi yang diterima.

- **ADR-01: PostgreSQL, bukan SQLite.** Butuh `SELECT FOR UPDATE`,
  `skip_locked`, dan advisory lock. SQLite tidak punya semantik locking yang
  kita ajarkan. *Konsekuensi:* tes integrasi butuh Docker.
- **ADR-02: Alembic sebagai satu-satunya sumber skema.** `create_all` +
  `init.sql` adalah dua sumber kebenaran yang pasti menyimpang (D3).
  *Konsekuensi:* satu langkah ekstra saat setup; `init.sql` turun pangkat jadi seed saja.
- **ADR-03: `create_app()` factory, bukan `app` global.** Tes butuh app dengan
  config berbeda dalam satu proses. *Konsekuensi:* `uvicorn app.main:create_app --factory`.
- **ADR-04: Container ber-type, bukan `app.state` mentah.** `app.state` adalah
  `SimpleNamespace` — typo jadi `AttributeError` saat runtime, bukan error
  saat type-check. *Konsekuensi:* satu lapisan tak-langsung tambahan.
- **ADR-05: Decimal untuk uang di seluruh lapisan.** Float tidak bisa
  merepresentasikan 0.1 secara eksak. *Konsekuensi:* perlu serializer eksplisit
  di batas Pydantic.
- **ADR-06: Pessimistic locking (`FOR UPDATE`) untuk stok, optimistic
  (`version`) untuk update produk.** Pengurangan stok harus serial; edit produk
  oleh admin itu jarang dan boleh gagal lalu retry. *Konsekuensi:* dua model
  konkurensi hidup bersama — dan itu memang disengaja, untuk bisa dibandingkan.
- **ADR-07: Outbox pattern untuk notifikasi.** Memanggil layanan eksternal di
  dalam transaksi DB membuat commit bergantung pada uptime pihak ketiga.
  *Konsekuensi:* perlu tabel outbox + worker pengirim.
- **ADR-08: SSE, bukan WebSocket, untuk update status.** Kebutuhannya satu arah
  (server → client). SSE jalan di atas HTTP biasa dan auto-reconnect.
  *Konsekuensi:* satu koneksi per tab; butuh pertimbangan saat di belakang proxy.
- **ADR-09: Scheduler di proses terpisah (atau di belakang advisory lock).**
  N uvicorn worker = N scheduler = job jalan N kali (D4). *Konsekuensi:*
  satu proses lagi untuk dijalankan saat development.

---

## 7. Cara memakai dokumen ini

- Mulai pekerjaan → baca [roadmap.md](roadmap.md), ambil phase berikutnya.
- Bingung konsep → baca folder [concepts/](concepts/).
- Mengubah arsitektur → perbarui bagian 4 dan tambahkan ADR di bagian 6, di PR
  yang sama dengan kodenya.
- Setiap phase selesai → tandai di roadmap, perbarui bagian 3 (baseline) kalau
  utang teknis-nya hilang, dan catat di [.agents/memory.md](../.agents/memory.md).
