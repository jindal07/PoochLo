"""The controlled trial (spec §8.8): real people decide a fix for a scripted fault, with PoochLo or with
the paper materials, and every decision becomes a real, closed work order in Atlas.

Design: counterbalanced. Group A uses PoochLo on scenarios 1 to 4 and the manual on 5 to 8; group B the
reverse. If the chosen fix is not the root-cause fix, a scripted "fault returned" work order is created a
few simulated days later in the same attempt, so first-time fix for the trial cohorts is computed from
CMMS records exactly as for any other cohort.

Nothing here decides or invents a result: it records what a participant chose and how long they took.
A participant whose name starts with TEST is a pipeline self-test, kept in its own cohort and never counted.
"""
import json
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from ..cmms.base import COHORT_TRIAL_CONTROL, COHORT_TRIAL_POOCHLO, CMMSClient, CMMSError
from .store import now_ts

IST = ZoneInfo("Asia/Kolkata")
COHORT_SELFTEST = "trial_selftest"
_DATA = json.loads((Path(__file__).resolve().parents[3] / "data" / "trial" / "scenarios.json").read_text())
SCENARIOS = {s["id"]: s for s in _DATA["scenarios"]}
ORDER = [s["id"] for s in _DATA["scenarios"]]
REPEAT_AFTER_DAYS = _DATA["repeat_after_days"]


class TrialError(Exception):
    pass


def condition_for(group: str, scenario_id: str) -> str:
    """Counterbalancing: group A has PoochLo for the first half, group B for the second."""
    first_half = ORDER.index(scenario_id) < len(ORDER) // 2
    return "poochlo" if (group.upper() == "A") == first_half else "control"


def public_scenarios(group: str) -> list[dict]:
    """What a participant's screen may know: no hint of which option is right."""
    return [
        {"id": s["id"], "asset": s["asset"], "fault": s["fault"], "text": s["text"], "condition": condition_for(group, s["id"]),
         "options": [{"id": o["id"], "text": o["text"]} for o in s["options"]]}
        for s in _DATA["scenarios"]
    ]


async def record_attempt(cmms: CMMSClient, store, *, participant: str, consent: bool, group: str, scenario_id: str, option_id: str,
                         language: str, time_to_decision_s: float, lookups: int, turns: int) -> dict:
    participant = participant.strip()[:16]
    if not participant:
        raise TrialError("Participant initials are required.")
    if not consent:
        raise TrialError("The participant's consent is required before anything is recorded.")
    scenario = SCENARIOS.get(scenario_id)
    if scenario is None:
        raise TrialError(f"Unknown scenario {scenario_id}.")
    option = next((o for o in scenario["options"] if o["id"] == option_id), None)
    if option is None:
        raise TrialError(f"Unknown option {option_id} for scenario {scenario_id}.")
    if group.upper() not in ("A", "B"):
        raise TrialError("Group must be A or B.")

    is_test = participant.upper().startswith("TEST")
    # One answer per participant per scenario: a second one would let them change their mind after seeing more.
    if not is_test and getattr(store, "enabled", False):
        done = await store.query(
            "SELECT COUNT(*) AS n FROM `{ds}.trial_attempts` WHERE NOT is_test AND UPPER(TRIM(participant)) = @p AND scenario_id = @s",
            {"p": participant.upper(), "s": scenario_id},
        )
        if done and done[0]["n"]:
            raise TrialError(f"{participant} has already answered {scenario_id}. Only the first answer counts; go on to the next scenario.")
    condition = condition_for(group, scenario_id)
    cohort = COHORT_SELFTEST if is_test else (COHORT_TRIAL_POOCHLO if condition == "poochlo" else COHORT_TRIAL_CONTROL)
    attempt_id = uuid.uuid4().hex[:10]
    now = datetime.now(IST)
    row = {
        "attempt_id": attempt_id, "participant": participant, "consent": True, "participant_group": group.upper(), "scenario_id": scenario_id,
        "condition": condition, "language": language, "chosen_option": option_id, "chosen_kind": option["kind"],
        "correct_first_attempt": option["kind"] == "root", "time_to_decision_s": round(float(time_to_decision_s), 1),
        "lookups": int(lookups), "turns": int(turns), "work_order_id": None, "repeat_work_order_id": None, "wo_created_ok": False,
        "is_test": is_test, "ts": now_ts(),
    }

    # The decision, as a real work order: opened when the participant started, closed with what they chose.
    try:
        title = f"[{scenario['fault']}] {scenario['asset']}: trial {scenario_id}, {condition}"
        text = f"{scenario['text']}\nTrial attempt by participant {participant} ({'with PoochLo' if condition == 'poochlo' else 'control: manual and shift log'})."
        wo = await cmms.create_work_order(scenario["asset"], title, text, scenario["fault"], cohort, sim_opened=now - timedelta(seconds=float(time_to_decision_s)), chain=attempt_id)
        await cmms.close_work_order(wo.id, f"Chosen fix: {option['text']}", sim_closed=now)
        row["work_order_id"] = wo.id
        if option["kind"] != "root":
            # Scripted consequence, clearly labelled, a few simulated days on.
            back = now + timedelta(days=REPEAT_AFTER_DAYS[option["kind"]])
            rep = await cmms.create_work_order(
                scenario["asset"], f"[{scenario['fault']}] {scenario['asset']}: fault returned (scripted trial outcome)",
                f"SCRIPTED: the fault returns because the fix chosen in trial attempt {attempt_id} does not address the root cause. Not a real event.",
                scenario["fault"], cohort, sim_opened=back, chain=attempt_id, scripted=True,
            )
            await cmms.close_work_order(rep.id, "Scripted repeat failure for the trial; no work was done.", sim_closed=back + timedelta(minutes=1))
            row["repeat_work_order_id"] = rep.id
        row["wo_created_ok"] = True
    except CMMSError as e:
        row["wo_created_ok"] = False
        row["error"] = str(e)

    await store.append("trial_attempts", [{k: v for k, v in row.items() if k != "error"}])
    # The participant is not told whether they were right: it would teach them the later scenarios.
    return {"attempt_id": attempt_id, "recorded": True, "work_order_recorded": row["wo_created_ok"]}
