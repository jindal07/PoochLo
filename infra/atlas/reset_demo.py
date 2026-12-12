"""Puts Atlas back to the demo's starting state after a recording or a test.

    uv run --project backend python infra/atlas/reset_demo.py [--dry-run]

- deletes every voice-raised work order (category `poochlo`) with its comments, which is where fix notes live;
- restocks each part to its seeded quantity (data/seed/parts.json);
- re-dates the "C2 E-47, cooler fins cleaned" work order to 4 days before today.
The seeded history, machines, parts and users are left alone. Trial work orders are not touched.
Restart the gateway afterwards (locally, or a new Cloud Run revision): it keeps fix notes in memory.
"""
import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from app.cmms.atlas import AtlasClient  # noqa: E402
from app.cmms.base import COHORT_POOCHLO, COHORT_SEED  # noqa: E402


async def main() -> None:
    dry = "--dry-run" in sys.argv
    c = AtlasClient(os.environ["ATLAS_BASE_URL"], os.environ["ATLAS_USER"], os.environ["ATLAS_PASSWORD"])
    try:
        orders = await c.list_all_work_orders()
        voice = [w for w in orders if w.cohort == COHORT_POOCHLO]
        other = [w for w in orders if w.cohort not in (COHORT_POOCHLO, COHORT_SEED)]
        print(f"{len(orders)} work orders: {len(orders) - len(voice) - len(other)} seeded, {len(voice)} voice-raised, {len(other)} other (left alone)")
        for w in voice:
            print(f"  {'would delete' if dry else 'deleting'} {(w.extra or {}).get('customId')} | {w.title} | {w.status} | raised by {w.raised_by}")
            if not dry:
                await c._request("DELETE", f"/work-orders/{w.id}")
        c._invalidate("parts")
        for seed in json.loads((ROOT / "data" / "seed" / "parts.json").read_text()):
            part = await c.get_part(seed["code"])
            want = float(seed["quantity"])
            if part is None or part.quantity == want:
                continue
            print(f"  {seed['code']}: {part.quantity:g} -> {want:g}{' (dry run)' if dry else ''}")
            if dry:
                continue
            if part.quantity < want:
                await c._request("POST", f"/parts/{part.id}/restock", json={"quantity": want - part.quantity, "description": "Reset to the demo's starting stock"})
            else:
                print(f"    !! {seed['code']} is above its seeded quantity; lower it in Atlas by hand")
    finally:
        await c.aclose()
    if not dry:
        subprocess.run([sys.executable, str(ROOT / "infra" / "atlas" / "seed.py"), "--refresh-demo-thread"], check=True)


if __name__ == "__main__":
    asyncio.run(main())
