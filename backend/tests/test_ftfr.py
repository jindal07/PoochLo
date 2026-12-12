from datetime import datetime, timedelta, timezone

from app.cmms.base import WorkOrder
from app.metrics.ftfr import by_cohort, judge

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
_id = iter(range(1, 10_000))


def wo(asset, fault, opened_days_ago, cohort="seed_simulated", closed=True, minutes=30, chain=None):
    opened = NOW - timedelta(days=opened_days_ago)
    return WorkOrder(
        id=next(_id), title="t", status="COMPLETE" if closed else "OPEN", asset_code=asset, fault_code=fault, cohort=cohort,
        sim_opened=opened, sim_closed=opened + timedelta(minutes=minutes) if closed else None, chain=chain,
    )


def status(orders):
    return [j.status for j in judge(orders, NOW)]


def test_a_fix_that_holds_for_seven_days_is_first_time_fixed():
    assert status([wo("C2", "E-47", 20)]) == ["first_time_fixed"]


def test_same_fault_on_the_same_machine_within_seven_days_is_a_repeat():
    quick, root = wo("C2", "E-47", 30), wo("C2", "E-47", 26)
    j = judge([quick, root], NOW)
    assert [x.status for x in j] == ["repeated", "first_time_fixed"] and j[0].repeated_by == root.id


def test_boundary_is_seven_days_inclusive():
    first = wo("C2", "E-47", 30, minutes=0)
    assert status([first, wo("C2", "E-47", 23, minutes=0)]) == ["repeated", "first_time_fixed"]  # exactly 7 days later
    assert status([first, wo("C2", "E-47", 22.9, minutes=0)]) == ["first_time_fixed", "first_time_fixed"]  # just over


def test_another_fault_or_another_machine_is_not_a_repeat():
    assert status([wo("C2", "E-47", 30), wo("C2", "E-12", 28)]) == ["first_time_fixed"] * 2
    assert status([wo("C2", "E-47", 30), wo("C1", "E-47", 28)]) == ["first_time_fixed"] * 2
    assert status([wo("c2", "E-47", 30), wo("C2", "E-47", 28)])[0] == "repeated"  # tags compare without case


def test_recently_closed_work_cannot_be_judged_yet():
    assert status([wo("C2", "E-47", 4)]) == ["pending"]
    # ...unless it has already failed.
    assert status([wo("C2", "E-47", 4), wo("C2", "E-47", 1)]) == ["repeated", "pending"]


def test_open_and_non_corrective_work_orders_are_left_out():
    assert status([wo("C2", "E-47", 20, closed=False), wo("C2", None, 20)]) == ["open", "not_corrective"]
    assert by_cohort(judge([wo("C2", "E-47", 20, closed=False), wo("C2", None, 20)], NOW)) == []


def test_an_open_repeat_still_counts_against_the_first_fix():
    assert status([wo("C2", "E-47", 20), wo("C2", "E-47", 18, closed=False)]) == ["repeated", "open"]


def test_a_real_repeat_counts_against_seeded_history_across_cohorts():
    seeded, voice = wo("C2", "E-47", 12), wo("C2", "E-47", 9, cohort="poochlo")
    assert status([seeded, voice]) == ["repeated", "first_time_fixed"]


def test_trial_attempts_do_not_count_against_each_other_or_against_the_plant():
    plant = wo("C2", "E-47", 2)
    a = wo("C2", "E-47", 0.5, cohort="poochlo_trial", chain="a1")
    b = wo("C2", "E-47", 0.4, cohort="control_trial", chain="b1")
    assert status([plant, a, b]) == ["pending", "first_time_fixed", "first_time_fixed"]


def test_a_trial_quick_fix_is_marked_by_its_own_scripted_repeat_only():
    quick = wo("C2", "E-47", 0.5, cohort="control_trial", chain="b1")
    scripted = WorkOrder(id=next(_id), title="scripted repeat", status="COMPLETE", asset_code="C2", fault_code="E-47", cohort="control_trial", chain="b1",
                         scripted=True, sim_opened=quick.closed_at + timedelta(days=4), sim_closed=quick.closed_at + timedelta(days=4, minutes=1))
    other = wo("C2", "E-47", 0.5, cohort="control_trial", chain="b2")
    judged = judge([quick, scripted, other], NOW)
    j = {x.work_order_id: x.status for x in judged}
    assert j[quick.id] == "repeated" and j[other.id] == "first_time_fixed" and j[scripted.id] == "scripted"
    # The scripted record is evidence against the quick fix, not a repair of its own: 1 fixed of 2 decisions, not 2 of 3.
    rate = by_cohort(judged)[0]
    assert (rate.first_time_fixed, rate.judged, rate.closed) == (1, 2, 2)


def test_rate_by_cohort_counts_only_what_can_be_judged():
    orders = [wo("C2", "E-47", 30), wo("C2", "E-47", 26), wo("C1", "E-12", 20), wo("P4", "SEAL", 3), wo("C1", "E-31", 15, cohort="poochlo")]
    rates = {c.cohort: c for c in by_cohort(judge(orders, NOW))}
    seed = rates["seed_simulated"]
    assert (seed.closed, seed.judged, seed.first_time_fixed, seed.pending) == (4, 3, 2, 1) and abs(seed.rate - 2 / 3) < 1e-9
    assert rates["poochlo"].rate == 1.0


def test_no_judged_work_gives_no_rate_rather_than_zero_or_one():
    c = by_cohort(judge([wo("C2", "E-47", 2)], NOW))[0]
    assert c.judged == 0 and c.rate is None


async def test_a_second_answer_to_the_same_scenario_is_refused():
    import pytest
    from app.cmms.fake import FakeCMMS
    from app.metrics import trial

    class Store:
        enabled = True

        def __init__(self, answered):
            self.answered = answered
            self.rows = []

        async def query(self, sql, params=None):
            return [{"n": 1 if (params["p"], params["s"]) in self.answered else 0}]

        async def append(self, table, rows):
            self.rows += rows

    cmms = FakeCMMS()
    for code in ("C1", "C2", "CNC-3", "CV-L3", "P4"):
        cmms.add_asset(code, code)
    store = Store({("AK", "S1")})
    args = dict(consent=True, group="A", option_id="c", language="hi", time_to_decision_s=30, lookups=1, turns=1)
    with pytest.raises(trial.TrialError, match="already answered S1"):
        await trial.record_attempt(cmms, store, participant=" ak ", scenario_id="S1", **args)
    assert store.rows == [] and not cmms.work_orders  # nothing written for the refused answer
    await trial.record_attempt(cmms, store, participant="AK", scenario_id="S2", **{**args, "option_id": "b"})
    await trial.record_attempt(cmms, store, participant="TEST1", scenario_id="S1", **args)  # practice runs may repeat
    assert [r["scenario_id"] for r in store.rows] == ["S2", "S1"]
