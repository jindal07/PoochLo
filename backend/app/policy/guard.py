"""Rules the agent cannot talk its way around (spec §9). One guard per session.

- Lockout-tagout gate: text from a hazard-flagged section is withheld until the technician has confirmed
  LOTO for that asset in this session, within the last 4 hours.
- Two-phase writes: nothing is written to the CMMS by `propose`. Only `confirm(pending_id)` writes, a
  proposal expires after 3 minutes, and a pending ID works once.
- Roles: what each role may do.
- Audit: every proposal, confirmation, cancellation and LOTO confirmation is recorded.

The prompt asks the model to follow the same rules; this module is what makes them hold.
"""
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from ..cmms.base import COHORT_POOCHLO, CMMSClient, CMMSError

LOTO_VALID_SECONDS = 4 * 60 * 60
PENDING_TTL_SECONDS = 3 * 60

KINDS = ("create_work_order", "reserve_part", "log_fault", "close_work_order", "escalate")
ALLOWED = {
    "technician": {"create_work_order", "reserve_part", "log_fault", "close_work_order"},
    "supervisor": {"create_work_order", "reserve_part", "log_fault", "close_work_order", "approve_fix_note"},
}


class GuardError(Exception):
    """A rule refused the request. `code` is stable for tests and logs; the message can be spoken."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass
class PendingAction:
    id: str
    kind: str
    params: dict[str, Any]
    items: list[dict[str, str]]
    readback: str
    expires_at: float
    status: str = "pending"  # pending | executed | cancelled | expired | superseded
    result: dict[str, Any] | None = None


def number_of(wo) -> str:
    """The work order's number as people say it: 'WO000048' -> '48'. Falls back to the internal id."""
    custom = (wo.extra or {}).get("customId") or ""
    digits = custom[2:].lstrip("0") if custom.upper().startswith("WO") else ""
    return digits or str(wo.id)


def spell(code: str) -> str:
    """'E-47' -> 'E-4-7', 'BRG-6205' -> 'BRG-6-2-0-5': how a code is read back for confirmation."""
    head, _, tail = code.partition("-")
    return f"{head}-{'-'.join(tail)}" if tail.isdigit() else code


_READBACK = {
    "en": {
        "wo": "Work order for {asset}, fault {fault}",
        "wo_nofault": "Work order for {asset}",
        "part": ", and reserve {qty} of {part}",
        "reserve": "Reserve {qty} of {part} on work order {wo}",
        "close": "Close work order {wo}: {resolution}",
        "end": ".",
    },
    "hi": {
        "wo": "{asset} के लिए work order, fault {fault}",
        "wo_nofault": "{asset} के लिए work order",
        "part": ", और {part} के {qty} piece reserve",
        "reserve": "Work order {wo} पर {part} के {qty} piece reserve",
        "close": "Work order {wo} बंद करना है: {resolution}",
        "end": "।",
    },
    "mr": {
        "wo": "{asset} साठी work order, fault {fault}",
        "wo_nofault": "{asset} साठी work order",
        "part": ", आणि {part} चे {qty} piece reserve",
        "reserve": "Work order {wo} वर {part} चे {qty} piece reserve",
        "close": "Work order {wo} बंद करायचा: {resolution}",
        "end": ".",
    },
    "ta": {
        "wo": "{asset}-க்கு work order, fault {fault}",
        "wo_nofault": "{asset}-க்கு work order",
        "part": ", {part} {qty} piece reserve",
        "reserve": "Work order {wo}-ல் {part} {qty} piece reserve",
        "close": "Work order {wo} மூட வேண்டும்: {resolution}",
        "end": ".",
    },
}


def _templates(lang: str | None) -> dict[str, str]:
    return _READBACK.get("hi" if lang == "hinglish" else (lang or "en"), _READBACK["en"])


class PolicyGuard:
    def __init__(
        self,
        session_id: str,
        tech_id: str,
        role: str,
        cmms: CMMSClient,
        clock: Callable[[], float] = time.monotonic,
        audit: Callable[[dict], None] | None = None,
        read_only: bool = False,
    ) -> None:
        self.read_only = read_only
        self.session_id = session_id
        self.tech_id = tech_id
        self.role = role if role in ALLOWED else "technician"
        self.cmms = cmms
        self._clock = clock
        self._audit_sink = audit
        self.audit_log: list[dict] = []
        self._loto: dict[str, float] = {}
        self._pending: dict[str, PendingAction] = {}

    # ───────────── audit ─────────────

    def _audit(self, event: str, **detail: Any) -> None:
        entry = {"event": event, "session_id": self.session_id, "tech_id": self.tech_id, "role": self.role, "ts": time.time(), **detail}
        self.audit_log.append(entry)
        if self._audit_sink:
            self._audit_sink(entry)

    # ───────────── lockout-tagout ─────────────

    def confirm_loto(self, asset_id: str, confirmed: bool, said: str = "") -> bool:
        asset = asset_id.strip().upper()
        if confirmed:
            self._loto[asset] = self._clock()
        else:
            self._loto.pop(asset, None)
        self._audit("loto_confirmed" if confirmed else "loto_withdrawn", asset_id=asset, transcript=said[:200])
        return confirmed

    def loto_ok(self, asset_id: str | None) -> bool:
        if not asset_id:
            return False
        at = self._loto.get(asset_id.strip().upper())
        return at is not None and self._clock() - at <= LOTO_VALID_SECONDS

    def may_read(self, hazards: list[str], chunk_assets: list[str], asset_id: str | None) -> bool:
        """Whether a section's text may be given to the model. Non-hazardous sections always may."""
        if not hazards:
            return True
        # The lock is on the machine being worked on. A section that covers several machines (one
        # manual, two compressors) is unlocked only for the asset named in the request.
        asset = (asset_id or "").strip().upper()
        if not asset or (chunk_assets and asset not in (a.upper() for a in chunk_assets)):
            return False
        return self.loto_ok(asset)

    # ───────────── two-phase writes ─────────────

    def _expire(self, p: PendingAction) -> None:
        if p.status == "pending" and self._clock() >= p.expires_at:
            p.status = "expired"
            self._audit("action_expired", pending_id=p.id, kind=p.kind)

    def pending(self) -> PendingAction | None:
        for p in self._pending.values():
            self._expire(p)
        return next((p for p in self._pending.values() if p.status == "pending"), None)

    async def propose(self, kind: str, lang: str | None = None, said: str = "", **params: Any) -> PendingAction:
        if kind not in KINDS:
            raise GuardError("unknown_kind", f"Unknown action {kind!r}. Use one of: {', '.join(KINDS)}.")
        if kind == "escalate":
            raise GuardError("not_available", "Escalation to an expert is not connected yet.")
        if self.read_only:
            raise GuardError("read_only", "Nothing is written by voice in this session. Tell them to choose the fix on the screen.")
        if kind not in ALLOWED[self.role]:
            raise GuardError("role", f"A {self.role} is not allowed to {kind.replace('_', ' ')}.")

        t = _templates(lang)
        clean: dict[str, Any] = {}
        items: list[dict[str, str]] = []

        if kind in ("create_work_order", "log_fault"):
            asset = await self.cmms.get_asset(str(params.get("asset_id", "")))
            if asset is None:
                raise GuardError("unknown_asset", f"There is no asset {params.get('asset_id')!r} in the CMMS. Ask which machine it is.")
            fault = str(params.get("fault_code") or "").strip().upper() or None
            summary = str(params.get("summary") or "").strip()
            clean = {"asset_id": asset.code, "fault_code": fault, "summary": summary}
            readback = (t["wo"] if fault else t["wo_nofault"]).format(asset=asset.code, fault=spell(fault or ""))
            items.append({"kind": kind, "label": "Work order", "detail": " · ".join(x for x in (asset.code, fault, summary) if x)})
            if params.get("part_code"):
                part, qty = await self._check_part(params.get("part_code"), params.get("quantity"))
                clean |= {"part_code": part.code, "quantity": qty}
                readback += t["part"].format(part=spell(part.code), qty=qty)
                items.append({"kind": "reserve_part", "label": "Reserve part", "detail": f"{part.code} × {qty}"})
            readback += t["end"]

        elif kind == "reserve_part":
            wo = await self._work_order(params.get("work_order_id"))
            part, qty = await self._check_part(params.get("part_code"), params.get("quantity"))
            clean = {"work_order_id": wo.id, "part_code": part.code, "quantity": qty}
            readback = t["reserve"].format(wo=number_of(wo), part=spell(part.code), qty=qty) + t["end"]
            items.append({"kind": kind, "label": "Reserve part", "detail": f"{part.code} × {qty} on work order {number_of(wo)}"})

        else:  # close_work_order
            wo = await self._work_order(params.get("work_order_id"))
            if wo.status == "COMPLETE":
                raise GuardError("already_closed", f"Work order {number_of(wo)} is already closed.")
            if self.role == "technician" and wo.raised_by != self.tech_id:
                raise GuardError("not_own", f"Work order {number_of(wo)} was not raised by you. A supervisor has to close it.")
            resolution = str(params.get("resolution") or "").strip()
            if not resolution:
                raise GuardError("no_resolution", "Ask what was done, then propose closing the work order with that as the resolution.")
            clean = {"work_order_id": wo.id, "resolution": resolution}
            readback = t["close"].format(wo=number_of(wo), resolution=resolution) + t["end"]
            items.append({"kind": kind, "label": "Close work order", "detail": f"{number_of(wo)}: {resolution}"})

        # A new proposal replaces the one before it: "no, quantity one" must not leave two live.
        for old in self._pending.values():
            self._expire(old)
            if old.status == "pending":
                old.status = "superseded"
                self._audit("action_superseded", pending_id=old.id, kind=old.kind)

        action = PendingAction(
            id=uuid.uuid4().hex[:10], kind=kind, params=clean, items=items, readback=readback, expires_at=self._clock() + PENDING_TTL_SECONDS
        )
        self._pending[action.id] = action
        self._audit("action_proposed", pending_id=action.id, kind=kind, params=clean, transcript=said[:200])
        return action

    async def _check_part(self, code: Any, quantity: Any):
        part = await self.cmms.get_part(str(code or ""))
        if part is None:
            raise GuardError("unknown_part", f"There is no part {code!r} in the CMMS. Check the part number.")
        try:
            qty = 1 if quantity in (None, "") else int(quantity)
        except (TypeError, ValueError):
            raise GuardError("bad_quantity", "The quantity must be a whole number.") from None
        if qty < 1:
            raise GuardError("bad_quantity", "The quantity must be at least 1.")
        if qty > part.quantity:
            raise GuardError("no_stock", f"Only {part.quantity:g} of {part.code} in stock, so {qty} cannot be reserved. A purchase request would be needed.")
        return part, qty

    async def _work_order(self, work_order_id: Any):
        try:
            return await self.cmms.get_work_order(int(work_order_id))
        except (TypeError, ValueError, CMMSError):
            raise GuardError("unknown_work_order", f"There is no work order {work_order_id!r}.") from None

    def get(self, pending_id: str) -> PendingAction:
        p = self._pending.get(pending_id)
        if p is None:
            raise GuardError("unknown_pending", "There is no such pending action. Propose it again.")
        self._expire(p)
        return p

    async def confirm(self, pending_id: str, said: str = "") -> dict[str, Any]:
        """Executes a proposed action. Safe to call twice: the second call returns the first result."""
        p = self.get(pending_id)
        if p.status == "executed":
            return p.result or {}
        if p.status == "executing":
            raise GuardError("in_progress", "That action is already being carried out.")
        if p.status == "expired":
            raise GuardError("expired", "That proposal has expired after three minutes. Propose it again and read it back.")
        if p.status in ("cancelled", "superseded"):
            raise GuardError(p.status, f"That proposal was {p.status}. Confirm the latest one, or propose again.")
        if p.kind not in ALLOWED[self.role]:
            raise GuardError("role", f"A {self.role} is not allowed to {p.kind.replace('_', ' ')}.")

        p.status = "executing"  # a concurrent second confirm must not write twice
        try:
            result = await self._execute(p)
        except CMMSError as e:
            p.status = "pending"
            self._audit("action_failed", pending_id=p.id, kind=p.kind, error=str(e)[:200])
            raise GuardError("cmms_error", f"The CMMS did not accept it: {e}") from e
        p.status, p.result = "executed", result
        self._audit("action_confirmed", pending_id=p.id, kind=p.kind, result=result, transcript=said[:200])
        return result

    async def _execute(self, p: PendingAction) -> dict[str, Any]:
        x = p.params
        if p.kind in ("create_work_order", "log_fault"):
            fault = x.get("fault_code")
            title = f"[{fault}] {x['asset_id']}: {x['summary'] or 'fault reported'}" if fault else f"{x['asset_id']}: {x['summary'] or 'fault reported'}"
            text = f"{x['summary'] or 'Fault reported.'}\nRaised by voice through PoochLo by {self.tech_id}."
            wo = await self.cmms.create_work_order(
                x["asset_id"], title, text, fault, COHORT_POOCHLO, priority="LOW" if p.kind == "log_fault" else "MEDIUM", raised_by=self.tech_id
            )
            result: dict[str, Any] = {"work_order_id": wo.id, "cmms_id": wo.extra.get("customId") or str(wo.id), "say_as": f"work order {number_of(wo)}", "url": wo.url, "asset_id": x["asset_id"]}
            summary = f"Work order {number_of(wo)} created for {x['asset_id']}"
            if x.get("part_code"):
                try:
                    part = await self.cmms.reserve_part(wo.id, x["part_code"], x["quantity"])
                    result["reserved"] = {"part_code": part.code, "quantity": x["quantity"], "stock_left": part.quantity}
                    summary += f"; {part.code} × {x['quantity']} reserved ({part.quantity:g} left in stock)"
                except CMMSError as e:
                    # The work order exists. Say exactly that, rather than pretend the whole action failed or succeeded.
                    result["reserve_error"] = str(e)
                    summary += f"; the part could NOT be reserved: {e}"
            result["summary"] = summary
            return result
        if p.kind == "reserve_part":
            part = await self.cmms.reserve_part(x["work_order_id"], x["part_code"], x["quantity"])
            wo = await self.cmms.get_work_order(x["work_order_id"])
            return {
                "work_order_id": wo.id, "cmms_id": wo.extra.get("customId") or str(wo.id), "url": wo.url,
                "reserved": {"part_code": part.code, "quantity": x["quantity"], "stock_left": part.quantity},
                "say_as": f"work order {number_of(wo)}",
                "summary": f"{part.code} × {x['quantity']} reserved on work order {number_of(wo)} ({part.quantity:g} left in stock)",
            }
        wo = await self.cmms.close_work_order(x["work_order_id"], x["resolution"])
        return {"work_order_id": wo.id, "cmms_id": wo.extra.get("customId") or str(wo.id), "say_as": f"work order {number_of(wo)}", "url": wo.url, "summary": f"Work order {number_of(wo)} closed"}

    def cancel(self, pending_id: str, reason: str = "user") -> PendingAction:
        p = self.get(pending_id)
        if p.status == "pending":
            p.status = "cancelled"
            self._audit("action_cancelled", pending_id=p.id, kind=p.kind, reason=reason)
        return p
