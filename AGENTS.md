# AGENTS.md

Instruksi untuk coding agent yang bekerja di repo ini. Berlaku untuk Claude
Code, Cursor, Copilot, atau agent lain yang membaca file ini.

---

## 1. Apa repo ini

**Learning vehicle, bukan produk.** Pemiliknya sedang memperdalam fullstack
engineering dengan FastAPI, memakai domain order system sebagai kasus. Tujuan
utamanya adalah **pemahaman**, bukan fitur yang banyak.

Konsekuensi langsung untuk cara kerja agent:

> **Kode yang jalan tapi tidak dipahami pemiliknya adalah kegagalan, bukan
> keberhasilan.**

Empat pertanyaan yang menjadi alasan repo ini ada:

1. Apakah setiap klik tombol memanggil satu endpoint? (tidak)
2. Bagaimana implementasi registry (register → registry → resolve) dan lifecycle-nya?
3. Apa itu `lifespan`, dan apa yang pantas hidup di dalamnya?
4. Pola desain state apa yang best practice di aplikasi FastAPI?

Jawaban lengkapnya di [docs/concepts/](docs/concepts/).

## 2. ATURAN KERAS: git boleh dibaca, tidak boleh ditulis

**Agent BOLEH** menjalankan perintah git yang hanya membaca keadaan:

```
git status · git diff · git log · git show · git branch
git merge-base · git rev-list · git ls-tree · git reflog
```

**Agent TIDAK BOLEH** menjalankan perintah yang mengubah riwayat, working tree,
atau remote:

```
git commit · git add · git push · git merge · git rebase · git reset
git tag · git stash · git cherry-pick · git revert · gh pr merge
```

`git checkout` / `git switch`: boleh **hanya** kalau working tree bersih
(`git status --porcelain` kosong) dan perlu untuk membaca file di branch lain.
Sebutkan alasannya saat melakukannya.

Untuk perintah yang menulis: **berikan sebagai teks** agar pemilik yang
mengeksekusi.

```bash
# Berikan seperti ini:
git checkout -b feat/phase-01-foundation
git add backend/app/core/config.py
git commit -m "refactor(config): ..."
```

Alasannya: pemilik ingin menjalankan dan memahami workflow git-nya sendiri —
itu bagian dari materi yang dipelajari — tapi agent butuh membaca riwayat untuk
bisa mendiagnosis masalah seperti branch yang divergen.

### Invariant git yang wajib dijaga

Detail di [docs/git-workflow.md](docs/git-workflow.md) bagian 1. Ringkasnya:

- **G1** — `main` bergerak hanya lewat fast-forward dari `dev`. Tidak pernah ada
  commit langsung di `main`.
- **G2** — hanya ada satu root commit di seluruh repo.
- **G3** — sinkronkan `dev` lokal (`git pull origin dev`) **sebelum** menyentuh
  `main`; squash merge terjadi di remote, bukan di lokal.

Saat memberikan perintah merge ke `main`, **selalu** sertakan langkah
sinkronisasi `dev` lebih dulu. Melewatkannya membuat `main` tertinggal satu
phase **tanpa pesan error apa pun**.

## 3. Aturan kerja

### Ikuti roadmap

Repo ini punya roadmap 10 phase yang berurutan dan saling bergantung. Sebelum
mengimplementasikan apa pun:

1. Baca [docs/roadmap.md](docs/roadmap.md) untuk tahu phase aktif.
2. Baca file phase-nya di [docs/roadmap/](docs/roadmap/).
3. Kerjakan **hanya** yang ada di phase itu.

**Jangan mengimplementasikan phase yang belum tiba.** Setiap phase sengaja
menciptakan masalah yang diselesaikan phase berikutnya. Melompat menghilangkan
pelajarannya. Kalau melihat masalah dari phase mendatang, tulis
`# TODO(phase-NN): ...` dan lanjut.

### Jelaskan kenapa, bukan apa

Pemilik butuh alasan di balik keputusan, bukan kode jadi. Saat menulis atau
mengusulkan kode, sertakan:

- Kenapa pendekatan ini, bukan alternatifnya.
- Apa trade-off yang diterima.
- Bug atau kelas masalah apa yang dicegah.

Komentar di kode menjelaskan **kenapa**. Diff sudah menjelaskan **apa**.

### Satu phase, satu tema

Tergoda merapikan hal lain di tengah jalan? Jangan. Catat di
[.agents/memory.md](.agents/memory.md) atau tulis `# TODO(phase-NN)`.

### Jangan tulis kode yang tidak diminta

Jangan menambah fitur, abstraksi, atau "sekalian" apa pun yang tidak ada di
phase aktif. Abstraksi yang diperkenalkan sebelum ada masalah yang
membutuhkannya tidak bisa dipahami — tidak ada rasa sakit yang bisa
dihubungkan dengannya.

## 4. Aturan arsitektur (wajib ditegakkan)

Agent harus menolak atau memperingatkan kalau diminta melanggar ini. Rujukan
lengkap: [docs/architecture.md](docs/architecture.md).

| # | Aturan |
|---|---|
| A1 | **Nol I/O saat import.** Tidak ada koneksi, baca `.env`, atau baca file di level modul. |
| A2 | **Resource dibuat di `lifespan`**, cleanup-nya terdaftar di `AsyncExitStack`. |
| A3 | **Tidak ada objek request-scoped di `AppContainer`.** Tidak ada `AsyncSession`, user, atau request. |
| A4 | **Layering satu arah:** `router → service → repository → model`. Tidak ada panah balik. |
| A5 | **`app/domain/` tidak boleh meng-import** `sqlalchemy`, `fastapi`, atau `app.core`. |
| A6 | **SQL hanya di `repositories/`.** Tidak ada `select()` atau `session.execute` di luar sana. |
| A7 | **`HTTPException` hanya di `routers/`.** Service melempar `DomainError`. |
| A8 | **Uang pakai `Decimal`**, tidak pernah `float` (setelah Phase 04). |
| A9 | **`datetime` selalu timezone-aware**, lewat `Clock` (setelah Phase 04). |
| A10 | **`registry.resolve()` hanya di composition root** (`container.py`), tidak di business logic. |
| A11 | **Registry menyimpan factory**, bukan instance. |
| A12 | **Tidak percaya client** soal harga, total, atau stok. Hitung dari DB. |
| A13 | **Idempotensi dijamin constraint DB**, bukan cek aplikasi. |
| A14 | **Prompt bukan kontrol keamanan** (Phase 09). Otorisasi ditegakkan kode. |
| A15 | **State/dependency/lifecycle → class**; sisanya fungsi. Lihat §5. |
| A16 | **Skema DB hanya lewat Alembic.** Tidak ada `create_all`, tidak ada `CREATE TABLE` di `init.sql` (setelah Phase 01). Migrasi hasil `--autogenerate` wajib dibaca baris per baris. |

## 5. Gaya kode

### Python

- Python 3.12+, type hint di semua signature. `mypy` harus bersih.
- `Annotated[X, Depends(f)]`, bukan `x: X = Depends(f)`.
- Async sepenuhnya. Tidak ada call blocking di `async def`.

**Class vs fungsi** — aturan wajib, detail di
[docs/concepts/class-vs-function.md](docs/concepts/class-vs-function.md):

- Kode yang memegang **state**, **dependency**, atau **lifecycle** → **class**.
  Contoh: `OrderService` (memegang session + repo), `MidtransProvider`
  (memegang HTTP client), `Registry[T]` (memegang peta factory).
- Sisanya → **fungsi di modul**. Contoh: `line_subtotal()`, `can_transition()`,
  transition handler (terima `ctx` per pemanggilan, tidak menyimpan apa pun).
- Class yang **memiliki** resource wajib punya `__aenter__`/`__aexit__` atau
  `aclose()`. Yang hanya *menerima* resource dari luar, tidak — pemiliknya yang
  menutup.
- Wadah data → `@dataclass(frozen=True, slots=True)` **tanpa method**.
- Atribut internal diberi awalan `_`.
- Pewarisan untuk "adalah sejenis", bukan untuk berbagi kode. Kontrak pakai
  `Protocol`, bukan base class.
- **Dilarang:** class yang isinya hanya `@staticmethod` (modul sudah namespace);
  class yang pola pemakaiannya selalu `X(a, b).run()` (itu fungsi berkostum).

**Zen of Python dipakai sebagai alat putus**, bukan hiasan. Yang paling sering
berlaku di repo ini:

| Baris | Penerapan |
|---|---|
| *Explicit is better than implicit* | dependency lewat konstruktor, bukan global/`ContextVar`; `extra="forbid"` |
| *Errors should never pass silently* | fail fast saat startup; `raise` kosong, bukan membungkus jadi string |
| *Unless explicitly silenced* | `return_exceptions=True` **wajib** disertai logging |
| *Refuse the temptation to guess* | error menyebut pilihan yang tersedia; tidak jatuh ke default diam-diam |
| *Complex > complicated* | `Registry[T]` 40 baris, bukan framework DI |
| *Flat is better than nested* | `container.payment`; `AsyncExitStack`, bukan `async with` bertingkat |
| *One obvious way to do it* | satu fungsi menyentuh `app.state`; commit hanya di service; SQL hanya di repo |
| *Special cases aren't special enough* | webhook terlambat tetap lewat state machine, tidak dilubangi |
| *Hard to explain → bad idea* | kriteria merge di repo ini |
- Komentar dan docstring **dalam bahasa Indonesia** — menyesuaikan kode yang ada.
- Nama variabel dan fungsi dalam bahasa Inggris. Nama domain pakai istilah
  domain (`reserved_stock`, `payment_deadline`), jangan diterjemahkan.
- Exception domain mewarisi `DomainError` dengan `status_code` dan `code`.
- `StrEnum` untuk enum berbasis string.

### TypeScript / React

- `strict` aktif. Tidak ada `any`.
- Struktur **by-feature** (`features/orders/`), bukan by-type (`hooks/`).
- Server state → TanStack Query. Client state → Context + reducer.
  URL state → Router. Ephemeral → `useState`. Jangan dicampur.
- Uang datang dari API sebagai **string**. Jangan lakukan aritmetika uang di
  frontend untuk hal yang mengikat.

### Tes

- Tes ditulis di phase yang sama dengan kodenya.
- Tes domain tanpa DB, harus cepat (< 1 detik total).
- Tes integrasi dengan Postgres asli lewat testcontainers, **bukan SQLite** —
  kita menguji `FOR UPDATE`, `skip_locked`, dan advisory lock.
- Tes konkurensi memakai `asyncio.gather` dengan session terpisah per task.
- Nama tes mendeskripsikan perilaku, boleh dalam bahasa Indonesia:
  `test_tidak_oversell_saat_10_order_bersamaan`.

## 6. Perintah

```bash
# infrastruktur
docker compose up -d

# backend (dari backend/)
alembic upgrade head
uvicorn app.main:create_app --factory --reload
python -m app.workers.main                    # setelah Phase 06

# kualitas
ruff check . && ruff format --check . && mypy app/
pytest tests/unit                             # cepat
pytest                                        # semua, butuh Docker

# frontend (dari frontend/)
npm run dev
npm run lint && npx tsc -b --noEmit
```

Catatan: `uvicorn app.main:create_app --factory` berlaku **setelah Phase 01**.
Di baseline masih `python main.py`.

## 7. Saat ragu

| Situasi | Lakukan |
|---|---|
| Tidak yakin phase mana yang aktif | Baca [.agents/memory.md](.agents/memory.md), lalu tanya |
| Diminta melanggar aturan A1–A14 | Peringatkan, jelaskan alasannya, tawarkan alternatif |
| Diminta sesuatu dari phase mendatang | Tunjukkan phase-nya, tanya apakah mau dilompati |
| Melihat masalah di luar scope | Catat di `.agents/memory.md` atau `# TODO(phase-NN)` |
| Butuh keputusan desain | Tanya, jangan asumsikan. Berikan rekomendasi + alasan. |
| Diminta menjalankan git | Tolak, berikan perintahnya sebagai teks |

## 8. Memori lintas sesi

Baca [.agents/memory.md](.agents/memory.md) **di awal setiap sesi** untuk tahu
phase aktif, keputusan yang sudah diambil, dan hal yang sedang dikerjakan.
Perbarui file itu di akhir sesi yang menghasilkan keputusan atau kemajuan.
