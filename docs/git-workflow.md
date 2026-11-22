# Git workflow (git flow ringan)

> **Aturan khusus repo ini:** asisten AI **tidak boleh mengeksekusi perintah git
> apa pun**. Semua perintah git diberikan sebagai teks untuk dieksekusi manual
> oleh pemilik repo. Berlaku untuk `commit`, `branch`, `merge`, `push`, `tag`,
> `stash`, `rebase` — semuanya.

---

## 1. Branch

Tiga tingkat, tidak lebih:

```
main   ─── hanya hasil phase yang sudah selesai & ter-tag. Selalu bisa jalan.
  └ dev ─── integrasi. Tempat PR mendarat.
      └ feat/phase-NN-slug ─── satu phase, satu branch.
```

Prefix:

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

## 2. Siklus satu phase

```bash
# ── 1. mulai dari dev yang terbaru
git checkout dev
git pull origin dev

# ── 2. buat branch phase
git checkout -b feat/phase-01-foundation

# ── 3. kerjakan task 1, lalu commit
git add backend/pyproject.toml
git commit -m "chore(deps): pin dependency backend di pyproject.toml"

# ── 4. kerjakan task 2, commit lagi. Satu task = satu commit.
git add backend/app/core/config.py
git commit -m "refactor(config): hapus instansiasi Settings saat import"

# ── 5. push
git push -u origin feat/phase-01-foundation

# ── 6. buka PR ke dev
gh pr create --base dev \
  --title "Phase 01 — fondasi: config, lifespan, migrasi" \
  --body-file docs/roadmap/phase-01-foundation.md

# ── 7. setelah exit criteria lewat, squash merge
gh pr merge --squash --delete-branch

# ── 8. promosikan ke main dan tag
git checkout main
git pull origin main
git merge --ff-only dev
git tag -a phase-01 -m "Phase 01: fondasi config, lifespan, migrasi"
git push origin main --tags

# ── 9. kembali ke dev untuk phase berikutnya
git checkout dev
git pull origin dev
```

Kenapa `--squash` ke `dev` tapi `--ff-only` ke `main`: riwayat `dev` jadi satu
commit bersih per phase, dan `main` tidak pernah punya merge commit sehingga
`git log main --oneline` persis menjadi daftar phase yang sudah selesai.

## 3. Format commit

Conventional Commits. Bukan karena formalitas — tapi karena `git log --oneline`
jadi bisa dibaca sebagai ringkasan perjalanan belajar.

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

## 4. Tag

Satu tag per phase, di `main`:

```bash
git tag -a phase-03 -m "Phase 03: registry — register, resolve, lifecycle"
git push origin --tags
```

Kegunaan praktisnya: bisa membandingkan arsitektur antar phase dan melihat
perkembangannya sebagai satu diff utuh.

```bash
git diff phase-02..phase-03 -- backend/app/
git diff phase-01..HEAD --stat
```

## 5. Commit saat belajar, bukan saat sudah rapi

Repo ini untuk belajar, jadi satu kebiasaan tambahan: kalau sebuah commit
mengandung keputusan yang **sempat salah dulu**, catat di body commit-nya.

```
fix(registry): resolve provider di lifespan, bukan per request

Implementasi pertama memanggil registry.resolve() di dalam dependency,
jadi setiap request membuat httpx.AsyncClient baru. Terlihat saat ada
peringatan "unclosed socket" dan jumlah FD naik terus di bawah beban.

Pelajaran: registry menentukan CARA MEMBUAT; scope ditentukan terpisah
oleh siapa yang memanggil resolve.
```

Enam bulan dari sekarang, commit seperti ini jauh lebih berharga daripada
riwayat yang bersih tapi tanpa cerita.

## 6. Yang tidak dilakukan

- **Tidak ada `git push --force` ke `main` atau `dev`.** Ke branch feature
  sendiri yang belum di-review, boleh.
- **Tidak ada commit langsung ke `main`.** Hanya lewat merge dari `dev`.
- **Tidak ada branch berumur panjang** selain `main` dan `dev`.
- **Tidak ada `git add .` membabi buta.** Pakai `git add -p` atau sebut path
  secara eksplisit — ini juga cara membaca ulang perubahan sendiri sebelum commit.
- **Tidak ada commit `.env`.** Cek `git status` sebelum `git add`.

## 7. Perintah yang sering dibutuhkan

```bash
# lihat perjalanan phase
git log main --oneline

# apa yang berubah di phase ini sejauh ini
git diff dev...HEAD --stat

# baca ulang perubahan sendiri sebelum commit (kebiasaan yang layak dibangun)
git diff
git add -p

# batalkan commit terakhir, pertahankan perubahannya di working tree
git reset --soft HEAD~1

# simpan pekerjaan setengah jadi untuk pindah branch
git stash push -m "wip: registry discovery"
git stash pop

# cari kapan sebuah baris masuk, dan commit mana yang membawanya
git log -S "AsyncExitStack" --oneline
```
