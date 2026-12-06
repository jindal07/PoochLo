"""Lockout-tagout confirmation. The guard, not the model, decides what this unlocks."""
from google.adk.tools import ToolContext

from ...runtime import of


async def confirm_loto(asset_id: str, confirmed: bool, tool_context: ToolContext = None) -> dict:
    """Record the technician's own spoken answer about lockout-tagout on a machine.

    Call it with confirmed=true only when the technician has clearly said the machine is isolated, locked
    and tagged. Never assume it. Call it with confirmed=false if they say it is not done.

    Args:
        asset_id: The machine's tag, for example "C2".
        confirmed: True if they said lockout-tagout is done, false if not.
    """
    rt = of(tool_context)
    asset = asset_id.strip().upper()
    if await rt.cmms.get_asset(asset) is None:
        return {"ok": False, "speak_hint": f"There is no machine with tag {asset_id}. Ask which machine they have locked out."}
    rt.guard.confirm_loto(asset, bool(confirmed), said=rt.last_user_text)
    await rt.note_asset(asset)
    if confirmed:
        await rt.emit({"type": "loto", "assetId": asset, "status": "confirmed"})
        return {"ok": True, "asset_id": asset, "loto": "confirmed", "valid_for_hours": 4, "ui_summary": f"LOTO confirmed for {asset}",
                "speak_hint": "Recorded. Now call get_procedure for the steps."}
    await rt.emit({"type": "loto", "assetId": asset, "status": "required"})
    return {"ok": True, "asset_id": asset, "loto": "not_done", "ui_summary": f"LOTO not done on {asset}",
            "speak_hint": "Do not give hazardous steps. Tell them to do lockout-tagout first; you can read the lockout steps from the SOP if they ask."}
