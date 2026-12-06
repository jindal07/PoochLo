"""First-time-fix rate (spec §8.8). The definition lives here and nowhere else.

A corrective work order is FIRST-TIME FIXED if it was closed and, within WINDOW_DAYS of closing, no new
corrective work order was opened for the same fault on the same machine.

    FTFR = first-time fixed / closed corrective work orders that can be judged

Choices made here, each of which changes the number:
- "Corrective" means the work order carries a fault code.
- A work order closed less than WINDOW_DAYS ago cannot be judged yet and is left out of both the top and
  the bottom of the fraction (reported separately as `pending`). The spec's wording would count it as
  fixed, which flatters recent work.
- A work order still open is not counted.
- Trial work orders are compared only within their own attempt (`chain`): eight participants deciding
  the same scenario are not eight failures of one machine. A trial attempt's outcome is scripted and
  known at once, so it is judged immediately rather than after seven days.
- The scripted "fault returned" record that follows a wrong trial decision counts against that decision
  and is otherwise ignored: it is not a repair, so it is neither a success nor a failure of its own.
- For seeded history the simulated dates are used, and that cohort must always be labelled SIMULATED.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta

WINDOW_DAYS = 7
TRIAL_COHORTS = ("poochlo_trial", "control_trial", "trial_selftest")


@dataclass
class Judged:
    work_order_id: int
    cohort: str | None
    status: str  # first_time_fixed | repeated | pending | open | not_corrective | scripted
    repeated_by: int | None = None


@dataclass
class CohortRate:
    cohort: str
    closed: int  # closed corrective work orders
    judged: int  # of those, the ones old enough to judge
    first_time_fixed: int
    pending: int

    @property
    def rate(self) -> float | None:
        return self.first_time_fixed / self.judged if self.judged else None


def judge(work_orders: list, now: datetime, window_days: int = WINDOW_DAYS) -> list[Judged]:
    """Classifies each work order. `work_orders` are app.cmms.base.WorkOrder (or anything with the same fields)."""
    window = timedelta(days=window_days)
    out = []
    for w in work_orders:
        if not w.fault_code:
            out.append(Judged(w.id, w.cohort, "not_corrective"))
            continue
        if w.scripted:
            out.append(Judged(w.id, w.cohort, "scripted"))
            continue
        if w.status != "COMPLETE" or w.closed_at is None:
            out.append(Judged(w.id, w.cohort, "open"))
            continue
        trial = w.cohort in TRIAL_COHORTS
        repeat = next(
            (
                o for o in work_orders
                if o is not w and o.fault_code == w.fault_code and (o.asset_code or "").upper() == (w.asset_code or "").upper()
                and o.opened_at is not None and timedelta(0) < o.opened_at - w.closed_at <= window
                # Trial work orders see only their own attempt; real and seeded ones see each other but never the trial's.
                and ((o.chain == w.chain) if trial else (o.cohort not in TRIAL_COHORTS))
            ),
            None,
        )
        if repeat is not None:
            out.append(Judged(w.id, w.cohort, "repeated", repeat.id))
        elif trial or now - w.closed_at > window:
            out.append(Judged(w.id, w.cohort, "first_time_fixed"))
        else:
            out.append(Judged(w.id, w.cohort, "pending"))
    return out


def by_cohort(judged: list[Judged]) -> list[CohortRate]:
    cohorts: dict[str, CohortRate] = {}
    for j in judged:
        if j.status in ("open", "not_corrective", "scripted"):
            continue
        c = cohorts.setdefault(j.cohort or "untagged", CohortRate(j.cohort or "untagged", 0, 0, 0, 0))
        c.closed += 1
        if j.status == "pending":
            c.pending += 1
        else:
            c.judged += 1
            c.first_time_fixed += j.status == "first_time_fixed"
    return sorted(cohorts.values(), key=lambda c: c.cohort)
