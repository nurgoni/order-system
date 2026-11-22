# Phase 06 — Outbox, worker, dan pekerjaan terjadwal

**Branch:** `feat/phase-06-outbox-worker` · **Estimasi:** 3 hari
**Utang yang dibayar:** D4, D10 (sisanya)

---

## Tujuan

Memperbaiki dua masalah yang dicatat tapi sengaja ditunda di phase sebelumnya:
notifikasi yang hilang tanpa jejak kalau proses mati, dan scheduler yang jalan
N kali dengan N uvicorn worker.

## Prasyarat

Phase 05 selesai. Baca
[concepts/lifespan-and-lifecycle.md bagian 6.1](../concepts/lifespan-and-lifecycle.md#61-multiple-worker--jebakan-terbesar).

## Konsep

Outbox pattern · dual-write problem · at-least-once + idempotensi ·
leader election dengan advisory lock · backoff eksponensial · dead letter

## Masalah yang sedang dirasakan

### Masalah 1 — dual write

```python
await session.commit()                                   # order tersimpan
bg.add_task(notify_all, channels, ORDER_CREATED, ...)    # notifikasi di memori
```

Kalau proses mati di antara dua baris itu, order ada tapi notifikasi hilang
**tanpa jejak sama sekali**. Tidak ada yang bisa kita periksa untuk mengetahui
bahwa itu terjadi.

Membalik urutannya tidak membantu: kalau notifikasi terkirim lalu commit gagal,
user dapat email tentang order yang tidak ada. Ini **dual-write problem** —
dua sistem yang harus berubah bersama tapi tidak punya transaksi bersama.

Buktikan sendiri:

```bash
# terminal 1
uvicorn app.main:create_app --factory
# terminal 2 — buat order, lalu langsung bunuh prosesnya
curl -X POST localhost:8000/api/v1/orders -d '...' & kill -9 $(pgrep -f uvicorn)
# order ada di DB, notifikasi tidak pernah terkirim, log tidak menyebut apa pun
```

### Masalah 2 — scheduler berlipat (D4)

```bash
uvicorn app.main:create_app --factory --workers 4
# lihat log: "expired N pending orders" muncul 4× setiap menit
```

Sekarang job-nya *hampir* idempoten jadi tidak ada yang rusak — hanya 4× beban
DB dan 4× baris log. Tapi `skip_locked` adalah satu-satunya yang menyelamatkan,
dan ketergantungan itu tidak disengaja. Job berikutnya yang tidak idempoten akan
rusak, dan penyebabnya akan sangat sulit dicari.

---

## Task

### Task 1 — Tabel outbox

```python
# app/models/outbox.py
class OutboxStatus(StrEnum):
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"        # habis percobaan → dead letter

class OutboxMessage(Base):
    __tablename__ = "outbox_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_type: Mapped[str] = mapped_column(String(50), index=True)
    recipient: Mapped[str] = mapped_column(String(255))
    payload: Mapped[dict] = mapped_column(JSONB)
    channel: Mapped[str] = mapped_column(String(50))

    status: Mapped[OutboxStatus] = mapped_column(default=OutboxStatus.PENDING)
    attempts: Mapped[int] = mapped_column(default=0)
    max_attempts: Mapped[int] = mapped_column(default=5)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("ix_outbox_siap_kirim", "next_attempt_at",
              postgresql_where=text("status = 'pending'")),
    )
```

Index partial itu bukan optimasi prematur: worker akan mem-query tabel ini
setiap beberapa detik, selamanya. Tanpa index, query-nya menjadi full scan atas
tabel yang terus bertambah — dan biayanya naik seiring jumlah pesan yang sudah
`sent`. Dengan `postgresql_where`, index hanya memuat baris yang relevan.

### Task 2 — Tulis outbox di dalam transaksi yang sama

```python
# app/services/order_service.py
self._orders.add(order)
self._outbox.enqueue(
    event_type=NotificationEvent.ORDER_CREATED,
    recipient=order.customer_email,
    payload={"order_number": order.order_number, "total": str(order.total_amount)},
    channels=self._settings.NOTIFICATION_CHANNELS,
)
await self._session.commit()        # order DAN niat mengirim, atomik
```

Inilah inti outbox pattern: niat mengirim notifikasi disimpan di **database yang
sama, dalam transaksi yang sama**, dengan data bisnisnya. Dual-write hilang
karena tidak ada lagi dua tulisan — hanya satu commit.

Harganya: pengiriman jadi asinkron dan butuh worker. Itu trade-off yang
diterima (ADR-07).

Hapus semua `bg.add_task(notify_all, ...)` dari router. `BackgroundTasks` masih
berguna untuk hal yang benar-benar boleh hilang (misal cache warming), tapi
tidak untuk ini.

### Task 3 — Worker pengirim dengan backoff

```python
# app/workers/outbox_worker.py
BACKOFF = [1, 5, 30, 120, 600]      # detik, per percobaan

async def proses_batch(container: AppContainer, batch: int = 50) -> int:
    async with container.sessionmaker() as session:
        rows = (await session.execute(
            select(OutboxMessage)
            .where(OutboxMessage.status == OutboxStatus.PENDING,
                   OutboxMessage.next_attempt_at <= utcnow())
            .order_by(OutboxMessage.next_attempt_at)
            .limit(batch)
            .with_for_update(skip_locked=True)    # beberapa worker boleh jalan bareng
        )).scalars().all()

        for msg in rows:
            channel = container.notification_channels.get(msg.channel)
            if channel is None:
                msg.status, msg.last_error = OutboxStatus.FAILED, "channel tidak ada"
                continue
            msg.attempts += 1
            try:
                await channel.send(NotificationEvent(msg.event_type),
                                   msg.recipient, msg.payload)
                msg.status, msg.sent_at = OutboxStatus.SENT, utcnow()
            except Exception as exc:
                msg.last_error = f"{type(exc).__name__}: {exc}"
                if msg.attempts >= msg.max_attempts:
                    msg.status = OutboxStatus.FAILED
                    logger.error("outbox masuk dead letter",
                                 extra={"id": msg.id, "error": msg.last_error})
                else:
                    delay = BACKOFF[min(msg.attempts - 1, len(BACKOFF) - 1)]
                    msg.next_attempt_at = utcnow() + timedelta(seconds=delay)
        await session.commit()
        return len(rows)
```

`skip_locked` membuat beberapa instance worker bisa jalan bersamaan tanpa saling
mengirim pesan yang sama — baris yang sudah dipegang worker lain dilewati, tidak
ditunggu. Berbeda dari scheduler, worker outbox memang **boleh** di-scale.

**Jaminan yang didapat: at-least-once, bukan exactly-once.** Kalau proses mati
setelah `channel.send()` berhasil tapi sebelum `commit()`, pesan akan terkirim
dua kali. Exactly-once lintas dua sistem terbukti tidak mungkin tanpa koordinasi
dua fase, jadi solusi praktisnya: buat penerimanya idempoten (sertakan
`message_id` yang stabil) dan terima kemungkinan duplikat. Ini prinsip yang
sama dengan dedup webhook di Phase 05, dilihat dari sisi pengirim.

### Task 4 — Leader election (D4)

```python
# app/workers/leader.py
SCHEDULER_LOCK_ID = 0x0D_DE_R_01        # konstanta arbitrer, harus konsisten

@asynccontextmanager
async def coba_jadi_leader(engine: AsyncEngine) -> AsyncIterator[bool]:
    """
    Advisory lock Postgres dipegang selama koneksi hidup.
    Kalau proses leader mati, Postgres melepas lock otomatis dan
    proses lain bisa mengambil alih pada percobaan berikutnya.
    """
    conn = await engine.connect()
    try:
        dapat = bool(await conn.scalar(
            select(func.pg_try_advisory_lock(SCHEDULER_LOCK_ID))
        ))
        yield dapat
    finally:
        await conn.close()      # lock terlepas bersama koneksi
```

`pg_try_advisory_lock` (bukan `pg_advisory_lock`) karena yang kedua **menunggu**
tanpa batas — itu akan menggantung startup worker non-leader selamanya.

Yang elegan dari advisory lock: failover-nya gratis. Tidak perlu heartbeat, tidak
perlu TTL, tidak perlu deteksi kematian. Lock terikat pada koneksi TCP, jadi
proses yang mati melepaskannya secara otomatis — bahkan saat `SIGKILL`, saat
tidak ada kode kita yang jalan.

### Task 5 — Proses worker terpisah (ADR-09)

```python
# app/workers/main.py
async def main() -> None:
    settings = get_settings()
    configure_logging(settings)
    async with build_container(settings) as container:      # dipakai ulang dari Phase 02
        scheduler = AsyncIOScheduler(timezone=UTC)
        scheduler.add_job(partial(proses_batch, container),
                          IntervalTrigger(seconds=5), id="outbox",
                          max_instances=1, coalesce=True)

        async with coba_jadi_leader(container.engine) as leader:
            if leader:
                scheduler.add_job(partial(expire_job, container),
                                  IntervalTrigger(minutes=1), id="expire",
                                  max_instances=1, coalesce=True)
                logger.info("proses ini leader; job expire aktif")
            else:
                logger.info("proses lain yang leader; hanya menjalankan outbox")
            scheduler.start()
            try:
                await asyncio.Event().wait()           # jalan sampai disinyal
            finally:
                scheduler.shutdown(wait=True)
```

Perhatikan bahwa `build_container` dipakai tanpa FastAPI sama sekali. Itu hasil
dari pemisahan container dan lifespan di Phase 02 — dan ini pembuktian bahwa
pemisahan itu berguna, bukan hanya rapi.

Dua argumen APScheduler yang wajib dan sering dilupakan:

- `max_instances=1` — mencegah job menumpuk kalau satu eksekusi lebih lama dari
  interval. Tanpa ini, job yang melambat akan saling tumpang tindih sampai
  menghabiskan pool koneksi.
- `coalesce=True` — kalau scheduler tertinggal (proses sempat sibuk), jalankan
  sekali saja, bukan mengejar semua jadwal yang terlewat.

Hapus `setup_scheduler()` dari lifespan aplikasi web sepenuhnya.

```yaml
# compose.yaml
  worker:
    build: ./backend
    command: python -m app.workers.main
    depends_on: [postgres]
    env_file: .env
```

### Task 6 — Observability outbox

```python
@router.get("/admin/outbox/stats")
async def outbox_stats(session: Session) -> dict[str, int]:
    rows = await session.execute(
        select(OutboxMessage.status, func.count()).group_by(OutboxMessage.status)
    )
    return {status: n for status, n in rows}
```

Satu endpoint ini adalah pembeda terbesar antara outbox dan `BackgroundTasks`:
ada **angka yang bisa dilihat**. `pending` yang terus naik = worker mati.
`failed` yang bertambah = ada channel yang rusak. Dengan `BackgroundTasks`,
kedua kondisi itu tidak terlihat sama sekali.

### Task 7 — Tes

```python
async def test_outbox_ditulis_dalam_transaksi_yang_sama(session, svc):
    await svc.create_order(data, idempotency_key=None)
    assert await count(OutboxMessage, status=PENDING) == 1

async def test_order_gagal_tidak_meninggalkan_outbox(session, svc):
    with pytest.raises(InsufficientStockError):
        await svc.create_order(data_stok_kurang, idempotency_key=None)
    assert await count(OutboxMessage) == 0      # rollback mencakup keduanya

async def test_backoff_naik_setiap_kegagalan(container, channel_selalu_gagal):
    msg = await buat_pesan_pending()
    for percobaan, delay_harapan in enumerate([1, 5, 30], start=1):
        await proses_batch(container)
        await refresh(msg)
        assert msg.attempts == percobaan
        assert msg.next_attempt_at == pytest.approx(
            utcnow() + timedelta(seconds=delay_harapan), abs=2
        )

async def test_dead_letter_setelah_max_attempts(container, channel_selalu_gagal):
    msg = await buat_pesan_pending(attempts=4, max_attempts=5)
    await proses_batch(container)
    await refresh(msg)
    assert msg.status == OutboxStatus.FAILED
    assert msg.last_error

async def test_hanya_satu_leader(engine):
    async with coba_jadi_leader(engine) as a, coba_jadi_leader(engine) as b:
        assert sorted([a, b]) == [False, True]

async def test_dua_worker_tidak_mengirim_pesan_yang_sama(container):
    await buat_pesan_pending(n=20)
    hasil = await asyncio.gather(proses_batch(container), proses_batch(container))
    assert sum(hasil) == 20          # bukan 40
```

Tes terakhir adalah yang membuktikan `skip_locked` bekerja. Tanpa itu, angkanya
akan 40 dan setiap user dapat dua email.

---

## Exit criteria

- [ ] Tidak ada `bg.add_task` untuk notifikasi; semua lewat outbox.
- [ ] Order dan pesan outbox ditulis dalam satu transaksi (dibuktikan tes).
- [ ] Order yang gagal tidak meninggalkan pesan outbox.
- [ ] Worker retry dengan backoff naik, dan masuk dead letter setelah batas.
- [ ] `uvicorn --workers 4` → log job expire muncul **sekali** per menit.
- [ ] `docker compose up` menjalankan web + worker sebagai proses terpisah.
- [ ] Dua worker paralel tidak mengirim pesan yang sama (`skip_locked` terbukti).
- [ ] `/admin/outbox/stats` menampilkan jumlah per status.
- [ ] Bunuh worker di tengah pengiriman → pesan tetap terkirim setelah restart.

Exit criterion terakhir itu pembuktian utama phase ini. Lakukan manual:
`kill -9` worker-nya saat ada pesan pending, nyalakan lagi, lihat pesannya
terkirim. Bandingkan dengan Phase 03 di mana pesan hilang tanpa jejak.

## Git

```bash
git checkout dev && git pull origin dev
git checkout -b feat/phase-06-outbox-worker

git add backend/app/models/outbox.py backend/alembic/versions/
git commit -m "feat(outbox): tabel outbox_messages dengan index partial

Index hanya memuat baris berstatus pending karena worker mem-query
tabel ini setiap 5 detik selamanya, dan tabelnya terus bertambah."

git add backend/app/services/ backend/app/routers/
git commit -m "feat(outbox): tulis niat notifikasi dalam transaksi bisnis

Mengganti bg.add_task yang hilang tanpa jejak kalau proses mati antara
commit dan pengiriman. Dual-write hilang karena sekarang hanya ada satu
tulisan: order dan niat mengirim di-commit bersama."

git add backend/app/workers/outbox_worker.py
git commit -m "feat(worker): pengirim outbox dengan backoff dan dead letter

skip_locked agar beberapa worker bisa jalan bersamaan tanpa mengirim
pesan yang sama. Jaminannya at-least-once, bukan exactly-once: proses
yang mati antara send dan commit akan mengirim ulang, jadi penerima
harus idempoten."

git add backend/app/workers/leader.py
git commit -m "fix(worker): leader election via advisory lock Postgres

Dengan 4 uvicorn worker, job expire jalan 4x per menit. Sejauh ini
hanya skip_locked yang mencegah kerusakan, dan ketergantungan itu
tidak disengaja.

pg_try_advisory_lock dipilih daripada pg_advisory_lock karena yang
kedua menunggu tanpa batas dan akan menggantung startup non-leader.
Lock terikat pada koneksi, jadi failover otomatis bahkan saat SIGKILL."

git add backend/app/workers/main.py compose.yaml
git commit -m "feat(worker): proses worker terpisah dari web

build_container dipakai tanpa FastAPI — hasil dari pemisahan container
dan lifespan di Phase 02."

git push -u origin feat/phase-06-outbox-worker
gh pr create --base dev --title "Phase 06 — outbox & worker" --fill
```

## Refleksi

1. Jelaskan dual-write problem. Kenapa membalik urutan commit dan pengiriman
   tidak menyelesaikannya?
2. Outbox memberi at-least-once, bukan exactly-once. Di titik mana duplikat bisa
   terjadi, dan kenapa exactly-once tidak dikejar?
3. Kenapa `pg_try_advisory_lock`, bukan `pg_advisory_lock`?
4. Kenapa advisory lock tidak butuh heartbeat atau TTL seperti lock di Redis?
5. Apa yang terjadi tanpa `max_instances=1` kalau satu eksekusi job lebih lama
   dari intervalnya?
6. Worker outbox boleh di-scale, scheduler tidak. Apa yang membedakan keduanya?
7. Kapan `BackgroundTasks` masih pilihan yang tepat?

## Berikutnya

[Phase 07 — Frontend state](phase-07-frontend-state.md)
