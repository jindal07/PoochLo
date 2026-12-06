"""Against the real Atlas instance: `uv run pytest -m live_cmms`.

Creates one work order in its own category, comments on it, reserves a part, closes it, then
deletes it and puts the stock back, so the demo data is left as it was found.
"""
import os

import pytest

from app.cmms.atlas import AtlasClient
from app.cmms.base import CMMSError

pytestmark = pytest.mark.live_cmms
TEST_COHORT = "automated_test"


@pytest.fixture
async def atlas():
    from dotenv import load_dotenv

    load_dotenv(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))
    client = AtlasClient(os.environ["ATLAS_BASE_URL"], os.environ["ATLAS_USER"], os.environ["ATLAS_PASSWORD"])
    yield client
    await client.aclose()


async def test_seeded_plant_is_present(atlas):
    assert {a.code for a in await atlas.list_assets()} >= {"C1", "C2", "CNC-3", "CV-L3", "P4"}
    parts = {p.code: p for p in await atlas.list_parts()}
    assert set(parts) >= {"BRG-6205", "BLT-A42", "OF-75", "SL-P4"}
    assert parts["OF-75"].quantity == 0  # the out-of-stock case the demo relies on
    c2 = await atlas.get_asset("c2")
    assert c2 is not None and c2.model == "Arkon AC-75"


async def test_c2_history_has_the_demo_thread(atlas):
    history = [w for w in await atlas.list_work_orders("C2") if w.fault_code == "E-47"]
    assert len(history) >= 3
    assert all(w.simulated and w.status == "COMPLETE" for w in history if w.cohort == "seed_simulated")
    assert any("BRG-6205" in (w.feedback or "") for w in history)


async def test_work_order_lifecycle_and_part_stock(atlas):
    before = (await atlas.get_part("SL-P4")).quantity
    assert before >= 1, "SL-P4 must be in stock for this test"
    wo = await atlas.create_work_order("P4", "[SEAL] P4: automated test", "Created by the live test suite.", "SEAL", TEST_COHORT)
    try:
        assert wo.status == "OPEN" and wo.asset_code == "P4" and wo.fault_code == "SEAL" and wo.cohort == TEST_COHORT
        assert wo.url.endswith(f"/app/work-orders/{wo.id}")

        await atlas.add_comment(wo.id, "Comment from the live test.")
        assert (await atlas._request("GET", f"/comments/count/{wo.id}"))["count"] == 1

        assert (await atlas.reserve_part(wo.id, "SL-P4", 1)).quantity == before - 1
        with pytest.raises(CMMSError, match="cannot reserve"):
            await atlas.reserve_part(wo.id, "SL-P4", 99)

        closed = await atlas.close_work_order(wo.id, "Closed by the live test.")
        assert closed.status == "COMPLETE" and closed.feedback == "Closed by the live test." and closed.completed_on is not None
        assert any(w.id == wo.id for w in await atlas.list_work_orders("P4"))
    finally:
        await atlas._request("DELETE", f"/work-orders/{wo.id}")
        atlas._invalidate("parts")
        after = (await atlas.get_part("SL-P4")).quantity
        if after < before:
            part = await atlas.get_part("SL-P4")
            await atlas._request("POST", f"/parts/{part.id}/restock", json={"quantity": before - after, "description": "Returned by the live test"})
            atlas._invalidate("parts")
    assert (await atlas.get_part("SL-P4")).quantity == before
