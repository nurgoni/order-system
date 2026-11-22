# Apakah satu klik = satu endpoint?

> **Jawaban singkat: tidak.** Hubungan antara tombol dan endpoint bukan 1:1.
> Yang 1:1 adalah **endpoint ↔ transisi state yang dimiliki server**.

Dokumen ini membongkar asumsi itu sampai habis, karena asumsi ini adalah akar
dari banyak desain API yang buruk.

---

## 1. Dari mana asumsi itu datang

Asumsi "satu klik satu endpoint" masuk akal kalau model mental kita adalah
**form HTML tahun 2005**:

```html
<form action="/submit-order" method="POST">
  <button>Submit</button>   <!-- 1 tombol → 1 request → 1 halaman baru -->
</form>
```

Di dunia itu, memang benar. Browser tidak punya state; setiap interaksi berarti
request baru dan render ulang halaman penuh. Tombol *adalah* request.

SPA mengubah premisnya. Browser sekarang punya memori yang bertahan antar
interaksi. Begitu client punya state sendiri, kita harus memutuskan — untuk
setiap potong data — **siapa yang memilikinya**. Dan dari situ keluar kesimpulan:
banyak klik tidak perlu menyentuh jaringan sama sekali.

---

## 2. Taksonomi: apa yang sebenarnya terjadi saat klik

Ada delapan kemungkinan. Semuanya sah di tempat yang tepat.

### (a) Klik → 0 request: mutasi state client

```
Klik "Tambah ke Keranjang" → dispatch({type:'ADD_ITEM'}) → re-render
```

Keranjang hidup di memori browser. Tidak ada yang perlu diberitahu.
**Di repo ini:** `CartContext` menangani ADD_ITEM, REMOVE_ITEM, UPDATE_QUANTITY,
CLEAR_CART — empat interaksi user, nol endpoint.

### (b) Klik → 0 request: nilai turunan

```
totalPrice = items.reduce((s,i) => s + i.price * i.qty, 0)
```

Tidak ada `GET /cart/total`. Menyimpan nilai turunan di state (atau menanyakannya
ke server) adalah cara menciptakan bug sinkronisasi dari nol. Hitung saat render.

### (c) Klik → 0 request: navigasi

```
Klik "Keranjang" → router pindah ke /cart
```

URL adalah state. React Router mengubahnya tanpa request. Kalau halaman tujuan
butuh data server, request itu milik *halaman*, bukan milik tombol.

### (d) Klik → 1 request: command

```
Klik "Buat Order" → POST /orders
```

Ini satu-satunya kategori yang cocok dengan asumsi awal. Ciri khasnya: user
meminta server **mengubah state yang dimiliki server**.

### (e) Klik → 1 request → N efek di server

Ini yang paling sering disalahpahami. Satu `POST /orders` di repo ini memicu:

```
1. lock baris product (SELECT FOR UPDATE)
2. validasi stok
3. hitung total dari harga DB
4. INSERT orders
5. INSERT order_items (N baris)
6. UPDATE products SET reserved_stock += qty
7. INSERT order_events
8. COMMIT
9. enqueue notifikasi (setelah commit)
```

Sembilan operasi, satu request, satu transaksi. Endpoint memodelkan **satu
transisi bisnis yang atomik**, bukan satu operasi database. Kalau kita memecah
ini jadi sembilan endpoint dan frontend memanggilnya berurutan, kita baru saja
memindahkan manajemen transaksi ke jaringan yang tidak reliabel — dan
atomisitasnya hilang.

> **Aturan:** kalau beberapa perubahan harus berhasil-atau-gagal bersama, mereka
> wajib berada dalam satu request. Atomisitas tidak bisa dikoordinasi dari client.

### (f) Klik → N request (biasanya desain yang salah)

```
Klik "Dashboard" → GET /orders + GET /products + GET /stats
```

Kadang wajar (tiga data independen, bisa paralel, bisa di-cache terpisah).
Menjadi masalah kalau berubah jadi *waterfall* — request B butuh hasil request A:

```
GET /orders → untuk setiap order → GET /orders/{id}/items   ← N+1 di jaringan
```

Perbaikannya ada di server: satu endpoint agregat yang mengembalikan bentuk yang
dibutuhkan halaman (pola BFF — *Backend For Frontend*).

### (g) Klik → 1 request yang di-debounce/batch

```
Ketik di kolom pencarian → debounce 300ms → 1 request, bukan 1 per ketikan
Toggle 5 checkbox → 1 PATCH berisi 5 perubahan
```

Di sini jumlah interaksi user **lebih banyak** dari jumlah request. Rasionya
bahkan bisa N:1.

### (h) Klik → 1 request → 202 Accepted → polling/subscribe

Untuk pekerjaan yang lebih lama dari batas sabar HTTP:

```
POST /reports        → 202 { job_id }    (server mulai bekerja)
GET  /jobs/{job_id}  → { status: running }
GET  /jobs/{job_id}  → { status: done, url }
```

Di sinilah pembungkusan AI Agent hampir selalu mendarat: inferensi LLM terlalu
lama untuk request-response sinkron. Satu klik → satu request untuk *memulai*,
lalu stream atau polling untuk hasilnya.

---

## 3. Arah sebaliknya: state berubah tanpa ada klik

Bagian yang hilang dari model mental "klik → endpoint": di sistem nyata, state
server berubah karena sebab yang **tidak berasal dari user ini sama sekali**.

Di repo ini ada tiga sumber:

| Pemicu | Contoh | Frontend tahu dari mana? |
|---|---|---|
| Sistem lain | webhook payment gateway → order jadi PAID | tidak tahu, sampai dia menanyakan |
| Waktu | job scheduler → order jadi EXPIRED setelah 15 menit | tidak tahu |
| User lain | user lain menghabiskan stok | tidak tahu |

Karena itu `OrderDetailPage` melakukan polling. Bukan karena user mengklik
sesuatu, tapi karena **kebenaran ada di server dan bisa berubah kapan saja.**

Tiga strategi sinkronisasi, dari sederhana ke kompleks:

| Strategi | Cara kerja | Latensi | Biaya | Kapan dipakai |
|---|---|---|---|---|
| Polling | `GET` tiap N detik | sampai N detik | N request/klien/menit | status yang berubah dalam hitungan menit |
| SSE | server push lewat HTTP satu arah | ~instan | 1 koneksi terbuka | notifikasi, progress, streaming token |
| WebSocket | dua arah, penuh | ~instan | 1 koneksi + manajemen state | chat, kolaborasi, game |

Repo ini: polling di Phase 0, pindah ke SSE di Phase 07. WebSocket **tidak**
dipakai — kebutuhannya satu arah, jadi WebSocket hanya menambah kompleksitas
tanpa manfaat (lihat ADR-08).

---

## 4. Cara memutuskan: siapa pemilik potongan state ini?

Pertanyaan ini diputuskan per-data, bukan per-halaman. Empat pertanyaan,
berurutan:

```
1. Apakah data ini harus bertahan setelah tab ditutup?
   ya  → server state
   tidak → lanjut

2. Apakah user lain perlu melihatnya?
   ya  → server state
   tidak → lanjut

3. Apakah data ini harus bisa di-bookmark / di-share lewat URL?
   ya  → URL state
   tidak → lanjut

4. Apakah lebih dari satu komponen membutuhkannya?
   ya  → client state global (Context / store)
   tidak → state lokal komponen (useState)
```

Terapkan ke order system ini:

| Data | Pertanyaan yang menentukan | Pemilik |
|---|---|---|
| Daftar produk | #2 ya — semua user lihat produk yang sama | server |
| Isi keranjang | #1 tidak, #2 tidak, #4 ya (Navbar + CartPage) | client global |
| Halaman keranjang aktif | #3 ya | URL |
| Nilai input email di checkout | #4 tidak | state lokal |
| Status order | #1 ya, #2 ya | server |
| Modal konfirmasi terbuka | #4 tidak | state lokal |

> **Catatan nuansa:** keranjang adalah *keputusan*, bukan hukum alam.
> Tokopedia menyimpan keranjang di server supaya sinkron antar perangkat. Kita
> menyimpannya di client supaya tidak ada operasi tulis sebelum user benar-benar
> berkomitmen. Keduanya benar — yang salah adalah tidak sadar sedang memilih.

---

## 5. Konsekuensi: cara mendesain endpoint

Kalau endpoint tidak mencerminkan tombol, apa yang dia cerminkan?

**Resource untuk data, command untuk transisi.**

```
# Resource (data yang dimiliki server)
GET    /products
GET    /orders/{order_number}

# Command (transisi state — pakai nama kata kerja, ini bukan bug REST)
POST   /orders                          buat (PENDING)
POST   /orders/{n}/cancel               → CANCELLED
POST   /orders/{n}/ship                 → SHIPPED
POST   /orders/{n}/deliver              → DELIVERED
POST   /webhooks/payment                → PAID (dipicu sistem lain)
```

Perhatikan: daftar command ini **identik dengan daftar panah di state machine**,
bukan identik dengan daftar tombol di UI. Satu command bisa dipicu dari tiga
tempat berbeda (tombol admin, webhook, job scheduler). Satu tombol bisa jadi
tidak memicu command apa pun.

Ini juga yang membuat `PUT /orders/{n}` dengan body `{"status": "paid"}` adalah
desain yang buruk: dia mengizinkan client memilih state tujuan apa pun, sehingga
validasi transisi (invariant I1) harus dikerjakan di handler yang sama untuk
semua kasus, dan intent-nya hilang dari log.

---

## 6. Latihan untuk mengecek pemahaman

Jawab dulu sebelum lanjut ke Phase 07. Jawaban ada di
[roadmap/phase-07-frontend-state.md](../roadmap/phase-07-frontend-state.md).

1. User menambah 3 produk ke keranjang, lalu refresh halaman. Keranjang kosong.
   Bug atau keputusan desain? Apa yang harus diubah kalau mau tetap ada?
2. User klik "Buat Order" dua kali dengan cepat. Berapa order yang terbentuk,
   dan mekanisme apa yang menentukannya?
3. Stok produk habis diambil user lain selagi keranjang kita sudah terisi. Di
   titik mana user kita mengetahuinya, dan error apa yang muncul?
4. Kita ingin tombol "Bayar" menampilkan status PAID secara instan tanpa
   menunggu webhook. Apa nama polanya, dan apa risikonya?
5. Halaman admin butuh daftar order **beserta** nama produknya. Lebih baik satu
   endpoint agregat atau dua endpoint yang digabung di client? Apa trade-off-nya?
