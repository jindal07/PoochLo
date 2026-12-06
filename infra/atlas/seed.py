"""Loads the SIMULATED demo plant into the live Atlas CMMS, through its API (spec §8.5).

    uv run --project backend python infra/atlas/seed.py [--dry-run] [--refresh-demo-thread]

Safe to re-run: existing locations, categories, assets and parts are left alone, and the work-order
history is loaded only once. Every seeded work order is closed as it is created (Atlas's free tier
allows 30 open work orders) and carries its simulated dates in a visible footer.

--refresh-demo-thread  re-dates the "C2 E-47, cleaned 4 days ago" work order to 4 days before today,
                       for use just before recording the demo.
"""
import argparse
import asyncio
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from app.cmms.atlas import AtlasClient  # noqa: E402
from app.cmms.base import COHORT_SEED, COHORTS, CMMSError, build_description, parse_description  # noqa: E402

SEED = ROOT / "data" / "seed"
IST = ZoneInfo("Asia/Kolkata")
LOCATION = "Line 3"
# Extra accounts for the Atlas UI. The gateway itself always signs in as the admin account.
USERS = [
    {"email": "ravi@shakti-auto.example", "firstName": "Ravi", "lastName": "Technician", "role": "TECHNICIAN"},
    {"email": "meena@shakti-auto.example", "firstName": "Meena", "lastName": "Supervisor", "role": "LIMITED_ADMIN"},
]


def when(days_ago: int, hour: int, minute: int, now: datetime) -> datetime:
    return (now - timedelta(days=days_ago)).replace(hour=hour, minute=minute, second=0, microsecond=0)


async def seed_users(c: AtlasClient) -> None:
    existing = {u.get("email") for u in (await c._request("POST", "/users/search", json={"filterFields": [], "pageNum": 0, "pageSize": 50}))["content"]}
    roles = {r["code"]: r["id"] for r in await c._request("GET", "/roles")}
    for u in USERS:
        if u["email"] in existing:
            print(f"  user {u['firstName']}: exists")
            continue
        try:
            await c._request("POST", "/users/invite", json={"role": {"id": roles[u["role"]]}, "emails": [u["email"]], "disableSendingEmail": True})
            # An invited address may then sign itself up into this company with the invited role.
            body = {"email": u["email"], "password": os.urandom(18).hex() + "Aa1", "firstName": u["firstName"], "lastName": u["lastName"],
                    "phone": "0000000000", "role": {"id": roles[u["role"]]}, "language": "EN", "timeZone": "Asia/Kolkata"}
            resp = await c._http.post("/auth/signup", json=body)
            ok = resp.status_code == 200 and resp.json().get("success")
            print(f"  user {u['firstName']} ({u['role']}): {'created' if ok else 'NOT created: ' + resp.text[:140]}")
        except CMMSError as e:
            print(f"  user {u['firstName']}: NOT created: {str(e)[:160]}")


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--refresh-demo-thread", action="store_true")
    a = ap.parse_args()
    now = datetime.now(IST)
    assets = json.loads((SEED / "assets.json").read_text())
    parts = json.loads((SEED / "parts.json").read_text())
    orders = json.loads((SEED / "work_orders.json").read_text())
    print(f"Atlas: {os.environ['ATLAS_BASE_URL']}   reference time: {now:%Y-%m-%d %H:%M} IST")
    if a.dry_run:
        print(f"dry run: would ensure 1 location, {len(COHORTS)} categories, {len(assets)} assets, {len(parts)} parts, {len(USERS)} users, {len(orders)} work orders")
        return

    c = AtlasClient(os.environ["ATLAS_BASE_URL"], os.environ["ATLAS_USER"], os.environ["ATLAS_PASSWORD"])
    try:
        if a.refresh_demo_thread:
            target = next(w for w in await c.list_work_orders("C2") if w.fault_code == "E-47" and w.extra.get("demo_thread") is None and "Did not check the fan motors" in (w.feedback or ""))
            raw = await c._request("GET", f"/work-orders/{target.id}")
            text, meta = parse_description(raw["description"])
            opened = when(4, 22, 20, now)
            body = {"title": raw["title"], "priority": raw["priority"], "asset": {"id": raw["asset"]["id"]}, "category": {"id": raw["category"]["id"]},
                    "description": build_description(text, meta.get("fault"), opened, opened + timedelta(minutes=18))}
            if raw.get("location"):
                body["location"] = {"id": raw["location"]["id"]}
            await c._request("PATCH", f"/work-orders/{target.id}", json=body)
            print(f"re-dated work order {target.id} to {opened:%Y-%m-%d %H:%M}")
            return

        loc = await c.ensure_location(LOCATION)
        print(f"location '{LOCATION}': id {loc}")
        for cohort in COHORTS:
            await c.ensure_category(cohort)
        print(f"categories: {', '.join(COHORTS)}")

        for x in assets:
            if await c.get_asset(x["code"]) is None:
                await c.create_asset(x["code"], x["name"], x["model"], loc)
                print(f"  asset {x['code']}: created")
            else:
                print(f"  asset {x['code']}: exists")
        for x in parts:
            if await c.get_part(x["code"]) is None:
                await c.create_part(x["code"], x["name"], x["quantity"], x["min_quantity"])
                print(f"  part {x['code']}: created with quantity {x['quantity']}")
            else:
                print(f"  part {x['code']}: exists (quantity left as it is)")

        await seed_users(c)

        # Resumable: a seeded work order is recognised by its asset, fault and title, so a run that
        # was cut short (Atlas rate-limits, for instance) carries on where it stopped.
        existing: dict[tuple, list] = {}
        for x in assets:
            for w in await c.list_work_orders(x["code"]):
                if w.cohort == COHORT_SEED:
                    existing.setdefault((x["code"], w.fault_code, w.description), []).append(w)
        created = closed_only = skipped = 0
        for i, o in enumerate(orders, 1):
            opened = when(o["days_ago"], o["hour"], o["minute"], now)
            closed = opened + timedelta(minutes=o["duration_min"])
            resolution = f"{o['resolution']} ({o['duration_min']} min, {o['tech']})"
            have = existing.get((o["asset"], o["fault"], o["description"]), [])
            match = next((w for w in have if w.status != "COMPLETE" or w.feedback == resolution), None)
            if match is not None and match.status == "COMPLETE":
                have.remove(match)
                skipped += 1
            elif match is not None:
                have.remove(match)
                await c.close_work_order(match.id, resolution, sim_closed=closed)
                closed_only += 1
            else:
                wo = await c.create_work_order(o["asset"], o["title"], o["description"], o["fault"], COHORT_SEED, priority="MEDIUM", sim_opened=opened)
                await c.close_work_order(wo.id, resolution, sim_closed=closed)
                created += 1
            if i % 10 == 0 or i == len(orders):
                print(f"  work orders: {i}/{len(orders)}")
        print(f"work-order history: {created} created, {closed_only} finished closing, {skipped} already there")
        print("done")
    finally:
        await c.aclose()


asyncio.run(main())
