"""One browser WebSocket bridged to one Gemini Live session through ADK.

Upstream:   binary frames (16 kHz PCM) and JSON control events from the browser.
Downstream: ADK events fanned out as the JSON events in protocol.py, plus the
            agent's 24 kHz PCM as binary frames.

Timing, on this process's monotonic clock (spec §8.2):
    t_user_speech_end    mode B: when the browser's activity_end arrives
                         mode A: when the server's VAD reports ACTIVITY_END
    t_first_model_audio  the first audio chunk of the answer
    TTFA = t_first_model_audio - t_user_speech_end

TTFA starts at the end-of-turn signal, so it leaves out the silence each mode
waits for before deciding the turn is over. The browser measures the gap from
the real end of speech itself; both are shown.
"""
import asyncio
import base64
import json
import logging
import time
import uuid
from datetime import datetime, timezone

from fastapi import WebSocket, WebSocketDisconnect
from google.adk.agents.live_request_queue import LiveRequestQueue
from google.adk.agents.run_config import RunConfig
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from . import lang, protocol, runtime
from .agent.root_agent import build_agent
from .agent.tools.actions import emit_executed
from .cmms.base import CMMSClient
from .config import settings
from .policy.guard import GuardError, PolicyGuard

log = logging.getLogger("poochlo.live")

APP_NAME = "poochlo"
MIC_MIME = "audio/pcm;rate=16000"
# The Live API closes the whole session with "1007 No audio present in the turn" if a manual
# turn is ended without audio in it, so an empty turn is padded with this much silence.
SILENCE_200MS = b"\0" * 6400
session_service = InMemorySessionService()

SENSITIVITY = {
    "LOW": types.StartSensitivity.START_SENSITIVITY_LOW,
    "HIGH": types.StartSensitivity.START_SENSITIVITY_HIGH,
}


def run_config(vad_mode: str, sensitivity: str | None = None, stt_langs: list[str] | None = None) -> RunConfig:
    """`sensitivity` and `stt_langs` are overrides used by the benchmark; a normal session leaves them unset."""
    if vad_mode == "B":
        # Client VAD: the browser's Silero opens and closes each turn, so plant noise cannot.
        detection = types.AutomaticActivityDetection(disabled=True)
    else:
        detection = types.AutomaticActivityDetection(
            start_of_speech_sensitivity=SENSITIVITY.get(sensitivity or settings.server_vad_start_sensitivity, SENSITIVITY["LOW"]),
            silence_duration_ms=settings.server_vad_silence_ms,
        )
    return RunConfig(
        response_modalities=["AUDIO"],
        realtime_input_config=types.RealtimeInputConfig(automatic_activity_detection=detection),
        # With language codes the transcript comes back in each language's own script, which an error-rate
        # comparison needs. Without them (the default) Hindi may be written in Latin letters, but machine
        # tags such as "C2" survive better (seen 6 Dec).
        input_audio_transcription=types.AudioTranscriptionConfig(language_codes=stt_langs) if stt_langs else types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        # Both are required, not optional: without compression a session with camera frames ends at 2 minutes,
        # and each connection lasts about 10 minutes before it must be resumed.
        session_resumption=types.SessionResumptionConfig(),
        context_window_compression=types.ContextWindowCompressionConfig(sliding_window=types.SlidingWindow()),
        # Mode A: have the server report when its VAD starts and ends a turn, for timing.
        explicit_vad_signal=True if vad_mode == "A" else None,
    )


class LiveSession:
    def __init__(
        self, ws: WebSocket, cmms: CMMSClient, tech_id: str, role: str, lang_hint: str | None, vad_mode: str,
        vad_sensitivity: str | None = None, stt_langs: list[str] | None = None, origin: str = "app", read_only: bool = False,
    ) -> None:
        self.ws = ws
        # Who is on the line: a person using the app, a trial participant, a test script or the benchmark.
        self.origin = origin if origin in ("app", "trial", "test", "bench") else "app"
        self.read_only = read_only
        self.rows: dict[str, dict] = {}  # turn rows waiting briefly for the device's own timings
        self.late_metrics: dict[str, dict] = {}
        self.vad_sensitivity = vad_sensitivity if vad_sensitivity in SENSITIVITY else None
        self.stt_langs = stt_langs or None
        self.cmms = cmms
        self.role = role if role in ("technician", "supervisor") else "technician"
        self.tech_id = tech_id or "anonymous"
        self.lang_hint = lang_hint if lang_hint and lang_hint != "auto" else None
        self.vad_mode = vad_mode if vad_mode in ("A", "B") else settings.default_vad_mode
        self.session_id = uuid.uuid4().hex[:12]
        self.queue = LiveRequestQueue()

        self.turn = 0
        self.agent_turns = 0
        self.user_turn_id = "u0"
        self.user_text = ""
        self.agent_turn_id: str | None = None
        self.agent_text = ""
        self.t_user_speech_end: float | None = None
        self.turn_ttfa: dict[str, int] = {}
        self.turn_heard: dict[str, str] = {}
        self.activity_open = False
        self.activity_bytes = 0
        self.suppressed_turn: str | None = None
        self.tool_started: dict[str, tuple[str, float]] = {}
        self.tool_args: dict[str, dict] = {}

    # ───────────── plumbing ─────────────

    async def send(self, event: dict) -> None:
        await self.ws.send_text(json.dumps(event, ensure_ascii=False))

    async def run(self) -> None:
        await session_service.create_session(app_name=APP_NAME, user_id=self.tech_id, session_id=self.session_id)
        # Tools reach the guard, the CMMS and this socket through the runtime, keyed by session ID.
        # Technician ID and role are taken as given: the prototype has no sign-in.
        self.rt = runtime.SessionRuntime(
            session_id=self.session_id, tech_id=self.tech_id, role=self.role, cmms=self.cmms,
            guard=PolicyGuard(self.session_id, self.tech_id, self.role, self.cmms, audit=self._audit, read_only=self.read_only),
            emit=self.send, lang=self.lang_hint,
        )
        runtime.register(self.rt)
        runner = Runner(app_name=APP_NAME, agent=build_agent(self.lang_hint, self.tech_id, self.role), session_service=session_service)
        await self.send(protocol.session(self.session_id, self.vad_mode, settings.live_model))
        log.info("session %s open tech=%s vad=%s lang_hint=%s", self.session_id, self.tech_id, self.vad_mode, self.lang_hint)

        up = asyncio.create_task(self._upstream(), name="upstream")
        down = asyncio.create_task(self._downstream(runner), name="downstream")
        try:
            done, pending = await asyncio.wait({up, down}, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            for task in done:
                exc = task.exception()
                if exc and not isinstance(exc, WebSocketDisconnect):
                    log.exception("session %s failed in %s", self.session_id, task.get_name(), exc_info=exc)
                    try:
                        await self.send(protocol.error("The voice session stopped unexpectedly. Start it again."))
                    except Exception:
                        pass  # the socket is already gone
        finally:
            self.queue.close()
            for turn_id in list(self.rows):
                self._emit_turn(turn_id)
            runtime.unregister(self.session_id)
            log.info("session %s closed after %d turns", self.session_id, self.turn)

    # ───────────── measurements ─────────────

    def _audit(self, entry: dict) -> None:
        runtime.audit_to_log({**entry, "origin": self.origin})

    _METRIC_COLUMNS = {"barge_in_local": "barge_local_ms", "barge_in_server": "barge_server_ms", "response_gap": "response_gap_ms"}

    def _device_metric(self, ev: dict) -> None:
        """A timing taken on the technician's device, tied to an agent turn."""
        column = self._METRIC_COLUMNS.get(str(ev.get("name")))
        try:
            value = int(ev.get("ms"))
        except (TypeError, ValueError):
            return
        if column is None or not 0 <= value < 60_000:
            return
        turn_id = str(ev.get("turnId") or self.agent_turn_id or "")
        if turn_id in self.rows:
            self.rows[turn_id][column] = value
        else:
            self.late_metrics.setdefault(turn_id, {})[column] = value

    def _queue_turn_row(self, turn_id: str, interrupted: bool) -> None:
        row = {
            "session_id": self.session_id, "turn_id": turn_id, "tech_id": self.tech_id, "origin": self.origin, "lang": self.rt.lang,
            "ttfa_ms": self.turn_ttfa.pop(turn_id, None), "response_gap_ms": None, "interrupted": interrupted, "barge_local_ms": None,
            "barge_server_ms": None, "vad_mode": self.vad_mode, "transcript_in": self.turn_heard.pop(turn_id, None),
            "transcript_out": self.agent_text.strip() or None, "ts": datetime.now(timezone.utc).isoformat(),
        }
        row.update(self.late_metrics.pop(turn_id, {}))
        self.rows[turn_id] = row
        # The device's timings for this turn can arrive just after it ends; give them a moment.
        asyncio.get_running_loop().call_later(3.0, self._emit_turn, turn_id)

    def _emit_turn(self, turn_id: str) -> None:
        row = self.rows.pop(turn_id, None)
        if row is not None and runtime.metrics is not None:
            runtime.metrics.emit("turns", row)

    # ───────────── browser → model ─────────────

    async def _upstream(self) -> None:
        while True:
            msg = await self.ws.receive()
            if msg["type"] == "websocket.disconnect":
                return
            data = msg.get("bytes")
            if data is not None:
                if len(data) % 2 == 0 and data:
                    self.activity_bytes += len(data)
                    self.queue.send_realtime(types.Blob(data=data, mime_type=MIC_MIME))
                continue
            text = msg.get("text")
            if not text:
                continue
            try:
                ev = json.loads(text)
            except json.JSONDecodeError:
                continue
            await self._handle_client_event(ev)

    async def _handle_client_event(self, ev: dict) -> None:
        kind = ev.get("type")
        if kind == "activity_start":
            # In mode A these are timing markers only: the server's own VAD decides the turn.
            if self.vad_mode == "B" and not self.activity_open:
                self.activity_open = True
                self.activity_bytes = 0
                self.queue.send_activity_start()
        elif kind == "activity_end":
            if self.vad_mode == "B" and self.activity_open:
                self._end_activity()
                self.t_user_speech_end = time.monotonic()
        elif kind == "interrupt":
            # Tap-to-interrupt. The model cannot be stopped without a user turn, and a silent turn
            # makes it hear phantom speech and start talking again (seen 6 Dec). So the rest of this
            # answer is simply not forwarded; the next real utterance interrupts the model as usual.
            if self.agent_turn_id is not None and self.suppressed_turn != self.agent_turn_id:
                self.suppressed_turn = self.agent_turn_id
                await self.send(protocol.agent_audio(self.agent_turn_id, "end"))
                await self.send(protocol.interrupted(self.agent_turn_id))
        elif kind == "image":
            try:
                jpeg = base64.b64decode(ev.get("data", ""), validate=True)
            except ValueError:
                return
            if jpeg:
                self.queue.send_realtime(types.Blob(data=jpeg, mime_type="image/jpeg"))
        elif kind == "text":
            body = str(ev.get("text", "")).strip()
            if body:
                self.queue.send_content(types.Content(role="user", parts=[types.Part(text=body)]))
        elif kind in ("action_confirm", "action_cancel"):
            await self._touch_action(kind, str(ev.get("pendingId", "")))
        elif kind == "metric":
            self._device_metric(ev)

    async def _touch_action(self, kind: str, pending_id: str) -> None:
        """Confirm or Cancel tapped on screen: the same guard path as the spoken yes or no."""
        try:
            if kind == "action_confirm":
                result = await self.rt.guard.confirm(pending_id, said="(tapped Confirm on screen)")
                await emit_executed(self.rt, pending_id, result)
                note = f"The technician tapped Confirm on the screen. The action was carried out: {result.get('summary', '')}. Tell them it is done in one short sentence."
            else:
                self.rt.guard.cancel(pending_id)
                await self.send({"type": "action_cancelled", "pendingId": pending_id, "reason": "user"})
                note = "The technician tapped Cancel on the screen. Nothing was written. Acknowledge briefly."
        except GuardError as e:
            await self.send({"type": "action_cancelled", "pendingId": pending_id, "reason": "expired" if e.code == "expired" else "superseded"})
            note = f"The technician tapped a button on the screen but it could not be done: {e}"
        # The model has to know what happened on screen, or it will keep waiting for a spoken answer.
        self.queue.send_content(types.Content(role="user", parts=[types.Part(text=f"[Screen event, not speech] {note}")]))

    def _end_activity(self) -> None:
        if self.activity_bytes == 0:
            self.queue.send_realtime(types.Blob(data=SILENCE_200MS, mime_type=MIC_MIME))
        self.activity_open = False
        self.queue.send_activity_end()

    # ───────────── model → browser ─────────────

    async def _downstream(self, runner: Runner) -> None:
        async for event in runner.run_live(
            user_id=self.tech_id,
            session_id=self.session_id,
            live_request_queue=self.queue,
            run_config=run_config(self.vad_mode, self.vad_sensitivity, self.stt_langs),
        ):
            await self._handle_model_event(event)

    async def _open_agent_turn(self) -> str:
        if self.agent_turn_id is None:
            self.agent_turns += 1
            self.agent_turn_id = f"a{self.agent_turns}"
            self.agent_text = ""
        return self.agent_turn_id

    async def _close_agent_turn(self, how: str) -> None:
        turn_id = self.agent_turn_id
        if turn_id is None:
            return
        self.agent_turn_id = None
        self._queue_turn_row(turn_id, how == "interrupted" or turn_id == self.suppressed_turn)
        if turn_id == self.suppressed_turn:
            self.suppressed_turn = None  # the browser was already told this turn was interrupted
            return
        await self.send(protocol.agent_audio(turn_id, "end"))
        await self.send(protocol.interrupted(turn_id) if how == "interrupted" else protocol.turn_complete(turn_id))

    async def _handle_model_event(self, event) -> None:
        if event.error_code or event.error_message:
            log.error("session %s model error %s %s", self.session_id, event.error_code, event.error_message)
            await self.send(protocol.error(event.error_message or f"Model error {event.error_code}"))
            return

        activity = event.voice_activity
        if activity is not None:
            if activity.voice_activity_type == types.VoiceActivityType.ACTIVITY_START:
                self.turn += 1
                self.user_turn_id = f"u{self.turn}"
                self.user_text = ""
                await self.send(protocol.user_speech("start"))
            elif activity.voice_activity_type == types.VoiceActivityType.ACTIVITY_END:
                if self.vad_mode == "A":
                    self.t_user_speech_end = time.monotonic()
                await self.send(protocol.user_speech("end"))

        heard = event.input_transcription
        if heard is not None and heard.text:
            # Pieces arrive incrementally; the finished event carries the whole utterance.
            self.user_text = heard.text if heard.finished else self.user_text + heard.text
            spoken = lang.detect(self.user_text)
            if heard.finished:
                # Read-backs and the audit trail use the language and words of the latest real utterance.
                self.rt.last_user_text = self.user_text.strip()
                if self.rt.debrief_work_order:
                    self.rt.debrief_said.append(self.user_text.strip())
                self.rt.lang = spoken or self.rt.lang
            await self.send(protocol.transcript("in", self.user_turn_id, self.user_text.strip(), bool(heard.finished), spoken))

        for part in (event.content.parts if event.content and event.content.parts else []):
            if part.inline_data and part.inline_data.data:
                first = self.agent_turn_id is None
                turn_id = await self._open_agent_turn()
                if first:
                    if self.t_user_speech_end is not None:
                        ttfa = int((time.monotonic() - self.t_user_speech_end) * 1000)
                        endpoint = settings.server_vad_silence_ms if self.vad_mode == "A" else None
                        await self.send(protocol.latency(turn_id, ttfa, endpoint))
                        self.t_user_speech_end = None
                        self.turn_ttfa[turn_id] = ttfa
                        self.turn_heard[turn_id] = self.rt.last_user_text
                    await self.send(protocol.agent_audio(turn_id, "start"))
                if turn_id != self.suppressed_turn:
                    await self.ws.send_bytes(part.inline_data.data)
            elif part.function_call:
                call = part.function_call
                call_id = call.id or uuid.uuid4().hex[:8]
                self.tool_started[call_id] = (call.name, time.monotonic())
                self.tool_args[call_id] = dict(call.args or {})
                await self.send(protocol.tool_call(call_id, call.name, dict(call.args or {})))
            elif part.function_response:
                resp = part.function_response
                name, started = self.tool_started.pop(resp.id or "", (resp.name, time.monotonic()))
                body = resp.response or {}
                ok = not (isinstance(body, dict) and body.get("error"))
                summary = body.get("ui_summary") if isinstance(body, dict) else None
                duration = int((time.monotonic() - started) * 1000)
                await self.send(protocol.tool_result(resp.id or "", name, ok, duration, summary))
                if runtime.metrics is not None:
                    runtime.metrics.emit("tool_calls", {
                        "session_id": self.session_id, "call_id": resp.id, "name": name, "ok": ok, "duration_ms": duration, "origin": self.origin,
                        "args": json.dumps(self.tool_args.pop(resp.id or "", {}), ensure_ascii=False, default=str), "ts": datetime.now(timezone.utc).isoformat(),
                    })

        said = event.output_transcription
        if said is not None and said.text:
            turn_id = await self._open_agent_turn()
            self.agent_text = said.text if said.finished else self.agent_text + said.text
            if turn_id != self.suppressed_turn:
                await self.send(protocol.transcript("out", turn_id, self.agent_text.strip(), bool(said.finished), lang.detect(self.agent_text)))

        if event.interrupted:
            await self._close_agent_turn("interrupted")
        elif event.turn_complete:
            await self._close_agent_turn("complete")
