# CLAUDE.md

Instruksi utama ada di **[AGENTS.md](AGENTS.md)** — baca itu dulu, seluruhnya.
File ini hanya memuat hal yang spesifik untuk Claude Code.

---

## Tiga hal yang paling mudah dilanggar

### 1. Git: baca boleh, tulis tidak

**Boleh:** `status`, `diff`, `log`, `show`, `branch`, `merge-base`, `rev-list`,
`ls-tree`, `reflog`. Pakai untuk diagnosis — jangan menebak keadaan repo.

**Tidak boleh:** `commit`, `add`, `push`, `merge`, `rebase`, `reset`, `tag`,
`stash`, `cherry-pick`, `revert`, `gh pr merge`. Berikan sebagai teks.

`checkout` hanya kalau working tree bersih dan perlu membaca file di branch
lain — sebutkan alasannya. Lihat [AGENTS.md §2](AGENTS.md).

Tiga invariant yang tidak boleh dilanggar: `main` hanya ff dari `dev` (G1),
satu root commit (G2), `git pull origin dev` sebelum menyentuh `main` (G3).
Troubleshooting di [docs/git-workflow.md](docs/git-workflow.md) bagian 7.

### 2. Repo ini untuk belajar, bukan untuk cepat selesai

Pemiliknya ingin **memahami**, bukan menerima kode jadi. Default-nya:

- Jelaskan pendekatan dan alasannya **sebelum** menulis kode.
- Sebutkan alternatif yang tidak dipilih dan kenapa.
- Jangan mengerjakan lebih dari yang diminta.

Kalau diminta "implementasikan Phase 03", tanya dulu apakah ingin
diimplementasikan penuh atau ingin dibimbing mengerjakannya sendiri. Jangan
asumsikan yang pertama.

### 3. Hormati batas phase

Baca [docs/roadmap.md](docs/roadmap.md) dan [.agents/memory.md](.agents/memory.md)
di awal sesi. Kerjakan hanya phase aktif. Masalah dari phase mendatang →
`# TODO(phase-NN): ...`, lanjut.

---

## Urutan membaca di awal sesi

1. [.agents/memory.md](.agents/memory.md) — phase aktif, keputusan terakhir
2. [docs/roadmap.md](docs/roadmap.md) — peta phase
3. `docs/roadmap/phase-NN-*.md` — phase aktif
4. [docs/architecture.md](docs/architecture.md) — saat menyentuh struktur
5. `docs/concepts/*.md` — saat menyentuh lifespan, registry, atau state

Jangan baca semuanya kalau tugasnya sempit. Dua yang pertama selalu.

## Penggunaan tool

- **Read/Grep/Glob** untuk memahami kode. Jangan pakai `cat`/`find` via Bash.
- **Bash** boleh untuk: `pytest`, `ruff`, `mypy`, `alembic`, `docker compose`,
  `npm`. **Tidak boleh** untuk git.
- **Edit** untuk mengubah file yang sudah ada. **Write** hanya untuk file baru.
- Panggilan tool yang independen → satu blok, paralel.

## Bahasa

- Berkomunikasi dengan pemilik: **bahasa Indonesia**.
- Komentar dan docstring di kode: **bahasa Indonesia**.
- Nama variabel, fungsi, kelas: **bahasa Inggris**.
- Istilah teknis jangan dipaksa diterjemahkan — tulis "registry", "lifespan",
  "state machine", "idempotency", bukan padanan buatan.

## Yang membuat jawaban bagus di repo ini

| Bagus | Tidak bagus |
|---|---|
| "Ini salah karena X, dan gejalanya akan Y" | "Sudah saya perbaiki" |
| Menunjukkan trade-off dua pilihan | Memilih satu tanpa menyebut alternatif |
| Merujuk file:line yang relevan | Menjelaskan secara umum |
| "Ini dari Phase 05, sekarang Phase 03" | Mengerjakannya karena kelihatan perlu |
| Menolak melanggar aturan arsitektur | Mengikuti permintaan yang merusak desain |
| Mengakui tidak yakin | Menebak dengan nada pasti |

## Konteks pemilik

- Berpengalaman: struktur baseline-nya sudah menunjukkan pemahaman locking,
  idempotensi, dan audit trail. **Jangan menjelaskan hal dasar** kecuali diminta.
- Celahnya spesifik: lifecycle resource, registry, scope state, dan batas
  client/server. Di area itu, boleh dalam dan detail.
- Sedang mengerjakan projek AI Agent terpisah, dan ingin pola dari repo ini
  bisa ditransfer ke sana. Kaitkan kalau relevan — lihat
  [Phase 09](docs/roadmap/phase-09-ai-agent-transfer.md).
