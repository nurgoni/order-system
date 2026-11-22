# Git workflow (git flow ringan)

> **Aturan untuk coding agent:** agent boleh menjalankan perintah git yang
> **hanya membaca** (`status`, `diff`, `log`, `show`, `branch`, `merge-base`)
> untuk diagnosis. Perintah yang **menulis** (`commit`, `push`, `merge`,
> `rebase`, `reset`, `tag`, `gh pr merge`) tetap dieksekusi oleh pemilik repo —
> agent memberikannya sebagai teks.

---

## 1. Invariant yang menjaga workflow ini tetap jalan

Tiga aturan ini bukan preferensi. Melanggarnya adalah penyebab **semua**
kegagalan merge di bagian 7.

| # | Invariant | Kenapa |
|---|---|---|
| **G1** | **`main` bergerak HANYA lewat fast-forward dari `dev`.** Tidak pernah ada commit yang dibuat langsung di `main`. | Begitu `main` punya satu commit yang tidak ada di `dev`, `merge --ff-only` gagal selamanya sampai diperbaiki manual. |
| **G2** | **Hanya ada satu root commit** di seluruh repo. | Dua root = tidak ada common ancestor = merge mustahil tanpa `--allow-unrelated-histories`. |
| **G3** | **Sinkronkan `dev` lokal sebelum menyentuh `main`.** | Squash merge terjadi di **remote**. `dev` lokal tidak otomatis tahu. |

G1 punya satu konsekuensi yang mudah dilanggar tanpa sadar: **jangan mengedit
file lewat web editor GitHub saat sedang di branch `main`**, dan jangan terima
saran "commit to main" dari UI apa pun. Itu cara paling umum G1 rusak.

### Cek cepat sebelum merge ke main

```bash
git fetch origin
git merge-base --is-ancestor origin/main origin/dev \
  && echo "AMAN — ff ke main akan berhasil" \
  || echo "DIVERGEN — lihat bagian 7 sebelum lanjut"
```

Biasakan menjalankan ini. Satu baris, dan dia menangkap masalah sebelum masalah
itu jadi panik.

## 2. Branch

```
main   ─── hanya hasil phase yang sudah selesai & ter-tag. Selalu bisa jalan.
  └ dev ─── integrasi. Tempat PR mendarat.
      └ feat/phase-NN-slug ─── satu phase, satu branch.
```

| Prefix | Untuk | Contoh |
|---|---|---|
| `feat/` | phase roadmap & fitur | `feat/phase-03-registry` |
| `fix/` | perbaikan bug | `fix/reserved-stock-negative` |
| `docs/` | dokumentasi saja | `docs/phase-00-baseline` |
| `chore/` | dependency, tooling, CI | `chore/pin-dependencies` |
| `spike/` | eksperimen, boleh dibuang | `spike/sse-vs-websocket` |

Branch `spike/` sengaja ada: saat mencoba dua pendekatan untuk membandingkannya,
jangan kotori branch phase. Spike yang kalah dihapus tanpa di-merge, tapi
kesimpulannya dicatat di `.agents/memory.md`.

## 3. Siklus satu phase

```bash
# ── 1. mulai dari dev yang terbaru
git checkout dev
git pull origin dev

# ── 2. buat branch phase
git checkout -b feat/phase-01-foundation

# ── 3. kerjakan task 1, lalu commit. Satu task = satu commit.
git add backend/pyproject.toml
git commit -m "chore(deps): pin dependency backend di pyproject.toml"

# ── 4. task berikutnya, commit lagi
git add backend/app/core/config.py
git commit -m "refactor(config): hapus instansiasi Settings saat import"

# ── 5. push
git push -u origin feat/phase-01-foundation

# ── 6. buka PR ke dev
gh pr create --base dev \
  --title "Phase 01 — fondasi: config, lifespan, migrasi" \
  --body-file docs/roadmap/phase-01-foundation.md

# ── 7. setelah exit criteria lewat, squash merge (ini terjadi di REMOTE)
gh pr merge --squash --delete-branch

# ── 8. SINKRONKAN dev lokal (G3) — langkah yang paling mudah terlewat
git checkout dev
git pull origin dev          # ambil commit hasil squash dari remote

# ── 9. promosikan ke main
git checkout main
git pull origin main
git merge --ff-only dev      # tidak akan bikin merge commit; gagal kalau divergen
git push origin main

# ── 10. tag di main
git tag -a phase-01 -m "Phase 01: fondasi config, lifespan, migrasi"
git push origin --tags

# ── 11. kembali ke dev untuk phase berikutnya
git checkout dev
```

> **Langkah 8 adalah yang paling sering dilupakan.** `gh pr merge --squash`
> membuat commit baru di `origin/dev`, bukan di `dev` lokal. Kalau langsung
> lompat ke langkah 9, `git merge --ff-only dev` akan mem-fast-forward `main`
> ke `dev` **lokal yang basi** — jadi `main` tertinggal satu phase, dan
> tag-nya menunjuk ke kode yang salah. Gejalanya halus: tidak ada error,
> hanya `main` yang isinya bukan apa yang Anda pikir.

Kenapa `--squash` ke `dev` tapi `--ff-only` ke `main`: riwayat `dev` jadi satu
commit bersih per phase, dan `main` tidak pernah punya merge commit sehingga
`git log main --oneline` persis menjadi daftar phase yang sudah selesai.

## 4. Format commit

Conventional Commits. Bukan formalitas — supaya `git log --oneline` bisa dibaca
sebagai ringkasan perjalanan belajar.

```
<type>(<scope>): <deskripsi imperatif, huruf kecil, tanpa titik>

[body: KENAPA, bukan APA. Diff sudah menjelaskan apa.]

[footer: Refs: docs/roadmap/phase-NN-*.md]
```

Type: `feat` `fix` `refactor` `docs` `test` `chore` `perf` `build` `ci`
Scope: `config` `lifespan` `container` `registry` `domain` `order` `webhook`
`worker` `api` `frontend` `deps` `db`

Contoh yang baik:

```
refactor(lifespan): pindah pembuatan engine dari import ke lifespan

Engine sebelumnya dibuat saat import app.core.database, sehingga:
- modul tidak bisa di-import tanpa .env yang valid
- tes tidak bisa memakai database berbeda tanpa monkeypatch env
  sebelum import pertama
- pool terbuka hanya karena ada yang meng-import modul

Sekarang engine dibuat di lifespan dan cleanup-nya terdaftar di
AsyncExitStack, sehingga startup yang gagal di tengah tidak bocor.

Refs: docs/roadmap/phase-01-foundation.md (task 3)
```

Contoh yang buruk: `update code`, `fix bug`, `wip`, `perubahan sesuai review`.

## 5. Tag

Satu tag per phase, di `main`:

```bash
git tag -a phase-03 -m "Phase 03: registry — register, resolve, lifecycle"
git push origin --tags
```

Kegunaan praktisnya: membandingkan arsitektur antar phase sebagai satu diff utuh.

```bash
git diff phase-02..phase-03 -- backend/app/
git diff phase-01..HEAD --stat
```

## 6. Commit saat belajar, bukan saat sudah rapi

Kalau sebuah commit mengandung keputusan yang **sempat salah dulu**, catat di
body commit-nya.

```
fix(registry): resolve provider di lifespan, bukan per request

Implementasi pertama memanggil registry.resolve() di dalam dependency,
jadi setiap request membuat httpx.AsyncClient baru. Terlihat saat ada
peringatan "unclosed socket" dan jumlah FD naik terus di bawah beban.

Pelajaran: registry menentukan CARA MEMBUAT; scope ditentukan terpisah
oleh siapa yang memanggil resolve.
```

Enam bulan dari sekarang, commit seperti ini jauh lebih berharga daripada
riwayat bersih tanpa cerita.

---

## 7. Troubleshooting: kalau merge ke main gagal

### Gejala A — `refusing to merge unrelated histories`

```
fatal: refusing to merge unrelated histories
```

**Diagnosis:**

```bash
git merge-base main dev || echo "TIDAK ADA common ancestor"
git rev-list --max-parents=0 --all --format='%h %ci %s' | grep -v '^commit'
```

Kalau perintah kedua mengeluarkan **lebih dari satu** baris, repo punya lebih
dari satu root commit — G2 dilanggar.

**Penyebab paling umum:** repo dibuat di GitHub dengan opsi "Add a README file"
(menghasilkan `Initial commit`), lalu repo lokal yang sudah punya commit sendiri
di-push ke branch lain. Dua riwayat yang tidak pernah bersinggungan.

**Perbaikan** — ada di bagian 8 (ini yang terjadi di repo ini).

### Gejala B — `Not possible to fast-forward`

```
fatal: Not possible to fast-forward, aborting.
```

**Diagnosis:**

```bash
git fetch origin
git rev-list --left-right --count origin/dev...origin/main
# keluaran "<N> <M>": M > 0 berarti main punya commit yang tidak ada di dev
git log origin/dev..origin/main --oneline      # commit apa saja itu
```

**Penyebab:** G1 dilanggar — ada commit yang dibuat langsung di `main`.
Biasanya lewat web editor GitHub, atau `git commit` saat lupa sedang di `main`.

**Perbaikan,** kalau commit di `main` itu memang berharga — pindahkan ke `dev`
lalu luruskan:

```bash
git checkout dev
git cherry-pick <sha-commit-di-main>     # bawa perubahannya ke dev
git push origin dev

git checkout main
git reset --hard origin/dev              # main mengikuti dev
git push --force-with-lease origin main
```

Kalau commit itu tidak berharga, lewati `cherry-pick`.

### Gejala C — main tertinggal satu phase, tanpa error apa pun

Tidak ada pesan error. `main` hanya berisi kode yang lebih tua dari yang Anda
harapkan, dan tag-nya menunjuk ke commit yang salah.

**Penyebab:** G3 dilanggar — langkah 8 terlewat, `main` di-fast-forward ke `dev`
lokal yang basi.

**Diagnosis & perbaikan:**

```bash
git fetch origin
git log --oneline origin/main -3
git log --oneline origin/dev -3           # bandingkan: main harus == dev

git checkout dev && git pull origin dev   # sinkronkan dulu (yang terlewat)
git checkout main
git merge --ff-only dev
git push origin main

# tag yang salah arah, perbaiki:
git tag -d phase-01
git push origin :refs/tags/phase-01       # hapus di remote
git tag -a phase-01 -m "Phase 01: ..."    # buat ulang di commit yang benar
git push origin --tags
```

---

## 8. Perbaikan satu kali: menyatukan dua root commit

Kondisi repo ini per 2026-11-22 — Gejala A. `main` berisi `Initial commit`
bikinan GitHub (hanya `.gitignore` + `README.md`), `dev` berisi seluruh kerjaan
dengan root commit terpisah.

Dipilih: **reset `main` ke `dev`.** `main` tidak punya apa pun yang tidak ada di
`dev` — `.gitignore`-nya (218 baris) adalah subset dari milik `dev` (287 baris),
dan README-nya hanya satu baris placeholder. Jadi tidak ada yang hilang selain
commit placeholder itu sendiri.

```bash
# 0. verifikasi dulu bahwa dev memang lengkap dan tidak ada kerjaan tercecer
git status --porcelain          # harus kosong
git stash list                  # harus kosong
git log dev --oneline

# 1. pastikan dev lokal sinkron dengan remote
git checkout dev
git pull origin dev

# 2. arahkan main ke dev
git checkout main
git reset --hard dev

# 3. force-push main (satu-satunya kali ini diizinkan — lihat bagian 9)
git push --force-with-lease origin main

# 4. verifikasi G1 dan G2 sekarang terpenuhi
git merge-base --is-ancestor main dev && echo "G1 OK — main ancestor dev"
test "$(git rev-list --max-parents=0 --all | wc -l)" -eq 1 && echo "G2 OK — satu root"

# 5. kembali ke dev
git checkout dev
```

Setelah ini, siklus di bagian 3 jalan normal untuk Phase 01 dan seterusnya.

> **Kenapa `--force-with-lease`, bukan `--force`:** `--force-with-lease` menolak
> push kalau `origin/main` sudah berubah sejak terakhir Anda `fetch`. Jadi kalau
> ada perubahan yang belum Anda lihat, push-nya gagal alih-alih menimpanya.
> `--force` menimpa tanpa bertanya. Biasakan yang pertama; `--force` tidak punya
> kasus pemakaian yang masuk akal di repo ini.

## 9. Yang tidak dilakukan

- **Tidak ada `git push --force` ke `main` atau `dev`.** Satu pengecualian:
  perbaikan terdokumentasi di bagian 8, dan pakai `--force-with-lease`.
  Ke branch feature sendiri yang belum di-review, boleh.
- **Tidak ada commit langsung ke `main`** (G1). Termasuk lewat web editor GitHub.
- **Tidak ada branch berumur panjang** selain `main` dan `dev`.
- **Tidak ada `git add .` membabi buta.** Pakai `git add -p` atau sebut path
  secara eksplisit — ini juga cara membaca ulang perubahan sendiri sebelum commit.
- **Tidak ada commit `.env`.** Cek `git status` sebelum `git add`.

## 10. Perintah yang sering dibutuhkan

```bash
# cek kesehatan branch sebelum merge (biasakan)
git fetch origin && git merge-base --is-ancestor origin/main origin/dev \
  && echo AMAN || echo DIVERGEN

# lihat perjalanan phase
git log main --oneline

# apa yang berubah di phase ini sejauh ini
git diff dev...HEAD --stat

# baca ulang perubahan sendiri sebelum commit
git diff
git add -p

# batalkan commit terakhir, pertahankan perubahannya di working tree
git reset --soft HEAD~1

# simpan pekerjaan setengah jadi untuk pindah branch
git stash push -m "wip: registry discovery"
git stash pop

# cari kapan sebuah baris masuk, dan commit mana yang membawanya
git log -S "AsyncExitStack" --oneline

# jaring penyelamat: semua posisi HEAD 30 hari terakhir, termasuk yang "hilang"
git reflog
```

Baris terakhir layak diingat: hampir semua kesalahan git bisa dibatalkan lewat
`git reflog` + `git reset --hard <sha>`, asal commit-nya pernah ada di lokal.
Yang benar-benar hilang hanya perubahan yang belum pernah di-commit.
