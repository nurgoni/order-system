# Order System

Learning repo untuk memperdalam fullstack engineering dengan **FastAPI** +
**React**, memakai domain order system sebagai kasus.

Ini bukan produk. Tujuannya pemahaman, dan strukturnya disusun untuk itu:
sepuluh phase berurutan, masing-masing memunculkan satu masalah nyata lalu
menyelesaikannya.

---

## Empat pertanyaan yang menjadi alasan repo ini ada

| # | Pertanyaan | Jawaban |
|---|---|---|
| 1 | Apakah setiap klik tombol memanggil satu endpoint? | [concepts/client-vs-server-state.md](docs/concepts/client-vs-server-state.md) — **tidak**, dan ini taksonominya |
| 2 | Bagaimana implementasi registry (register → registry → resolve) dan lifecycle-nya? | [concepts/registry-pattern.md](docs/concepts/registry-pattern.md) |
| 3 | Apa itu `lifespan`, dan apa yang pantas hidup di dalamnya? | [concepts/lifespan-and-lifecycle.md](docs/concepts/lifespan-and-lifecycle.md) |
| 4 | Pola desain state apa yang best practice di FastAPI? | [concepts/state-management-patterns.md](docs/concepts/state-management-patterns.md) |

Dua dokumen pendukung: [kapan class, kapan fungsi](docs/concepts/class-vs-function.md)
(+ Zen of Python sebagai alat putus) dan
[kapan Alembic diperlukan](docs/concepts/migrations-with-alembic.md) (8 skenario konkret).

## Dokumen

| Dokumen | Isi |
|---|---|
| [docs/architecture.md](docs/architecture.md) | Kondisi sekarang, arsitektur target, peta scope state, 9 ADR |
| [docs/roadmap.md](docs/roadmap.md) | 10 phase, berurutan, dengan exit criteria |
| [docs/concepts/](docs/concepts/) | Empat dokumen konsep di atas |
| [docs/setup.md](docs/setup.md) | Cara menjalankan |
| [docs/git-workflow.md](docs/git-workflow.md) | Git flow ringan |
| [AGENTS.md](AGENTS.md) · [CLAUDE.md](CLAUDE.md) | Instruksi untuk coding agent |
| [.agents/memory.md](.agents/memory.md) | Keadaan sekarang & keputusan |

## Status

**Phase 00 selesai** (dokumen & roadmap). Kode masih baseline — sengaja
dipertahankan sebagai pembanding. Berikutnya:
[Phase 01 — Fondasi](docs/roadmap/phase-01-foundation.md).

## Mulai cepat

```bash
docker compose up -d                  # Postgres + pgAdmin

cd backend
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
# buat backend/.env — isinya ada di docs/setup.md (belum ada .env.example)
uvicorn app.main:create_app --factory --reload   # http://localhost:8000/docs

cd ../frontend && npm install && npm run dev    # http://localhost:5173
```

Detail dan troubleshooting: [docs/setup.md](docs/setup.md).

## Domain singkat

```
                 ┌──────────► CANCELLED (terminal)
                 │                 ▲
      ──────► PENDING ──────────► PAID ──────► SHIPPED ──────► DELIVERED (terminal)
                 │
                 └──────────► EXPIRED (terminal)
```

Yang membuat domain ini layak dipakai sebagai bahan belajar: dia memaksa kita
menghadapi state machine, pencegahan overselling (`stock` vs `reserved_stock`),
idempotensi, pekerjaan terjadwal, dan sinkronisasi state client↔server —
semuanya topik yang sama yang muncul saat membungkus AI Agent dengan service API.

Invariant lengkap ada di
[architecture.md bagian 2.2](docs/architecture.md#22-state-machine-order).

## Stack

**Backend** — FastAPI · SQLAlchemy 2 (async) · PostgreSQL · Alembic · APScheduler
**Frontend** — React 19 · Vite · TypeScript · React Router · axios
**Infra** — Docker Compose

## Catatan untuk agent

Satu aturan keras: **agent tidak boleh mengeksekusi perintah git apa pun** —
hanya memberikan perintahnya sebagai teks. Selengkapnya di [AGENTS.md](AGENTS.md).
