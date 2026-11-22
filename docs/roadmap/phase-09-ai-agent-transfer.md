# Phase 09 — Transfer ke kasus AI Agent

**Branch:** `feat/phase-09-agent-transfer` · **Estimasi:** 2–3 hari

---

## Tujuan

Membuktikan bahwa pola yang dipelajari di delapan phase sebelumnya **adalah
pola yang sama** yang dibutuhkan untuk membungkus AI Agent dengan service API —
dengan membangun agent kecil nyata di dalam order system ini.

Yang dibangun: endpoint `/agent/chat` berisi agent yang bisa menjawab pertanyaan
tentang order lewat tool. Sengaja kecil. Tujuannya memetakan pola, bukan
membangun produk AI.

## Prasyarat

Phase 08 selesai. Semua pola sudah ada di tempatnya.

## Konsep

Tool registry · state percakapan dan scope-nya · streaming · job berumur panjang ·
batas biaya · observability untuk sistem non-deterministik

---

## Peta pola: order system → AI agent

Baca tabel ini sebelum menulis kode. Inilah inti phase ini.

| Pola | Di order system | Di AI agent | Berubah? |
|---|---|---|---|
| Registry + resolve | payment provider | **tool registry** | key dari LLM, bukan config |
| Registry (process) | notification channel | **klien LLM per model** | sama |
| Protocol | `PaymentProvider` | `Tool` | sama |
| Lifespan | engine, HTTP client | + klien LLM, vector store | sama |
| Container | `AppContainer` | + `llm`, `tools` | sama |
| Scope request | `AsyncSession` | + konteks percakapan, budget token | sama |
| State machine | status order | status run agent | sama |
| Audit trail | `OrderEvent` | **jejak langkah agent** | jauh lebih penting |
| Idempotensi | `Idempotency-Key` | sama, dan lebih mahal kalau gagal | sama |
| Outbox | notifikasi | tool yang punya efek samping | sama |
| Job berumur panjang | expire order | **agent loop** | jadi jalur utama |
| Streaming | SSE status order | **SSE token** | sama, trafik jauh lebih tinggi |

Sepuluh dari dua belas baris: **tidak berubah**. Itu kesimpulan yang dicari.

---

## Task

### Task 1 — Tool registry

```python
# app/agent/tools/base.py
class ToolResult(BaseModel):
    ok: bool
    content: str                                 # yang dibaca LLM
    data: Mapping[str, Any] | None = None        # untuk kode kita

@runtime_checkable
class Tool(Protocol):
    name: str
    description: str                 # dibaca LLM — ini bagian dari prompt
    args_schema: type[BaseModel]     # divalidasi sebelum dijalankan

    async def run(self, args: BaseModel, ctx: ToolContext) -> ToolResult: ...

tool_registry: Registry[Tool] = Registry("tool")
```

`Registry` yang sama dari Phase 03, dipakai apa adanya. Tapi butuh satu method
tambahan yang tidak dibutuhkan payment provider:

```python
def describe(self) -> list[dict[str, Any]]:
    """Serialisasi semua tool ke JSON schema untuk dikirim ke LLM."""
    return [
        {
            "name": t.name,
            "description": t.description,
            "input_schema": t.args_schema.model_json_schema(),
        }
        for t in (self.resolve(k) for k in self.keys())
    ]
```

Ini perbedaan konseptual yang penting: registry di sini bukan hanya mekanisme
resolusi internal, dia menjadi **sumber dokumentasi yang dibaca konsumen**.
Field `description` berhenti menjadi komentar dan menjadi bagian dari prompt
yang menentukan perilaku sistem.

### Task 2 — Tiga tool atas domain order

```python
# app/agent/tools/order_tools.py
class CariOrderArgs(BaseModel):
    order_number: str = Field(description="Nomor order berformat UUID")

@tool_registry.register("cari_order")
class CariOrderTool:
    name = "cari_order"
    description = (
        "Ambil detail sebuah order berdasarkan nomor order. "
        "Gunakan saat user menyebut nomor order tertentu."
    )
    args_schema = CariOrderArgs

    async def run(self, args: CariOrderArgs, ctx: ToolContext) -> ToolResult:
        order = await OrderRepository(ctx.session).get_by_order_number(
            args.order_number, with_items=True
        )
        if order is None:
            return ToolResult(ok=False, content=f"Order {args.order_number} tidak ditemukan")
        return ToolResult(ok=True, content=format_order_untuk_llm(order),
                          data={"status": order.status})
```

Plus `cek_stok` dan `batalkan_order`. Yang terakhir sengaja: dia punya **efek
samping**, dan itu memunculkan masalah yang tidak ada pada tool read-only.

```python
@tool_registry.register("batalkan_order")
class BatalkanOrderTool:
    name = "batalkan_order"
    description = (
        "Batalkan order yang masih berstatus pending. "
        "HANYA gunakan setelah user mengonfirmasi secara eksplisit."
    )
    args_schema = BatalkanOrderArgs
    requires_confirmation = True            # ← ditegakkan kode, bukan oleh prompt

    async def run(self, args, ctx: ToolContext) -> ToolResult:
        if not ctx.confirmed:
            return ToolResult(ok=False,
                content="Butuh konfirmasi eksplisit dari user sebelum membatalkan.")
        ...
```

> **Jangan pernah mengandalkan prompt untuk menegakkan otorisasi.** Kalimat
> "HANYA gunakan setelah user mengonfirmasi" adalah *petunjuk*, bukan *kontrol*.
> LLM bisa diyakinkan untuk mengabaikannya. Yang mengikat adalah `if not
> ctx.confirmed` — kode, di jalur eksekusi. Ini pelajaran keamanan terpenting
> di phase ini, dan analoginya langsung dengan invariant I4 di order system:
> jangan percaya angka dari client, jangan percaya keputusan dari LLM.

### Task 3 — `ToolContext`: pelajaran scope, lagi

```python
@dataclass(frozen=True, slots=True)
class ToolContext:
    session: AsyncSession          # request-scoped
    conversation_id: str           # request-scoped
    user_email: str | None         # request-scoped
    confirmed: bool                # per pemanggilan
    settings: Settings             # process-scoped
    request_id: str                # request-scoped
```

Tool diresolusi **per pemanggilan** (stateless, konstruksi gratis), tapi
konteksnya request-scoped. Berbeda dari klien LLM yang process-scoped karena
memegang connection pool — persis pembagian yang sama dengan transition handler
vs payment provider di Phase 03.

Inilah tempat bug paling mahal di layanan AI Agent terjadi:

```python
# ✗ BUG: riwayat percakapan bocor antar user
@tool_registry.register("ingat")
class IngatTool:
    def __init__(self):
        self.catatan = []                # instance ini dibagi!
```

Kalau tool di-resolve sekali di startup dan menyimpan state, dua user akan
berbagi `catatan`. Ini pelanggaran aturan yang sama dengan menyimpan
`AsyncSession` di `AppContainer` (lihat
[concepts/state-management-patterns.md bagian 7](../concepts/state-management-patterns.md#7-peta-ke-kasus-ai-agent)),
dan gejalanya juga sama: lolos semua tes single-user, muncul hanya saat ada dua
user bersamaan.

### Task 4 — Klien LLM lewat registry (process-scoped)

```python
# app/agent/llm/base.py
@runtime_checkable
class LLMClient(Protocol):
    async def complete(self, messages: Sequence[Message],
                       tools: Sequence[dict]) -> LLMResponse: ...
    def stream(self, messages, tools) -> AsyncIterator[StreamEvent]: ...

llm_registry: Registry[LLMClient] = Registry("llm client")
```

Daftarkan `claude` (lewat SDK Anthropic) dan `fake` (deterministik, untuk tes).
Resolve di `build_container`, sama seperti payment provider:

```python
llm = llm_registry.resolve(settings.LLM_PROVIDER, settings=settings,
                           http_client=http_client)
```

`fake` bukan pelengkap — dia yang membuat agent bisa dites sama sekali. Tanpa
klien LLM yang deterministik, tes menjadi lambat, mahal, dan **flaky by design**.
Peranannya identik dengan `FakePaymentProvider` di Phase 03.

### Task 5 — Agent loop sebagai state machine

Pola yang sama dengan status order:

```
       ┌──────────────────────────────┐
       ▼                              │
CREATED → THINKING → CALLING_TOOL ────┘
              │
              ├──► COMPLETED (terminal)
              ├──► FAILED (terminal)
              └──► MAX_STEPS (terminal)
```

```python
MAX_STEPS = 10

async def jalankan(self, run_id: str, pesan: str, ctx: ToolContext) -> AgentRun:
    run = await self._repo.buat(run_id, pesan)
    riwayat = [Message(role="user", content=pesan)]

    for langkah in range(MAX_STEPS):
        await self._repo.catat_langkah(run, langkah, AgentState.THINKING)
        resp = await self._llm.complete(riwayat, tools=tool_registry.describe())

        if not resp.tool_calls:
            return await self._repo.selesai(run, resp.text)

        for call in resp.tool_calls:
            await self._repo.catat_langkah(run, langkah, AgentState.CALLING_TOOL,
                                           tool=call.name, args=call.args)
            if call.name not in tool_registry:
                # LLM berhalusinasi nama tool — ini NORMAL, bukan exception.
                hasil = ToolResult(ok=False, content=(
                    f"Tool '{call.name}' tidak ada. "
                    f"Tool yang tersedia: {tool_registry.keys()}"
                ))
            else:
                tool = tool_registry.resolve(call.name)
                try:
                    args = tool.args_schema.model_validate(call.args)
                except ValidationError as exc:
                    hasil = ToolResult(ok=False, content=f"Argumen tidak valid: {exc}")
                else:
                    hasil = await tool.run(args, ctx)
            riwayat.append(Message(role="tool", content=hasil.content))

    return await self._repo.max_steps(run)
```

Tiga hal yang **berbeda** dari order system, dan ketiganya penting:

1. **`NotRegisteredError` bukan lagi bug config.** LLM berhalusinasi nama tool —
   itu kondisi runtime yang normal dan sering. Jadi pesan errornya **dikembalikan
   ke LLM sebagai hasil tool**, bukan dilempar sebagai exception. LLM biasanya
   akan memperbaiki diri di langkah berikutnya. Bandingkan dengan Phase 03, di
   mana key yang tidak dikenal berarti proses tidak boleh start.
2. **`MAX_STEPS` wajib ada.** Tanpa batas, agent bisa berputar selamanya dan
   setiap putaran berbiaya uang. Ini analog `max_attempts` di outbox, tapi
   konsekuensi finansialnya langsung.
3. **Jejak langkah bukan opsional.** Pada sistem deterministik, audit trail
   berguna untuk sengketa. Pada sistem non-deterministik, dialah **satu-satunya
   cara** menjawab "kenapa dia melakukan itu" — input yang sama bisa menghasilkan
   jalur yang berbeda, jadi tanpa jejak, kejadian itu tidak bisa direkonstruksi.

### Task 6 — Endpoint: sinkron, async, dan streaming

Tiga bentuk yang mencerminkan taksonomi dari
[client-vs-server-state.md bagian 2](../concepts/client-vs-server-state.md#2-taksonomi-apa-yang-sebenarnya-terjadi-saat-klik):

```python
# (d) satu klik → satu request, tunggu selesai. Hanya untuk agent cepat.
@router.post("/agent/chat")
async def chat(req: ChatRequest, svc: AgentServiceDep,
               idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None
) -> AgentRunResponse: ...

# (h) satu klik → 202 → polling. Untuk agent berumur panjang.
@router.post("/agent/runs", status_code=202)
async def mulai_run(req: ChatRequest, svc: AgentServiceDep) -> RunAccepted:
    run_id = await svc.enqueue(req)           # dikerjakan worker Phase 06
    return RunAccepted(run_id=run_id, status_url=f"/agent/runs/{run_id}")

# streaming token — SSE yang sama dengan Phase 07
@router.get("/agent/runs/{run_id}/stream")
async def stream(run_id: str, svc: AgentServiceDep) -> StreamingResponse: ...
```

Endpoint pertama punya `Idempotency-Key` dengan alasan yang lebih kuat daripada
di order: double-submit pada agent berarti **membayar inferensi dua kali**. Pola
yang sama, insentif ekonominya lebih tajam.

Worker dari Phase 06 dipakai apa adanya untuk menjalankan run yang panjang.
Tidak ada infrastruktur baru yang dibutuhkan — itu bukti bahwa Phase 06 memang
membangun hal yang benar.

### Task 7 — Batas biaya

Ini yang tidak punya padanan di order system dan harus dipikirkan dari awal:

```python
@dataclass(frozen=True, slots=True)
class BudgetToken:
    max_input_tokens: int
    max_output_tokens: int
    max_steps: int
    max_wall_seconds: float

class BudgetExceededError(DomainError):
    status_code, code = 429, "budget_exceeded"
```

Budget adalah **request-scoped**, dilewatkan ke loop, dan dikurangi setiap
langkah. Catat pemakaian aktual ke `AgentRun` agar biaya bisa dihubungkan ke
request dan ke user.

Alasan ini wajib dan tidak bisa ditunda: pada order system, request yang
berputar hanya membuang CPU kita sendiri. Pada agent, setiap putaran adalah
tagihan ke pihak ketiga, dan satu bug perulangan bisa menjadi angka yang nyata
sebelum ada yang memperhatikan. Tambahkan metrik `tokens_per_hour` ke endpoint
metrik Phase 08.

### Task 8 — Tes dengan LLM palsu

```python
@llm_registry.register("scripted", override=True)
class ScriptedLLM:
    """Mengembalikan urutan respons yang sudah ditentukan."""
    def __init__(self, respons: list[LLMResponse]): self._respons = iter(respons)
    async def complete(self, messages, tools): return next(self._respons)

async def test_agent_memanggil_tool_lalu_menjawab(container):
    llm = ScriptedLLM([
        LLMResponse(tool_calls=[ToolCall("cari_order", {"order_number": "abc"})]),
        LLMResponse(text="Order abc berstatus pending."),
    ])
    run = await bangun_agent(container, llm).jalankan("run1", "cek order abc", ctx)
    assert run.state == AgentState.COMPLETED
    assert [s.tool for s in run.langkah if s.tool] == ["cari_order"]

async def test_tool_halusinasi_tidak_menjatuhkan_run(container):
    llm = ScriptedLLM([
        LLMResponse(tool_calls=[ToolCall("tool_yang_tidak_ada", {})]),
        LLMResponse(text="Maaf, saya tidak bisa melakukan itu."),
    ])
    run = await bangun_agent(container, llm).jalankan("run2", "...", ctx)
    assert run.state == AgentState.COMPLETED           # bukan FAILED

async def test_max_steps_menghentikan_loop(container):
    llm = ScriptedLLM([LLMResponse(tool_calls=[ToolCall("cek_stok", {"id": 1})])] * 20)
    run = await bangun_agent(container, llm).jalankan("run3", "...", ctx)
    assert run.state == AgentState.MAX_STEPS
    assert len(run.langkah) <= MAX_STEPS * 2

async def test_tool_efek_samping_butuh_konfirmasi(container):
    """Prompt bukan kontrol keamanan. Buktikan kode yang menegakkannya."""
    llm = ScriptedLLM([
        LLMResponse(tool_calls=[ToolCall("batalkan_order", {"order_number": "x"})]),
        LLMResponse(text="Butuh konfirmasi."),
    ])
    ctx = ToolContext(..., confirmed=False)
    await bangun_agent(container, llm).jalankan("run4", "batalkan order x", ctx)
    assert (await muat_order("x")).status == OrderStatus.PENDING    # tidak batal
```

Tes terakhir adalah yang paling berharga: dia membuktikan bahwa otorisasi
ditegakkan kode, bukan oleh prompt. Tes seperti ini yang membedakan layanan AI
yang bisa dipercaya dari demo.

---

## Exit criteria

- [ ] `Registry` dari Phase 03 dipakai untuk tool dan klien LLM **tanpa
      perubahan** selain penambahan `describe()`.
- [ ] Tool di-resolve per pemanggilan; klien LLM di-resolve di lifespan.
- [ ] Tidak ada tool yang menyimpan state di `self`.
- [ ] Nama tool yang berhalusinasi → hasil tool, bukan exception; run tetap `COMPLETED`.
- [ ] Argumen tool divalidasi lewat Pydantic sebelum dijalankan.
- [ ] `MAX_STEPS` dan budget token ditegakkan, dan ada tesnya.
- [ ] Tool berefek-samping menolak jalan tanpa `ctx.confirmed`, dibuktikan tes.
- [ ] Setiap langkah agent tercatat dan bisa direkonstruksi dari DB.
- [ ] Tiga bentuk endpoint jalan: sinkron, 202+polling, SSE streaming.
- [ ] Run panjang dijalankan worker Phase 06 **tanpa infrastruktur baru**.
- [ ] Semua tes agent jalan tanpa memanggil LLM sungguhan.

## Git

```bash
git checkout dev && git pull origin dev
git checkout -b feat/phase-09-agent-transfer

git add backend/app/agent/tools/
git commit -m "feat(agent): tool registry memakai Registry[T] dari Phase 03

Satu tambahan: describe() yang menserialisasi semua tool ke JSON schema
untuk dikirim ke LLM. Registry di sini bukan hanya mekanisme resolusi
internal — dia jadi sumber dokumentasi yang dibaca konsumennya, sehingga
field description menjadi bagian dari prompt."

git add backend/app/agent/llm/ backend/app/container.py
git commit -m "feat(agent): klien LLM lewat registry, di-resolve di lifespan

Process-scoped karena memegang connection pool, sama seperti payment
provider. Klien 'fake' deterministik adalah yang membuat agent bisa
dites: tanpa itu tes jadi lambat, mahal, dan flaky by design."

git add backend/app/agent/runner.py backend/app/models/agent_run.py
git commit -m "feat(agent): agent loop sebagai state machine dengan jejak langkah

Tiga hal berbeda dari order system:
- nama tool yang tidak dikenal dikembalikan ke LLM sebagai hasil tool,
  bukan dilempar sebagai exception: halusinasi itu kondisi normal
- MAX_STEPS wajib karena setiap putaran berbiaya uang
- jejak langkah satu-satunya cara menjawab 'kenapa dia melakukan itu'
  pada sistem non-deterministik"

git add backend/app/agent/budget.py
git commit -m "feat(agent): batas token, langkah, dan wall clock per run

Tidak ada padanannya di order system: request yang berputar di sana
hanya membuang CPU sendiri, di sini setiap putaran adalah tagihan ke
pihak ketiga."

git add backend/app/api/v1/agent.py
git commit -m "feat(agent): endpoint sinkron, 202+polling, dan SSE streaming

Run panjang dijalankan worker dari Phase 06 tanpa infrastruktur baru."

git add backend/tests/integration/test_agent.py
git commit -m "test(agent): LLM scripted untuk halusinasi, max steps, konfirmasi

Tes konfirmasi membuktikan otorisasi ditegakkan kode, bukan oleh prompt:
kalimat 'HANYA gunakan setelah user mengonfirmasi' adalah petunjuk, dan
LLM bisa diyakinkan mengabaikannya."

git push -u origin feat/phase-09-agent-transfer
gh pr create --base dev --title "Phase 09 — transfer ke kasus AI Agent" --fill
```

## Refleksi

Ini refleksi penutup seluruh roadmap.

1. Dari 12 baris tabel pemetaan di atas, yang mana yang benar-benar berubah, dan
   kenapa justru yang itu?
2. Kenapa `NotRegisteredError` di order system = proses tidak boleh start, tapi
   di agent = hasil tool yang biasa? Apa prinsip umum yang menentukannya?
3. Kenapa tool di-resolve per pemanggilan tapi klien LLM di-resolve di lifespan?
   Apa aturan yang bisa dipakai untuk memutuskan ini pada provider baru?
4. Apa bug yang terjadi kalau tool menyimpan state di `self`? Kenapa tidak
   terdeteksi tes single-user?
5. Kenapa prompt tidak boleh dipakai sebagai kontrol otorisasi? Hubungkan dengan
   invariant I4 di order system.
6. Kenapa jejak langkah agent lebih penting daripada `OrderEvent`?
7. Sebutkan tiga hal yang pada agent **wajib** tapi pada order system opsional.
8. Terakhir: dari sembilan phase, pola mana yang ternyata paling banyak terpakai
   di luar order system? Dan pola mana yang ternyata kurang penting dari
   perkiraan awal?

## Setelah ini

Roadmap selesai. Arah lanjutan yang sudah punya fondasinya:

- **Postgres `LISTEN`/`NOTIFY`** menggantikan polling di SSE (dicatat di Phase 07).
- **Auth & multi-tenant** — menguji apakah pembagian scope benar-benar bertahan
  saat ada dimensi tenant.
- **OpenTelemetry** menggantikan logging manual; trace menembus web → worker → LLM.
- **Proses refund** untuk order yang ditandai `needs_refund` di Phase 05.
- **Rate limiting** dengan Redis — contoh state yang tidak boleh in-memory.

Perbarui [architecture.md](../architecture.md) bagian 3 saat roadmap ini selesai:
"kondisi sekarang" harus berhenti mendeskripsikan baseline.
