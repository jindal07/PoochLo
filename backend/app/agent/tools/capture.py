"""Debrief capture and camera readings.

The debrief turns what the technician says when the job is done into a structured fix note. The note is
built from the transcript of their own words (structured by Gemini Flash), not from the voice model's
paraphrase, and is stored on the work order in Atlas and in the retrieval index as unverified.
"""
import logging

from google.adk.tools import ToolContext

from ... import runtime
from ...cmms.base import CMMSError
from ...fixnotes import FixNote, extract, new_note_id, today
from ...policy.guard import number_of
from ...rag.chunks import normalise_fault
from ...runtime import of

log = logging.getLogger("poochlo.capture")
DEBRIEF_SECONDS = 20


async def _work_order(rt, work_order_id: int):
    ref = work_order_id or rt.debrief_work_order or rt.last_work_order_id
    if not ref:
        return None
    try:
        return await rt.cmms.get_work_order(int(ref))
    except (CMMSError, TypeError, ValueError):
        return None


async def start_debrief(work_order_id: int = 0, tool_context: ToolContext = None) -> dict:
    """Start the short debrief when the technician says the job is done ("kaam ho gaya", "ho gaya", "done").

    After calling it, ask in ONE line: what was the cause, what did you do, how long did it take, and any
    tip for the next person. Then listen. When they have answered, call save_fix_note.

    Args:
        work_order_id: The work order's numeric id (work_order_id from get_asset_history or from the action
            you executed). Leave 0 to use the work order raised earlier in this conversation.
    """
    rt = of(tool_context)
    wo = await _work_order(rt, work_order_id)
    if wo is None:
        return {"ok": False, "ui_summary": "No work order to debrief",
                "speak_hint": "You do not know which work order this is. Ask which machine, call get_asset_history to find the open work order, then call start_debrief with its work_order_id."}
    rt.debrief_work_order, rt.debrief_said = wo.id, []
    await rt.note_asset(wo.asset_code, wo.fault_code)
    await rt.emit({"type": "debrief", "state": "started", "workOrderId": wo.extra.get("customId") or str(wo.id), "seconds": DEBRIEF_SECONDS})
    return {"ok": True, "work_order_id": wo.id, "say_as": f"work order {number_of(wo)}", "asset_id": wo.asset_code, "fault_code": wo.fault_code,
            "ui_summary": f"Debrief started for {wo.extra.get('customId') or wo.id}",
            "speak_hint": "Ask in one line: what was the cause, what did you do, how long did it take, and any tip for the next person?"}


async def save_fix_note(work_order_id: int = 0, cause: str = "", action: str = "", minutes: int = 0, tip: str = "", language: str = "", tool_context: ToolContext = None) -> dict:
    """Save the technician's debrief as a fix note on the work order. Call it once they have described the job.

    The note is built from the recording of what they said. Pass what you understood as well, in English,
    in case the transcript is unclear.

    Args:
        work_order_id: The work order's numeric id. Leave 0 to use the one from start_debrief.
        cause: The root cause, as you understood it.
        action: What was done.
        minutes: How long it took, in minutes.
        tip: Their tip for the next person, if any.
        language: The language they spoke: "hi", "mr", "ta", "en" or "hinglish".
    """
    rt = of(tool_context)
    wo = await _work_order(rt, work_order_id)
    if wo is None:
        return {"ok": False, "ui_summary": "No work order to attach the note to", "speak_hint": "Ask which work order this was for, then call start_debrief."}
    said = " ".join(rt.debrief_said).strip() or rt.last_user_text
    hints = {"cause": cause.strip(), "action": action.strip(), "parts": [], "minutes": max(0, int(minutes or 0)), "tip": tip.strip()}

    fields, source = hints, "voice model (transcript could not be structured)"
    if said:
        try:
            got = await extract(said, f"{wo.asset_code}, fault {wo.fault_code or 'not recorded'}, work order '{wo.title}'")
            # Flash works from the transcript; where it found nothing, fall back to what the voice model understood.
            fields = {k: got[k] or hints[k] for k in hints}
            source = "transcript, structured by Gemini Flash"
        except Exception as e:  # network, quota, malformed JSON: keep the technician's note anyway
            log.warning("fix-note extraction failed, using the voice model's fields: %s", e)
    if not (fields["cause"] or fields["action"]):
        return {"ok": False, "ui_summary": "Nothing to save yet", "speak_hint": "You did not get the cause or what was done. Ask again in one line, then call save_fix_note."}

    note = FixNote(
        id=new_note_id(wo.id), work_order_id=wo.id, work_order_number=wo.extra.get("customId"), asset_id=wo.asset_code or "",
        fault_code=wo.fault_code or (normalise_fault(said) or [None])[0], cause=fields["cause"], action=fields["action"], parts=fields["parts"],
        minutes=fields["minutes"], tip=fields["tip"], author=rt.tech_id, language=rt.lang or language or "en", transcript=said, date=today(),
    )
    try:
        note = await runtime.fix_notes.save(note)
    except CMMSError as e:
        return {"ok": False, "error": str(e), "ui_summary": "CMMS did not accept the note", "speak_hint": "The note could not be saved in the maintenance system. Say so and try once more."}
    rt.guard._audit("fix_note_saved", note_id=note.id, work_order_id=wo.id, source=source, transcript=said[:200])
    rt.debrief_work_order, rt.debrief_said = None, []
    await rt.emit({"type": "debrief", "state": "saved", "note": note.to_client()})
    return {"ok": True, "note_id": note.id, "work_order_id": wo.id, "status": "pending_approval", "built_from": source,
            "saved": {"cause": note.cause, "action": note.action, "parts": note.parts, "minutes": note.minutes, "tip": note.tip},
            "ui_summary": "Fix note saved, pending approval",
            "speak_hint": "Say the note is saved and the supervisor will approve it. Then offer to close the work order: if they agree, call propose_action with kind close_work_order, this work_order_id, and the action as the resolution."}


async def report_camera_reading(asset_id: str, fault_code: str = "", tool_context: ToolContext = None) -> dict:
    """Report a machine tag or an error code you can read in the camera image. Call it as soon as you read one.

    Then say what you read and ask the technician to confirm it before acting on it.

    Args:
        asset_id: The machine tag you can read, for example "C2". Only what is actually printed.
        fault_code: The error code shown, for example "E-47". Empty if none is visible.
    """
    rt = of(tool_context)
    asset = await rt.cmms.get_asset(asset_id)
    if asset is None:
        known = ", ".join(a.code for a in await rt.cmms.list_assets())
        return {"ok": False, "ui_summary": f"Unknown tag {asset_id}", "speak_hint": f"That tag is not a known machine ({known}). Say what you can read and ask them to hold the camera steady or tell you the machine."}
    fault = (normalise_fault(fault_code) or [fault_code.strip().upper()])[0] if fault_code.strip() else None
    await rt.note_asset(asset.code, fault)
    event = {"type": "camera_read", "assetId": asset.code}
    if fault:
        event["faultCode"] = fault
    await rt.emit(event)
    return {"ok": True, "asset_id": asset.code, "fault_code": fault, "ui_summary": f"Read {asset.code}{' · ' + fault if fault else ''} from the camera",
            "speak_hint": f"Say what you see and ask them to confirm, for example '{asset.code} pe {fault or 'yeh machine'} dikh raha hai, sahi?'. Wait for their yes before looking anything up."}
