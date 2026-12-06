"""Read-only CMMS tools: the machine, its repair history, and part stock. All live from Atlas."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from google.adk.tools import ToolContext

from ...cmms.base import CMMSError, WorkOrder
from ...policy.guard import number_of
from ...rag.chunks import normalise_fault
from ...runtime import of

IST = ZoneInfo("Asia/Kolkata")


async def get_asset(asset_id: str, tool_context: ToolContext = None) -> dict:
    """Look up a machine in the CMMS by its tag.

    Args:
        asset_id: The machine's tag as printed on it, for example "C2", "CNC-3", "CV-L3" or "P4".
    """
    rt = of(tool_context)
    try:
        asset = await rt.cmms.get_asset(asset_id)
    except CMMSError as e:
        return {"error": str(e), "ui_summary": "CMMS did not answer", "speak_hint": "The maintenance system did not answer. Say so and try again in a moment."}
    if asset is None:
        known = ", ".join(a.code for a in await rt.cmms.list_assets())
        return {"found": False, "ui_summary": "No such machine", "speak_hint": f"There is no machine with tag {asset_id}. Known tags: {known}. Ask which one they mean."}
    await rt.note_asset(asset.code)
    return {"found": True, "asset_id": asset.code, "name": asset.name, "model": asset.model, "status": asset.status, "location": asset.location,
            "ui_summary": f"{asset.code}: {asset.model}", "speak_hint": f"{asset.code} is the {asset.name}, model {asset.model}."}


def _repeated(w: WorkOrder, history: list[WorkOrder]) -> bool:
    """True if the same fault came back on this machine within 7 days of this work order being closed."""
    if w.closed_at is None:
        return False
    return any(o is not w and o.fault_code == w.fault_code and o.opened_at and timedelta(0) < o.opened_at - w.closed_at <= timedelta(days=7) for o in history)


async def get_asset_history(asset_id: str, fault_code: str = "", days: int = 60, tool_context: ToolContext = None) -> dict:
    """Get a machine's recent work orders from the CMMS: what went wrong, what was done, and whether it lasted.

    Use it when a fault has come back ("phir aa gaya", "again"), or when asked what was done before.

    Args:
        asset_id: The machine's tag, for example "C2".
        fault_code: Only this fault code, for example "E-47". Leave empty for all faults.
        days: How far back to look. Default 60.
    """
    rt = of(tool_context)
    fault = (normalise_fault(fault_code) or [fault_code.strip().upper()])[0] if fault_code.strip() else None
    await rt.note_asset(asset_id, fault)
    now = datetime.now(IST)
    try:
        history = await rt.cmms.list_work_orders(asset_id, since=now - timedelta(days=max(1, min(int(days), 365))))
    except CMMSError as e:
        return {"error": str(e), "ui_summary": "CMMS did not answer", "speak_hint": "The maintenance system did not answer. Say so and try again in a moment."}
    if fault:
        history = [w for w in history if w.fault_code == fault]
    if not history:
        return {"asset_id": asset_id.upper(), "fault_code": fault, "count": 0, "work_orders": [], "ui_summary": "No work orders",
                "speak_hint": f"No work orders for {fault or 'any fault'} on {asset_id.upper()} in the last {days} days."}

    def row(w: WorkOrder) -> dict:
        opened = w.opened_at.astimezone(IST) if w.opened_at else None
        return {
            "work_order_id": w.id,
            "number": number_of(w),
            "raised_by": w.raised_by,
            "fault_code": w.fault_code,
            "date": opened.strftime("%d %b") if opened else None,
            "days_ago": (now.date() - opened.date()).days if opened else None,
            "status": w.status,
            "what_was_done": w.feedback,
            "fault_returned_within_7_days": _repeated(w, history),
        }

    rows = [row(w) for w in history][-6:]
    out: dict = {"asset_id": asset_id.upper(), "fault_code": fault, "count": len(history), "work_orders": rows, "source": "Atlas CMMS, live"}
    if any(w.simulated for w in history):
        out["note"] = "This history is seeded demo data with simulated dates."

    still_open = [r for r in rows if r["status"] != "COMPLETE"]
    if still_open:
        out["open_work_orders"] = [{"work_order_id": r["work_order_id"], "number": r["number"], "raised_by": r["raised_by"]} for r in still_open]
    last = rows[-1]
    hint = f"{len(history)} work orders. The last was {last['days_ago']} days ago: {last['what_was_done']}"
    lasting = next((r for r in reversed(rows[:-1]) if r["status"] == "COMPLETE" and not r["fault_returned_within_7_days"]), None)
    if fault and len(history) >= 2 and lasting:
        out["insight"] = f"The fix that lasted was on {lasting['date']}: {lasting['what_was_done']}"
        hint += f" The fix that lasted before was on {lasting['date']}: {lasting['what_was_done']}"
    out["ui_summary"] = f"{len(history)} work orders, last {last['days_ago']} days ago"
    out["speak_hint"] = hint + " Tell the technician briefly, then search the manual for what to check."
    return out


async def check_part_stock(part_code: str, tool_context: ToolContext = None) -> dict:
    """Check live stock of a spare part in the store.

    Args:
        part_code: The part number, for example "BRG-6205" or "OF-75".
    """
    rt = of(tool_context)
    try:
        part = await rt.cmms.get_part(part_code)
    except CMMSError as e:
        return {"error": str(e), "ui_summary": "CMMS did not answer", "speak_hint": "The maintenance system did not answer. Say so and try again in a moment."}
    if part is None:
        known = ", ".join(p.code for p in await rt.cmms.list_parts())
        return {"found": False, "ui_summary": "No such part", "speak_hint": f"There is no part {part_code} in the store list. Known parts: {known}. Check the number with the technician."}
    in_stock = part.quantity >= 1
    return {
        "found": True, "part_code": part.code, "name": part.name, "quantity": part.quantity, "in_stock": in_stock, "source": "Atlas CMMS, live",
        "ui_summary": f"{part.quantity:g} in stock" if in_stock else "Out of stock",
        "speak_hint": f"{part.quantity:g} of {part.code} in the store." if in_stock
        else f"{part.code} is not in stock. Say so. It cannot be reserved; the supervisor has to raise a purchase request.",
    }
