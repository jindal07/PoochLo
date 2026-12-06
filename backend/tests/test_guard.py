import asyncio

import pytest

from app.cmms.fake import FakeCMMS
from app.policy.guard import LOTO_VALID_SECONDS, PENDING_TTL_SECONDS, GuardError, PolicyGuard, spell


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def cmms():
    c = FakeCMMS()
    c.add_asset("C1", "Compressor 1", "Arkon AC-75")
    c.add_asset("C2", "Compressor 2", "Arkon AC-75")
    c.add_part("BRG-6205", "Bearing", 3, 1)
    c.add_part("OF-75", "Oil filter", 0, 1)
    return c


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def guard(cmms, clock):
    return PolicyGuard("s1", "ravi", "technician", cmms, clock=clock)


# ───────────── lockout-tagout gate ─────────────


def test_hazardous_text_is_withheld_until_loto_is_confirmed(guard):
    assert guard.may_read([], ["C1", "C2"], None)  # ordinary sections are always readable
    assert not guard.may_read(["electrical"], ["C1", "C2"], "C2")
    guard.confirm_loto("C2", True, said="haan LOTO ho gaya")
    assert guard.may_read(["electrical"], ["C1", "C2"], "C2")


def test_loto_is_per_asset(guard):
    guard.confirm_loto("C2", True)
    assert not guard.may_read(["electrical"], ["C1", "C2"], "C1")  # locking out C2 does not unlock work on C1
    assert not guard.may_read(["electrical"], ["C1", "C2"], None)  # no machine named: stay locked
    assert not guard.may_read(["electrical"], ["CNC-3"], "C2")  # a different machine's procedure


def test_loto_expires_after_four_hours(guard, clock):
    guard.confirm_loto("c2", True)
    clock.t += LOTO_VALID_SECONDS - 1
    assert guard.loto_ok("C2")
    clock.t += 2
    assert not guard.loto_ok("C2")
    assert not guard.may_read(["pressure"], ["C2"], "C2")


def test_a_no_withdraws_loto(guard):
    guard.confirm_loto("C2", True)
    guard.confirm_loto("C2", False)
    assert not guard.loto_ok("C2")


# ───────────── two-phase writes ─────────────


async def test_propose_writes_nothing(guard, cmms):
    p = await guard.propose("create_work_order", lang="hi", asset_id="C2", fault_code="E-47", summary="fan bearing", part_code="BRG-6205", quantity=2)
    assert cmms.work_orders == {} and (await cmms.get_part("BRG-6205")).quantity == 3
    assert p.readback == "C2 के लिए work order, fault E-4-7, और BRG-6-2-0-5 के 2 piece reserve।"
    assert [i["detail"] for i in p.items] == ["C2 · E-47 · fan bearing", "BRG-6205 × 2"]


async def test_confirm_executes_once_and_is_idempotent(guard, cmms):
    p = await guard.propose("create_work_order", asset_id="C2", fault_code="E-47", summary="fan bearing", part_code="BRG-6205", quantity=1)
    first = await guard.confirm(p.id)
    again = await guard.confirm(p.id)
    assert first == again and len(cmms.work_orders) == 1
    assert (await cmms.get_part("BRG-6205")).quantity == 2  # reserved once, not twice
    wo = cmms.work_orders[first["work_order_id"]]
    assert wo.cohort == "poochlo" and wo.fault_code == "E-47" and wo.raised_by == "ravi"


async def test_concurrent_confirms_write_once(guard, cmms):
    p = await guard.propose("create_work_order", asset_id="C2", fault_code="E-47", summary="x")
    results = await asyncio.gather(guard.confirm(p.id), guard.confirm(p.id), return_exceptions=True)
    assert len(cmms.work_orders) == 1
    assert sum(isinstance(r, dict) for r in results) >= 1


async def test_proposal_expires_after_three_minutes(guard, cmms, clock):
    p = await guard.propose("create_work_order", asset_id="C2", fault_code="E-47", summary="x")
    clock.t += PENDING_TTL_SECONDS + 1
    with pytest.raises(GuardError) as e:
        await guard.confirm(p.id)
    assert e.value.code == "expired" and cmms.work_orders == {}
    assert guard.pending() is None


async def test_a_correction_supersedes_the_earlier_proposal(guard, cmms):
    two = await guard.propose("create_work_order", asset_id="C2", fault_code="E-47", summary="x", part_code="BRG-6205", quantity=2)
    one = await guard.propose("create_work_order", asset_id="C2", fault_code="E-47", summary="x", part_code="BRG-6205", quantity=1)
    with pytest.raises(GuardError) as e:
        await guard.confirm(two.id)
    assert e.value.code == "superseded"
    await guard.confirm(one.id)
    assert (await cmms.get_part("BRG-6205")).quantity == 2


async def test_cancelled_proposal_cannot_be_confirmed(guard, cmms):
    p = await guard.propose("create_work_order", asset_id="C2", fault_code="E-47", summary="x")
    guard.cancel(p.id)
    with pytest.raises(GuardError) as e:
        await guard.confirm(p.id)
    assert e.value.code == "cancelled" and cmms.work_orders == {}


async def test_unknown_pending_id(guard):
    with pytest.raises(GuardError) as e:
        await guard.confirm("nope")
    assert e.value.code == "unknown_pending"


# ───────────── validation at proposal time ─────────────


@pytest.mark.parametrize(
    "params,code",
    [
        ({"asset_id": "C9", "fault_code": "E-47"}, "unknown_asset"),
        ({"asset_id": "C2", "part_code": "XYZ-1", "quantity": 1}, "unknown_part"),
        ({"asset_id": "C2", "part_code": "OF-75", "quantity": 1}, "no_stock"),
        ({"asset_id": "C2", "part_code": "BRG-6205", "quantity": 4}, "no_stock"),
        ({"asset_id": "C2", "part_code": "BRG-6205", "quantity": 0}, "bad_quantity"),
        ({"asset_id": "C2", "part_code": "BRG-6205", "quantity": "many"}, "bad_quantity"),
    ],
)
async def test_bad_proposals_are_refused_before_any_readback(guard, cmms, params, code):
    with pytest.raises(GuardError) as e:
        await guard.propose("create_work_order", **params)
    assert e.value.code == code and cmms.work_orders == {} and guard.pending() is None


async def test_unknown_and_unavailable_kinds(guard):
    with pytest.raises(GuardError) as e:
        await guard.propose("delete_everything")
    assert e.value.code == "unknown_kind"
    with pytest.raises(GuardError) as e:
        await guard.propose("escalate", summary="help")
    assert e.value.code == "not_available"


# ───────────── roles ─────────────


async def test_technician_closes_only_their_own_work_order(cmms, clock):
    ravi = PolicyGuard("s1", "ravi", "technician", cmms, clock=clock)
    suresh = PolicyGuard("s2", "suresh", "technician", cmms, clock=clock)
    meena = PolicyGuard("s3", "meena", "supervisor", cmms, clock=clock)
    wo_id = (await ravi.confirm((await ravi.propose("create_work_order", asset_id="C2", fault_code="E-47", summary="x")).id))["work_order_id"]

    with pytest.raises(GuardError) as e:
        await suresh.propose("close_work_order", work_order_id=wo_id, resolution="done")
    assert e.value.code == "not_own"
    with pytest.raises(GuardError) as e:
        await ravi.propose("close_work_order", work_order_id=wo_id, resolution="")
    assert e.value.code == "no_resolution"

    await ravi.confirm((await ravi.propose("close_work_order", work_order_id=wo_id, resolution="Replaced bearing")).id)
    assert cmms.work_orders[wo_id].status == "COMPLETE"
    with pytest.raises(GuardError) as e:
        await meena.propose("close_work_order", work_order_id=wo_id, resolution="again")
    assert e.value.code == "already_closed"


async def test_supervisor_may_close_someone_elses(cmms, clock):
    ravi = PolicyGuard("s1", "ravi", "technician", cmms, clock=clock)
    meena = PolicyGuard("s3", "meena", "supervisor", cmms, clock=clock)
    wo_id = (await ravi.confirm((await ravi.propose("log_fault", asset_id="C1", fault_code="E-12", summary="low oil pressure")).id))["work_order_id"]
    await meena.confirm((await meena.propose("close_work_order", work_order_id=wo_id, resolution="Filter replaced")).id)
    assert cmms.work_orders[wo_id].status == "COMPLETE"


def test_unknown_role_gets_technician_rights(cmms):
    assert PolicyGuard("s", "x", "admin'; drop", cmms).role == "technician"


# ───────────── audit and read-back ─────────────


async def test_every_step_is_audited(guard):
    guard.confirm_loto("C2", True, said="haan")
    p = await guard.propose("create_work_order", asset_id="C2", fault_code="E-47", summary="x", said="work order bana do")
    q = await guard.propose("create_work_order", asset_id="C2", fault_code="E-47", summary="y")
    guard.cancel(q.id)
    r = await guard.propose("create_work_order", asset_id="C2", fault_code="E-47", summary="z")
    await guard.confirm(r.id, said="haan")
    events = [e["event"] for e in guard.audit_log]
    assert events == ["loto_confirmed", "action_proposed", "action_superseded", "action_proposed", "action_cancelled", "action_proposed", "action_confirmed"]
    assert all(e["session_id"] == "s1" and e["tech_id"] == "ravi" for e in guard.audit_log)
    assert guard.audit_log[1]["transcript"] == "work order bana do" and p.status == "superseded"


def test_codes_are_spelled_for_read_back():
    assert spell("E-47") == "E-4-7" and spell("BRG-6205") == "BRG-6-2-0-5" and spell("SL-P4") == "SL-P4" and spell("C2") == "C2"


@pytest.mark.parametrize("lang,expected", [("en", "Work order for C2, fault E-4-7, and reserve 1 of BRG-6-2-0-5."), ("mr", "C2 साठी work order, fault E-4-7, आणि BRG-6-2-0-5 चे 1 piece reserve."), ("ta", "C2-க்கு work order, fault E-4-7, BRG-6-2-0-5 1 piece reserve."), ("hinglish", "C2 के लिए work order, fault E-4-7, और BRG-6-2-0-5 के 1 piece reserve।")])
async def test_read_back_follows_the_technicians_language(guard, lang, expected):
    p = await guard.propose("create_work_order", lang=lang, asset_id="c2", fault_code="e-47", summary="x", part_code="brg-6205", quantity=1)
    assert p.readback == expected
