# Phase 07 — Frontend: server state vs client state

**Branch:** `feat/phase-07-frontend-state` · **Estimasi:** 3–4 hari
**Utang yang dibayar:** D13, D14

---

## Tujuan

Menegakkan pemisahan empat jenis state di frontend, dan mengganti polling
dengan SSE. Setelah phase ini, pertanyaan "tombol ini memanggil endpoint apa?"
bisa dijawab dengan menunjuk tabel, bukan dengan menebak.

Ini phase yang menjawab pertanyaan #1 secara praktis.

## Prasyarat

Backend sampai Phase 06 selesai. Baca
[concepts/client-vs-server-state.md](../concepts/client-vs-server-state.md) sampai habis,
termasuk latihan di bagian 6.

## Konsep

Server state vs client state vs URL state vs ephemeral state · cache dan
invalidasi · optimistic update · SSE · dedup request

---

## Jawaban latihan dari dokumen konsep

Jawab dulu sendiri sebelum membaca ini.

**1. Keranjang hilang setelah refresh — bug atau desain?**
Konsekuensi dari keputusan desain (keranjang = client state), bukan bug. Yang
hilang adalah *durabilitas*, dan itu dimensi yang terpisah dari *pemilik*.
Agar bertahan tanpa memindahkannya ke server: persist ke `localStorage`
(Task 2). Memindahkannya ke server membeli sinkronisasi antar perangkat dengan
harga satu tabel, satu set endpoint, dan pertanyaan "keranjang milik siapa kalau
user belum login".

**2. Klik "Buat Order" dua kali cepat — berapa order?**
Satu. Tiga lapis pertahanan, dari lemah ke kuat: (a) tombol di-`disable` saat
`isPending` — mencegah kasus umum tapi tidak mencegah retry jaringan;
(b) `Idempotency-Key` dari `useRef` yang stabil selama sesi checkout; (c) unique
constraint di `orders.idempotency_key` — satu-satunya yang benar-benar menjamin,
karena dialah yang atomik. Lapisan (a) adalah UX, (b) adalah protokol, (c)
adalah jaminan.

**3. Stok habis diambil user lain — kapan user kita tahu?**
Saat menekan "Buat Order", lewat `409 insufficient_stock`. Bukan lebih awal, dan
itu benar: menanyakan stok terus-menerus tetap tidak bisa menghilangkan jendela
antara pemeriksaan dan pembelian. Stok adalah server state yang kompetitif —
satu-satunya pemeriksaan yang bermakna adalah yang terjadi di dalam transaksi
yang memegang lock.

**4. Tampilkan PAID instan tanpa menunggu webhook — nama polanya?**
Optimistic update. Risikonya: kalau pembayaran ternyata gagal, UI sudah
menampilkan kebohongan dan harus di-*rollback*, yang membingungkan user. Aturan
praktis: optimistic update layak untuk aksi yang **hampir selalu berhasil dan
murah untuk dibatalkan** (hapus item keranjang, toggle favorit). Status
pembayaran gagal di kedua syarat itu. Jangan.

**5. Daftar order + nama produk: satu endpoint agregat atau gabung di client?**
Satu endpoint agregat. Alternatifnya adalah N+1 lewat jaringan — tiap order
butuh satu request untuk item-nya. Yang hilang dengan endpoint agregat:
granularitas cache (invalidasi produk memaksa refetch seluruh daftar order).
Trade-off itu hampir selalu layak; N+1 di jaringan jauh lebih mahal daripada
cache yang kurang presisi.

---

## Task

### Task 1 — TanStack Query untuk server state (D14)

```bash
npm install @tanstack/react-query
```

```tsx
// src/lib/queryClient.ts
export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,          // dianggap segar 30 detik
      retry: (count, error) =>
        count < 2 && !(error instanceof ApiError && error.status < 500),
    },
  },
})
```

Fungsi `retry` itu penting: **jangan pernah retry 4xx.** `409 insufficient_stock`
yang di-retry tiga kali hanya memperlambat pesan error yang sudah pasti.
Retry hanya bermakna untuk kegagalan transien (5xx, jaringan).

```tsx
// src/features/products/useProducts.ts
export function useProducts() {
  return useQuery({
    queryKey: ['products'],
    queryFn: productApi.getAll,
  })
}
```

Bandingkan dengan `useApi.ts` di baseline: ~40 baris per hook untuk mengelola
`isLoading`/`error`/`data` secara manual, tanpa cache, tanpa dedup, tanpa retry.
Yang didapat gratis dari penggantian ini: dua komponen yang memanggil
`useProducts()` menghasilkan **satu** request (dedup), data di-cache antar
navigasi, dan refetch otomatis saat tab kembali fokus.

Hapus `src/hooks/useApi.ts`.

### Task 2 — Keranjang tetap client state, tapi durable

```tsx
// src/features/cart/CartContext.tsx
const STORAGE_KEY = 'order-system:cart:v1'

function muatAwal(): CartState {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return { items: [] }
    const parsed = CartStateSchema.safeParse(JSON.parse(raw))   // validasi!
    return parsed.success ? parsed.data : { items: [] }
  } catch {
    return { items: [] }
  }
}

export function CartProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(cartReducer, undefined, muatAwal)
  useEffect(() => {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(state))
  }, [state])
  // ...
}
```

Dua hal yang mudah salah di sini:

- **Validasi isi `localStorage`.** Isinya adalah data dari luar yang
  tidak terpercaya: bisa berasal dari versi aplikasi yang lebih lama, atau diedit
  user. Tanpa validasi, bentuk yang berubah akan membuat aplikasi crash saat
  startup, untuk user yang bahkan tidak tahu kenapa.
- **Versi di nama key (`:v1`).** Saat bentuk keranjang berubah, naikkan menjadi
  `v2`. Data lama ditinggalkan, bukan di-migrasi — untuk keranjang, itu
  trade-off yang tepat.

Harga di keranjang tetap **hanya untuk tampilan**. Total yang mengikat tetap
dihitung server (invariant I4). Tampilkan dengan jelas bahwa itu estimasi.

### Task 3 — Mutasi dan invalidasi

```tsx
// src/features/orders/useCreateOrder.ts
export function useCreateOrder() {
  const qc = useQueryClient()
  const idempotencyKey = useRef(crypto.randomUUID())   // stabil selama sesi ini

  return useMutation({
    mutationFn: (data: OrderCreate) =>
      orderApi.create(data, idempotencyKey.current),
    onSuccess: (order) => {
      qc.setQueryData(['orders', order.order_number], order)   // isi cache
      qc.invalidateQueries({ queryKey: ['products'] })         // stok berubah
    },
  })
}
```

`useRef`, bukan `useState`: nilainya harus bertahan antar render **tanpa**
memicu render. Kalau pakai `useState`, setiap render yang meng-generate UUID baru
akan menghasilkan key yang berubah — dan idempotensinya hilang justru pada
kasus yang ingin dicegah.

`invalidateQueries(['products'])` adalah bentuk eksplisit dari fakta bahwa satu
mutasi punya efek di luar entitas yang dimutasi: membuat order mengurangi stok
produk, jadi cache produk sudah tidak akurat.

### Task 4 — SSE menggantikan polling (ADR-08)

Backend:

```python
@router.get("/orders/{order_number}/events")
async def order_events(order_number: str, request: Request, c: Container):
    async def generator() -> AsyncIterator[str]:
        last: OrderStatus | None = None
        while not await request.is_disconnected():
            async with c.sessionmaker() as s:
                order = await OrderRepository(s).get_by_order_number(order_number)
            if order is None:
                yield "event: error\ndata: {\"code\":\"not_found\"}\n\n"
                return
            if order.status != last:
                last = order.status
                yield f"event: status\ndata: {json.dumps({'status': order.status})}\n\n"
            if order.status in TERMINAL_STATUSES:
                return
            yield ": keepalive\n\n"           # cegah proxy menutup koneksi idle
            await asyncio.sleep(2)

    return StreamingResponse(generator(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache",
                                      "X-Accel-Buffering": "no"})
```

Jujur soal apa ini: implementasi di atas masih **polling, tapi dipindahkan ke
server**. Yang didapat: satu koneksi menggantikan N request, latensi turun dari
10 detik ke 2 detik, dan client jadi sederhana. Yang belum didapat: push yang
benar-benar event-driven. Untuk itu butuh `LISTEN`/`NOTIFY` Postgres atau Redis
pub/sub — perbaikan yang layak dicatat tapi tidak dikerjakan sekarang.

Dua header itu bukan hiasan: `X-Accel-Buffering: no` mencegah nginx menyangga
respons (yang membuat SSE tidak pernah sampai), dan `: keepalive` mencegah proxy
menutup koneksi yang dianggap idle. Dua masalah klasik SSE di balik proxy, dan
keduanya bergejala sebagai "jalan di lokal, mati di produksi".

Frontend:

```tsx
export function useOrderStream(orderNumber: string) {
  const qc = useQueryClient()
  useEffect(() => {
    const es = new EventSource(`/api/v1/orders/${orderNumber}/events`)
    es.addEventListener('status', (e) => {
      const { status } = JSON.parse(e.data)
      qc.setQueryData(['orders', orderNumber], (old) =>
        old ? { ...old, status } : old)
      if (TERMINAL.includes(status)) {
        qc.invalidateQueries({ queryKey: ['orders', orderNumber] })  // ambil data penuh
        es.close()
      }
    })
    return () => es.close()      // WAJIB — kalau tidak, koneksi bocor
  }, [orderNumber, qc])
}
```

`es.close()` di cleanup adalah satu baris yang sangat mudah dilupakan. Tanpa itu,
setiap navigasi masuk-keluar halaman order meninggalkan satu koneksi terbuka,
dan `EventSource` akan terus auto-reconnect selamanya. Gejalanya: tab yang makin
lambat dan jumlah koneksi server yang naik terus.

### Task 5 — Tabel pemetaan interaksi

Taruh di `frontend/README.md`. Ini dokumen yang menjawab pertanyaan #1 untuk
aplikasi ini secara spesifik:

| Interaksi | State yang berubah | Request |
|---|---|---|
| Buka `/` | server (cache) | `GET /products` (dedup, cache 30s) |
| Klik "Tambah" | client (`CartContext`) | — |
| Ubah qty | client | — |
| Hapus item | client | — |
| Klik "Keranjang" | URL | — |
| Isi email | lokal komponen | — |
| Klik "Buat Order" | server | `POST /orders` + `Idempotency-Key` |
| Redirect ke detail | URL | `GET /orders/{n}` |
| Halaman detail terbuka | — | `GET /orders/{n}/events` (SSE) |
| Webhook tiba di server | server | — (push lewat SSE) |
| Job expire jalan | server | — (push lewat SSE) |
| Klik "Batalkan" | server | `POST /orders/{n}/cancel` |

Enam dari dua belas baris tidak punya request. Dua baris terakhir yang ber-state
tidak dipicu klik sama sekali. Itu intinya.

### Task 6 — Pilih satu: Vite proxy atau CORS (D13)

Baseline punya keduanya. Pilih Vite proxy untuk dev, dan sempitkan CORS:

```python
# dev saja; di produksi frontend disajikan dari origin yang sama → CORS tak perlu
allow_origins=settings.CORS_ORIGINS if settings.ENV != "prod" else []
```

Pahami bedanya: Vite proxy bekerja karena browser melihat request sebagai
same-origin (`localhost:5173` → `/api` → diteruskan Vite). CORS bekerja dengan
membuat browser mengizinkan request cross-origin. Keduanya menyelesaikan masalah
yang sama dengan mekanisme berbeda, dan memakai keduanya berarti ada satu yang
tidak pernah benar-benar teruji.

### Task 7 — Tampilkan uang yang berbentuk string

Phase 04 membuat uang diserialisasi sebagai string.

```ts
const formatRupiah = (nilai: string): string =>
  new Intl.NumberFormat('id-ID', {
    style: 'currency', currency: 'IDR', minimumFractionDigits: 0,
  }).format(Number(nilai))
```

`Number()` di sini hanya untuk pemformatan tampilan, dan itu aman — tidak ada
aritmetika yang dilakukan di atasnya. Aturan yang dipegang: **jangan pernah
menjumlahkan uang di frontend untuk hal yang mengikat.** Total yang mengikat
datang dari server.

### Task 8 — Struktur by-feature

```
src/
├── features/
│   ├── products/   api.ts, useProducts.ts, ProductCard.tsx, ProductListPage.tsx
│   ├── cart/       CartContext.tsx, cartReducer.ts, CartPage.tsx
│   └── orders/     api.ts, useOrder.ts, useCreateOrder.ts, useOrderStream.ts, ...
├── lib/            apiClient.ts, queryClient.ts, format.ts
├── components/     Navbar.tsx, Button.tsx   (benar-benar generik)
└── types/
```

Alasannya: struktur by-type (`hooks/`, `services/`, `components/`) membuat satu
fitur tersebar di lima folder. Menambah fitur berarti menyentuh lima tempat, dan
menghapus fitur berarti mencari sisa-sisanya. By-feature membuat satu fitur bisa
dihapus dengan menghapus satu folder.

---

## Exit criteria

- [ ] `src/hooks/useApi.ts` terhapus; semua server state lewat TanStack Query.
- [ ] Dua komponen memanggil `useProducts()` → satu request (cek Network tab).
- [ ] Keranjang bertahan setelah refresh, dan isi `localStorage` yang rusak
      tidak membuat aplikasi crash.
- [ ] Klik "Tambah ke Keranjang" → **nol** request di Network tab.
- [ ] Klik "Buat Order" 5× cepat → satu order terbentuk.
- [ ] SSE: webhook simulate → UI berubah < 3 detik tanpa refresh.
- [ ] Keluar dari halaman order → koneksi SSE tertutup (cek Network tab).
- [ ] 4xx tidak di-retry; 5xx di-retry maksimal 2×.
- [ ] Tabel pemetaan interaksi ada di `frontend/README.md`.
- [ ] Uang tampil sebagai Rupiah terformat, tanpa aritmetika float di frontend.

## Git

```bash
git checkout dev && git pull origin dev
git checkout -b feat/phase-07-frontend-state

git add frontend/package.json frontend/src/lib/queryClient.ts
git commit -m "feat(frontend): TanStack Query untuk server state

retry dikonfigurasi agar tidak pernah mengulang 4xx: 409 insufficient_stock
yang di-retry hanya memperlambat pesan error yang sudah pasti."

git add frontend/src/features/products/ && git rm frontend/src/hooks/useApi.ts
git commit -m "refactor(frontend): ganti hook fetch manual dengan useQuery

Menghapus ~40 baris per hook untuk mengelola loading/error/data, dan
mendapat dedup request, cache antar navigasi, serta refetch saat tab
kembali fokus."

git add frontend/src/features/cart/
git commit -m "feat(cart): persist keranjang ke localStorage dengan validasi

Isi localStorage adalah input tidak terpercaya (versi lama aplikasi,
atau diedit user), jadi divalidasi sebelum dipakai. Key diberi versi
agar perubahan bentuk tidak membuat aplikasi crash saat startup."

git add backend/app/api/v1/orders.py frontend/src/features/orders/useOrderStream.ts
git commit -m "feat(orders): SSE menggantikan polling 10 detik

Masih polling, tapi di sisi server: satu koneksi menggantikan N request
dan latensi turun ke 2 detik. Push yang benar-benar event-driven butuh
LISTEN/NOTIFY — dicatat sebagai perbaikan lanjutan.

Header X-Accel-Buffering: no dan komentar keepalive mencegah proxy
menyangga atau menutup koneksi; keduanya bergejala sebagai 'jalan di
lokal, mati di produksi'."

git add frontend/src/ frontend/README.md
git commit -m "refactor(frontend): struktur by-feature + tabel pemetaan interaksi

Tabel memetakan 12 interaksi ke request-nya: 6 di antaranya tidak punya
request sama sekali, dan 2 perubahan state tidak dipicu klik."

git push -u origin feat/phase-07-frontend-state
gh pr create --base dev --title "Phase 07 — frontend state" --fill
```

## Refleksi

1. Dari 12 baris tabel pemetaan, berapa yang punya request? Apa pola yang
   membedakan yang punya dan yang tidak?
2. Kenapa `useRef` untuk idempotency key, bukan `useState`? Apa yang rusak kalau
   salah pilih?
3. Tiga lapis pertahanan terhadap double-submit. Mana yang benar-benar menjamin,
   dan kenapa dua lainnya tetap ada?
4. Kenapa 4xx tidak boleh di-retry?
5. SSE di phase ini masih polling di sisi server. Apa yang sebenarnya didapat,
   dan apa yang belum?
6. Kapan optimistic update layak dipakai? Kenapa status pembayaran tidak termasuk?
7. Vite proxy dan CORS menyelesaikan masalah yang sama. Jelaskan perbedaan
   mekanismenya, dan kenapa memakai keduanya bermasalah.

## Berikutnya

[Phase 08 — Observability & testing](phase-08-observability.md)
