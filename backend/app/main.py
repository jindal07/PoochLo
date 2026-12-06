"""PoochLo live gateway.

    WS  /ws/live?tech_id=&lang_hint=&vad_mode=   one Gemini Live session per socket
    GET /api/health                              liveness and configuration summary (also /healthz, which Cloud Run hides)
    GET /                                        the built frontend, when frontend/dist exists
"""
import hmac
import logging
import os
from contextlib import asynccontextmanager

import markdown
from fastapi import Depends, FastAPI, Header, HTTPException, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field
from fastapi.staticfiles import StaticFiles

from .config import settings  # imported first: it sets the environment ADK reads
from . import runtime
from .cmms import CMMSError, build_client
from .config import ROOT
from .fixnotes import FixNoteStore
from .metrics import summary as metrics_summary
from .metrics import trial
from .metrics.store import build_store
from .metrics.sync import sync_work_orders
from .live_session import LiveSession
from .rag import get_index

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")



@asynccontextmanager
async def lifespan(app: FastAPI):
    # Fails fast on a bad configuration, and refuses the test CMMS outright when ENV=demo (spec §8.5).
    app.state.cmms = build_client()
    logging.getLogger("poochlo").info("CMMS backend: %s", os.environ.get("CMMS_BACKEND", "atlas"))
    # Embed the documents now rather than during the first technician's first question.
    index = await get_index()
    # Fix notes live on their work orders in Atlas; read them back so they are findable again.
    runtime.fix_notes = FixNoteStore(app.state.cmms, index)
    notes = await runtime.fix_notes.load()
    logging.getLogger("poochlo").info("knowledge index: %d chunks, of which %d fix notes from Atlas", len(index.chunks), notes)
    runtime.metrics = app.state.metrics = build_store()
    await app.state.metrics.start()
    logging.getLogger("poochlo").info("metrics: %s", "BigQuery " + app.state.metrics.dataset if app.state.metrics.enabled else "off (in memory)")
    yield
    await app.state.metrics.stop()
    await app.state.cmms.aclose()


app = FastAPI(title="PoochLo gateway", lifespan=lifespan)

# The Vite dev server is a different origin from the gateway; the deployed app is served by the gateway itself.
_origins = [o.strip() for o in os.environ.get("CORS_ORIGINS", "http://localhost:5199,http://127.0.0.1:5199" if settings.env == "dev" else "").split(",") if o.strip()]
if _origins:
    app.add_middleware(CORSMiddleware, allow_origins=_origins, allow_methods=["GET", "POST"], allow_headers=["*"])


# A public deployment sets ACCESS_CODE. Voice sessions and every endpoint that writes then need it, so a stranger who
# finds the URL cannot spend the project's Gemini quota or write to the CMMS. Reading stays open: the data is simulated.
ACCESS_CODE = os.environ.get("ACCESS_CODE", "").strip()


def _code_ok(given: str) -> bool:
    return not ACCESS_CODE or hmac.compare_digest(given.encode(), ACCESS_CODE.encode())


def _need_code(x_access_code: str = Header(default=""), code: str = "") -> None:
    if not _code_ok(x_access_code or code):
        raise HTTPException(status_code=401, detail="This deployment needs an access code. Open the link you were given, or enter the code in Settings.")


# Cloud Run answers /healthz itself and never passes it on, so the app asks /api/health. /healthz stays for local scripts.
@app.get("/api/health")
@app.get("/healthz")
async def healthz() -> dict:
    return {
        "ok": True,
        "env": settings.env,
        "liveModel": settings.live_model,
        "location": settings.location,
        "defaultVadMode": settings.default_vad_mode,
        "cmms": os.environ.get("CMMS_BACKEND", "atlas"),
        "accessCode": bool(ACCESS_CODE),
    }


@app.get("/api/fix-notes")
async def list_fix_notes() -> list[dict]:
    """Fix notes from debriefs, pending ones first."""
    return [n.to_client() for n in runtime.fix_notes.list()]


@app.post("/api/fix-notes/{note_id}/approve", dependencies=[Depends(_need_code)])
async def approve_fix_note(note_id: str, tech_id: str = "anonymous", role: str = "technician") -> dict:
    """Supervisor approval: the note loses its "unverified" label in answers. Role is self-declared (no sign-in yet)."""
    if role != "supervisor":
        raise HTTPException(status_code=403, detail="Only a supervisor can approve a fix note.")
    try:
        note = await runtime.fix_notes.approve(note_id, by=tech_id)
    except CMMSError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    runtime.audit_to_log({"event": "fix_note_approved", "note_id": note_id, "tech_id": tech_id, "role": role})
    return note.to_client()


# ───────────── results ─────────────


def _need_metrics() -> None:
    if not app.state.metrics.enabled:
        raise HTTPException(status_code=503, detail="Metrics are not connected (BigQuery is not configured).")


@app.get("/api/metrics/summary")
async def metrics_summary_endpoint() -> dict:
    """Every figure on the Results page, computed from BigQuery, each with its n."""
    _need_metrics()
    return await metrics_summary.build(app.state.metrics)


@app.post("/api/metrics/sync", dependencies=[Depends(_need_code)])
async def metrics_sync() -> dict:
    """Copy the work orders from Atlas into BigQuery now and re-judge first-time fix."""
    _need_metrics()
    return await sync_work_orders(app.state.cmms, app.state.metrics)


# ───────────── controlled trial ─────────────


class Attempt(BaseModel):
    participant: str = Field(min_length=1, max_length=16)
    consent: bool
    group: str
    scenario_id: str
    option_id: str
    language: str = "en"
    time_to_decision_s: float = Field(ge=0, le=3600)
    lookups: int = Field(default=0, ge=0, le=1000)
    turns: int = Field(default=0, ge=0, le=1000)


_MATERIALS = {
    "arkon": ("Arkon AC-75 compressor manual (C1, C2)", "manuals/arkon_ac75_manual.md"),
    "cnc3": ("CNC-3 manual", "manuals/cnc3_manual.md"),
    "conveyor": ("Conveyor CV-L3 manual", "manuals/conveyor_manual.md"),
    "pump": ("Coolant pump P4 manual", "manuals/pump_p4_manual.md"),
    "loto": ("Lockout-tagout SOP (Hindi)", "sops/loto_sop_hi.md"),
    "whatsapp": ("Line 3 shift group, WhatsApp export", "whatsapp/line3_shift_group.txt"),
}


@app.get("/api/trial/scenarios")
async def trial_scenarios(group: str = "A") -> dict:
    """Scenarios in order for one counterbalancing group, without any hint of the right answer."""
    if group.upper() not in ("A", "B"):
        raise HTTPException(status_code=400, detail="group must be A or B")
    return {"scenarios": trial.public_scenarios(group), "materials": [{"id": k, "title": v[0]} for k, v in _MATERIALS.items()]}


@app.post("/api/trial/attempts", dependencies=[Depends(_need_code)])
async def trial_attempt(a: Attempt) -> dict:
    _need_metrics()
    try:
        result = await trial.record_attempt(app.state.cmms, app.state.metrics, **a.model_dump())
    except trial.TrialError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return result


_DOC_STYLE = (
    "<style>body{font:17px/1.6 system-ui,sans-serif;max-width:48rem;margin:2rem auto;padding:0 1rem;color:#1f1b10}"
    "table{border-collapse:collapse}td,th{border:1px solid #ccc;padding:6px 10px;text-align:left}pre{white-space:pre-wrap;font:15px/1.6 ui-monospace,monospace}"
    "h1{font-size:1.5rem}h2{font-size:1.2rem;margin-top:2rem}h3{font-size:1.05rem}</style>"
)


@app.get("/api/docs/{doc_id}", response_class=HTMLResponse)
async def trial_document(doc_id: str) -> str:
    """The plant's documents as plain pages: what the control condition of the trial reads instead of asking PoochLo."""
    if doc_id not in _MATERIALS:
        raise HTTPException(status_code=404, detail="No such document")
    title, rel = _MATERIALS[doc_id]
    text = (ROOT / "data" / rel).read_text(encoding="utf-8")
    body = f"<h1>{title}</h1><pre>{text.replace('&', '&amp;').replace('<', '&lt;')}</pre>" if rel.endswith(".txt") else markdown.markdown(text, extensions=["tables"])
    return f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>{title}</title>{_DOC_STYLE}{body}"


@app.websocket("/ws/live")
async def ws_live(
    ws: WebSocket, tech_id: str = "anonymous", role: str = "technician", lang_hint: str = "auto", vad_mode: str = "",
    vad_sensitivity: str = "", stt_langs: str = "", origin: str = "app", read_only: str = "", code: str = "",
) -> None:
    """`origin` says who is on the line (app | trial | test | bench): only app and trial count in the results.
    `read_only=1` forbids writes by voice (trial sessions). `vad_sensitivity` and `stt_langs` exist for the benchmark."""
    await ws.accept()
    if not _code_ok(code):
        await ws.close(code=4401, reason="access code needed")  # the app turns 4401 into a readable message
        return
    langs = [x.strip() for x in stt_langs.split(",") if x.strip()]
    try:
        await LiveSession(
            ws, ws.app.state.cmms, tech_id, role, lang_hint, vad_mode or settings.default_vad_mode, vad_sensitivity.upper() or None, langs,
            origin=origin, read_only=read_only in ("1", "true"),
        ).run()
    finally:
        # Cloud Run may take the CPU away once the last socket closes, so the session's rows are written now.
        await ws.app.state.metrics.flush()


if settings.frontend_dist.is_dir():
    app.mount("/assets", StaticFiles(directory=settings.frontend_dist / "assets"), name="assets")
    if (settings.frontend_dist / "vad").is_dir():
        app.mount("/vad", StaticFiles(directory=settings.frontend_dist / "vad"), name="vad")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str) -> FileResponse:
        """Static files at the root, and index.html for the app's client-side routes."""
        candidate = (settings.frontend_dist / path).resolve()
        if path and candidate.is_file() and settings.frontend_dist.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(settings.frontend_dist / "index.html")
