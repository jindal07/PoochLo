from types import SimpleNamespace

import pytest

from app import runtime
from app.agent.tools import capture
from app.cmms.base import COHORT_POOCHLO
from app.cmms.fake import FakeCMMS
from app.fixnotes import FixNote, FixNoteStore
from app.policy.guard import PolicyGuard


class MemoryIndex:
    def __init__(self):
        self.chunks = {}

    async def add(self, chunk):
        self.chunks[chunk.id] = chunk


def note(**kw):
    base = dict(id="fixnote-7", work_order_id=7, work_order_number="WO000007", asset_id="C2", fault_code="E-47", cause="Fan motor bearing worn",
                action="Replaced BRG-6205 on M2B", parts=["BRG-6205 × 1"], minutes=45, tip="Spin the fan by hand first", author="ravi", language="hi",
                transcript="बेयरिंग घिस गया था, बदल दिया", date="2026-12-06")
    return FixNote(**{**base, **kw})


def test_comment_round_trip_keeps_every_field():
    n = note()
    text = n.to_comment()
    assert text.startswith("FIX NOTE, pending supervisor approval (from ravi's debrief)\nCause: Fan motor bearing worn")
    back = FixNote.from_comment(text, comment_id=3)
    assert back == FixNote(**{**n.__dict__, "comment_id": 3})


def test_ordinary_comments_are_not_fix_notes():
    assert FixNote.from_comment("Just a comment", 1) is None
    assert FixNote.from_comment("— poochlo-fixnote: {not json", 1) is None
    assert FixNote.from_comment(None, 1) is None


def test_chunk_carries_the_unverified_flag():
    c = note().to_chunk()
    assert c.doc_type == "fix_note" and not c.approved and c.asset_ids == ["C2"] and c.fault_codes == ["E-47"] and c.sender == "ravi"
    assert "Spin the fan by hand first" in c.text and "बेयरिंग घिस गया था" in c.text
    assert note(status="approved").to_chunk().approved


@pytest.fixture
async def world():
    cmms = FakeCMMS()
    cmms.add_asset("C2", "Compressor 2", "Arkon AC-75")
    wo = await cmms.create_work_order("C2", "[E-47] C2: bearing", "text", "E-47", COHORT_POOCHLO, raised_by="ravi")
    index = MemoryIndex()
    store = FixNoteStore(cmms, index)
    return SimpleNamespace(cmms=cmms, wo=wo, index=index, store=store)


async def test_save_writes_a_comment_and_indexes_the_note(world):
    n = await world.store.save(note(id="fixnote-1", work_order_id=world.wo.id))
    comments = await world.cmms.list_comments(world.wo.id)
    assert len(comments) == 1 and comments[0].id == n.comment_id and "pending supervisor approval" in comments[0].text
    assert not world.index.chunks["fixnote-1"].approved


async def test_approve_updates_the_same_comment_and_the_index(world):
    await world.store.save(note(id="fixnote-1", work_order_id=world.wo.id))
    approved = await world.store.approve("fixnote-1", by="meena")
    comments = await world.cmms.list_comments(world.wo.id)
    assert approved.status == "approved" and len(comments) == 1 and comments[0].text.startswith("FIX NOTE, approved by meena")
    assert world.index.chunks["fixnote-1"].approved


async def test_notes_are_read_back_from_the_cmms_after_a_restart(world):
    await world.store.save(note(id="fixnote-1", work_order_id=world.wo.id))
    await world.store.approve("fixnote-1", by="meena")
    await world.cmms.add_comment(world.wo.id, "an ordinary comment")
    fresh_index = MemoryIndex()
    fresh = FixNoteStore(world.cmms, fresh_index)  # as after a gateway restart
    assert await fresh.load() == 1
    assert fresh.list()[0].approved_by == "meena" and fresh_index.chunks["fixnote-1"].approved


@pytest.fixture
async def session(world, monkeypatch):
    events = []

    async def emit(ev):
        events.append(ev)

    rt = runtime.SessionRuntime("sess", "ravi", "technician", world.cmms, PolicyGuard("sess", "ravi", "technician", world.cmms), emit, lang="hi")
    runtime.register(rt)
    monkeypatch.setattr(runtime, "fix_notes", world.store)
    yield SimpleNamespace(tool=SimpleNamespace(session=SimpleNamespace(id="sess")), rt=rt, events=events, **world.__dict__)
    runtime.unregister("sess")


async def test_debrief_builds_the_note_from_the_transcript(session, monkeypatch):
    async def fake_extract(transcript, context):
        assert "पैंतालीस मिनट" in transcript and "C2" in context
        return {"cause": "Cooling fan motor bearing worn", "action": "Replaced BRG-6205", "parts": ["BRG-6205 × 1"], "minutes": 45, "tip": ""}

    monkeypatch.setattr(capture, "extract", fake_extract)
    started = await capture.start_debrief(session.wo.id, tool_context=session.tool)
    assert started["ok"] and session.events[-1] == {"type": "debrief", "state": "started", "workOrderId": str(session.wo.id), "seconds": 20}

    session.rt.debrief_said.append("बेयरिंग घिस गया था। BRG-6205 बदला, पैंतालीस मिनट लगे।")
    saved = await capture.save_fix_note(tip="Listen to the fan before cleaning fins", tool_context=session.tool)
    assert saved["ok"] and saved["built_from"].startswith("transcript")
    stored = session.store.notes[f"fixnote-{session.wo.id}"]
    assert stored.cause == "Cooling fan motor bearing worn" and stored.minutes == 45 and stored.author == "ravi"
    assert stored.tip == "Listen to the fan before cleaning fins"  # the transcript gave no tip, so the voice model's is kept
    assert stored.transcript.startswith("बेयरिंग घिस गया था")
    assert session.events[-1]["type"] == "debrief" and session.events[-1]["note"]["status"] == "pending_approval"
    assert session.rt.guard.audit_log[-1]["event"] == "fix_note_saved"


async def test_debrief_survives_a_failed_extraction(session, monkeypatch):
    async def broken(transcript, context):
        raise RuntimeError("quota")

    monkeypatch.setattr(capture, "extract", broken)
    await capture.start_debrief(session.wo.id, tool_context=session.tool)
    session.rt.debrief_said.append("bearing badal diya")
    saved = await capture.save_fix_note(cause="Bearing worn", action="Replaced bearing", minutes=40, tool_context=session.tool)
    assert saved["ok"] and "voice model" in saved["built_from"] and session.store.notes[f"fixnote-{session.wo.id}"].minutes == 40


async def test_nothing_is_saved_without_a_cause_or_action(session, monkeypatch):
    async def empty(transcript, context):
        return {"cause": "", "action": "", "parts": [], "minutes": 0, "tip": ""}

    monkeypatch.setattr(capture, "extract", empty)
    await capture.start_debrief(session.wo.id, tool_context=session.tool)
    session.rt.debrief_said.append("hmm")
    assert not (await capture.save_fix_note(tool_context=session.tool))["ok"] and session.store.notes == {}


async def test_debrief_needs_a_work_order(session):
    assert not (await capture.start_debrief(0, tool_context=session.tool))["ok"]
    assert not (await capture.start_debrief(999, tool_context=session.tool))["ok"]


async def test_camera_reading_is_shown_and_unknown_tags_are_refused(session):
    ok = await capture.report_camera_reading("c2", "E 47", tool_context=session.tool)
    assert ok["ok"] and {"type": "camera_read", "assetId": "C2", "faultCode": "E-47"} in session.events
    assert "sahi?" in ok["speak_hint"]
    bad = await capture.report_camera_reading("C9", "E-47", tool_context=session.tool)
    assert not bad["ok"] and "not a known machine" in bad["speak_hint"]
