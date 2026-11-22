# Roadmap

> Sepuluh phase, berurutan. Setiap phase = satu branch = satu PR = satu
> kemampuan baru yang bisa dijelaskan ke orang lain.
>
> **Aturan main:** jangan lompat phase. Setiap phase sengaja menciptakan rasa
> sakit yang diselesaikan phase berikutnya. Kalau Phase 03 (registry) dikerjakan
> sebelum Phase 02 (container), registry tidak punya tempat untuk hidup dan
> materinya akan terasa abstrak.

---

## Peta

```
Phase 00  Baseline & audit                  ← dokumen ini, selesai
   │
Phase 01  Fondasi: config, lifespan, migrasi    ◄── jawab pertanyaan #3
   │
Phase 02  Container, DI, lapisan repository     ◄── jawab pertanyaan #4
   │
Phase 03  Registry: register → resolve          ◄── jawab pertanyaan #2
   │
Phase 04  Domain: state machine, uang, konkurensi
   │
Phase 05  Webhook pembayaran & idempotensi
   │
Phase 06  Outbox, worker, pekerjaan terjadwal
   │
Phase 07  Frontend: server state vs client state ◄── jawab pertanyaan #1
   │
Phase 08  Observability & testing
   │
Phase 09  Transfer ke kasus AI Agent
```

## Tabel phase

| Phase | Judul | Branch | Estimasi | Konsep inti | Utang teknis yang dibayar |
|---|---|---|---|---|---|
| 00 | [Baseline & audit](roadmap/phase-00-baseline.md) | `docs/phase-00-baseline` | 0.5 hari | — | — |
| 01 | [Fondasi: config, lifespan, migrasi](roadmap/phase-01-foundation.md) | `feat/phase-01-foundation` | 2–3 hari | lifespan, fail fast, app factory | D1 D2 D3 D15 |
| 02 | [Container, DI, repository](roadmap/phase-02-container-di.md) | `feat/phase-02-container-di` | 2–3 hari | scope state, DI, layering | D1 D9 D16 |
| 03 | [Registry](roadmap/phase-03-registry.md) | `feat/phase-03-registry` | 3–4 hari | register/resolve/discovery/lifecycle | D10 |
| 04 | [Domain & konkurensi](roadmap/phase-04-domain.md) | `feat/phase-04-domain` | 3–4 hari | state machine, Decimal, locking | D5 D6 D7 D8 |
| 05 | [Webhook & idempotensi](roadmap/phase-05-webhook.md) | `feat/phase-05-webhook` | 2 hari | idempotensi, verifikasi signature | D11 |
| 06 | [Outbox & worker](roadmap/phase-06-outbox-worker.md) | `feat/phase-06-outbox-worker` | 3 hari | outbox, leader election, retry | D4 D10 |
| 07 | [Frontend state](roadmap/phase-07-frontend-state.md) | `feat/phase-07-frontend-state` | 3–4 hari | server vs client state, SSE | D13 D14 |
| 08 | [Observability & testing](roadmap/phase-08-observability.md) | `feat/phase-08-observability` | 3 hari | structured log, tes konkurensi, CI | D12 D17 |
| 09 | [Transfer ke AI Agent](roadmap/phase-09-ai-agent-transfer.md) | `feat/phase-09-agent-transfer` | 2–3 hari | registry tool, streaming, job | — |

Total: sekitar 25–30 hari kerja santai. Bukan lomba.

## Cara mengeksekusi satu phase

1. Baca file phase-nya sampai habis **sebelum** menulis kode.
2. Baca dokumen konsep yang dirujuk di bagian "Konsep".
3. Buat branch (perintah git ada di tiap file phase).
4. Kerjakan task berurutan. Commit per task, bukan satu commit raksasa.
5. Jalankan exit criteria. Semua harus lewat.
6. Jawab pertanyaan refleksi **tanpa melihat catatan**. Kalau ada yang tidak
   bisa dijawab, phase-nya belum selesai — itu intinya.
7. Perbarui [.agents/memory.md](../.agents/memory.md) dan tabel di atas.
8. Buka PR ke `dev`, merge, lalu tag.

## Prinsip yang berlaku di semua phase

- **Satu phase, satu tema.** Tergoda merapikan hal lain di tengah jalan?
  Catat di `.agents/memory.md`, kerjakan nanti.
- **Tes ditulis di phase yang sama dengan kodenya.** Phase 08 adalah tentang
  *infrastruktur* tes dan tes yang sulit (konkurensi), bukan tempat menumpuk
  utang tes dari delapan phase sebelumnya.
- **Kalau tidak bisa menjelaskan kenapa, jangan merge.** Repo ini untuk belajar.
  Kode yang jalan tapi tidak dipahami adalah kegagalan, bukan keberhasilan.
- **Dokumen ikut berubah bersama kode.** Mengubah arsitektur tanpa memperbarui
  [architecture.md](architecture.md) di PR yang sama = PR ditolak (oleh diri sendiri).
