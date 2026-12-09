# Memori agent

Catatan lintas sesi. **Baca di awal sesi, perbarui di akhir sesi.**
Yang ditulis di sini: keadaan sekarang, keputusan yang sudah diambil, dan hal
yang tidak bisa dibaca dari kode.

---

## Keadaan sekarang

| | |
|---|---|
| **Phase aktif** | [Phase 02](../docs/roadmap/phase-02-container-di.md) — kode selesai, belum di-commit. Phase 01 task 4–5 (Alembic) masih ditunda |
| **Branch** | `feat/phase-02-container-di`, bercabang dari `feat/phase-01-foundation` (Phase 01 **belum** di-merge ke `dev`) |
| **Terakhir diperbarui** | 2026-12-09 |
| **Kode** | container + DI + repository + error handler; Alembic belum; belum pernah diuji dengan DB asli |

### Yang sudah dikerjakan

- **2026-11-21** — Phase 00. Audit baseline (17 temuan utang teknis), menulis
  `docs/architecture.md` (+ 9 ADR), 4 dokumen konsep, roadmap 10 phase,
  `docs/git-workflow.md`, `AGENTS.md`, `CLAUDE.md`. **Tidak ada kode yang
  diubah** — baseline sengaja dipertahankan sebagai pembanding.
- **2026-11-22** — Phase 00 lanjutan. Dua dokumen konsep tambahan atas permintaan
  pemilik: `class-vs-function.md` (aturan class + Zen of Python) dan
  `migrations-with-alembic.md` (8 skenario konkret). Aturan A15 & A16 masuk
  AGENTS.md, prinsip 7 & 8 masuk `architecture.md`.
- **2026-11-22** — Perbaikan git workflow. Didiagnosis: `main` (`2a6aae9`
  "Initial commit" bikinan GitHub) dan `dev` (root `cf0b981`) punya **dua root
  commit terpisah**, tanpa common ancestor → semua merge ke `main` gagal.
  `git-workflow.md` ditulis ulang: invariant G1/G2/G3, urutan pull yang benar,
  bagian 7 (troubleshooting 3 gejala) dan bagian 8 (resep perbaikan).
  Juga diperbaiki bug di doc sendiri: urutan lama mem-ff `main` ke `dev` **lokal
  yang basi** setelah squash merge di remote → `main` tertinggal tanpa error.

- **2026-11-2x** — Pemilik menjalankan perbaikan riwayat (bagian 8). `main` = `dev`
  = `6e55b61`, tag `phase00` (tanpa tanda hubung — dokumen menulis `phase-00`).
- **2026-12-08** — Phase 01, task 1–3 & 6–9. Pemilik mengetik, agent melengkapi:
  file dipindah ke layout target (`app/main.py`, `app/lifespan.py`,
  `app/core/db.py`, `app/core/logging.py`, `app/routers/health.py`);
  `get_db` membaca `app.state.sessionmaker`; scheduler menerima sessionmaker
  sebagai argumen dan didaftarkan ke `AsyncExitStack`; `.env` di-rename ke
  `POSTGRES_*`. 3 tes lulus. Docker tidak jalan → belum diuji dengan DB asli.
  Keputusan: `requires-python >=3.11` (hanya 3.11 terpasang); pin = versi di `.venv`;
  settings diikat ke lifespan via `functools.partial` (lihat Keputusan).

- **2026-12-09** — Insiden git: pemilik stash di branch phase-01, pindah ke `dev`,
  lalu `stash pop` → konflik, karena `dev` belum punya Phase 01. Dipulihkan dengan
  `reset --hard` + branch baru dari `feat/phase-01-foundation` + `stash pop`.
- **2026-12-09** — Phase 02. Pemilik mengetik ulang potongan dari dokumen (banyak
  yang belum punya import atau belum disambung); agent melengkapi: repository
  dipakai service, `ProductService` + `ProductRepository.get/list_all/add`,
  `build_order_service` di `container.py`, scheduler menerima container, error
  handler dipasang, schema dipecah, `conftest.py` + 3 tes override.
  Hasil: 6 tes lulus, `mypy app/ tests/` bersih, ruff tinggal 10 temuan (semua di `models/`).

### Yang sedang dikerjakan

- Phase 01 task 4–5 (Alembic + `verify_migrations`): penandanya
  `TODO(phase-01 task 4-5)` di `app/container.py`. Skema masih dari `init.sql`.
- Uji end-to-end dengan Docker + frontend belum pernah dilakukan (sejak Phase 01).
- Ruff: 10 temuan di `app/models/` dibiarkan; model ditulis ulang di Phase 04.

---

## Keputusan yang sudah diambil

Jangan tawarkan ulang hal yang sudah diputuskan di sini.

| Keputusan | Alasan singkat |
|---|---|
| Agent **boleh git baca, tidak boleh git tulis** | Direvisi 2026-11-22 (sebelumnya dilarang total). Agent butuh `log`/`merge-base` untuk mendiagnosis branch divergen; `commit`/`push`/`merge` tetap pemilik. Lihat AGENTS.md §2 |
| Phase 00 hanya dokumen, kode tidak diubah | Baseline jadi pembanding; pemilik yang mengimplementasikan tiap phase agar porsi belajar hands-on tetap ada |
| Registry diajarkan lewat order-system dulu, lalu ditransfer ke AI Agent di Phase 09 | Pola lebih mudah dipahami dalam domain yang sudah dikuasai |
| Dokumen dalam bahasa Indonesia | Menyesuaikan komentar yang sudah ada di baseline |
| **State/dependency/lifecycle → class; sisanya fungsi** | Permintaan pemilik, 2026-11-22. Zen of Python dipakai sebagai alat putus. Lihat `docs/concepts/class-vs-function.md` dan AGENTS.md A15 |
| Skema DB hanya lewat Alembic (A16) | Diperkuat 2026-11-22 dengan `docs/concepts/migrations-with-alembic.md` — 8 skenario konkret |
| Lifespan menerima `Settings` lewat `partial(lifespan, settings=...)`, bukan memanggil `get_settings()` sendiri | 2026-12-08. Kode di dokumen Phase 01/02 memanggil `get_settings()` di lifespan → Settings yang disuntik tes ke `create_app()` diabaikan untuk resource. Phase 02: `build_container(settings)` tetap menerima dari luar |
| Service dirakit di `container.py` (`build_order_service`), `deps.py` hanya membungkus | 2026-12-09. Scheduler juga butuh `OrderService`; kalau perakitan ada di `deps.py`, job harus merakit sendiri → dua tempat yang harus diubah saat Phase 03 menambah `payment` |
| Respons error menyertakan `detail` di samping `error` | 2026-12-09. Frontend baseline membaca `data.detail`; exit criteria Phase 02 melarang mengubah frontend. Dihapus di Phase 07 |
| Error "product tidak ada" saat create order tetap 400 (`DomainError`), bukan 404 | Menjaga kontrak API baseline selama refactor |
| Scheduler tetap di lifespan sampai Phase 06 | Dokumen Phase 01 Task 6 tidak menyebutnya; tanpa scheduler, order tidak pernah EXPIRED |
| 9 ADR di `architecture.md` bagian 6 | Postgres, Alembic sebagai sumber skema tunggal, app factory, container ber-type, Decimal, dua model locking, outbox, SSE (bukan WebSocket), scheduler terpisah |

---

## Hal yang perlu diingat tentang pemilik

- **Bukan pemula.** Baseline sudah memakai `SELECT FOR UPDATE` sebelum validasi
  stok, idempotency key sebagai unique constraint DB, snapshot harga di
  `OrderItem`, transition table sebagai data, dan audit trail sejak awal.
  Jangan jelaskan hal dasar kecuali diminta.
- **Celahnya spesifik:** lifecycle resource, registry, scope state, batas
  client/server. Di area ini boleh dalam dan detail.
- Sedang membangun **AI Agent di projek terpisah** yang dibungkus service API.
  Itu motivasi utama di balik minat pada registry dan lifespan. Kaitkan kalau
  relevan.
- Tujuannya **pemahaman**, bukan fitur. Kode jadi tanpa penjelasan tidak
  berguna di repo ini.

---

## Backlog: hal yang dicatat tapi di luar scope phase aktif

Tambahkan ke sini saat melihat masalah yang bukan bagian dari phase aktif.

| Catatan | Phase relevan |
|---|---|
| `notification_serice.py` salah ketik (`serice`) dan kosong | 03 |
| `README.md` baseline menyebut struktur folder lama (`order-frontend/`) — sudah diperbaiki di Phase 00 | — |
| SSE di Phase 07 masih polling di sisi server; `LISTEN`/`NOTIFY` adalah perbaikan lanjutan | pasca-09 |
| Proses refund untuk order yang ditandai `needs_refund` belum ada | pasca-09 |
| `init.sql` dan `compose.yaml` punya kredensial hardcoded — oke untuk dev lokal, tapi jangan dibawa ke produksi | pasca-09 |
| Belum ada auth sama sekali; endpoint admin (`ship`, `deliver`) terbuka untuk siapa pun | pasca-09 |

---

## Template update akhir sesi

Salin, isi, taruh di bagian "Yang sudah dikerjakan":

```markdown
- **YYYY-MM-DD** — Phase NN, task X–Y. <apa yang berubah>.
  Keputusan: <kalau ada, pindahkan juga ke tabel Keputusan>.
  Terhambat: <kalau ada>.
```
