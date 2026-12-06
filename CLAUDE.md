# PoochLo — Prototype Build Spec (for Claude Code)

> **"Kuch bhi doubt ho, bas pooch lo."**
> A hands-free, camera-aware, vernacular voice agent for plant-maintenance technicians, built on the Gemini Live API and the Gemini Enterprise Agent Platform.

**How to use this file:** Put it in the root of an empty repo as `CLAUDE.md` (or keep the name and tell Claude Code to read it first). Then say: *"Read CLAUDE.md fully. Start with Phase 0 and stop for my confirmation at each phase gate."*

---

## 0. Instructions to Claude Code (read first)

1. **Build in the phase order in §12.** Each phase ends with acceptance checks. Run them, show me the output, and wait for my go-ahead before starting the next phase.
2. **Verify every external API against current docs before coding against it.** Model names, SDK method names, config field names and CMMS endpoint paths change, and this spec was written from docs as of early December 2026. Where this file says **VERIFY**, look it up first: use the Gemini Docs MCP server (`https://gemini-api-docs-mcp.dev`) if it's available, otherwise the official docs and the installed package source. Never guess an endpoint or field name.
3. **Never fabricate metrics.** Every number shown in the UI, dashboard, README or demo must come from a real measurement logged by this system. Label simulated or seeded data as **SIMULATED** everywhere it appears. The judges asked for *actual* first-time-fix improvements, so honesty about sample size matters more than impressive numbers.
4. **Prefer working over complete.** If a P1/P2 item threatens a P0 item, stop and tell me.
5. **Secrets** go in `.env` (git-ignored) locally and Secret Manager in the cloud. Never commit keys.
6. Keep a running `PROGRESS.md` with what's done, what's verified, what's open, and any deviations from this spec, with reasons.

---

## 1. Context

### 1.1 The hackathon (Stage 2: prototype)
- **Event:** Build with Google Gemini (YourStory × Google Cloud × Hack2skill), problem statement **PS01: Voice-Powered Enterprise Knowledge & Decision Agent**.
- **Stage 2 deliverables:** a working prototype on Gemini Enterprise / Google Cloud, a **1–2 minute demo video**, and LinkedIn build-journey posts tagging Google Cloud, YourStory and Hack2skill with #BuildwithGemini. (Check the Hack2skill dashboard for any extra required fields, e.g. GitHub link or live URL.)
- **Timeline on the event page:** prototype development phase ends **6 Dec 2026**; evaluations run 7–13 Dec; top teams announced 15 Dec; virtual demo day 18–19 Dec. **Confirm the exact submission deadline on the dashboard.** If it's 6 Dec, only the P0 scope in §2 is realistic.
- **Judging weights:**

| Criterion | Weight | What it means for this build |
|---|---|---|
| Use case & business impact | 20% | Real FTFR and time-saved numbers from the trial (§8.8) |
| Gemini Enterprise capability | 25% | Live API native audio, ADK multi-agent, Agent Engine / Memory Bank, RAG grounding, used correctly |
| Product quality & execution | 25% | It works live, in noise, in three Indian languages, against a real CMMS |
| Innovation & presentation | 20% | Camera + voice, LOTO gate, fix-note loop, a clear video |
| User generated content | 10% | Build-in-public posts (outside this repo's scope) |

### 1.2 Problem statement requirements (all must appear in the demo)
- Live voice interaction with natural turn-taking and **at least one interruption**.
- At least one interaction in a **non-English or code-switched language, ideally with background noise**.
- A **grounded response** showing how the input connected to organizational knowledge (citations).
- At least **one real backend action** triggered by speech.
- **Visible response latency.**
- Cross-language retrieval (question in Hindi/Tamil/Marathi, source in English).
- Spoken read-back before important actions.

### 1.3 Jury feedback from Stage 1 (these are the explicit asks — treat as P0)
> "Creative camera-plus-voice maintenance agent with strong LOTO checks, feature-phone support, and 20-second shift debriefs. In the prototype, **prove sub-second Hindi/Tamil/Marathi barge-in under loud plant noise**, **connect live CMMS APIs beyond mocks**, and **track actual first-time fix improvements**."

| Jury ask | How we prove it | Section |
|---|---|---|
| Sub-second barge-in in Hindi, Tamil, Marathi under loud plant noise | Benchmark harness with recorded native-speaker clips mixed with plant noise at set SNRs; p50/p90 latency report; live on-screen latency meter | §8.1, §8.9 |
| Live CMMS APIs beyond mocks | Self-hosted **Atlas CMMS** (open source, REST API) on a GCE VM; every work order, part reservation and asset lookup goes through its real API | §8.5 |
| Actual first-time-fix improvements | FTFR computed from real CMMS work-order data, plus a small controlled A/B trial with real participants; dashboard shows n and caveats | §8.8 |
| LOTO checks, feature phone, 20-second debriefs | Policy guard enforces LOTO in code; telephony bridge (stretch); debrief → fix note → shift handover | §8.3, §8.7, §8.10 |

---

## 2. Scope tiers

**P0 — must exist for the demo video**
1. Browser PWA: streaming mic audio, agent audio playback, camera frames, glass-box panel with live transcript, language, sources, tool calls and latency.
2. Gemini Live session (native audio) via an ADK bidi-streaming backend on Cloud Run.
3. Client-side barge-in (instant local playback stop) plus server interruption handling.
4. Hindi, Tamil and Marathi (plus Hinglish and English) understood and answered in the user's language.
5. Grounded retrieval over English manuals, a Hindi SOP and a Hinglish WhatsApp shift log, with citations.
6. Live Atlas CMMS: asset lookup, asset work-order history, create work order, check and reserve parts.
7. Two-phase confirm (propose → spoken read-back → confirm) and LOTO gate, both enforced in code.
8. 20-second debrief → structured fix note → stored in CMMS and the knowledge index.
9. Latency and barge-in benchmark harness with a results report (JSON + Markdown + chart).
10. FTFR computation from CMMS data, plus the controlled-trial logging flow and dashboard page.

**P1 — strongly wanted**
- Shift handover briefing ("Pichhli shift mein kya hua?" — "What happened last shift?").
- Agent Engine deployment of the agent and Memory Bank per technician.
- Escalation to Google Chat with an English summary.
- Session resumption and context-window compression for long sessions.

**P2 — stretch**
- Feature-phone access through a telephony media-stream bridge (§8.10).
- Supervisor agent exposed in the Gemini Enterprise app (§8.11).
- Offline action queue.

---

## 3. Architecture

```
┌──────────────────────────── Browser PWA (React + Vite) ────────────────────────────┐
│ Mic 16 kHz PCM (AudioWorklet) ─┐   Local VAD (Silero, onnx) ──► instant playback stop │
│ Camera JPEG ≤1 fps ────────────┤   Player 24 kHz PCM (AudioWorklet, flushable queue)  │
│ Glass-box panel: transcript · language · sources · tool calls · TTFA · barge-in ms   │
└────────────────────────────────┬───────────────────────────────────────────────────┘
                                 │ WebSocket (binary audio + JSON events)
┌────────────────────────────────▼───────────────────────────────────────────────────┐
│ Live gateway: FastAPI on Cloud Run (min instances 1, session affinity)              │
│  ADK Runner.run_live + LiveRequestQueue ─► Gemini Live (Vertex AI / Agent Platform) │
│  Agents: VoiceOrchestrator (root) ─ tools ─► KnowledgeTools · CMMSTools · Capture    │
│  PolicyGuard: LOTO gate · two-phase confirm · role check · idempotency              │
│  Metrics emitter ─► BigQuery (latency, turns, tool calls, trial events)             │
└───────┬─────────────────────┬─────────────────────┬────────────────────────────────┘
        │                     │                     │
┌───────▼───────┐   ┌─────────▼─────────┐   ┌───────▼──────────────────────────┐
│ Vertex AI RAG │   │ Atlas CMMS (live) │   │ BigQuery: metrics, trial, FTFR    │
│ Engine corpus │   │ GCE VM, Docker    │   │ Looker Studio / in-app dashboard  │
│ manuals, SOP, │   │ REST API + JWT    │   └───────────────────────────────────┘
│ WhatsApp log, │   │ assets, WOs, parts│
│ fix notes     │   └───────────────────┘
└───────────────┘
Optional: Twilio/Exotel media stream ─► /telephony WebSocket ─► same ADK session (P2)
```

---

## 4. Technology decisions (with VERIFY items)

| Area | Choice | VERIFY before coding |
|---|---|---|
| Live model | `gemini-3.8-live` on Vertex AI / Gemini Enterprise Agent Platform. Fallback: `gemini-3.1-flash-live-preview` | Exact model ID available in your project and region; whether 3.8 Live on Vertex supports async function calling and video input; regional endpoint closest to India |
| Agent framework | Google ADK (Python), bidi-streaming (`Runner.run_live`, `LiveRequestQueue`, `RunConfig`) | Current ADK version and live-streaming API names; how to pass `realtime_input_config`, transcription config and language settings through `RunConfig` |
| Backend | Python 3.12, FastAPI, uvicorn, `google-genai`, `google-adk` | — |
| Frontend | React + Vite + TypeScript, AudioWorklet, `@ricky0123/vad-web` (Silero VAD) | Package version and ONNX asset loading under Vite |
| Retrieval | Vertex AI RAG Engine corpus (multilingual embeddings); fallback: in-process embedding index with `text-embedding` model + cosine search | RAG Engine API, multilingual embedding model ID, cost of the default vector DB backend |
| CMMS | Atlas CMMS (github.com/Grashjs/cmms), self-hosted via docker-compose on a GCE VM | Actual REST endpoint paths and auth flow — read the Spring Boot controllers in the repo or its Swagger UI if enabled |
| Data / metrics | BigQuery dataset `poochlo` | — |
| Hosting | Cloud Run (gateway + static frontend), GCE e2-medium (Atlas) | Cloud Run WebSocket timeout (set to max), session affinity flag |
| Secrets | Secret Manager | — |
| Escalation | Google Chat incoming webhook | — |
| Telephony (P2) | Twilio Media Streams or Exotel streaming | Indian number availability, KYC lead time — likely too slow for 6 Dec |

**Known Live API behaviour to design around** (VERIFY current status):
- **Phantom speech in noise.** A developer forum thread (Oct 2026) reports that `gemini-3.8-live` with `START_SENSITIVITY_HIGH` produced one-word phantom transcripts from background noise containing no speech, which `gemini-3.1-flash-live-preview` did not. In a loud plant this is the main risk to barge-in. Mitigation: support **two VAD modes** behind a config flag and benchmark both (§8.1).
- **Interruption signal.** The server sends `interrupted: true` when user activity cuts off the model's response. The client must immediately flush its playback queue on that signal.
- **Turn coverage.** Live 3.x defaults to including all video frames in the turn. Keep camera frames ≤1 fps and only while the camera is on, to save tokens and latency.

---

## 5. Repository layout

```
poochlo/
├── CLAUDE.md                  # this file
├── PROGRESS.md
├── README.md                  # setup, architecture, honest results, data provenance
├── .env.example
├── infra/
│   ├── atlas/                 # docker-compose override, seed scripts, VM startup script
│   ├── deploy_gateway.sh      # Cloud Run deploy
│   ├── bigquery_schema.sql
│   └── setup_gcp.sh           # APIs, service accounts, secrets
├── backend/
│   ├── app/
│   │   ├── main.py            # FastAPI: /ws/live, /api/*, static frontend
│   │   ├── live_session.py    # ADK run_live bridge, event fan-out, timing
│   │   ├── agent/
│   │   │   ├── root_agent.py  # VoiceOrchestrator + system prompt
│   │   │   ├── prompts.py
│   │   │   └── tools/
│   │   │       ├── knowledge.py      # search_knowledge, get_procedure
│   │   │       ├── cmms.py           # asset, history, parts, work orders
│   │   │       ├── actions.py        # propose_action / confirm_action / cancel_action
│   │   │       ├── safety.py         # confirm_loto
│   │   │       ├── capture.py        # start_debrief, save_fix_note
│   │   │       ├── handover.py       # shift_handover (P1)
│   │   │       └── escalate.py       # escalate_to_expert (P1)
│   │   ├── policy/guard.py    # LOTO gate, pending actions, idempotency, roles
│   │   ├── cmms/
│   │   │   ├── base.py        # CMMSClient protocol
│   │   │   ├── atlas.py       # live implementation
│   │   │   └── fake.py        # unit tests ONLY, never used in the demo
│   │   ├── rag/               # ingest + query
│   │   ├── metrics/           # BigQuery emitter, FTFR job, trial endpoints
│   │   └── telephony/         # P2
│   └── tests/
├── frontend/
│   └── src/
│       ├── audio/             # capture worklet, player worklet, vad.ts, resample
│       ├── camera/
│       ├── components/        # GlassBox, LatencyMeter, ActionCard, Sources, Trial UI
│       ├── pages/             # Live, Dashboard, Trial
│       └── ws.ts
├── data/
│   ├── manuals/               # English manuals (markdown → PDF)
│   ├── sops/                  # Hindi SOP
│   ├── whatsapp/              # Hinglish shift-group export (.txt)
│   ├── seed/                  # assets, parts, historical work orders (SIMULATED)
│   └── PROVENANCE.md
└── bench/
    ├── corpus/                # recorded clips + manifest.csv
    ├── noise/                 # plant noise files + licence notes
    ├── mix.py                 # SNR mixing
    ├── run_bench.py           # drives /ws/live in real time, records timings
    └── report.py              # p50/p90 tables + charts → bench/results/
```

---

## 6. Demo plant dataset (SIMULATED, but realistic)

Create a small fictional plant, **"Shakti Auto Components, Pune — Line 3"**. Keep all of it consistent across manuals, CMMS seed data and the WhatsApp log.

**Assets (seed into Atlas):**

| Asset ID | Name | Notes |
|---|---|---|
| C1, C2 | Screw air compressors (fictional OEM "Arkon AC-75") | Fault codes E-12 low oil pressure, E-31 belt slip, E-47 discharge over-temperature |
| CNC-3 | Vertical machining centre | Spindle alarm SP-21, coolant low CL-05 |
| CV-L3 | Line 3 conveyor | Motor overload OL-2, belt tracking |
| P4 | Coolant pump | Cavitation, seal leak |

**Parts (Atlas inventory):** bearing BRG-6205 (qty 3), drive belt BLT-A42 (qty 1), oil filter OF-75 (qty 0 — out of stock, to show a "not available, raise purchase request" path), coolant pump seal SL-P4 (qty 2).

**Documents (in `data/`):**
- `manuals/arkon_ac75_manual.md` — English, with a troubleshooting table for E-12/E-31/E-47, LOTO steps, torque values. Mark hazardous sections with `HAZARD: electrical` / `HAZARD: pressure` lines so the policy guard can detect them.
- `manuals/cnc3_manual.md`, `manuals/conveyor_manual.md` — shorter.
- `sops/loto_sop_hi.md` — Hindi lockout-tagout SOP (Devanagari).
- `whatsapp/line3_shift_group.txt` — about 60 messages over 3 weeks in Hinglish, WhatsApp export format (`dd/mm/yy, hh:mm - Name: message`). Include at least these, because the demo uses them:
  - C2 E-47 recurring; Ramesh fixed it once by cleaning the cooler fins (quick fix) and it came back 4 days later; the real fix was bearing BRG-6205 on the cooling fan motor, which took 45 minutes.
  - CV-L3 belt tracking tip from a senior.
  - A message that conflicts with the newer SOP (to show "newest SOP wins").
- **Historical work orders (SIMULATED):** about 40 WOs over 60 days, some with repeat failures on the same asset and fault code within 7 days, so the baseline FTFR is visibly below 100% (for example about 60–70%). Write them into Atlas through its API with a custom field or tag `source=seed_simulated`.

Document all of this in `data/PROVENANCE.md`.

---

## 7. Agent behaviour (system prompt requirements)

Write the system prompt in `agent/prompts.py`. It must make the agent:

1. **Persona:** "PoochLo", a calm senior technician (ustaad) on the plant floor. Short spoken sentences. No markdown, no lists read aloud.
2. **Language:** detect the user's language each turn and reply in it (Hindi, Hinglish, Tamil, Marathi, English). Technical terms (part numbers, fault codes) stay as-is. Numbers and codes are read back digit by digit when confirming. VERIFY whether the Live API config can restrict output languages to these; if yes, set it.
3. **Grounding:** call `search_knowledge` before answering any technical question. Answer only from retrieved content and tool results. Cite briefly in speech ("Manual section 6.2 aur 14 Nov ke WhatsApp message ke hisaab se" — "according to manual section 6.2 and the 14 Nov WhatsApp message"). If nothing relevant is found, say so plainly and offer escalation. Never invent procedures, torque values or part numbers.
4. **Conflicts:** when sources disagree, prefer the newest approved SOP or manual over chat messages, and say so.
5. **Safety:** before giving steps from any hazard-flagged section, ask whether lockout-tagout is done and call `confirm_loto`. The policy guard blocks hazardous content otherwise (§9).
6. **Actions:** never execute a write directly. Call `propose_action`, read back the returned summary, wait for an explicit yes ("haan", "ho", "aamaa", "yes"), then call `confirm_action`. Accept corrections ("nahi, quantity chaar") by calling `propose_action` again with the change.
7. **Talk while working:** before slow tools, say a short filler in the user's language ("ek second, store check kar raha hoon" — "one second, checking the store").
8. **Camera:** when a frame shows a nameplate, asset tag or HMI error code, read it and confirm it ("C2 pe E-47 dikh raha hai, sahi?" — "I see E-47 on C2, right?").
9. **Debrief:** when the user says the job is done, call `start_debrief` and ask in one line: what was the cause, what was done, how long it took, any tip. Then call `save_fix_note`.
10. **Brevity:** first answer in at most 2–3 sentences; offer more detail.

---

## 8. Component specs

### 8.1 Audio client and barge-in (P0 — jury ask #1)

**Capture:** `getUserMedia({audio: {echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1}})`. An AudioWorklet downsamples to **16 kHz, 16-bit mono PCM** and sends **20 ms frames** (640 bytes) over the WebSocket as binary.

**Playback:** the model returns 24 kHz PCM. Play it through an AudioWorklet ring buffer with a **`flush()`** that empties the buffer instantly. Track `agentSpeaking` state.

**Local VAD (instant barge-in):** run Silero VAD (`@ricky0123/vad-web`) on the mic stream. When speech onset is detected while `agentSpeaking`:
1. Call `player.flush()` immediately (target under 150 ms from speech onset).
2. Record `t_local_stop - t_speech_onset` and send it to the backend as a `barge_in` metric event.
3. Keep sending audio. The server's VAD (mode A) or the client's `activityStart` (mode B) produces the model-side interruption.

Tune Silero thresholds (`positiveSpeechThreshold`, `minSpeechFrames`) on the noisy benchmark set so **plant noise alone does not trigger** barge-in. Track the false-trigger rate in the benchmark.

**On server `interrupted: true`:** flush again (idempotent), drop any buffered audio from the interrupted turn, and log `t_interrupted_received`.

**Two VAD modes (config flag `VAD_MODE`):**
- **Mode A — server VAD:** `automatic_activity_detection` enabled. Benchmark `start_of_speech_sensitivity` LOW vs HIGH and `silence_duration_ms` 300–800 ms. VERIFY field names and enum values for the chosen model.
- **Mode B — client VAD:** automatic activity detection `disabled: true`. The client's Silero VAD sends `activityStart` / `activityEnd` through the gateway. This avoids phantom triggers from noise, because only client-confirmed speech opens a turn.

Pick the default mode from benchmark results, and record the decision in `PROGRESS.md`.

**Echo:** the demo setup should use a headset, or a phone with the speaker away from the mic. Keep `echoCancellation: true`. Note the setup used in the README.

**Camera:** when toggled on, capture a 768 px-wide JPEG at 1 fps and send it as a realtime video/image input. Show a small preview.

### 8.2 Live gateway (P0)
- `GET /` serves the built frontend. `WS /ws/live?tech_id=...&lang_hint=...` opens one ADK live session per socket.
- Binary frames are audio. JSON frames are control messages: `{type: "image", data}`, `{type: "activity_start"|"activity_end"}` (mode B), `{type: "metric", ...}`, `{type: "text", text}` (debug only).
- Fan out ADK events to the client as JSON: `transcript_in` (partial/final), `transcript_out`, `audio` (binary), `tool_call`, `tool_result`, `interrupted`, `turn_complete`, `latency`, `action_proposed`, `action_executed`, `sources`.
- **Timing (server-side):** for each turn, record `t_user_speech_end` (activity end or server VAD end), `t_first_model_audio`, tool start/end times, and `t_interrupted`. Compute **TTFA = t_first_model_audio − t_user_speech_end** and send it to the client and BigQuery.
- Enable input and output transcription. VERIFY config names.
- P1: session resumption handles and context-window compression. VERIFY.
- Cloud Run: `--min-instances=1 --session-affinity --timeout=3600 --concurrency=20`. Choose the region by measured RTT to the Live endpoint (§8.9 includes a ping test).

### 8.3 Tools (ADK FunctionTools)
All tools return compact JSON with a `speak_hint` field (one short line the model can say) and `sources` where relevant.

| Tool | Purpose | Notes |
|---|---|---|
| `search_knowledge(query, asset_id?, language?)` | RAG over manuals, SOP, WhatsApp log, fix notes | Returns top 4 chunks with `doc`, `section`, `date`, `hazard` flag, `snippet` (≤300 chars), `score`. Translating the query to English for retrieval is allowed; report both |
| `get_procedure(asset_id, fault_code)` | Fetch the fix procedure section | **Blocked by the policy guard** if the hazard flag is set and LOTO is not confirmed for the session/asset |
| `confirm_loto(asset_id, confirmed: bool)` | Records the technician's spoken LOTO confirmation | Writes to session state and logs an audit event (and a CMMS WO comment if a WO is open) |
| `get_asset(asset_id)` | Live Atlas lookup | — |
| `get_asset_history(asset_id, fault_code?, days=60)` | Live Atlas WO history, summarised | Used for "kal bhi aaya tha?" ("did it come up yesterday too?") and the repeat-failure insight |
| `check_part_stock(part_code)` | Live Atlas inventory | — |
| `propose_action(kind, params)` | `kind` ∈ `create_work_order`, `reserve_part`, `log_fault`, `close_work_order`, `escalate` | Validates input, checks the role, returns `{pending_id, readback_text}`. No write happens |
| `confirm_action(pending_id)` | Executes against Atlas | Idempotent on `pending_id`; returns the real CMMS ID (e.g. WO number) |
| `cancel_action(pending_id)` | — | — |
| `start_debrief(work_order_id)` / `save_fix_note(work_order_id, cause, action, minutes, tip, language)` | Debrief capture | Gemini Flash structures the transcript into fields. Saved as an Atlas WO comment or custom fields, and appended to the RAG corpus with status `pending_approval` (retrievable, but labelled unverified until approved) |
| `shift_handover(line="L3", hours=12)` (P1) | Spoken summary of open and closed WOs and new fix notes from the last shift | — |
| `escalate_to_expert(summary, asset_id)` (P1) | Google Chat webhook with an English summary | Goes through `propose_action` / `confirm_action` |

### 8.4 Retrieval (P0)
- Ingest `data/manuals`, `data/sops`, `data/whatsapp` (one chunk per message cluster of about 5 messages, keeping date and sender) and approved fix notes.
- Chunk metadata: `doc_type` (manual | sop | chat | fix_note), `asset_ids`, `fault_codes`, `date`, `hazard`, `language`, `approved`.
- Primary: Vertex AI RAG Engine corpus with a multilingual embedding model. Fallback: a local embedding index, behind the same `rag.query()` interface, selected by `RAG_BACKEND=vertex|local`.
- Retrieval eval: 30 questions (10 per language: Hindi, Tamil, Marathi) with expected source chunk IDs in `backend/tests/rag_eval.yaml`. Report recall@4.

### 8.5 Live CMMS: Atlas (P0 — jury ask #2)
- Deploy Atlas CMMS on a **GCE e2-medium VM** (Ubuntu, Docker, docker-compose from the Atlas repo), with a static external IP and HTTPS via Caddy. Store credentials in Secret Manager.
- Create an organization, users (technician Ravi, supervisor Meena, admin), the assets and parts from §6, then seed the historical WOs through the **API** (not the UI), using `infra/atlas/seed.py`.
- `cmms/atlas.py` implements the `CMMSClient` protocol: `get_asset`, `list_work_orders(asset_id, since)`, `create_work_order`, `update_work_order`, `add_comment`, `close_work_order(resolution)`, `get_part`, `reserve_part` (or decrement / create a parts request — whatever Atlas supports), `list_parts`.
- **VERIFY every endpoint** by reading the Spring Boot `@RestController` classes in the Atlas repo (or Swagger if exposed). Record the endpoint map in `infra/atlas/ENDPOINTS.md`. Handle JWT login and refresh.
- Tag every WO created by PoochLo with `source=poochlo` (custom field, category or description prefix — whatever Atlas supports) so FTFR can split cohorts.
- **The demo must show it's real:** after a voice-created WO, show the same WO appearing in the Atlas web UI (split screen in the video).
- `cmms/fake.py` exists only for unit tests. Add a startup assertion that refuses `CMMS_BACKEND=fake` when `ENV=demo`.

### 8.6 Glass-box panel (P0)
A side panel on the Live page showing:
- Live transcript (user and agent), with a detected-language badge per turn.
- **Latency meter:** last TTFA (ms), last barge-in local stop (ms), last server-interrupt latency (ms), plus a rolling p50.
- Tool-call timeline: tool name, args summary, duration.
- Sources: chips with doc, section and date; WhatsApp sources marked with a chat icon.
- Pending action card showing the read-back text, then the executed result with the CMMS ID linking to Atlas.
- A LOTO status chip per asset.

### 8.7 Fix-note loop and shift handover
- Debrief flow: about 20 seconds of speech → transcript → Gemini Flash JSON extraction `{cause, action, parts, minutes, tip}` → Atlas WO comment / close resolution → RAG append (`approved=false`).
- Supervisor approval page (simple list with an Approve button) flips `approved=true` and re-indexes the note.
- P1 handover: query Atlas for the last N hours on line L3 plus new fix notes, and return a spoken summary in the requested language.

### 8.8 First-time fix tracking (P0 — jury ask #3)
**Definition (configurable in `metrics/ftfr.py`):** a corrective work order counts as **first-time fixed** if it was closed and, within **7 days** of closure, there is no reopen and no new corrective WO on the **same asset** with the **same fault code** (or the same failure class). FTFR = first-time-fixed ÷ closed corrective WOs.

**Data sources:**
1. **Atlas CMMS** (live): a nightly or on-demand job pulls all WOs into BigQuery `poochlo.work_orders` and computes FTFR per cohort: `seed_simulated` (baseline, labelled SIMULATED), `poochlo_trial` and `control_trial`.
2. **Controlled trial** (real people, small n): run this before recording the video.
   - **Participants:** at least 4 people (colleagues or friends; ideally someone with maintenance or ITI background). Record only first names or initials, plus consent.
   - **Scenarios:** 8 fault scenarios from the dataset (e.g. "C2 shows E-47 again; it was cleaned 4 days ago"). Each scenario has one root-cause fix that is correct per the manual plus WhatsApp history, and plausible wrong "quick fixes".
   - **Design:** counterbalanced A/B. Each participant does half the scenarios with PoochLo and half with "control" (a PDF manual plus the WhatsApp export on a laptop). Swap halves across participants.
   - **Per attempt, log:** scenario, condition, language used, chosen fix (selected in the Trial page), correct-on-first-attempt (bool), time to decision (s), number of lookups / turns, whether the WO was created correctly in Atlas.
   - Each trial attempt creates and closes a real Atlas WO tagged `poochlo_trial` or `control_trial`. If the chosen fix is the known quick fix, the trial script auto-creates the scripted "repeat failure" WO 4 days later (simulated date, labelled). FTFR for trial cohorts therefore comes from real CMMS records of real decisions.
- **Dashboard page** (`/dashboard`): FTFR by cohort with n, first-attempt accuracy, median time-to-decision with vs without PoochLo, TTFA and barge-in distributions, and language mix. Show `n=` on every metric and a footnote: "Small controlled trial, not a field deployment."
- **Never** hard-code or extrapolate trial results. The README "Results" section is generated from BigQuery by `metrics/report.py`.

### 8.9 Latency and noise benchmark (P0 — jury ask #1)
**Corpus (`bench/corpus/`, manifest CSV):**
- 3 languages × at least 2 native speakers × 12 utterances = at least 72 query clips (e.g. "C2 pe E-47 aa raha hai, kya karun?", the Tamil and Marathi equivalents, and code-switched variants).
- At least 30 **barge-in clips**: short interrupts ("ruko", "wait", "nahi, pehle yeh batao" — "no, tell me this first"; Tamil and Marathi equivalents).
- Recorded on a phone at 16 kHz or more. Native speakers record their own language; nothing is TTS-generated for the language claims. Log speaker initials and consent in the manifest.

**Noise (`bench/noise/`):** real industrial recordings (compressor, CNC, conveyor, grinding), either recorded on site or from CC0/CC-BY sources, with licences noted. `mix.py` mixes each clip at **SNR = clean, 10 dB, 5 dB, 0 dB**. Also include **noise-only clips** for the false-trigger test.

**Runner (`run_bench.py`):** opens the same `/ws/live` endpoint as the browser, streams clips in real time (20 ms frames, wall-clock paced) and measures with a monotonic clock:
- **TTFA:** end of utterance → first agent audio byte.
- **Server barge-in latency:** while the agent is speaking a long answer, inject a barge-in clip at a random offset, then measure onset → `interrupted` event, and onset → last agent audio frame received.
- **False barge-in rate:** play noise-only clips during agent speech and count interruptions.
- **Transcript CER** per language vs reference text (from input transcription).
- **Tool accuracy:** did the expected tool fire with the right asset and fault code.
- Repeat for `VAD_MODE` A (LOW and HIGH sensitivity) and B.
- Also run a network RTT test from the gateway region to the Live endpoint.

**Browser-side measurement:** the local VAD stop latency (§8.1) is logged from real sessions and from a scripted Playwright run that plays clips into a fake mic (`--use-file-for-fake-audio-capture`).

**Report (`report.py`):** a Markdown table plus PNG charts of p50/p90 per language × SNR × VAD mode, saved to `bench/results/<date>/`. **Targets:** local barge-in stop p90 < 300 ms; server barge-in p50 < 1000 ms; TTFA p50 < 1000 ms at 5 dB SNR in all three languages. Report misses honestly, with the reason (e.g. network RTT).

### 8.10 Feature-phone access (P2)
`/telephony/ws` accepts a Twilio Media Streams (or Exotel) WebSocket: 8 kHz μ-law in → decode and resample to 16 kHz PCM → the same ADK live session (camera disabled) → 24 kHz out → resample to 8 kHz μ-law back. Barge-in sends a `clear` message to the telephony provider to stop playback. If a number can't be provisioned before the deadline, show it working with a SIP/WebRTC softphone test and say so. Do not claim PSTN support unless it's tested.

### 8.11 Supervisor in Gemini Enterprise (P2)
Expose a text agent (ADK, deployed to Agent Engine) with read-only tools over BigQuery and Atlas ("Line 3 pe is hafte kaunse faults repeat hue?" — "Which faults repeated on Line 3 this week?"), registered in the Gemini Enterprise app. VERIFY the current registration flow.

---

## 9. Policy guard (enforced in code, not just the prompt)
- **LOTO gate:** `get_procedure` and any knowledge chunk with `hazard != none` are redacted to a summary line ("Iske steps LOTO ke baad bataunga" — "I'll give these steps after LOTO") unless `session.loto[asset_id] == confirmed` within the last 4 hours. Unit-test this.
- **Two-phase writes:** only `confirm_action(pending_id)` can write to Atlas. A pending action expires after 3 minutes. `pending_id` is single-use (idempotency).
- **Roles:** a technician can create WOs, reserve parts, log faults and close own WOs. A supervisor can also approve fix notes. Purchase requests over a threshold are routed to the supervisor.
- **Audit:** every proposal, confirmation, cancellation and LOTO confirmation goes to the BigQuery `poochlo.audit` table with a session ID and transcript snippet.

---

## 10. BigQuery schema (`infra/bigquery_schema.sql`)
Tables: `turns` (session_id, turn_id, lang, ttfa_ms, interrupted, barge_local_ms, barge_server_ms, vad_mode, transcript_in, transcript_out, ts), `tool_calls`, `audit`, `work_orders` (synced from Atlas, plus `cohort`), `trial_attempts`, `bench_runs`.

---

## 11. Environment and deployment

`.env.example`:
```
ENV=dev|demo
GOOGLE_CLOUD_PROJECT=
GOOGLE_CLOUD_LOCATION=            # VERIFY region for Live model
GOOGLE_GENAI_USE_VERTEXAI=true
LIVE_MODEL=gemini-3.8-live        # VERIFY; fallback gemini-3.1-flash-live-preview
FLASH_MODEL=                      # VERIFY current Flash model ID
VAD_MODE=A|B
SERVER_VAD_START_SENSITIVITY=LOW|HIGH
RAG_BACKEND=vertex|local
RAG_CORPUS=
CMMS_BACKEND=atlas
ATLAS_BASE_URL=https://cmms.<your-domain-or-ip>
ATLAS_USER=
ATLAS_PASSWORD=
BQ_DATASET=poochlo
GCHAT_WEBHOOK_URL=
```

Scripts:
- `infra/setup_gcp.sh`: enable Vertex AI, Cloud Run, BigQuery, Secret Manager, Compute; create service accounts with least privilege; create secrets.
- `infra/atlas/vm_startup.sh`: install Docker, clone Atlas, configure `.env`, set up Caddy HTTPS, `docker compose up -d`.
- `infra/deploy_gateway.sh`: build the frontend, build the container, deploy to Cloud Run with the flags in §8.2.

**Budget (from the $100 credits):** GCE e2-medium for about 2 weeks ≈ $12; Cloud Run min-instance ≈ $10–15; Live API for development, benchmark and demo ≈ $15–25 (the benchmark at about 150 clips × 4 SNR × 3 modes is the biggest item — run the full matrix once and the smoke subset otherwise); RAG and BigQuery small. Set a **billing budget alert at $60**.

---

## 12. Build phases and acceptance gates

**Phase 0 — Setup and verification (≈1 h)**
- Create the repo skeleton, `.env.example`, `PROGRESS.md`.
- Resolve every VERIFY item in §4 and write the answers into `PROGRESS.md` (model IDs, region, ADK API names, VAD config fields).
- ✅ Gate: a 20-line Python script opens a Live session with the chosen model, sends a Hindi WAV and saves the audio reply to a file.

**Phase 1 — Voice loop (≈3 h)**
- Gateway with ADK `run_live`; frontend capture and playback worklets; transcripts; TTFA timing.
- Local VAD barge-in plus server-interrupt flush; both VAD modes.
- ✅ Gate: in the browser, ask in Hindi, Tamil and Marathi and get spoken replies in the same language; interrupting mid-answer stops audio within about 300 ms locally; the latency meter shows TTFA.

**Phase 2 — Live CMMS (≈2–3 h, can run in parallel with Phase 1)**
- Atlas on GCE with HTTPS; `ENDPOINTS.md`; `atlas.py`; seed script.
- ✅ Gate: `pytest -m live_cmms` creates, comments on and closes a WO and checks part stock against the live Atlas instance; seeded assets, parts and WOs are visible in the Atlas UI.

**Phase 3 — Knowledge and tools (≈3 h)**
- Generate the dataset (§6); ingest into RAG; knowledge tools; CMMS tools; policy guard; propose/confirm; LOTO.
- ✅ Gate: voice flow "C2 pe E-47 phir aa gaya" → agent reads the history from Atlas, cites the manual and the WhatsApp message, asks for LOTO, gives steps, proposes WO + BRG-6205 reservation, reads back, accepts a voice correction, executes, and the WO appears in Atlas. RAG eval recall@4 is reported.

**Phase 4 — Camera, debrief, glass box (≈2 h)**
- Camera frames; asset and error-code reading; debrief → fix note; approval page; full glass-box panel.
- ✅ Gate: pointing the camera at a printed "C2 / E-47" tag gets it recognised and confirmed; the debrief creates a structured note visible in Atlas and in later retrieval.

**Phase 5 — Benchmark (≈2 h, plus recording time)**
- Record the corpus with native speakers (start early — this needs people). Mix noise. Run the matrix. Pick the default VAD mode.
- ✅ Gate: `bench/results/<date>/report.md` with p50/p90 tables and charts per language × SNR × mode, and the false-trigger rate.

**Phase 6 — FTFR and trial (≈2 h, plus trial sessions)**
- Sync job, FTFR computation, Trial page, dashboard.
- Run the trial with at least 4 participants.
- ✅ Gate: the dashboard shows real cohort numbers with n; the README Results section is generated.

**Phase 7 — Deploy and polish (≈1–2 h)**
- Cloud Run deploy; min instance; budget alert; README with architecture diagram, setup, honest results, data provenance, limitations.
- ✅ Gate: the public URL works from a phone on mobile data; a full demo run-through succeeds twice in a row.

**P1/P2** only after Phase 7, in this order: shift handover → Agent Engine / Memory Bank → escalation → session resumption → telephony → Gemini Enterprise supervisor.

---

## 13. Demo video (1–2 min) — shot list

Record in a genuinely noisy place, or play loud plant noise from a speaker near the mic, and **show the noise source on camera**. Keep the glass-box panel visible throughout.

| Time | Shot | Proves |
|---|---|---|
| 0:00–0:08 | Hook: technician with gloves at a compressor (or a printed mock-up), loud noise. Title "PoochLo — Kuch bhi doubt ho, bas pooch lo" | Setting |
| 0:08–0:30 | Points camera at the C2 / E-47 tag; asks in **Hindi**: "Yeh E-47 phir aa gaya, kya karun?" Agent confirms the tag, recalls the Atlas history ("4 din pehle cooler saaf kiya tha" — "the cooler was cleaned 4 days ago"), cites the manual + WhatsApp message, then asks about LOTO | Camera, grounding, cross-language, live CMMS read, LOTO |
| 0:30–0:42 | Technician **interrupts** mid-answer: "Ruko — bearing stock mein hai?" Audio stops instantly; latency meter shows the barge-in ms | Barge-in in noise |
| 0:42–1:00 | Agent checks stock live, proposes WO + reservation, reads back; technician corrects the quantity; executes; **split screen shows the WO appearing in Atlas** | Real backend action, read-back, correction |
| 1:00–1:12 | Quick **Tamil** and **Marathi** exchanges (two short clips) with TTFA visible | Multilingual, sub-second |
| 1:12–1:25 | 20-second debrief → fix note appears; next shift's handover briefing mentions it | Knowledge loop |
| 1:25–1:50 | Results card from the real benchmark and trial: barge-in p50/p90 at 5 dB SNR per language; TTFA p50; FTFR and first-attempt accuracy, PoochLo vs control, with n | Jury asks, honestly |
| 1:50–2:00 | Architecture in one frame (Gemini Live · ADK · Agent Engine · RAG Engine · Atlas CMMS · BigQuery) + tagline | Gemini Enterprise depth |

---

## 14. Submission checklist
- [ ] Public Cloud Run URL works; Atlas UI reachable (read-only demo login prepared for judges, if the form allows sharing).
- [ ] GitHub repo is public (or shared as required), with no secrets, a complete README and a Results section generated from data.
- [ ] `bench/results/` report committed.
- [ ] Dashboard screenshot plus trial protocol in the README.
- [ ] Demo video 1–2 minutes, captions in English for the Hindi, Tamil and Marathi parts.
- [ ] Every SIMULATED dataset clearly labelled.
- [ ] LinkedIn posts with #BuildwithGemini, tagging Google Cloud, YourStory and Hack2skill.

---

## 15. Risks and fallbacks

| Risk | Fallback |
|---|---|
| `gemini-3.8-live` phantom triggers in noise | VAD mode B (client VAD) or switch `LIVE_MODEL` to 3.1 Flash Live; report both in the benchmark |
| Live model not available in an India-near region, so high RTT | Pick the lowest-RTT supported region; report RTT alongside TTFA; local barge-in stop is unaffected by RTT |
| Atlas endpoint unclear or broken | Read the controller source; if a specific feature (e.g. part reservation) is missing, implement it as a WO comment plus inventory quantity update and document this |
| RAG Engine setup slow | `RAG_BACKEND=local` with the same interface |
| Not enough native speakers for the corpus | Record what you can (even 1 speaker per language), state n honestly, and expand after submission |
| Telephony number not provisioned | Leave out of the demo claims; keep the code path with a softphone test |
| Time runs out | Ship P0 items 1–8 plus a reduced benchmark (1 SNR level, 5 dB) and a 2-participant trial, clearly labelled as preliminary |
