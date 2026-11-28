"""Wear tracker roundtrip off the event loop (T7a-06).

The JSON-I/O in ``wear_tracking.json`` used to run synchronously under the
global ``threading.Lock`` — on the Pi 5's SD card that block sits in the event
loop (MQTT, WebSockets, scheduler live in the same loop). The routes now route
``get_wear_overview`` / ``reset_wear_component`` / ``record_print_usage``
through ``asyncio.to_thread``; these tests drive the wrappers the way the
routes do.

One file per test lives in ``tmp_path`` so nothing touches the checkout.
"""

import asyncio
import json

import pytest

from backend.app.services import wear_predictor, wear_tracker

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _wear_file_in_tmp(tmp_path, monkeypatch):
    monkeypatch.setattr(wear_tracker, "WEAR_FILE", tmp_path / "wear_tracking.json")


class TestTheRoundtrip:
    @pytest.mark.asyncio
    async def test_a_booking_survives_the_async_roundtrip(self):
        overview = await wear_tracker.record_print_usage_async("p1", 2.0, "PLA")
        assert overview["components"][0]["used_hours"] == pytest.approx(2.0)  # nozzle, PLA = 1.0 factor

        again = await wear_tracker.get_wear_overview_async("p1")
        assert again["components"][0]["used_hours"] == pytest.approx(2.0)

    @pytest.mark.asyncio
    async def test_reset_roundtrip_via_to_thread(self):
        await wear_tracker.record_print_usage_async("p1", 10.0, "PLA")
        assert await wear_tracker.reset_wear_component_async("p1", "nozzle") is True
        overview = await wear_tracker.get_wear_overview_async("p1")
        nozzle = next(c for c in overview["components"] if c["id"] == "nozzle")
        assert nozzle["used_hours"] == 0.0

    @pytest.mark.asyncio
    async def test_the_json_file_is_actually_written(self):
        await wear_tracker.record_print_usage_async("p1", 3.0, "ABS")
        data = json.loads(wear_tracker.WEAR_FILE.read_text(encoding="utf-8"))
        # ABS loads the carbon filter; PLA bookings would not.
        assert data["p1"]["carbon_filter_hours"] == pytest.approx(3.0)
        assert data["p1"]["nozzle_hours"] == pytest.approx(3.0)

    @pytest.mark.asyncio
    async def test_concurrent_readers_do_not_corrupt_a_write(self):
        """Reads may overlap a booked write (the lock, not the event loop, serialises)."""
        await wear_tracker.record_print_usage_async("p1", 1.0, "PLA")
        await asyncio.gather(
            wear_tracker.record_print_usage_async("p1", 2.0, "PLA"),
            *(wear_tracker.get_wear_overview_async("p1") for _ in range(5)),
        )
        final = await wear_tracker.get_wear_overview_async("p1")
        assert final["components"][0]["used_hours"] == pytest.approx(3.0)

    @pytest.mark.asyncio
    async def test_alert_fires_exactly_at_the_status_change(self, monkeypatch):
        """The webhook only fires on the transition to WARN/CRITICAL, not on every print."""
        fired = []
        from backend.app.services import outbound_webhooks

        monkeypatch.setattr(
            outbound_webhooks,
            "dispatch_event",
            lambda name, payload: fired.append((name, payload)),
        )
        # Against the 75 h steel-rod interval, 100 h lands in CRITICAL; the
        # second booking stays there without firing again.
        await wear_tracker.record_print_usage_async("p1", 100.0, "PLA")
        await wear_tracker.record_print_usage_async("p1", 1.0, "PLA")
        assert len(fired) == 1
        assert fired[0][0] == "maintenance.wear_alert"
        assert fired[0][1]["overall_status"] in ("WARN", "CRITICAL")


class TestTheDriftBetweenTheValueTables:
    """wear_tracker and wear_predictor keep their value tables separate on
    purpose (T7a-06: not merged — the predictor knows nozzle types and
    materials the tracker cannot evaluate). The tests below lock the values
    that MUST agree, so a one-sided edit fails loudly instead of drifting
    silently."""

    def test_shared_nozzle_and_tube_lifespans_agree(self):
        shared = set(wear_tracker.LIFESPANS) & set(wear_predictor.COMPONENT_NOMINAL_HOURS)
        for key in sorted(shared):
            assert wear_tracker.LIFESPANS[key] == wear_predictor.COMPONENT_NOMINAL_HOURS[key], key

    def test_shared_abrasive_factors_agree(self):
        """A material rated in both tables must carry the same multiplier."""
        for key, mult in wear_tracker.ABRASIVE_MULTIPLIERS.items():
            if key in wear_predictor.ABRASIVE_FACTORS:
                assert wear_predictor.ABRASIVE_FACTORS[key] == mult, key

    def test_the_predictor_table_is_additions_only_against_the_tracker(self):
        """No shared key was re-valued in one table only — additions drift is
        fine, value drift is not."""
        shared = set(wear_tracker.LIFESPANS) & set(wear_predictor.COMPONENT_NOMINAL_HOURS)
        assert {"nozzle_hardened_steel", "nozzle_brass", "ptfe_tubes"} <= shared
