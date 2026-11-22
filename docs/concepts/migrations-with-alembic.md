# Kapan Alembic benar-benar diperlukan

> `create_all()` hanya bisa melakukan satu hal: **membuat tabel yang belum ada.**
> Dia tidak pernah menyentuh tabel yang sudah ada, meski definisi modelnya sudah
> berubah. Dan dia **tidak melaporkan** bahwa dia melewatkannya.
>
> Dokumen ini berisi delapan skenario konkret — enam di antaranya pasti terjadi
> di roadmap repo ini.

---

## 0. Yang sebenarnya dilakukan `create_all`

Ini sumber semua kebingungan, jadi perjelas dulu.

```python
await conn.run_sync(Base.metadata.create_all)
```

Yang dia lakukan, per tabel: `CREATE TABLE IF NOT EXISTS`. Selesai. Tidak ada
diff, tidak ada `ALTER`, tidak ada peringatan.

```
Tabel belum ada            → dibuat sesuai model.   ✓
Tabel ada, model berubah   → DILEWATI TANPA SUARA.  ✗  ← sumber semua masalah
```

Konsekuensinya: `create_all` hanya benar selama database selalu kosong. Di
development dengan `docker compose down -v` setiap kali, itu terasa benar. Di
database yang punya data, dia mulai berbohong — dan bohongnya diam.

---

## Skenario 1 — Ini akan terjadi di Phase 04 (`float` → `Numeric`)

Skenario paling konkret, karena sudah pasti ada di roadmap.

**Hari ke-1, Phase 00.** Model seperti sekarang:

```python
total_amount: Mapped[float] = mapped_column(Numeric(10, 2))
```

`create_all` jalan, tabel terbentuk, 2.000 order masuk selama dua minggu.

**Hari ke-14, Phase 04.** Anda memperbaiki D6:

```python
total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
```

Restart aplikasi. `create_all` jalan lagi. Perhatikan apa yang terjadi:

```
INFO:  database tables ready        ← log mengatakan semuanya baik
```

Tapi di database:

```sql
order_system_db=# \d orders
 total_amount | numeric(10,2) |        ← masih 10,2. TIDAK berubah.
```

Aplikasi jalan. Tidak ada error. Sampai suatu hari ada order senilai
Rp 150.000.000:

```
asyncpg.exceptions.NumericValueOutOfRangeError:
  numeric field overflow
  A field with precision 10, scale 2 must round to an absolute value less than 10^8
```

**Jarak antara penyebab dan gejala: dua minggu.** Dan pesan errornya menunjuk ke
baris `INSERT`, bukan ke migrasi yang tidak pernah terjadi. Inilah kelas bug
yang Alembic hilangkan.

Dengan Alembic:

```bash
$ alembic revision --autogenerate -m "perbesar presisi kolom uang"
INFO  [alembic.autogenerate.compare] Detected type change from
      NUMERIC(precision=10, scale=2) to NUMERIC(precision=12, scale=2)
      on 'orders.total_amount'
```

Perubahannya **terlihat**, tercatat sebagai file, dan bisa direview sebelum jalan.

---

## Skenario 2 — Dua sumber skema yang menyimpang (bug yang ada SEKARANG)

Ini D3, dan ini sudah aktif di baseline.

Repo ini punya **dua** pihak yang membuat tabel `orders`:

| Sumber | Kapan jalan |
|---|---|
| `init.sql` | sekali, saat volume Postgres **pertama kali** dibuat |
| `create_all` di lifespan | setiap startup aplikasi |

Yang bikin ini berbahaya: `init.sql` di `/docker-entrypoint-initdb.d/` **hanya
jalan kalau direktori data masih kosong**. Jadi:

```bash
docker compose up -d        # volume baru → init.sql jalan → tabel versi init.sql
# ... kerja berminggu-minggu, ubah model ...
docker compose restart      # init.sql TIDAK jalan, create_all melewati tabel
```

Sekarang jawaban untuk "seperti apa bentuk tabel `orders`?" bergantung pada
**kapan volume Docker Anda dibuat**. Mesin Anda dan mesin orang lain bisa punya
skema berbeda dari repo yang sama.

Gejala khasnya, dan ini yang membuatnya mahal: *"di laptop saya jalan."*

Buktikan sendiri sekarang:

```bash
docker compose exec postgres psql -U order_user -d order_system_db -c "\d orders"
# bandingkan dengan backend/app/models/order.py — apakah sama persis?
```

Alembic menyelesaikannya dengan membuat skema punya **nomor versi** yang
tersimpan di database:

```sql
order_system_db=# SELECT * FROM alembic_version;
 version_num
--------------
 a3f8c21b9e04
```

Pertanyaan "skema saya versi berapa" jadi punya jawaban. Dan `verify_migrations`
di Phase 01 Task 5 mengubah ketidaksesuaian menjadi kegagalan startup:

```
RuntimeError: migrasi tertinggal: DB di 'a3f8c21b9e04', kode butuh 'f72d9e1a0c33'.
Jalankan: alembic upgrade head
```

---

## Skenario 3 — Kolom baru yang `NOT NULL` di tabel yang sudah berisi data

Phase 05 menambahkan kolom `provider` ke `processed_webhook`.

```python
provider: Mapped[str] = mapped_column(String(50))     # NOT NULL
```

Tabelnya sudah punya 500 baris. Apa yang harus diisikan ke 500 baris itu?
`create_all` tidak punya konsep untuk pertanyaan ini — dia hanya melewati tabelnya.
Postgres, kalau diminta langsung, menolak:

```
ERROR:  column "provider" of relation "processed_webhook" contains null values
```

Alembic memaksa Anda **menjawab pertanyaannya**:

```python
def upgrade() -> None:
    # 1. tambah sebagai nullable supaya baris lama tidak melanggar
    op.add_column("processed_webhook", sa.Column("provider", sa.String(50)))
    # 2. isi baris lama — semua webhook lama berasal dari satu provider
    op.execute("UPDATE processed_webhook SET provider = 'midtrans' WHERE provider IS NULL")
    # 3. baru sekarang kencangkan constraint-nya
    op.alter_column("processed_webhook", "provider", nullable=False)

def downgrade() -> None:
    op.drop_column("processed_webhook", "provider")
```

Tiga langkah ini adalah pola **expand → migrate → contract**, dan dia muncul
setiap kali ada kolom wajib baru. Nilai utama Alembic di sini bukan otomatisasi —
tapi memaksa keputusan "baris lama diisi apa" menjadi eksplisit dan terekam.

---

## Skenario 4 — Mengubah arti data, bukan hanya bentuknya

Phase 04 juga mengubah `DateTime` → `DateTime(timezone=True)` (D5).

Ini bukan sekadar ganti tipe kolom. Ada 2.000 baris `payment_deadline` yang
tersimpan sebagai waktu naive. Pertanyaannya: **angka itu selama ini berarti
jam berapa?**

```python
# ✗ Postgres akan mengasumsikan timezone session, yang bisa apa saja
op.alter_column("orders", "payment_deadline", type_=sa.DateTime(timezone=True))

# ✓ nyatakan secara eksplisit bahwa data lama adalah UTC
op.execute(
    "ALTER TABLE orders ALTER COLUMN payment_deadline "
    "TYPE TIMESTAMPTZ USING payment_deadline AT TIME ZONE 'UTC'"
)
```

Kalau server dulu berjalan di `Asia/Jakarta`, klausa `USING` yang benar adalah
`AT TIME ZONE 'Asia/Jakarta'`. Pilihan yang salah menggeser **semua** deadline
tujuh jam — tanpa error, tanpa gejala, sampai ada yang menyadari order
kedaluwarsa pada waktu yang aneh.

Keputusan sebesar ini harus berupa file yang bisa direview, bukan efek samping
dari sebuah restart. Dan perhatikan: autogenerate **sering melewatkan** perubahan
`timezone=True`. Ini salah satu alasan migrasi hasil autogenerate harus dibaca
baris per baris sebelum dijalankan.

---

## Skenario 5 — Constraint baru yang dilanggar data lama

Phase 04 menambahkan CHECK constraint untuk invariant I2 (D8).

```python
op.create_check_constraint(
    "ck_products_reserved_valid", "products",
    "reserved_stock >= 0 AND reserved_stock <= stock",
)
```

Postgres memvalidasi constraint terhadap **data yang sudah ada**. Kalau selama
dua minggu ada bug yang membuat satu produk punya `reserved_stock = -3`:

```
ERROR:  check constraint "ck_products_reserved_valid" of relation "products"
        is violated by some row
```

Migrasi gagal, dan **itu hasil yang benar**. Dia baru saja memberi tahu Anda
bahwa data Anda sudah rusak — fakta yang tanpa ini mungkin tidak pernah
diketahui. Perbaiki datanya di migrasi yang sama, secara eksplisit:

```python
def upgrade() -> None:
    # Perbaiki kerusakan yang ada sebelum mengencangkan aturan.
    # Jumlah baris yang terpengaruh dicatat di pesan commit.
    op.execute("UPDATE products SET reserved_stock = 0 WHERE reserved_stock < 0")
    op.execute("UPDATE products SET reserved_stock = stock WHERE reserved_stock > stock")
    op.create_check_constraint(...)
```

`create_all` tidak akan pernah memberi tahu Anda apa pun soal ini.

---

## Skenario 6 — Rename: tempat autogenerate berbahaya

Misalkan `metadata_json` di `OrderEvent` diganti nama menjadi `context`.

Autogenerate melihat **dua tabel**, bukan niat Anda:

```python
def upgrade() -> None:
    op.add_column("order_events", sa.Column("context", sa.JSON()))
    op.drop_column("order_events", "metadata_json")      # ← seluruh audit trail hilang
```

Secara teknis benar: kolom lama tidak ada di model baru, kolom baru belum ada di
DB. Tapi niat Anda adalah rename, dan jaraknya ke bencana adalah satu
`alembic upgrade head`.

Yang benar, ditulis manual:

```python
def upgrade() -> None:
    op.alter_column("order_events", "metadata_json", new_column_name="context")
```

> **Ini alasan utama kenapa migrasi hasil autogenerate wajib dibaca baris per
> baris.** Alembic adalah alat untuk *mencatat* keputusan Anda, bukan untuk
> *mengambil* keputusan. `--autogenerate` adalah draf, bukan hasil.

---

## Skenario 7 — Rollback

Deploy Phase 06, lalu ternyata ada masalah dan harus kembali.

```bash
alembic current                      # f72d9e1a0c33
alembic downgrade -1                 # kembali satu langkah
alembic downgrade a3f8c21b9e04       # atau ke versi spesifik
```

Dengan `create_all`, operasi ini tidak punya bentuk sama sekali. Satu-satunya
"rollback" adalah `DROP DATABASE` lalu buat ulang dari nol — yang di development
berarti kehilangan data uji, dan di produksi berarti tidak ada opsi.

Karena itu `downgrade()` harus benar-benar ditulis, bukan dibiarkan `pass`.
Dan harus pernah **dicoba** minimal sekali:

```bash
alembic upgrade head && alembic downgrade -1 && alembic upgrade head
```

Tiga perintah ini layak dijalankan setiap kali membuat migrasi baru. Keterbatasan
yang harus disadari: `downgrade` yang menghapus kolom **tidak bisa** memulihkan
data yang hilang. Downgrade memulihkan *bentuk*, bukan *isi*.

---

## Skenario 8 — Index pada tabel besar (menolak transaksi)

Phase 06 menambahkan index partial untuk tabel outbox. Saat tabelnya sudah punya
jutaan baris, `CREATE INDEX` biasa akan **mengunci tabel** selama pembuatan —
dan selama itu tidak ada order yang bisa masuk.

```python
# Alembic menjalankan migrasi dalam transaksi; CONCURRENTLY tidak boleh di dalamnya
def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.create_index(
            "ix_outbox_siap_kirim", "outbox_messages", ["next_attempt_at"],
            postgresql_where=sa.text("status = 'pending'"),
            postgresql_concurrently=True,
        )
```

Yang menarik: masalah ini **hanya bisa diekspresikan** karena migrasi adalah
kode yang kita kontrol. `create_all` tidak punya tempat untuk menampung
pertimbangan "jangan mengunci tabel saat ada trafik".

---

## Ringkasan: kapan `create_all` cukup

Jujur, dia memang cukup untuk sebagian kasus:

| Situasi | Cukup? |
|---|---|
| Skrip sekali pakai, database dibuang setelahnya | ya |
| Prototipe, `docker compose down -v` setiap kali | ya |
| Tes yang membuat skema dari nol | ya — tapi lihat catatan di bawah |
| **Ada data yang tidak boleh hilang** | **tidak** |
| **Lebih dari satu orang / lebih dari satu environment** | **tidak** |
| **Model pernah berubah setelah tabel ada** | **tidak** |

Tiga baris terakhir semuanya berlaku untuk repo ini begitu Phase 04 tiba.

Catatan soal tes: Phase 08 memakai Alembic untuk menyiapkan skema tes, bukan
`create_all`, dengan alasan tersendiri — **migrasinya ikut teruji**. Kalau tes
memakai `create_all` sementara produksi memakai migrasi, maka tidak ada apa pun
yang memverifikasi bahwa hasil keduanya identik. Dan ketika mereka menyimpang,
yang gagal adalah produksi.

---

## Perintah harian

```bash
alembic current                         # saya di versi berapa?
alembic history --verbose               # riwayat lengkap
alembic revision --autogenerate -m "..."  # buat draf — WAJIB dibaca ulang
alembic upgrade head                    # maju ke terbaru
alembic downgrade -1                    # mundur satu
alembic upgrade head --sql              # cetak SQL tanpa menjalankan (untuk review)
```

`--sql` berguna untuk melihat persis apa yang akan dieksekusi sebelum menyentuh
database yang berisi data.

## Checklist review migrasi

- [ ] Hasil `--autogenerate` dibaca baris per baris, bukan dipercaya.
- [ ] Rename ditulis sebagai `alter_column`, bukan `add` + `drop`.
- [ ] Kolom `NOT NULL` baru memakai pola expand → migrate → contract.
- [ ] Perubahan tipe yang mengubah arti data punya klausa `USING` yang eksplisit.
- [ ] Constraint baru disertai perbaikan data lama yang melanggarnya.
- [ ] `downgrade()` ditulis, dan siklus upgrade→downgrade→upgrade sudah dicoba.
- [ ] Operasi pada tabel besar mempertimbangkan locking (`CONCURRENTLY`).
- [ ] Satu migrasi = satu perubahan logis, dengan pesan yang mendeskripsikannya.
