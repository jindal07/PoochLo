"""Copies every work order from Atlas into BigQuery, judged for first-time fix (spec §8.8).

    uv run python -m app.metrics.sync          # on demand; the gateway also exposes POST /api/metrics/sync

The table is replaced in full each time: Atlas is the record, BigQuery is a copy to count from.
"""
import asyncio
from datetime import datetime, timezone

from ..cmms.base import CMMSClient
from .ftfr import by_cohort, judge
from .store import now_ts


def to_row(wo, judged, synced_at: str) -> dict:
    iso = lambda d: d.isoformat() if d else None
    return {
        "work_order_id": wo.id, "number": (wo.extra or {}).get("customId"), "asset": wo.asset_code, "fault_code": wo.fault_code,
        "cohort": wo.cohort, "status": wo.status, "title": wo.title, "resolution": wo.feedback, "raised_by": wo.raised_by,
        "attempt_id": wo.chain, "opened_at": iso(wo.opened_at), "closed_at": iso(wo.closed_at),
        "simulated_dates": wo.sim_opened is not None or wo.sim_closed is not None,
        "ftf_status": judged.status, "repeated_by": judged.repeated_by, "synced_at": synced_at,
    }


async def sync_work_orders(cmms: CMMSClient, store, now: datetime | None = None) -> dict:
    orders = await cmms.list_all_work_orders()
    judged = judge(orders, now or datetime.now(timezone.utc))
    stamp = now_ts()
    await store.replace("work_orders", [to_row(w, j, stamp) for w, j in zip(orders, judged)])
    return {
        "work_orders": len(orders),
        "synced_at": stamp,
        "cohorts": [{"cohort": c.cohort, "closed": c.closed, "judged": c.judged, "first_time_fixed": c.first_time_fixed, "pending": c.pending, "rate": c.rate} for c in by_cohort(judged)],
    }


if __name__ == "__main__":
    from ..cmms import build_client
    from ..config import settings  # noqa: F401  (loads .env)
    from .store import build_store

    async def main() -> None:
        cmms = build_client()
        try:
            result = await sync_work_orders(cmms, build_store())
        finally:
            await cmms.aclose()
        print(f"synced {result['work_orders']} work orders at {result['synced_at']}")
        for c in result["cohorts"]:
            rate = "n/a" if c["rate"] is None else f"{c['rate']:.0%}"
            print(f"  {c['cohort']:16s} closed {c['closed']:3d}  judged {c['judged']:3d}  first-time fixed {c['first_time_fixed']:3d}  pending {c['pending']:2d}  FTFR {rate}")

    asyncio.run(main())
