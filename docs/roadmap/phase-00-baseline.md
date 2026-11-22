# Phase 00 — Baseline & audit

**Branch:** `docs/phase-00-baseline` · **Estimasi:** 0.5 hari · **Status:** selesai

---

## Tujuan

Memotret kondisi awal secara jujur, mendefinisikan arsitektur target, dan
menyiapkan dokumen yang akan menjadi rujukan sembilan phase berikutnya.

Phase ini **tidak menyentuh kode sama sekali**. Itu disengaja: kondisi
baseline harus bisa dibandingkan dengan hasil akhir.

## Deliverable

- [x] [docs/architecture.md](../architecture.md) — kondisi sekarang, target, 9 ADR
- [x] [docs/concepts/](../concepts/) — empat dokumen konsep
- [x] [docs/roadmap.md](../roadmap.md) + 10 file phase
- [x] [docs/git-workflow.md](../git-workflow.md)
- [x] [AGENTS.md](../../AGENTS.md), [CLAUDE.md](../../CLAUDE.md)
- [x] [.agents/memory.md](../../.agents/memory.md)
- [x] [docs/setup.md](../setup.md)

## Yang dipelajari dari audit

Dua kesimpulan yang membentuk seluruh roadmap:

**1. Fondasi domainnya sudah benar.** Locking pesimistik sebelum validasi stok,
idempotency key sebagai unique constraint DB, snapshot harga di `OrderItem`,
tabel transisi sebagai data, audit trail sejak awal. Ini bukan kode pemula.
Roadmap membangun di atasnya, bukan membongkarnya.

**2. Masalahnya terpusat pada satu tema: lifecycle.** Hampir semua temuan
(D1, D2, D3, D4, D9) adalah variasi dari satu kesalahan yang sama — **resource
dibuat saat import, bukan saat startup**. Dan itu persis topik yang ingin
diperdalam. Jadi urutan phase bukan karangan: 01 memperbaiki akarnya, 02
memberinya tempat tinggal, 03 memanfaatkannya.

Daftar lengkap 17 temuan ada di
[architecture.md bagian 3.3](../architecture.md#33-daftar-utang-teknis--phase-penanganan).

## Exit criteria

- [x] Semua dokumen di atas ada dan saling merujuk dengan benar.
- [x] Setiap temuan utang teknis punya phase penanganan.
- [x] Keempat pertanyaan awal punya dokumen konsep yang menjawabnya.

## Git

```bash
git checkout dev
git pull origin dev
git checkout -b docs/phase-00-baseline

git add AGENTS.md CLAUDE.md .agents/ docs/ README.md
git commit -m "docs: baseline arsitektur, konsep, dan roadmap 10 phase

Audit repo baseline menghasilkan 17 temuan utang teknis, mayoritas
berakar pada satu masalah yang sama: resource dibuat saat import
modul, bukan saat startup. Roadmap disusun mengikuti temuan itu.

Mendefinisikan arsitektur target, 9 ADR, dan 4 dokumen konsep yang
menjawab pertanyaan tentang client/server state, registry, lifespan,
dan pola state."

git push -u origin docs/phase-00-baseline
gh pr create --base dev --title "Phase 00 — baseline & roadmap" --fill
gh pr merge --squash --delete-branch
```

### Promosi ke `main` — tertunda oleh perbaikan riwayat

Commit dokumen sudah mendarat di `dev` (`9e361fe`), tapi promosi ke `main`
**belum bisa dilakukan**: repo ini punya dua root commit terpisah, jadi `main`
dan `dev` tidak punya common ancestor sama sekali.

```
2a6aae9 "Initial commit"  ← dibuat GitHub saat repo di-create
   └─ main                   isi: .gitignore + README.md placeholder

cf0b981 "first commit"    ← root TERPISAH, dari repo lokal
   └─ 9e361fe "docs: baseline..."
        └─ dev              isi: semua kode + dokumen
```

Jalankan perbaikan satu kali di
[git-workflow.md bagian 8](../git-workflow.md#8-perbaikan-satu-kali-menyatukan-dua-root-commit),
lalu lanjutkan:

```bash
git checkout dev && git pull origin dev     # G3: sinkronkan dev lokal dulu
git checkout main
git merge --ff-only dev
git push origin main
git tag -a phase-00 -m "Phase 00: baseline & roadmap"
git push origin --tags
git checkout dev
```

## Refleksi

1. Dari 17 temuan, mana yang paling mengejutkan, dan kenapa tidak terlihat
   saat menulis kodenya?
2. Kode baseline **jalan dengan baik**. Apa argumen untuk tetap merombaknya,
   dan apa argumen untuk membiarkannya?
3. Kalau hanya boleh mengerjakan tiga phase, mana yang dipilih?

## Berikutnya

[Phase 01 — Fondasi](phase-01-foundation.md)
