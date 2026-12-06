"""Shift handover (spec §8.7, P1): what the outgoing shift leaves for the technician coming on.

Read-only. Work orders and stock come live from Atlas; fix notes come from the debriefs saved on those
work orders. `build_handover` is a pure function so the rules can be unit-tested without a session.
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from google.adk.tools import ToolContext

from ... import runtime
from ...cmms.base import COHORT_POOCHLO, COHORT_SEED, CMMSError, Part, WorkOrder
from ...fixnotes import FixNote
from ...policy.guard import number_of
from ...runtime import of
from .knowledge import _source

IST = ZoneInfo("Asia/Kolkata")
# Work orders from the plant itself. Trial work orders are decisions in an exercise, not events on the line.
PLANT_COHORTS = (COHORT_POOCHLO, COHORT_SEED)
REPEAT_WINDOW = timedelta(days=7)
MAX_ROWS = 6


def _at(dt: datetime | None) -> datetime | None:
    """Dates from seeded history may carry no timezone; they were written as plant time."""
    if dt is None:
        return None
    return dt.replace(tzinfo=IST) if dt.tzinfo is None else dt.astimezone(IST)


def _row(w: WorkOrder, now: datetime) -> dict:
    opened, closed = _at(w.opened_at), _at(w.closed_at)
    row = {
        "work_order_id": w.id, "number": number_of(w), "asset_id": w.asset_code, "fault_code": w.fault_code, "title": w.title,
        "raised_by": w.raised_by, "status": w.status,
        "opened": opened.strftime("%d %b %H:%M") if opened else None,
        "hours_open": round((now - opened).total_seconds() / 3600, 1) if opened and closed is None else None,
    }
    if closed:
        row["closed"] = closed.strftime("%d %b %H:%M")
        row["what_was_done"] = w.feedback
    return {k: v for k, v in row.items() if v is not None}


def build_handover(work_orders: list[WorkOrder], notes: list[FixNote], parts: list[Part], now: datetime, hours: int) -> tuple[dict, list[FixNote]]:
    """The briefing as the tool returns it, and the fix notes it drew on."""
    since = now - timedelta(hours=hours)
    plant = [w for w in work_orders if w.cohort in PLANT_COHORTS and not w.scripted]

    def in_shift(dt: datetime | None) -> bool:
        dt = _at(dt)
        return dt is not None and since <= dt <= now

    still_open = sorted((w for w in plant if w.closed_at is None and w.status != "COMPLETE"), key=lambda w: _at(w.opened_at) or now)
    closed = sorted((w for w in plant if in_shift(w.closed_at)), key=lambda w: _at(w.closed_at))

    # A fault raised this shift that had been "fixed" on the same machine in the week before: the earlier fix did not hold.
    came_back = []
    for w in plant:
        if not in_shift(w.opened_at) or not w.fault_code:
            continue
        opened = _at(w.opened_at)
        earlier = [o for o in plant if o is not w and o.asset_code == w.asset_code and o.fault_code == w.fault_code and o.closed_at
                   and timedelta(0) < opened - _at(o.closed_at) <= REPEAT_WINDOW]
        if earlier:
            last = max(earlier, key=lambda o: _at(o.closed_at))
            came_back.append({
                "asset_id": w.asset_code, "fault_code": w.fault_code, "number": number_of(w),
                "previous_fix": last.feedback, "previous_fix_on": _at(last.closed_at).strftime("%d %b"), "previous_number": number_of(last),
            })

    by_id = {w.id: w for w in plant}
    new_notes = [n for n in notes if n.date and n.date >= since.date().isoformat() and n.work_order_id in by_id]
    note_rows = [{
        "work_order": n.work_order_number or str(n.work_order_id), "asset_id": n.asset_id, "fault_code": n.fault_code, "by": n.author,
        "cause": n.cause, "action": n.action, "minutes": n.minutes, "tip": n.tip,
        "approved": n.approved, **({} if n.approved else {"unverified": "Not yet approved by the supervisor. Say so."}),
    } for n in new_notes]

    out_of_stock = [p.code for p in parts if p.quantity < 1]
    low = [{"part_code": p.code, "quantity": p.quantity} for p in parts if 1 <= p.quantity <= p.min_quantity]

    out: dict = {
        "window_hours": hours, "from": since.strftime("%d %b %H:%M"), "to": now.strftime("%d %b %H:%M"),
        "still_open": [_row(w, now) for w in still_open][:MAX_ROWS], "closed_this_shift": [_row(w, now) for w in closed][-MAX_ROWS:],
        "faults_that_came_back": came_back, "new_fix_notes": note_rows, "out_of_stock": out_of_stock, "low_stock": low,
        "counts": {"still_open": len(still_open), "closed": len(closed), "came_back": len(came_back), "fix_notes": len(note_rows), "out_of_stock": len(out_of_stock)},
        "source": "Atlas CMMS, live",
    }
    if any(w.simulated for w in still_open + closed):
        out["note"] = "Some of these work orders are seeded demo data with simulated dates."

    quiet = not (still_open or closed or came_back or note_rows)
    plural = lambda n, one, many: f"{n} {one if n == 1 else many}"
    bits = [plural(len(still_open), "job still open", "jobs still open"), plural(len(closed), "job closed", "jobs closed")]
    if came_back:
        bits.append(plural(len(came_back), "fault that came back", "faults that came back"))
    if note_rows:
        bits.append(plural(len(note_rows), "new fix note", "new fix notes"))
    if out_of_stock:
        bits.append("out of stock: " + ", ".join(out_of_stock))
    out["ui_summary"] = "Quiet shift" if quiet else " · ".join(bits[:4])
    if quiet:
        stock = f" Still mention that {', '.join(out_of_stock)} is out of stock." if out_of_stock else ""
        out["speak_hint"] = f"Nothing was raised, closed or noted in the last {hours} hours, and no job is open. Say that plainly.{stock}"
    else:
        out["speak_hint"] = (
            f"Last {hours} hours: " + ", ".join(bits) + ". Brief them in this order: jobs still open (machine, fault, who raised it), then what was closed "
            "and how, then any fault that came back, then fix notes (whose note, the cause, the tip, and whether it is approved). "
            "At most five short sentences. Then ask whether they want the details of any one job."
        )
    return out, new_notes


async def shift_handover(hours: int = 12, tool_context: ToolContext = None) -> dict:
    """Brief the technician coming on shift: jobs still open, jobs closed and how, faults that came back,
    new fix notes from debriefs, and parts that are out of stock. Line 3, live from the CMMS.

    Use it when asked what happened in the last shift or for a handover ("pichhli shift mein kya hua",
    "handover do", "kal raat kya hua", "what did the last shift do").

    Args:
        hours: How far back to look. Default 12, one shift. Use 24 for "since yesterday".
    """
    rt = of(tool_context)
    hours = max(1, min(int(hours or 12), 72))
    try:
        work_orders = await rt.cmms.list_all_work_orders()
        parts = await rt.cmms.list_parts()
    except CMMSError as e:
        return {"error": str(e), "ui_summary": "CMMS did not answer", "speak_hint": "The maintenance system did not answer. Say so and try again in a moment."}
    notes = runtime.fix_notes.list() if runtime.fix_notes else []
    out, new_notes = build_handover(work_orders, notes, parts, datetime.now(IST), hours)
    # The fix notes the briefing draws on are shown as sources, like any other document the agent cites.
    if new_notes:
        await rt.emit({"type": "sources", "turnId": "", "sources": [_source(n.to_chunk(), True) for n in new_notes]})
    return out
