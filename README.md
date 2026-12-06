# PoochLo

> "Kuch bhi doubt ho, bas pooch lo." (Any doubt at all, just ask.)

A hands-free voice agent for plant-maintenance technicians. A technician at a machine asks a question aloud in Hindi, Hinglish, Tamil, Marathi or English, can point the phone camera at a fault code, and gets a spoken answer drawn from the plant's manuals, its safety procedure and the shift WhatsApp group. By voice, the technician can also raise a work order and reserve a part in a live maintenance system (CMMS).

Built on the Gemini Live API for the Build with Google Gemini hackathon, problem statement PS01.

Video Link with Audio :- https://youtube.com/shorts/aFTFtYlteMk

Video Link without Audio :- https://www.youtube.com/shorts/iP-Llfhuf8I



## What is proven and what is not

Read this before the rest. Status as of 6 Dec 2026.

| Claim | Status |
|---|---|
| Voice loop, interruption (barge-in), grounded answers with citations, lockout-tagout gate, read-back before any write, camera reading, debrief to fix note | Built. Each passes a scripted end-to-end check against real Gemini and the live CMMS, and the project owner has tried it by voice, on a laptop and on a phone, and reported it working. All scripted checks use synthetic speech |
| Work orders and part reservations go to a real CMMS, not a mock | Yes: a self-hosted Atlas CMMS on a Google Cloud VM, through its REST API |
| Sub-second barge-in in Hindi, Tamil and Marathi under plant noise | **Not proven.** The benchmark harness is built, but has run only on text-to-speech placeholder clips. Native-speaker recordings are still needed |
| First-time-fix improvement | **Not measured.** Tracking, the trial flow and the Results page work, but no participant has taken the trial. The only first-time-fix figure is for seeded history, which is SIMULATED |
| Tamil and Marathi | The agent answers in both, checked with synthetic speech only. No native speaker has tested either |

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

Deploy to Cloud Run with `infra/deploy_gateway.sh`. Tests: `cd backend && uv run pytest` (unit), `uv run pytest -m live_cmms` (against Atlas), `uv run python scripts/e2e_flow.py` (the voice flow above, end to end).

## Results

<!-- RESULTS:START (generated by backend/app/metrics/report.py; do not edit by hand) -->

Generated 2026-12-06T15:19:12+00:00 from BigQuery. Work orders last synced from Atlas 2026-12-06T15:18:45+00:00.

### First-time fix rate

A closed corrective work order counts as first-time fixed if the same fault does not come back on the same machine within 7 days. Work closed less than 7 days ago is not judged yet. Definition: `backend/app/metrics/ftfr.py`.

| Cohort | First-time fix rate | First-time fixed / judged | Not yet judged |
|---|---|---|---|
| Seeded history (SIMULATED) | 65% | 26 / 40 (n=40) | 1 |

The seeded history is designed data: its rate is a property of how it was built (`data/PROVENANCE.md`), not a finding.

### Controlled trial

**Not run yet.** No participant has taken the trial, so there is no comparison of PoochLo against the manual to report.

### Live sessions

27 turns in 3 sessions (test scripts and the benchmark harness excluded). These are sessions by anyone who opened the app, including the project team trying it. They are not measurements from technicians on a plant floor, and background noise was not controlled.

| Measure | p50 | p90 | Samples |
|---|---|---|---|
| First audio after end of speech (on the device) | 1210 ms | 1709 ms | n=22 |
| First audio after end-of-turn signal (gateway) | 660 ms | 1211 ms | n=22 |
| Barge-in, local stop | 62 ms | 110 ms | n=10 |
| Barge-in, server confirmation | 274 ms | 313 ms | n=10 |

Languages: hinglish 18, hi 4.

### Noise benchmark

**No valid run yet.** The harness has been run only on text-to-speech placeholder clips to prove that it works (`bench/results/2026-12-06/report.md`, which says so on its first line). Those figures are not results.

<!-- RESULTS:END -->

## Trial protocol

The trial compares deciding a fix with PoochLo against deciding it with the manual and the WhatsApp export open on a laptop. It has not been run yet.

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
- **First answer is slower than the one-second target.** In checks so far it arrives about 1.2 to 1.4 seconds after the technician stops speaking, longer when a tool call is needed. The few sessions by a person so far agree (Results, above).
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
# PoochLo
# PoochLo
