"""Checks the trial pipeline end to end with two fake participants, then removes every trace.

    uv run python scripts/trial_selftest.py [--keep]

Participants named TEST-* go to their own cohort (`trial_selftest`) and are flagged `is_test`, so they can
never be counted as trial results. This proves the plumbing: scenario delivery, counterbalancing, the
work orders in Atlas, the scripted repeat, first-time-fix judging, BigQuery rows, and that the public
summary ignores them.
"""
import asyncio
import json
import os
import sys
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT.parent / ".env")

from app.cmms.atlas import AtlasClient  # noqa: E402
from app.metrics import trial  # noqa: E402
from app.metrics.ftfr import by_cohort, judge  # noqa: E402
from app.metrics.store import build_store  # noqa: E402

HTTP = "http://127.0.0.1:8080"


def call(path, body=None):
    req = urllib.request.Request(HTTP + path, method="POST" if body is not None else "GET",
                                 data=json.dumps(body).encode() if body is not None else None, headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


async def main():
    from datetime import datetime, timezone

    atlas = AtlasClient(os.environ["ATLAS_BASE_URL"], os.environ["ATLAS_USER"], os.environ["ATLAS_PASSWORD"])
    store = build_store()
    checks = {}
    # A fixed pattern of choices: which KIND each fake participant picks per scenario.
    plan = {"TEST-A": ["root", "quick", "root", "wrong", "root", "root", "quick", "root"], "TEST-B": ["quick", "root", "root", "root", "wrong", "quick", "root", "root"]}
    expect_root = sum(k == "root" for p in plan.values() for k in p)
    attempts = []
    try:
        for who, kinds in plan.items():
            group = who[-1]
            status, body = call(f"/api/trial/scenarios?group={group}")
            checks[f"scenarios for group {group}: 8, no answer leaked"] = status == 200 and len(body["scenarios"]) == 8 and all(set(o) == {"id", "text"} for s in body["scenarios"] for o in s["options"])
            conds = [s["condition"] for s in body["scenarios"]]
            checks[f"group {group} is counterbalanced 4/4"] = conds.count("poochlo") == 4 and conds == ([("poochlo" if group == "A" else "control")] * 4 + [("control" if group == "A" else "poochlo")] * 4)
            for s, kind in zip(body["scenarios"], kinds):
                option = next(o["id"] for o in trial.SCENARIOS[s["id"]]["options"] if o["kind"] == kind)
                st, res = call("/api/trial/attempts", {"participant": who, "consent": True, "group": group, "scenario_id": s["id"], "option_id": option,
                                                        "language": "hi", "time_to_decision_s": 42.5, "lookups": 2, "turns": 1})
                attempts.append((who, s["id"], kind, st, res))
        checks["all 16 attempts accepted and their work orders recorded"] = all(st == 200 and r.get("work_order_recorded") for *_, st, r in attempts)
        checks["the reply never says whether the choice was right"] = all("correct" not in json.dumps(r).lower() and "kind" not in r for *_, r in attempts)

        st, _ = call("/api/trial/attempts", {"participant": "TEST-A", "consent": False, "group": "A", "scenario_id": "S1", "option_id": "a", "time_to_decision_s": 1})
        checks["an attempt without consent is refused"] = st == 400

        mine = [w for w in await atlas.list_all_work_orders() if w.cohort == trial.COHORT_SELFTEST]
        repeats = [w for w in mine if w.scripted]
        checks[f"Atlas has 16 decision work orders and {16 - expect_root} scripted repeats, all closed"] = len(mine) - len(repeats) == 16 and len(repeats) == 16 - expect_root and all(w.status == "COMPLETE" for w in mine)
        checks["every one carries its attempt ID and simulated dates"] = all(w.chain and w.sim_opened and w.sim_closed for w in mine)
        rate = next(c for c in by_cohort(judge(mine, datetime.now(timezone.utc))) if c.cohort == trial.COHORT_SELFTEST)
        checks[f"first-time fix from the Atlas records is exactly the share who chose the root fix ({expect_root}/16)"] = (rate.first_time_fixed, rate.judged) == (expect_root, 16)
        print(f"  (self-test cohort, judged from Atlas records: {rate.first_time_fixed} first-time fixed of {rate.judged})")

        rows = await store.query("SELECT participant, COUNT(*) n, COUNTIF(correct_first_attempt) correct, COUNTIF(wo_created_ok) wo_ok, COUNTIF(repeat_work_order_id IS NOT NULL) repeats FROM `{ds}.trial_attempts` WHERE is_test GROUP BY participant ORDER BY participant")
        got = {r["participant"]: r for r in rows}
        checks["BigQuery has 8 rows per fake participant with the right counts"] = all(got.get(w, {}).get("n") == 8 and got[w]["correct"] == plan[w].count("root") and got[w]["wo_ok"] == 8 and got[w]["repeats"] == 8 - plan[w].count("root") for w in plan)

        st, synced = call("/api/metrics/sync", {})
        st2, summary = call("/api/metrics/summary")
        checks["the public summary ignores the self-test"] = st2 == 200 and summary["trial"]["attempts"] == 0 and all(c["cohort"] != trial.COHORT_SELFTEST for c in summary["ftfr"])
        seed = next((c for c in summary["ftfr"] if c["cohort"] == "seed_simulated"), None)
        checks["the summary still shows the seeded cohort, flagged simulated, 26 of 40"] = bool(seed and seed["simulated"] and (seed["first_time_fixed"], seed["judged"]) == (26, 40))
    finally:
        if "--keep" not in sys.argv:
            left = [w for w in await atlas.list_all_work_orders() if w.cohort == trial.COHORT_SELFTEST]
            for w in left:
                await atlas._request("DELETE", f"/work-orders/{w.id}")
            await store.query("DELETE FROM `{ds}.trial_attempts` WHERE is_test")
            call("/api/metrics/sync", {})
            remaining = await store.query("SELECT COUNT(*) n FROM `{ds}.trial_attempts`")
            print(f"cleaned up: {len(left)} work orders deleted from Atlas; trial_attempts rows left in BigQuery: {remaining[0]['n']}")
        await atlas.aclose()

    print("\n=== trial pipeline self-test")
    for name, ok in checks.items():
        print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    print("\nALL PASSED" if all(checks.values()) else "\nSOME CHECKS FAILED")


asyncio.run(main())
