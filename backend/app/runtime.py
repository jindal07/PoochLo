"""Per-session state that tools need and the model must not control: who is talking, in what
role, the policy guard, the CMMS client, and the channel back to their browser."""
import asyncio
import json
import logging
from dataclasses import dataclass, field
from typing import Awaitable, Callable

from .cmms.base import CMMSClient
from .policy.guard import PENDING_TTL_SECONDS, PolicyGuard

log = logging.getLogger("poochlo.runtime")


@dataclass
class SessionRuntime:
    session_id: str
    tech_id: str
    role: str
    cmms: CMMSClient
    guard: PolicyGuard
    emit: Callable[[dict], Awaitable[None]]
    lang: str | None = None  # language of the technician's latest turn
    last_user_text: str = ""
    asset_id: str | None = None
    fault_code: str | None = None
    last_work_order_id: int | None = None  # the work order this conversation last raised or closed
    debrief_work_order: int | None = None  # set while a debrief is being taken
    debrief_said: list = field(default_factory=list)
    tasks: set = field(default_factory=set)

    async def note_asset(self, asset_id: str | None, fault_code: str | None = None) -> None:
        """Records which machine the conversation is about and shows it on the technician's screen."""
        code = (asset_id or "").strip().upper()
        fault = (fault_code or "").strip().upper() or None
        if not code or (code == self.asset_id and (fault is None or fault == self.fault_code)):
            return
        asset = await self.cmms.get_asset(code)
        if asset is None:
            return
        self.asset_id, self.fault_code = asset.code, fault or (self.fault_code if code == self.asset_id else None)
        event = {"type": "asset", "assetId": asset.code, "name": asset.model or asset.name}
        if self.fault_code:
            event["faultCode"] = self.fault_code
        await self.emit(event)

    def watch_expiry(self, pending_id: str) -> None:
        """Tells the browser when a proposal lapses unconfirmed, so its card does not sit there looking live."""

        async def later() -> None:
            await asyncio.sleep(PENDING_TTL_SECONDS + 0.5)
            try:
                if self.guard.get(pending_id).status == "expired":
                    await self.emit({"type": "action_cancelled", "pendingId": pending_id, "reason": "expired"})
            except Exception:  # the session has gone
                pass

        task = asyncio.create_task(later())
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    def close(self) -> None:
        for t in self.tasks:
            t.cancel()


_sessions: dict[str, SessionRuntime] = {}

# Shared across sessions; set once at gateway startup.
fix_notes = None  # FixNoteStore
metrics = None  # MemoryStore | BigQueryStore


def register(rt: SessionRuntime) -> None:
    _sessions[rt.session_id] = rt


def unregister(session_id: str) -> None:
    rt = _sessions.pop(session_id, None)
    if rt:
        rt.close()


def of(tool_context) -> SessionRuntime:
    """The runtime for the session a tool call belongs to."""
    return _sessions[tool_context.session.id]


_AUDIT_COLUMNS = ("session_id", "tech_id", "role", "event", "transcript", "origin")


def audit_to_log(entry: dict) -> None:
    """Every proposal, confirmation, cancellation and LOTO answer: to the log, and to `poochlo.audit` (spec §9)."""
    log.info("audit %s", entry)
    if metrics is not None:
        from datetime import datetime, timezone

        row = {k: entry.get(k) for k in _AUDIT_COLUMNS}
        row["session_id"] = row["session_id"] or "-"
        row["detail"] = json.dumps({k: v for k, v in entry.items() if k not in _AUDIT_COLUMNS and k != "ts"}, ensure_ascii=False, default=str)
        row["ts"] = datetime.fromtimestamp(entry["ts"], timezone.utc).isoformat() if isinstance(entry.get("ts"), (int, float)) else datetime.now(timezone.utc).isoformat()
        metrics.emit("audit", row)
