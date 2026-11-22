# Setup & menjalankan

> Petunjuk ini untuk **kondisi baseline** (sebelum Phase 01). Beberapa perintah
> berubah setelah Phase 01 — ditandai di bawah.

---

## Prasyarat

- Docker + Docker Compose
- Python 3.12+
- Node.js 22+

## 1. Infrastruktur

```bash
docker compose up -d
```

Menjalankan:

| Layanan | Port | Keterangan |
|---|---|---|
| PostgreSQL | 5432 | `order_user` / `order_pass_123` / db `order_system_db` |
| pgAdmin | 5050 | `admin@admin.com` / `admin123` |

> `compose.yaml` ada di **root** repo, bukan di dalam `frontend/`. README lama
> menyebut lokasi yang salah.

Koneksi dari pgAdmin: host `postgres` (nama service, bukan `localhost`), port
`5432`.

## 2. Backend

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt          # Phase 01: pip install -e ".[dev]"
```

Buat `backend/.env`:

```env
USERNAME_DB=order_user
PASSWORD_DB=order_pass_123
HOST_DB=localhost
PORT_DB=5432
NAME_DB=order_system_db
DATABASE_ECHO=false
ORDER_PAYMENT_TIMEOUT_MINUTES=15
```

> Nama variabel di atas sesuai baseline. Phase 01 mengubahnya menjadi
> `POSTGRES_*` dan menambahkan `extra="forbid"`, jadi variabel yang salah tulis
> akan menggagalkan startup alih-alih diabaikan diam-diam.

Jalankan:

```bash
python main.py                                        # baseline
# uvicorn app.main:create_app --factory --reload      # setelah Phase 01
```

- API: http://localhost:8000
- Swagger: http://localhost:8000/docs

## 3. Frontend

```bash
cd frontend
npm install
npm run dev
```

http://localhost:5173

Request ke `/api/*` diteruskan Vite ke `localhost:8000` (lihat `vite.config.ts`).
Karena itu browser melihatnya sebagai same-origin dan CORS tidak ikut bermain —
meski backend juga memasang CORS middleware. Redundansi ini adalah D13, dirapikan
di Phase 07.

## 4. Worker (setelah Phase 06)

```bash
cd backend
python -m app.workers.main
```

Atau lewat compose, yang akan punya service `worker` setelah Phase 06.

---

## Verifikasi jalur lengkap

```bash
curl localhost:8000/health
curl localhost:8000/products

# buat order
curl -X POST localhost:8000/orders \
  -H 'Content-Type: application/json' \
  -H "Idempotency-Key: $(uuidgen)" \
  -d '{"customer_email":"a@b.com","items":[{"product_id":1,"quantity":2}]}'

# kirim dua kali dengan Idempotency-Key yang SAMA → satu order
```

Lalu buka http://localhost:5173, tambahkan produk ke keranjang, dan checkout.
Perhatikan Network tab: klik "Tambah ke Keranjang" **tidak** menghasilkan
request. Itu bukan bug — lihat
[concepts/client-vs-server-state.md](concepts/client-vs-server-state.md).

## Masalah umum

| Gejala | Penyebab |
|---|---|
| `ValidationError` saat start backend | `backend/.env` belum ada (D2 — diperbaiki Phase 01) |
| `connection refused` ke port 5432 | `docker compose up -d` belum jalan |
| CORS error di browser | request tidak lewat `/api` sehingga tidak melalui proxy Vite |
| Tabel tidak ada | baseline membuatnya lewat `create_all` saat startup; cek log startup. Setelah Phase 01: `alembic upgrade head` |
| Order tidak pernah EXPIRED | scheduler jalan tiap 1 menit; cek log, dan cek `payment_deadline` |
| pgAdmin tidak bisa connect | pakai host `postgres`, bukan `localhost` |

## Reset total

```bash
docker compose down -v        # -v menghapus volume, jadi data hilang
docker compose up -d
```
