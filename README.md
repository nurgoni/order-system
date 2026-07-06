# Order System — Frontend + Backend Setup Guide

## Struktur Project

```
order-system/          ← backend FastAPI (dari sebelumnya)
order-frontend/        ← frontend React (baru)
  ├── src/
  │   ├── types/         ← TypeScript interfaces (mirror backend schemas)
  │   ├── services/      ← API calls (axios)
  │   ├── contexts/      ← Global state (CartContext)
  │   ├── hooks/         ← Custom hooks (data fetching)
  │   ├── components/    ← Reusable UI components
  │   └── pages/         ← Halaman-halaman app
  ├── docker-compose.yml ← PostgreSQL + pgAdmin
  ├── init.sql           ← Seed data dummy
  └── .env.example       ← Template environment variables
```

---

## Cara Menjalankan

### Step 1: Jalankan Database (PostgreSQL via Docker)

```bash
cd order-frontend
docker compose up -d
```

Ini akan:
- Menjalankan PostgreSQL di port **5432**
- Menjalankan pgAdmin (UI database) di **http://localhost:5050**
- Otomatis membuat tabel dan mengisi dummy data via `init.sql`

Login pgAdmin: `admin@admin.com` / `admin123`
Koneksi ke DB: host `postgres`, user `order_user`, pass `order_pass_123`

### Step 2: Jalankan Backend (FastAPI)

```bash
cd order-system

# Buat virtual environment
python -m venv venv
source venv/bin/activate      # Linux/Mac
# atau: venv\Scripts\activate  # Windows

# Install dependencies
pip install fastapi uvicorn sqlalchemy asyncpg pydantic-settings apscheduler

# Salin .env
cp ../order-frontend/.env.example .env

# Jalankan server
python main.py
```

Backend berjalan di **http://localhost:8000**
Swagger docs di **http://localhost:8000/docs**

### Step 3: Jalankan Frontend (React)

```bash
cd order-frontend

# Install dependencies
npm install

# Jalankan dev server
npm run dev
```

Frontend berjalan di **http://localhost:5173**

---

## Konsep-Konsep Penting

### 1. Data Flow: Frontend State vs Backend State

```
FRONTEND STATE (CartContext)
User pilih produk → addItem() → CartContext.items update → Re-render otomatis
User ubah qty     → updateQuantity() → CartContext update
User hapus item   → removeItem() → CartContext update

Tidak ada API call selama di sini ↑

TITIK TRANSISI (CheckoutPage.handleSubmit)
User klik "Buat Order" → POST /orders → Backend:
  1. Lock product rows (with_for_update)
  2. Validasi stok
  3. Hitung harga dari DB (bukan dari frontend)
  4. Buat Order + reserve stock
  5. Return order data

BACKEND STATE (PostgreSQL)
Order tersimpan di DB
Status bisa berubah dari backend (webhook, scheduler, admin)
Frontend polling setiap 10 detik untuk detect perubahan
```

### 2. React Context + useReducer Pattern

```
CartContext = "mini Redux"

dispatch(action) → cartReducer(state, action) → new state → semua subscriber re-render

Action types: ADD_ITEM | REMOVE_ITEM | UPDATE_QUANTITY | CLEAR_CART
State: { items: CartItem[] }
Derived: totalItems, totalPrice (dihitung saat render, bukan disimpan di state)
```

### 3. Custom Hooks

```typescript
// useProducts() = encapsulate fetch logic
// Komponen tidak perlu tahu detail implementasi fetch
const { products, isLoading, error, refetch } = useProducts()

// Equivalent tanpa custom hook (lebih verbose, tidak reusable):
const [products, setProducts] = useState([])
const [isLoading, setIsLoading] = useState(true)
// ... dst di setiap komponen yang butuh products
```

### 4. Idempotency Key

```
Problem: User klik tombol 2x → 2 order terbuat

Solusi:
1. Generate UUID saat halaman checkout dibuka (useRef)
2. Kirim UUID ini sebagai header "Idempotency-Key"
3. Backend cek: kalau key sudah pernah dipakai → return order lama
4. UUID stabil selama session (useRef, bukan useState)
```

### 5. Polling vs WebSocket

```
Polling (yang dipakai di sini):
Frontend → GET /orders/:id setiap 10 detik
Pros: Sederhana, tidak butuh infra tambahan
Cons: Boros bandwidth, ada delay maksimal 10 detik

WebSocket (lebih advanced):
Backend push notifikasi saat status berubah → instant
Pros: Real-time, efisien
Cons: Lebih kompleks, butuh manajemen koneksi

Untuk production: pertimbangkan WebSocket atau Server-Sent Events
```

### 6. Vite Proxy

```javascript
// vite.config.ts
proxy: {
  '/api': {
    target: 'http://localhost:8000',
    rewrite: (path) => path.replace(/^\/api/, '')
  }
}

// Request dari frontend:
axios.get('/api/products')

// Vite forward ke:
GET http://localhost:8000/products

// Kenapa perlu proxy?
// Browser CORS policy: tidak boleh request dari localhost:5173 ke localhost:8000
// Dengan proxy, request terlihat sama-origin dari browser
```

---

## Flow Lengkap: Dari Klik "Tambah" sampai Order Terbuat

```
1. User buka http://localhost:5173
   → ProductListPage mount
   → useProducts() dipanggil
   → GET /api/products → Backend → DB
   → products state terisi → ProductCard di-render

2. User klik "Tambah" di ProductCard
   → addItem(product) dipanggil
   → cartReducer: ADD_ITEM action
   → CartContext state update
   → Navbar badge update (totalItems berubah)
   → TIDAK ada API call

3. User ubah quantity / hapus di CartPage
   → updateQuantity() / removeItem()
   → cartReducer update state
   → UI update otomatis
   → TIDAK ada API call

4. User klik "Checkout" → isi email → klik "Buat Order"
   → generateUUID() untuk idempotency key
   → POST /api/orders dengan { customer_email, items: [{product_id, quantity}] }
   → Header: Idempotency-Key: <uuid>
   → Backend proses (lock, validasi, hitung harga, simpan)
   → Return { order_number, status: "pending", total_amount, ... }

5. Sukses → clearCart() → navigate('/orders/xxx-xxx-xxx')
   → OrderDetailPage mount
   → GET /api/orders/xxx-xxx-xxx
   → Tampilkan detail + countdown timer
   → Polling setiap 10 detik
```