"""The agent's tools, with the fake CMMS and the real document chunks (no network: retrieval is stubbed)."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import runtime
from app.agent.tools import actions, cmms as cmms_tools, knowledge, safety
from app.cmms.fake import FakeCMMS
from app.policy.guard import PolicyGuard
from app.rag.chunks import load_corpus
from app.rag.index import Hit

CHUNKS = load_corpus(Path(__file__).resolve().parents[2] / "data")
BY_ID = {c.id: c for c in CHUNKS}


class StubIndex:
    chunks = CHUNKS

    def __init__(self, ids):
        self.ids = ids

    async def query(self, text, asset_id=None, k=4):
        return [Hit(BY_ID[i], 0.9) for i in self.ids]


@pytest.fixture
def ctx(monkeypatch):
    cmms = FakeCMMS()
    cmms.add_asset("C1", "Screw air compressor No. 1", "Arkon AC-75")
    cmms.add_asset("C2", "Screw air compressor No. 2", "Arkon AC-75")
    cmms.add_part("BRG-6205", "Bearing", 3, 1)
    cmms.add_part("OF-75", "Oil filter", 0, 1)
    events = []

    async def emit(ev):
        events.append(ev)

    rt = runtime.SessionRuntime("sess", "ravi", "technician", cmms, PolicyGuard("sess", "ravi", "technician", cmms), emit, lang="hi")
    runtime.register(rt)

    def use(*ids):
        async def get_index():
            return StubIndex(list(ids))

        monkeypatch.setattr(knowledge, "get_index", get_index)

    use("arkon_ac75_manual#6.2", "arkon_ac75_manual#7.1", "wa#2026-11-14T08:10")
    yield SimpleNamespace(tool=SimpleNamespace(session=SimpleNamespace(id="sess")), rt=rt, cmms=cmms, events=events, use=use)
    runtime.unregister("sess")


def kinds(events):
    return [e["type"] for e in events]


async def test_search_withholds_hazardous_steps_until_loto(ctx):
    out = await knowledge.search_knowledge("E-47 phir aa gaya", asset_id="C2", tool_context=ctx.tool)
    by_section = {r.get("section", r.get("from")): r for r in out["results"]}
    locked = by_section["7.1 Replacing a cooling fan motor bearing (M2A or M2B)"]
    assert locked["locked"] and "45 N·m" not in locked["text"] and "set screw" not in locked["text"]
    assert "spin each fan by hand" in by_section["6.2 E-47 Discharge over-temperature"]["text"]  # diagnosis is not locked
    # The technician's screen is told, and the source chip carries no procedure text either.
    assert {"type": "loto", "assetId": "C2", "status": "required"} in ctx.events
    chip = next(s for e in ctx.events if e["type"] == "sources" for s in e["sources"] if s["id"] == "arkon_ac75_manual#7.1")
    assert chip["snippet"].startswith("Steps are locked") and chip["hazard"] == "electrical"

    await safety.confirm_loto("C2", True, tool_context=ctx.tool)
    out = await knowledge.search_knowledge("E-47 phir aa gaya", asset_id="C2", tool_context=ctx.tool)
    unlocked = next(r for r in out["results"] if r.get("section", "").startswith("7.1"))
    assert "locked" not in unlocked and "45 N·m" in unlocked["text"]


async def test_get_procedure_is_blocked_then_allowed(ctx):
    blocked = await knowledge.get_procedure("C2", "E 47", tool_context=ctx.tool)
    assert blocked["blocked"] and blocked["reason"] == "loto_required" and "procedure" not in blocked
    await safety.confirm_loto("C2", True, tool_context=ctx.tool)
    ok = await knowledge.get_procedure("C2", "E-47", tool_context=ctx.tool)
    assert not ok["blocked"] and "Tighten the M10 mounting bolts to 45 N·m" in ok["procedure"]
    # LOTO on C2 does not open the same procedure for C1.
    assert (await knowledge.get_procedure("C1", "E-47", tool_context=ctx.tool))["blocked"]


async def test_loto_no_keeps_it_locked_and_unknown_machine_is_refused(ctx):
    assert not (await safety.confirm_loto("C7", True, tool_context=ctx.tool))["ok"]
    await safety.confirm_loto("C2", False, tool_context=ctx.tool)
    assert (await knowledge.get_procedure("C2", "E-47", tool_context=ctx.tool))["blocked"]


async def test_nothing_found_says_so(ctx):
    ctx.use()
    out = await knowledge.search_knowledge("forklift ka tyre", tool_context=ctx.tool)
    assert out["results"] == [] and "do not guess" in out["speak_hint"]


async def test_asset_context_is_shown_on_screen(ctx):
    await knowledge.search_knowledge("E47 kya hai", asset_id="c2", tool_context=ctx.tool)
    assert {"type": "asset", "assetId": "C2", "name": "Arkon AC-75", "faultCode": "E-47"} in ctx.events


async def test_stock_check_and_out_of_stock(ctx):
    assert (await cmms_tools.check_part_stock("brg-6205", tool_context=ctx.tool))["quantity"] == 3
    out = await cmms_tools.check_part_stock("OF-75", tool_context=ctx.tool)
    assert out["in_stock"] is False and "cannot be reserved" in out["speak_hint"]
    assert (await cmms_tools.check_part_stock("XX-1", tool_context=ctx.tool))["found"] is False


async def test_propose_correct_confirm_through_the_tools(ctx):
    first = await actions.propose_action("create_work_order", asset_id="C2", fault_code="E-47", summary="fan bearing", part_code="BRG-6205", quantity=2, tool_context=ctx.tool)
    assert first["ok"] and first["nothing_written_yet"] and ctx.cmms.work_orders == {}
    second = await actions.propose_action("create_work_order", asset_id="C2", fault_code="E-47", summary="fan bearing", part_code="BRG-6205", quantity=1, tool_context=ctx.tool)
    assert kinds(ctx.events)[-3:] == ["asset", "action_cancelled", "action_proposed"] or kinds(ctx.events)[-2:] == ["action_cancelled", "action_proposed"]
    assert ctx.events[-1]["readback"] == "C2 के लिए work order, fault E-4-7, और BRG-6-2-0-5 के 1 piece reserve।"

    stale = await actions.confirm_action(first["pending_id"], tool_context=ctx.tool)
    assert not stale["ok"] and stale["error"] == "superseded" and ctx.cmms.work_orders == {}

    done = await actions.confirm_action(second["pending_id"], tool_context=ctx.tool)
    assert done["ok"] and len(ctx.cmms.work_orders) == 1 and (await ctx.cmms.get_part("BRG-6205")).quantity == 2
    assert ctx.events[-1]["type"] == "action_executed" and ctx.events[-1]["pendingId"] == second["pending_id"]


async def test_out_of_stock_part_cannot_even_be_proposed(ctx):
    out = await actions.propose_action("create_work_order", asset_id="C1", fault_code="E-12", summary="oil filter", part_code="OF-75", quantity=1, tool_context=ctx.tool)
    assert not out["ok"] and out["error"] == "no_stock"
    assert "action_proposed" not in kinds(ctx.events)


async def test_cancel_writes_nothing(ctx):
    p = await actions.propose_action("log_fault", asset_id="C1", fault_code="E-31", summary="belt noise", tool_context=ctx.tool)
    assert (await actions.cancel_action(p["pending_id"], tool_context=ctx.tool))["ok"]
    assert ctx.events[-1] == {"type": "action_cancelled", "pendingId": p["pending_id"], "reason": "user"}
    assert not (await actions.confirm_action(p["pending_id"], tool_context=ctx.tool))["ok"] and ctx.cmms.work_orders == {}


async def test_a_relevant_fix_note_always_gets_a_result_slot():
    """Chat messages about the same incident must not crowd a fix note out (found by the Stage G gate)."""
    from app.rag.chunks import Chunk
    from app.rag.index import LocalIndex

    index = LocalIndex(Path("."), Path("."))
    make = lambda i, kind: Chunk(id=i, doc_type=kind, doc=kind, text="x", fault_codes=["E-47"], asset_ids=["C2"], approved=kind != "fix_note")
    index.chunks = [make("m1", "manual"), make("m2", "manual"), make("c1", "chat"), make("c2", "chat"), make("c3", "chat"), make("n1", "fix_note")]
    scores = {"m1": 0.80, "m2": 0.75, "c1": 0.95, "c2": 0.93, "c3": 0.91, "n1": 0.70}
    index._vectors = {i: [s] for i, s in scores.items()}

    async def embed(texts, task):
        return [[1.0]]

    index._embed = embed
    got = [h.chunk.id for h in await index.query("anything")]
    assert got == ["m1", "m2", "n1", "c1"]


# ───────────── shift handover ─────────────

from datetime import datetime, timedelta  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

from app.agent.tools import handover  # noqa: E402
from app.cmms.base import Part, WorkOrder  # noqa: E402
from app.fixnotes import FixNote  # noqa: E402

NOW = datetime(2026, 12, 6, 6, 0, tzinfo=ZoneInfo("Asia/Kolkata"))  # the morning shift coming on


def _wo(id, asset, fault, opened_h_ago, closed_h_ago=None, cohort="poochlo", feedback=None, raised_by="ravi", scripted=False):
    return WorkOrder(
        id=id, title=f"[{fault}] {asset}", status="COMPLETE" if closed_h_ago is not None else "OPEN", asset_code=asset, cohort=cohort, fault_code=fault,
        feedback=feedback, raised_by=raised_by, scripted=scripted, created_at=NOW - timedelta(hours=opened_h_ago),
        completed_on=None if closed_h_ago is None else NOW - timedelta(hours=closed_h_ago), extra={"customId": f"WO{id:06d}"},
    )


def _note(wo_id, date, approved=False):
    return FixNote(id=f"fixnote-{wo_id}", work_order_id=wo_id, asset_id="C2", cause="Fan motor bearing worn", action="Replaced BRG-6205", minutes=45,
                   tip="Spin the fan by hand first", author="ravi", fault_code="E-47", status="approved" if approved else "pending_approval", date=date,
                   work_order_number=f"WO{wo_id:06d}")


PARTS = [Part(1, "BRG-6205", "Bearing", 3, 1), Part(2, "OF-75", "Oil filter", 0, 1), Part(3, "BLT-A42", "Belt", 1, 1)]


def test_handover_sorts_the_shift_into_open_closed_and_notes():
    orders = [
        _wo(1, "C2", "E-47", opened_h_ago=5, closed_h_ago=3, feedback="Replaced fan motor bearing"),   # raised and closed this shift
        _wo(2, "CV-L3", "OL-2", opened_h_ago=2, raised_by="meena"),                                      # raised this shift, still open
        _wo(3, "P4", "SEAL", opened_h_ago=40),                                                           # carried over from an earlier shift, still open
        _wo(4, "CNC-3", "SP-21", opened_h_ago=60, closed_h_ago=30, feedback="Reset drive"),              # closed before this shift: not in the briefing
        _wo(5, "C1", "E-12", opened_h_ago=3, closed_h_ago=1, cohort="poochlo_trial"),                    # a trial decision, not a plant event
    ]
    out, used = handover.build_handover(orders, [_note(1, "2026-12-06"), _note(4, "2026-12-01")], PARTS, NOW, hours=12)
    assert [r["work_order_id"] for r in out["still_open"]] == [3, 2]          # oldest first
    assert out["still_open"][0]["hours_open"] == 40.0 and out["still_open"][1]["raised_by"] == "meena"
    assert [r["work_order_id"] for r in out["closed_this_shift"]] == [1]
    assert out["closed_this_shift"][0]["what_was_done"] == "Replaced fan motor bearing"
    assert [n["work_order"] for n in out["new_fix_notes"]] == ["WO000001"] and [n.id for n in used] == ["fixnote-1"]
    assert out["new_fix_notes"][0]["approved"] is False and "unverified" in out["new_fix_notes"][0]
    assert out["out_of_stock"] == ["OF-75"] and out["low_stock"] == [{"part_code": "BLT-A42", "quantity": 1}]
    assert out["counts"] == {"still_open": 2, "closed": 1, "came_back": 0, "fix_notes": 1, "out_of_stock": 1}
    assert "2 jobs still open" in out["speak_hint"] and "1 job closed" in out["speak_hint"]


def test_handover_flags_a_fault_that_came_back_within_a_week():
    orders = [
        _wo(1, "C2", "E-47", opened_h_ago=100, closed_h_ago=96, feedback="Cleaned cooler fins"),  # the quick fix, four days ago
        _wo(2, "C2", "E-47", opened_h_ago=2),                                                       # back again this shift
        _wo(3, "C1", "E-47", opened_h_ago=100, closed_h_ago=96, feedback="Cleaned cooler fins"),  # same fault, other machine: not a repeat
        _wo(4, "CV-L3", "OL-2", opened_h_ago=24 * 20, closed_h_ago=24 * 19),                        # same machine as below, but longer than a week ago
        _wo(5, "CV-L3", "OL-2", opened_h_ago=1),
        _wo(6, "C2", "E-47", opened_h_ago=50, closed_h_ago=49, scripted=True),                      # a scripted trial repeat never counts
    ]
    out, _ = handover.build_handover(orders, [], PARTS, NOW, hours=12)
    assert out["faults_that_came_back"] == [{
        "asset_id": "C2", "fault_code": "E-47", "number": handover.number_of(orders[1]), "previous_fix": "Cleaned cooler fins",
        "previous_fix_on": "02 Dec", "previous_number": handover.number_of(orders[0]),
    }]
    assert "1 fault that came back" in out["speak_hint"]


def test_handover_of_a_quiet_shift_says_so():
    out, used = handover.build_handover([_wo(1, "C2", "E-47", opened_h_ago=60, closed_h_ago=30)], [_note(1, "2026-12-01")], PARTS, NOW, hours=12)
    assert out["ui_summary"] == "Quiet shift" and out["still_open"] == [] and out["closed_this_shift"] == [] and used == []
    assert "Nothing was raised" in out["speak_hint"] and "OF-75" in out["speak_hint"]


async def test_handover_tool_reads_the_cmms_and_shows_fix_notes_as_sources(ctx, monkeypatch):
    wo = await ctx.cmms.create_work_order("C2", "[E-47] C2", "", "E-47", "poochlo", raised_by="ravi")
    await ctx.cmms.close_work_order(wo.id, "Replaced fan motor bearing")
    await ctx.cmms.create_work_order("C1", "[E-12] C1", "", "E-12", "poochlo", raised_by="meena")
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
    note = _note(wo.id, today)
    monkeypatch.setattr(runtime, "fix_notes", SimpleNamespace(list=lambda: [note]))
    out = await handover.shift_handover(tool_context=ctx.tool)
    assert out["counts"]["still_open"] == 1 and out["counts"]["closed"] == 1 and out["counts"]["fix_notes"] == 1
    chips = [s for e in ctx.events if e["type"] == "sources" for s in e["sources"]]
    assert [c["id"] for c in chips] == [note.id] and chips[0]["docType"] == "fix_note" and chips[0]["approved"] is False
