# PoochLo

> "Kuch bhi doubt ho, bas pooch lo." (Any doubt at all, just ask.)

A hands-free voice agent for plant-maintenance technicians. A technician at a machine asks a question aloud in Hindi, Hinglish, Tamil, Marathi or English, can point the phone camera at a fault code, and gets a spoken answer drawn from the plant's manuals, its safety procedure and the shift WhatsApp group. By voice, the technician can also raise a work order and reserve a part in a live maintenance system (CMMS).

Built on the Gemini Live API for the Build with Google Gemini hackathon, problem statement PS01.

**Demo video (1:59):** https://youtu.be/OS1l8dMmqws. The live app, recorded on a phone with machine noise played from a speaker. Waits for the agent are at real speed; idle moments are sped up and two long answers trimmed, as marked in the video.

## What is proven and what is not

Read this before the rest. Status as of 12 Dec 2026. The figures quoted here come from the generated [Results](#results) section.

| Claim | Status |
|---|---|
| Voice loop, interruption (barge-in), grounded answers with citations, lockout-tagout gate, read-back before any write, camera reading, debrief to fix note | Built. Each passes a scripted end-to-end check against real Gemini and the live CMMS, and the project owner has tried it by voice, on a laptop and on a phone, and reported it working. All scripted checks use synthetic speech |
| Work orders and part reservations go to a real CMMS, not a mock | Yes: a self-hosted Atlas CMMS on a Google Cloud VM, through its REST API |
| Sub-second barge-in in Hindi, Tamil and Marathi under plant noise | **Partly shown, for Hindi and Hinglish only.** In sessions by people using the app (mostly the project team, noise not controlled), the agent's audio stopped 66 ms (median) after the person started speaking, and the server confirmed the interruption at 277 ms (median, n=42). The noise benchmark has run only on text-to-speech placeholder clips, so there is no measured result under set plant-noise levels, and none at all for Tamil or Marathi |
| First-time-fix improvement | **Preliminary only.** Two participants took the trial: 7 of 8 decisions were right first time with PoochLo, against 3 of 8 with the manual and shift log. But both people decided the document scenarios in 5 to 11 seconds without reading the documents, so the comparison is not fair, and n=2 is far too small to show an improvement. See the notes under Results |
| Tamil and Marathi | The agent understands and answers in both, checked with synthetic speech only (ElevenLabs and macOS voices). No native speaker has tested either |
| First answer within one second | **Missed.** Median 1.2 s from the end of speech to the agent's first audio in people's sessions (n=128); 0.66 s of that is the model after the end-of-turn signal |

The plant, its machines, documents, chat log and work-order history are fictional and labelled SIMULATED wherever they appear ([data/PROVENANCE.md](data/PROVENANCE.md)). [PROGRESS.md](PROGRESS.md) records what was built, how each part was checked, and every deviation from the build spec ([CLAUDE.md](CLAUDE.md)).

## How it works

```
Phone or laptop browser (React PWA)
  microphone 16 kHz ─┐        on-device speech detector ─► stops playback at once when the technician talks
  camera 1 frame/s ──┤        glass-box panel: transcript, sources, tool calls, latency
                     │ WebSocket
Gateway (FastAPI on Cloud Run, Mumbai)
  Google ADK live session ─► Gemini Live (gemini-3.8-live, Vertex AI, asia-south1)
  13 tools: search documents, read CMMS history and stock, propose / confirm actions, record lockout, debrief, handover
  Policy guard in code: lockout gate, two-step writes, roles, audit trail
     │                    │                         │
  Document index      Atlas CMMS (live)         BigQuery
  manuals, Hindi SOP, Google Cloud VM,          turns, tool calls, audit,
  WhatsApp log,       REST API                  work orders, trial attempts,
  fix notes                                     benchmark runs
```

- **Barge-in:** a speech detector in the browser (Silero VAD) pauses the agent's audio as soon as the technician speaks, without waiting for the network. The browser then tells Gemini where the technician's turn starts and ends.
- **Grounding:** the agent must search the documents before answering a technical question, and cites what it used. A question in Hindi or Tamil finds English manual sections (multilingual embeddings).
- **Lockout-tagout gate:** steps from a section marked hazardous are withheld until the technician confirms lockout for that machine. The check is in code, not only in the prompt.
- **Two-step writes:** the agent can only propose a work order or reservation. It reads the proposal back, and nothing is written until the technician says yes. A correction ("no, quantity one") replaces the proposal.
- **Fix-note loop:** when the job is done, a 20-second spoken debrief becomes a structured note on the work order. It is searchable at once, marked unverified until a supervisor approves it.
- **Shift handover:** "Pichhli shift mein kya hua?" gets a spoken briefing from the CMMS: jobs still open, what was closed and how, faults that came back, new fix notes, parts out of stock.

## Try the deployed app

The app runs on Cloud Run at `https://poochlo-7alsz36lca-el.a.run.app`. Starting a voice session or saving anything needs an access code, which is carried in the link shared by the project owner (`?code=…`). Use Chrome and a headset: with a loudspeaker next to the microphone, the agent can interrupt itself.

| Page | Path | What it is |
|---|---|---|
| Live | `/` | Talk to the agent; the glass-box panel shows transcript, sources, tool calls and latency |
| Fix notes | `/approvals` | Notes from debriefs; a supervisor approves them |
| Results | `/dashboard` | The figures below, computed live from BigQuery |
| Trial | `/trial` | The controlled trial (see Trial protocol) |
| Settings | `/settings` | Technician ID, role, language, speech-detection mode, access code |

The work orders the agent raises can be checked in the Atlas CMMS web app at `https://cmms.34-93-127-110.sslip.io`. A view-only login for judges is given in the submission form, not here.

A flow that shows most of it, in Hindi:

1. "C2 pe E-47 phir aa gaya, kya karun?" The agent recalls the machine's history, cites the manual and a WhatsApp message, and asks about lockout.
2. "Haan, LOTO ho gaya hai." It gives the steps.
3. Interrupt it mid-answer: "Ruko, bearing stock mein hai?"
4. "Work order bana do aur do bearing reserve karo." Then correct it: "Nahi, quantity ek rakho." Then: "Haan, pakka karo."
5. The new work order is in Atlas.

## Run it locally

Interface only, on a scripted (SIMULATED) conversation, with no cloud account:

```bash
cd frontend && npm install && npm run dev
```

The real agent needs a Google Cloud project, an Atlas instance and a filled-in `.env` (copy `.env.example`):

```bash
infra/setup_gcp.sh <project-id>          # APIs, service account, secrets, budget alert
infra/setup_bigquery.sh                  # dataset and tables
# Atlas: create a VM with infra/atlas/vm_startup.sh as its startup script, then
cd backend && uv sync && uv run python ../infra/atlas/seed.py
cd ../frontend && npm install && npm run build
cd ../backend && uv run uvicorn app.main:app --port 8080     # open http://127.0.0.1:8080
```

Deploy to Cloud Run with `infra/deploy_gateway.sh`; `infra/deploy_gateway.sh --link` prints the link to share, with its access code. Tests: `cd backend && uv run pytest` (unit), `uv run pytest -m live_cmms` (against Atlas), `uv run python scripts/e2e_flow.py` (the voice flow above, end to end).

Other commands, from the repository root:

| Command | What it does |
|---|---|
| `uv run --project backend python infra/atlas/reset_demo.py` | Puts Atlas back to the demo's starting state: deletes voice-raised work orders, restocks parts, re-dates the "cleaned 4 days ago" history. Restart the gateway afterwards |
| `cd backend && uv run python -m app.metrics.sync` | Copies Atlas work orders into BigQuery and recomputes first-time fix |
| `cd backend && uv run python -m app.metrics.report` | Rewrites the Results section of this README from BigQuery |
| `uv run --project backend --group bench python bench/corpus/import_take.py <file> <initials>` | Splits one recording of the Hindi benchmark lines ([bench/corpus/hindi_recording.html](bench/corpus/hindi_recording.html)) into clips |

## Configuration

Settings live in `.env` locally (copy [.env.example](.env.example)) and in Cloud Run and Secret Manager when deployed. Current values:

| Setting | Value | Why |
|---|---|---|
| Live model | `gemini-3.8-live`, Vertex AI, `asia-south1` (Mumbai) | Closest region that serves it |
| Text model (fix notes) | `gemini-3.8-flash`, `global` | Not served from `asia-south1` for this project |
| Speech detection | Mode B: on-device Silero VAD opens and closes each turn; thresholds 0.7 / 0.55, at least 250 ms of speech | The server's own detection missed short interruptions in noise in the placeholder benchmark |
| Retrieval | Local index (`RAG_BACKEND=local`), `text-multilingual-embedding-002` | No standing cost |
| CMMS | Atlas, self-hosted on a GCE e2-medium VM in `asia-south1-a` | Live system, not a mock |
| Metrics | BigQuery dataset `poochlo` | |
| Cloud Run | 1 instance always on (min 1, max 1), 1 vCPU, 1 GiB, 1-hour sockets, session affinity | Session state is in the gateway's memory |
| Access code | Secret `access-code`, required for voice sessions and every write | Keeps strangers off the project's credits and CMMS |
| Secrets | `atlas-user`, `atlas-password`, `access-code`, `atlas-judge-password` in Secret Manager; never in the repository | |

## Results

<!-- RESULTS:START (generated by backend/app/metrics/report.py; do not edit by hand) -->

Generated 2026-12-12T11:33:06+00:00 from BigQuery. Work orders last synced from Atlas 2026-12-12T11:32:24+00:00.

### First-time fix rate

A closed corrective work order counts as first-time fixed if the same fault does not come back on the same machine within 7 days. Work closed less than 7 days ago is not judged yet. Definition: `backend/app/metrics/ftfr.py`.

| Cohort | First-time fix rate | First-time fixed / judged | Not yet judged |
|---|---|---|---|
| Trial, control | 38% | 3 / 8 (n=8) | 0 |
| Trial, with PoochLo | 88% | 7 / 8 (n=8) | 0 |
| Seeded history (SIMULATED) | 65% | 26 / 40 (n=40) | 1 |

The seeded history is designed data: its rate is a property of how it was built (`data/PROVENANCE.md`), not a finding.
The trial rates follow from the participants' choices: each choice is a real work order, and a quick or wrong fix is followed by a scripted repeat failure with a simulated date. They restate the trial's decisions as first-time fix; they are not observed machine repairs.

### Controlled trial

2 participants, 16 attempts. Counterbalanced: each participant decided half the scenarios with PoochLo and half with the manual and shift log.

| Condition | Right fix at first attempt | Median time to decide | Median lookups |
|---|---|---|---|
| Control (manual + shift log) | 38% (3/8, n=8) | 9 s (n=8) | 6 |
| With PoochLo | 88% (7/8, n=8) | 33 s (n=8) | 2 |

By participant (each counted once; only first answers count):

| Participant | Group | Condition | Right first time | Median time | Median lookups |
|---|---|---|---|---|---|
| AK | A | Control (manual + shift log) | 0/4 | 8 s | 4 |
| AK | A | With PoochLo | 3/4 | 28 s | 1 |
| RK | B | Control (manual + shift log) | 3/4 | 10 s | 6 |
| RK | B | With PoochLo | 4/4 | 41 s | 3 |

**How the sessions ran** (read before the numbers):

- Both participants took the trial once each (first sitting), one in Group A and one in Group B.
- In both sessions the document-only scenarios were decided in about 5 to 11 seconds after opening several documents, too fast to have read them. The control figures therefore show skimming, not what the manual and shift log are worth, and are not a fair comparison with PoochLo.
- An earlier session was discarded at the owner's request because the page was restarted and the documents were not opened. Its outcome, 2 of 4 right in each condition, is recorded in PROGRESS.md (trial log).

Small controlled trial, not a field deployment. With this few attempts, differences can easily be chance.

### Live sessions

183 turns in 34 sessions (test scripts and the benchmark harness excluded). These are sessions by anyone who opened the app, including the project team trying it. They are not measurements from technicians on a plant floor, and background noise was not controlled.

| Measure | p50 | p90 | Samples |
|---|---|---|---|
| First audio after end of speech (on the device) | 1212 ms | 2096 ms | n=128 |
| First audio after end-of-turn signal (gateway) | 660 ms | 1336 ms | n=131 |
| Barge-in, local stop | 66 ms | 116 ms | n=42 |
| Barge-in, server confirmation | 277 ms | 437 ms | n=42 |

Languages: hinglish 78, hi 26, en 24, unknown 3.

### Noise benchmark

**No valid run yet.** The harness has been run only on text-to-speech placeholder clips to prove that it works (`bench/results/2026-12-06/report.md`, which says so on its first line). Those figures are not results.

<!-- RESULTS:END -->

## Trial protocol

The trial compares deciding a fix with PoochLo against deciding it with the manual and the WhatsApp export open on a laptop. Two participants have taken it so far (12 Dec); their results and how the sessions ran are under [Results](#results).

- **Participants:** at least 4, recorded by initials, with consent. No audio is kept.
- **Scenarios:** 8 scripted faults ([data/trial/scenarios.json](data/trial/scenarios.json)). Each has one root-cause fix, one quick fix that does not hold, and wrong options.
- **Design:** counterbalanced. Each participant decides 4 faults with PoochLo and 4 with the documents; Group B swaps the halves. Alternate groups between participants.
- **Logged per attempt:** scenario, condition, language, chosen fix, whether it was right at the first attempt, time to decide, and lookups.
- **Work orders:** each decision is raised and closed as a real work order in Atlas. A quick or wrong fix is followed by a scripted repeat work order with a simulated date, labelled as such.
- **What it can show:** whether people choose the right fix more often, and faster, with PoochLo. It is a small controlled exercise with scripted outcomes, not a measurement of machines in a plant.

Run it from the Trial page of the app.

## Limits

- **No sign-in.** The technician ID and role are chosen in Settings. The access code keeps strangers out; it does not identify anyone.
- **One gateway instance.** Pending actions and lockout confirmations are held in its memory and are lost if it restarts.
- **Echo.** Measurements and the demo assume a headset.
- **First answer is slower than the one-second target.** Median 1.2 s after the person stops speaking in people's sessions (n=128), longer when a tool call is needed.
- **The trial is tiny.** Two participants, and neither read the documents in the control half; see the notes under Results.
- **No native-speaker testing** in Tamil or Marathi, and no valid noise-benchmark run.
- **Retrieval is a small in-process index** (49 chunks), not Vertex AI RAG Engine, to avoid its standing cost.
- **Not built:** feature-phone access, escalation to Google Chat, purchase requests, the supervisor agent in Gemini Enterprise.

## Repository

| Path | Contents |
|---|---|
| `frontend/` | React + Vite PWA, Material 3 Expressive |
| `backend/` | FastAPI gateway: ADK live session, tools, policy guard, CMMS client, retrieval, metrics |
| `infra/` | Google Cloud setup, Cloud Run deploy, Atlas VM startup, seeding, the Atlas endpoint map |
| `data/` | The SIMULATED plant: manuals, SOP, WhatsApp log, seed data, trial scenarios |
| `bench/` | Latency and noise benchmark: recording script, CC0 noise, harness, report ([bench/README.md](bench/README.md)) |
