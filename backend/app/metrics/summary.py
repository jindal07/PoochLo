"""Everything the Results page and the README show, computed from BigQuery. No number is typed in.

Each figure comes with its n. Where there is nothing measured, the value is null and n is 0, and the
page says so instead of showing a placeholder.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

# Sessions that are people using the product, as opposed to test scripts and the benchmark harness.
REAL_ORIGINS = "('app', 'trial')"

# Only a participant's first answer to each scenario counts ("right at the first attempt"). A second answer to the
# same scenario (a restarted page, a second sitting) is kept in the table but left out of every figure.
FIRST_ATTEMPTS = """
SELECT * FROM `{ds}.trial_attempts`
WHERE NOT is_test
QUALIFY ROW_NUMBER() OVER (PARTITION BY UPPER(TRIM(participant)), scenario_id ORDER BY ts) = 1
"""

FTFR_SQL = """
SELECT cohort,
       COUNTIF(ftf_status IN ('first_time_fixed', 'repeated', 'pending')) AS closed,
       COUNTIF(ftf_status IN ('first_time_fixed', 'repeated')) AS judged,
       COUNTIF(ftf_status = 'first_time_fixed') AS first_time_fixed,
       COUNTIF(ftf_status = 'pending') AS pending,
       LOGICAL_OR(simulated_dates) AS simulated_dates,
       MAX(synced_at) AS synced_at
FROM `{ds}.work_orders`
WHERE cohort IS NOT NULL AND cohort != 'trial_selftest' AND cohort != 'automated_test'
  AND (cohort NOT IN ('poochlo_trial', 'control_trial') OR attempt_id IN (SELECT attempt_id FROM (""" + FIRST_ATTEMPTS + """)))
GROUP BY cohort ORDER BY cohort
"""

TRIAL_SQL = """
SELECT condition,
       COUNT(*) AS attempts,
       COUNT(DISTINCT participant) AS participants,
       COUNTIF(correct_first_attempt) AS correct,
       APPROX_QUANTILES(time_to_decision_s, 2)[OFFSET(1)] AS median_time_s,
       APPROX_QUANTILES(lookups, 2)[OFFSET(1)] AS median_lookups,
       COUNTIF(NOT wo_created_ok) AS work_order_failures
FROM (""" + FIRST_ATTEMPTS + """)
GROUP BY condition ORDER BY condition
"""

TRIAL_PARTICIPANT_SQL = """
SELECT UPPER(TRIM(participant)) AS participant, ANY_VALUE(participant_group) AS participant_group, condition,
       COUNT(*) AS attempts, COUNTIF(correct_first_attempt) AS correct,
       APPROX_QUANTILES(time_to_decision_s, 2)[OFFSET(1)] AS median_time_s,
       APPROX_QUANTILES(lookups, 2)[OFFSET(1)] AS median_lookups,
       ANY_VALUE(language) AS language
FROM (""" + FIRST_ATTEMPTS + """)
GROUP BY participant, condition ORDER BY participant, condition
"""

TRIAL_LANG_SQL = """
SELECT language, COUNT(*) AS attempts FROM (""" + FIRST_ATTEMPTS + """) WHERE condition = 'poochlo' GROUP BY language ORDER BY attempts DESC
"""

LIVE_SQL = f"""
SELECT COUNT(*) AS turns,
       COUNT(DISTINCT session_id) AS sessions,
       COUNTIF(ttfa_ms IS NOT NULL) AS ttfa_n,
       APPROX_QUANTILES(ttfa_ms, 100 IGNORE NULLS)[SAFE_OFFSET(50)] AS ttfa_p50,
       APPROX_QUANTILES(ttfa_ms, 100 IGNORE NULLS)[SAFE_OFFSET(90)] AS ttfa_p90,
       COUNTIF(response_gap_ms IS NOT NULL) AS gap_n,
       APPROX_QUANTILES(response_gap_ms, 100 IGNORE NULLS)[SAFE_OFFSET(50)] AS gap_p50,
       APPROX_QUANTILES(response_gap_ms, 100 IGNORE NULLS)[SAFE_OFFSET(90)] AS gap_p90,
       COUNTIF(barge_local_ms IS NOT NULL) AS barge_local_n,
       APPROX_QUANTILES(barge_local_ms, 100 IGNORE NULLS)[SAFE_OFFSET(50)] AS barge_local_p50,
       APPROX_QUANTILES(barge_local_ms, 100 IGNORE NULLS)[SAFE_OFFSET(90)] AS barge_local_p90,
       COUNTIF(barge_server_ms IS NOT NULL) AS barge_server_n,
       APPROX_QUANTILES(barge_server_ms, 100 IGNORE NULLS)[SAFE_OFFSET(50)] AS barge_server_p50,
       APPROX_QUANTILES(barge_server_ms, 100 IGNORE NULLS)[SAFE_OFFSET(90)] AS barge_server_p90
FROM `{{ds}}.turns` WHERE origin IN {REAL_ORIGINS}
"""

LANG_SQL = f"""
SELECT IFNULL(lang, 'unknown') AS lang, COUNT(*) AS turns FROM `{{ds}}.turns` WHERE origin IN {REAL_ORIGINS} AND transcript_in IS NOT NULL AND transcript_in != '' GROUP BY lang ORDER BY turns DESC
"""

BENCH_SQL = """
SELECT run_id, ANY_VALUE(valid_for_language_claims) AS valid, COUNT(*) AS trials, MAX(loaded_at) AS loaded_at
FROM `{ds}.bench_runs` GROUP BY run_id ORDER BY loaded_at DESC LIMIT 5
"""


def _trial_notes() -> list[str]:
    path = Path(__file__).resolve().parents[3] / "data" / "trial" / "notes.json"
    try:
        return list(json.loads(path.read_text()).get("notes", []))
    except (OSError, ValueError):
        return []


def _i(v):
    return None if v is None else int(v)


async def build(store) -> dict:
    ftfr_rows = await store.query(FTFR_SQL)
    trial_rows = await store.query(TRIAL_SQL)
    trial_langs = await store.query(TRIAL_LANG_SQL)
    per_person = await store.query(TRIAL_PARTICIPANT_SQL)
    live = (await store.query(LIVE_SQL))[0]
    langs = await store.query(LANG_SQL)
    bench = await store.query(BENCH_SQL)

    ftfr = [
        {
            "cohort": r["cohort"], "closed": r["closed"], "judged": r["judged"], "first_time_fixed": r["first_time_fixed"], "pending": r["pending"],
            "rate": (r["first_time_fixed"] / r["judged"]) if r["judged"] else None,
            # The seeded history is designed data; the trial's dates are simulated but its decisions are real people's.
            "simulated": r["cohort"] == "seed_simulated",
        }
        for r in ftfr_rows
    ]
    trial = [
        {
            "condition": r["condition"], "attempts": r["attempts"], "participants": r["participants"], "correct": r["correct"],
            "accuracy": (r["correct"] / r["attempts"]) if r["attempts"] else None,
            "median_time_s": None if r["median_time_s"] is None else float(r["median_time_s"]),
            "median_lookups": _i(r["median_lookups"]), "work_order_failures": r["work_order_failures"],
        }
        for r in trial_rows
    ]
    stat = lambda p: {"n": live[f"{p}_n"], "p50": _i(live[f"{p}_p50"]), "p90": _i(live[f"{p}_p90"])}
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "work_orders_synced_at": max((r["synced_at"] for r in ftfr_rows), default=None) and max(r["synced_at"] for r in ftfr_rows).isoformat(timespec="seconds"),
        "ftfr": ftfr,
        "trial": {"by_condition": trial, "participants": max((t["participants"] for t in trial), default=0), "attempts": sum(t["attempts"] for t in trial),
                  "languages": [{"lang": r["language"] or "unknown", "attempts": r["attempts"]} for r in trial_langs],
                  "by_participant": [
                      {"participant": r["participant"], "group": r["participant_group"], "condition": r["condition"], "attempts": r["attempts"], "correct": r["correct"],
                       "median_time_s": None if r["median_time_s"] is None else float(r["median_time_s"]), "median_lookups": _i(r["median_lookups"]), "language": r["language"]}
                      for r in per_person
                  ],
                  "notes": _trial_notes()},
        "live": {"turns": live["turns"], "sessions": live["sessions"], "ttfa": stat("ttfa"), "response_gap": stat("gap"),
                 "barge_local": stat("barge_local"), "barge_server": stat("barge_server"),
                 "languages": [{"lang": r["lang"], "turns": r["turns"]} for r in langs]},
        "benchmark": {"runs": [{"run_id": r["run_id"], "valid_for_language_claims": bool(r["valid"]), "trials": r["trials"]} for r in bench],
                      "has_valid_run": any(r["valid"] for r in bench)},
        "caveat": "Small controlled trial, not a field deployment.",
    }
