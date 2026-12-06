from datetime import datetime, timezone

import pytest

from app.cmms import build_client
from app.cmms.base import COHORT_POOCHLO, CMMSError, build_description, parse_description
from app.cmms.fake import FakeCMMS


def test_description_footer_round_trip():
    opened = datetime(2026, 11, 6, 9, 30, tzinfo=timezone.utc)
    closed = datetime(2026, 11, 6, 9, 48, tzinfo=timezone.utc)
    text = build_description("C2 stopped with E-47.\nSecond line.", "E-47", opened, closed)
    assert "SIMULATED dates" in text  # anyone reading the work order in Atlas can see it
    body, meta = parse_description(text)
    assert body == "C2 stopped with E-47.\nSecond line."
    assert meta["fault"] == "E-47"
    assert datetime.fromisoformat(meta["sim_opened"]) == opened
    assert datetime.fromisoformat(meta["sim_closed"]) == closed


def test_description_without_metadata_is_untouched():
    assert build_description("  plain text ", None) == "plain text"
    assert parse_description("plain text") == ("plain text", {})
    assert parse_description(None) == ("", {})


def test_real_work_order_has_no_simulated_marker():
    text = build_description("Raised by voice.", "E-47")
    assert "SIMULATED" not in text
    assert parse_description(text)[1] == {"fault": "E-47"}


@pytest.fixture
def cmms():
    c = FakeCMMS()
    c.add_asset("C2", "Screw air compressor No. 2", "Arkon AC-75")
    c.add_part("BRG-6205", "Bearing", 3, 1)
    c.add_part("OF-75", "Oil filter", 0, 1)
    return c


async def test_reserve_sets_quantity_and_moves_stock(cmms):
    wo = await cmms.create_work_order("C2", "[E-47] C2", "text", "E-47", COHORT_POOCHLO)
    assert (await cmms.reserve_part(wo.id, "BRG-6205", 2)).quantity == 1
    # A correction ("no, quantity one") sets the reservation; it does not add to it.
    assert (await cmms.reserve_part(wo.id, "brg-6205", 1)).quantity == 2
    assert (await cmms.reserve_part(wo.id, "BRG-6205", 3)).quantity == 0


async def test_cannot_reserve_more_than_stock(cmms):
    wo = await cmms.create_work_order("C2", "[E-12] C2", "text", "E-12", COHORT_POOCHLO)
    with pytest.raises(CMMSError, match="Only 0 of OF-75"):
        await cmms.reserve_part(wo.id, "OF-75", 1)
    with pytest.raises(CMMSError, match="cannot reserve 4"):
        await cmms.reserve_part(wo.id, "BRG-6205", 4)
    assert (await cmms.get_part("BRG-6205")).quantity == 3  # nothing moved


async def test_unknown_asset_and_part_are_errors(cmms):
    with pytest.raises(CMMSError):
        await cmms.create_work_order("C9", "t", "d", None, COHORT_POOCHLO)
    wo = await cmms.create_work_order("C2", "t", "d", None, COHORT_POOCHLO)
    with pytest.raises(CMMSError):
        await cmms.reserve_part(wo.id, "NOPE-1", 1)
    assert await cmms.get_asset("c2") is not None  # tags are matched without regard to case
    assert await cmms.get_asset("C9") is None


async def test_history_is_per_asset_and_closing_records_resolution(cmms):
    cmms.add_asset("C1", "Compressor 1")
    a = await cmms.create_work_order("C2", "a", "d", "E-47", COHORT_POOCHLO)
    await cmms.create_work_order("C1", "b", "d", "E-47", COHORT_POOCHLO)
    closed = await cmms.close_work_order(a.id, "Replaced bearing")
    assert closed.status == "COMPLETE" and closed.feedback == "Replaced bearing"
    assert [w.id for w in await cmms.list_work_orders("C2")] == [a.id]


def test_fake_backend_is_refused_in_demo(monkeypatch):
    monkeypatch.setenv("CMMS_BACKEND", "fake")
    monkeypatch.setenv("ENV", "demo")
    with pytest.raises(RuntimeError, match="refused when ENV=demo"):
        build_client()
    monkeypatch.setenv("ENV", "dev")
    assert isinstance(build_client(), FakeCMMS)
