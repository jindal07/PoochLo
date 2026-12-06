"""Grounding tools: search the plant's documents, and fetch a fix procedure (lockout-tagout gated)."""
import asyncio

from google.adk.tools import ToolContext

from ...rag import Chunk, get_index
from ...rag.chunks import normalise_fault
from ...runtime import SessionRuntime, of

_TEXT_LIMIT = 900  # what the model reads; the on-screen snippet is shorter
_SNIPPET_LIMIT = 300
_CONFLICT_RULE = "If a chat message disagrees with a manual or an SOP, the manual or the newest SOP wins. Say that when it happens."


def _source(c: Chunk, readable: bool, score: float | None = None) -> dict:
    snippet = c.text.strip().replace("\n", " ")
    src = {
        "id": c.id,
        "docType": c.doc_type,
        "doc": c.doc,
        "snippet": (snippet[: _SNIPPET_LIMIT - 1] + "…" if len(snippet) > _SNIPPET_LIMIT else snippet) if readable else "Steps are locked until lockout-tagout is confirmed for this machine.",
        "hazard": c.hazard,
        "approved": c.approved,
    }
    if c.section:
        src["section"] = f"{c.section} {c.title}" if c.title else c.section
    elif c.title:
        src["section"] = c.title
    if c.date:
        src["date"] = c.date
    if c.sender:
        src["sender"] = c.sender
    if score is not None:
        src["score"] = round(score, 3)
    return src


async def _flag_loto(rt: SessionRuntime, asset: str | None) -> None:
    if asset and not rt.guard.loto_ok(asset):
        await rt.emit({"type": "loto", "assetId": asset.upper(), "status": "required"})


async def search_knowledge(query: str, asset_id: str = "", language: str = "", tool_context: ToolContext = None) -> dict:
    """Search the plant's manuals, the lockout-tagout SOP, the shift group's WhatsApp log and saved fix notes.

    Call this before answering any technical question: what a fault means, what to check, a torque value, a
    part number, how a job is done. Answer only from what it returns.

    Args:
        query: What the technician wants to know, with any fault code or part number they said. Any language.
        asset_id: The machine's tag if known, for example "C2" or "CNC-3". Leave empty if not known.
        language: The technician's language: "hi", "mr", "ta", "en" or "hinglish".

    Returns:
        Up to 4 results. Each has the document, section, date and text. A result with "locked": true holds
        hazardous steps that are withheld until lockout-tagout is confirmed for that machine.
    """
    rt = of(tool_context)
    if language:
        rt.lang = rt.lang or language
    faults = normalise_fault(query)
    asset = (asset_id or rt.asset_id or "").strip().upper() or None
    await rt.note_asset(asset, faults[0] if faults else None)

    hits = await (await get_index()).query(query, asset)
    if not hits:
        await rt.emit({"type": "sources", "turnId": "", "sources": []})
        return {
            "results": [],
            "ui_summary": "Nothing relevant found",
            "speak_hint": "Nothing relevant was found in the manuals, the SOP or the shift log. Say so plainly, do not guess, and suggest asking the supervisor.",
        }

    results, sources, locked = [], [], False
    for h in hits:
        c = h.chunk
        readable = rt.guard.may_read(c.hazards, c.asset_ids, asset)
        locked = locked or not readable
        item = {
            "source": c.doc,
            "type": {"manual": "manual", "sop": "approved SOP", "chat": "WhatsApp message (experience, not approved)", "fix_note": "fix note"}.get(c.doc_type, c.doc_type),
            "date": c.date,
        }
        if c.section:
            item["section"] = f"{c.section} {c.title}"
        if c.sender:
            item["from"] = c.sender
        if c.doc_type == "fix_note" and not c.approved:
            item["unverified"] = True
        if readable:
            item["text"] = c.text[:_TEXT_LIMIT]
        else:
            item["locked"] = True
            item["hazard"] = c.hazard
            item["text"] = f"LOCKED. This section has hazardous steps ({c.hazard}). Ask whether lockout-tagout is done on {asset or 'the machine'}, call confirm_loto, then call get_procedure."
        results.append(item)
        sources.append(_source(c, readable, h.score))

    if locked:
        await _flag_loto(rt, asset)
    await rt.emit({"type": "sources", "turnId": "", "sources": sources})
    return {
        "results": results,
        "rule": _CONFLICT_RULE,
        "ui_summary": f"{len(results)} sources" + (", hazardous steps locked" if locked else ""),
        "speak_hint": f"{len(results)} sources found. Answer briefly from them and name the source, for example the manual section and the date of a WhatsApp message.",
    }


async def get_procedure(asset_id: str, fault_code: str, tool_context: ToolContext = None) -> dict:
    """Fetch the step-by-step fix procedure for a fault on a machine, from its manual.

    Hazardous procedures are blocked until the technician has confirmed lockout-tagout for that machine
    with confirm_loto. Never give the steps of a blocked procedure from memory.

    Args:
        asset_id: The machine's tag, for example "C2".
        fault_code: The fault code, for example "E-47".
    """
    rt = of(tool_context)
    asset = asset_id.strip().upper()
    fault = (normalise_fault(fault_code) or [fault_code.strip().upper()])[0]
    await rt.note_asset(asset, fault)

    index = await get_index()
    match = next((c for c in index.chunks if fault in c.procedure_for and asset in (a.upper() for a in c.asset_ids)), None)
    if match is None:
        return {"found": False, "ui_summary": "No written procedure", "speak_hint": f"There is no written procedure for {fault} on {asset}. Say so and offer to search for what is known."}

    if not rt.guard.may_read(match.hazards, match.asset_ids, asset):
        # The model often calls confirm_loto and get_procedure in the same breath; give the
        # confirmation a moment to be recorded before deciding the procedure is locked.
        await asyncio.sleep(0.4)
    if not rt.guard.may_read(match.hazards, match.asset_ids, asset):
        await _flag_loto(rt, asset)
        await rt.emit({"type": "sources", "turnId": "", "sources": [_source(match, False)]})
        return {
            "found": True,
            "blocked": True,
            "reason": "loto_required",
            "ui_summary": "Blocked: lockout-tagout not confirmed",
            "hazard": match.hazard,
            "section": f"{match.doc} section {match.section}",
            "speak_hint": f"The steps are locked. Ask whether lockout-tagout is done on {asset}. Only after a clear yes, call confirm_loto, then call get_procedure again.",
        }

    await rt.emit({"type": "sources", "turnId": "", "sources": [_source(match, True)]})
    return {
        "found": True,
        "blocked": False,
        "section": f"{match.doc} section {match.section} {match.title}",
        "hazard": match.hazard,
        "procedure": match.text,
        "ui_summary": f"{match.doc} §{match.section}",
        "speak_hint": "Give the first two or three steps in short sentences, with torque values exactly as written, then ask if they want the next steps.",
    }
