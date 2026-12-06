"""Writes to the CMMS, always in two steps: propose (nothing is written), then confirm after a spoken yes."""
from google.adk.tools import ToolContext

from ...policy.guard import PENDING_TTL_SECONDS, GuardError
from ...runtime import SessionRuntime, of


async def emit_executed(rt: SessionRuntime, pending_id: str, result: dict) -> None:
    if result.get("work_order_id"):
        rt.last_work_order_id = result["work_order_id"]
    event = {"type": "action_executed", "pendingId": pending_id, "cmmsId": str(result.get("cmms_id", "")), "summary": result.get("summary", "")}
    if result.get("url"):
        event["cmmsUrl"] = result["url"]
    await rt.emit(event)


async def propose_action(
    kind: str,
    asset_id: str = "",
    fault_code: str = "",
    summary: str = "",
    part_code: str = "",
    quantity: int = 1,
    work_order_id: int = 0,
    resolution: str = "",
    tool_context: ToolContext = None,
) -> dict:
    """Prepare a change in the maintenance system. This writes NOTHING. It returns a read-back to say aloud.

    After calling it: read the returned readback_text to the technician in their language, saying codes one
    character at a time, and wait for a clear yes. Only then call confirm_action. If they correct something
    ("no, quantity one"), call propose_action again with the change.

    Args:
        kind: "create_work_order" (optionally reserving a part with it), "reserve_part" (on an existing work
            order), "log_fault" (record a fault with no job yet) or "close_work_order".
        asset_id: Machine tag, for create_work_order and log_fault. Example "C2".
        fault_code: Fault code, for create_work_order and log_fault. Example "E-47".
        summary: A few words in English on the problem or the job. Example "cooling fan motor bearing worn".
        part_code: Part to reserve, if any. Example "BRG-6205".
        quantity: How many of the part. Default 1.
        work_order_id: The work order's number, for reserve_part and close_work_order.
        resolution: What was done, for close_work_order.
    """
    rt = of(tool_context)
    params = {"asset_id": asset_id, "fault_code": fault_code, "summary": summary, "part_code": part_code or None, "quantity": quantity,
              "work_order_id": work_order_id or None, "resolution": resolution}
    previous = rt.guard.pending()
    try:
        action = await rt.guard.propose(kind, lang=rt.lang, said=rt.last_user_text, **params)
    except GuardError as e:
        return {"ok": False, "error": e.code, "ui_summary": f"Refused: {e.code}", "speak_hint": str(e)}

    if previous is not None:
        await rt.emit({"type": "action_cancelled", "pendingId": previous.id, "reason": "superseded"})
    await rt.emit({"type": "action_proposed", "pendingId": action.id, "readback": action.readback, "items": action.items, "expiresInS": PENDING_TTL_SECONDS})
    rt.watch_expiry(action.id)
    return {
        "ok": True,
        "pending_id": action.id,
        "readback_text": action.readback,
        "nothing_written_yet": True,
        "ui_summary": "Proposed; nothing written yet",
        "speak_hint": "Read this back and ask for a yes. Do not call confirm_action until the technician clearly agrees.",
    }


async def confirm_action(pending_id: str, tool_context: ToolContext = None) -> dict:
    """Carry out a proposed action. Call this ONLY after the technician has clearly said yes to the read-back
    ("haan", "ho", "aamaa", "yes", "kar do").

    Args:
        pending_id: The pending_id returned by propose_action.
    """
    rt = of(tool_context)
    try:
        result = await rt.guard.confirm(pending_id, said=rt.last_user_text)
    except GuardError as e:
        if e.code in ("expired", "cancelled", "superseded"):
            await rt.emit({"type": "action_cancelled", "pendingId": pending_id, "reason": "expired" if e.code == "expired" else "superseded"})
        return {"ok": False, "error": e.code, "ui_summary": f"Refused: {e.code}", "speak_hint": str(e)}
    await emit_executed(rt, pending_id, result)
    return {"ok": True, **{k: v for k, v in result.items() if k != "url"}, "ui_summary": f"Executed: {result.get('cmms_id', '')}", "speak_hint": f"Done. {result.get('summary', '')}. Tell the technician in one short sentence."}


async def cancel_action(pending_id: str, tool_context: ToolContext = None) -> dict:
    """Drop a proposed action because the technician said no or changed their mind. Nothing is written.

    Args:
        pending_id: The pending_id returned by propose_action.
    """
    rt = of(tool_context)
    try:
        rt.guard.cancel(pending_id)
    except GuardError as e:
        return {"ok": False, "error": e.code, "speak_hint": str(e)}
    await rt.emit({"type": "action_cancelled", "pendingId": pending_id, "reason": "user"})
    return {"ok": True, "ui_summary": "Cancelled; nothing written", "speak_hint": "Cancelled. Nothing was written."}
