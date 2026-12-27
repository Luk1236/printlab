"""„Eingelegtes Filament zuerst“: ein Auftrag ohne passendes Filament lässt den nächsten vor, statt falsch zu drucken."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.app.models.settings import Settings
from backend.app.services.print_scheduler import PrintScheduler
from backend.tests.unit.test_scheduler_upload_requeue_3210 import _item, _scheduler, farm  # noqa: F401

pytestmark = pytest.mark.unit

WHITE_PLA = {"id": "0", "tray_type": "PLA", "tray_color": "FFFFFFFF"}
BLACK_PETG = {"id": "1", "tray_type": "PETG", "tray_color": "000000FF"}


def _status(*trays) -> SimpleNamespace:
    return SimpleNamespace(
        state="IDLE",
        subtask_id=None,
        gcode_file=None,
        raw_data={"ams": [{"id": "0", "tray": [*trays, {"id": "3"}]}], "vt_tray": []},
    )


def _needs(ftype: str, color: str, slot: int = 1) -> list[dict]:
    return [{"slot_id": slot, "type": ftype, "color": color, "tray_info_idx": ""}]


async def _switch_on(ctx) -> None:
    async with ctx.session_maker() as db:
        db.add(Settings(key="queue_loaded_filament_first", value="true"))
        await db.commit()


async def _pass(ctx, needs: dict[int, list[dict]], trays: dict[int, tuple], scheduler=None) -> None:
    """Ein Durchlauf: ``needs`` je Auftrag, ``trays`` die eingelegten Fächer je Drucker."""
    scheduler = scheduler or PrintScheduler()

    async def requirements(_db, item):
        return needs.get(item.id)

    async with _scheduler(ctx, AsyncMock(return_value=True), scheduler=scheduler):
        with (
            patch.object(scheduler, "_get_filament_requirements", requirements),
            patch(
                "backend.app.services.print_scheduler.printer_manager.get_status",
                MagicMock(side_effect=lambda pid: _status(*trays.get(pid, ()))),
            ),
        ):
            await scheduler.check_queue()


@pytest.mark.asyncio
async def test_the_loaded_job_goes_first_and_the_other_says_what_it_needs(farm):  # noqa: F811
    await _switch_on(farm)
    pid = farm.ids.healthy
    red = await farm.add_item(printer_id=pid)
    white = await farm.add_item(printer_id=pid)

    await _pass(farm, {red: _needs("PLA", "#FF0000"), white: _needs("PLA", "#FFFFFF")}, {pid: (WHITE_PLA,)})

    assert (await _item(farm, white)).status == "printing"
    held = await _item(farm, red)
    assert held.status == "pending"
    assert held.waiting_reason == "Waiting for filament: P2S-9 (needs PLA (#FF0000))"


@pytest.mark.asyncio
async def test_without_the_setting_the_order_stays(farm):  # noqa: F811
    pid = farm.ids.healthy
    red = await farm.add_item(printer_id=pid)
    white = await farm.add_item(printer_id=pid)

    await _pass(farm, {red: _needs("PLA", "#FF0000"), white: _needs("PLA", "#FFFFFF")}, {pid: (WHITE_PLA,)})

    assert (await _item(farm, red)).status == "printing"
    assert (await _item(farm, white)).status == "pending"


@pytest.mark.asyncio
async def test_a_model_job_takes_the_printer_that_has_the_filament(farm):  # noqa: F811
    await _switch_on(farm)
    item_id = await farm.add_item(target_model="P2S")
    trays = {farm.ids.refusing: (WHITE_PLA,), farm.ids.healthy: (WHITE_PLA, BLACK_PETG)}

    await _pass(farm, {item_id: _needs("PETG", "#000000")}, trays)

    item = await _item(farm, item_id)
    assert (item.status, item.printer_id) == ("printing", farm.ids.healthy)


@pytest.mark.asyncio
async def test_a_model_job_waits_when_no_printer_has_it(farm):  # noqa: F811
    await _switch_on(farm)
    item_id = await farm.add_item(target_model="P2S")
    trays = {farm.ids.refusing: (WHITE_PLA,), farm.ids.healthy: (WHITE_PLA,)}

    await _pass(farm, {item_id: _needs("PETG", "#000000")}, trays)

    item = await _item(farm, item_id)
    assert (item.status, item.printer_id) == ("pending", None)
    assert item.waiting_reason.count("needs PETG (#000000)") == 2


class TestMissingFilaments:
    @staticmethod
    async def _missing(needs, trays, *, mapping=None, overrides=None, connected=True):
        scheduler = PrintScheduler()
        item = SimpleNamespace(
            id=1, archive_id=1, library_file_id=None, plate_id=1, ams_mapping=mapping, filament_overrides=overrides
        )
        with (
            patch.object(scheduler, "_get_filament_requirements", AsyncMock(return_value=needs)) as read,
            patch(
                "backend.app.services.print_scheduler.printer_manager.is_connected", MagicMock(return_value=connected)
            ),
            patch(
                "backend.app.services.print_scheduler.printer_manager.get_status",
                MagicMock(return_value=_status(*trays)),
            ),
        ):
            first = await scheduler.missing_filaments(None, item, 1)
            assert await scheduler.missing_filaments(None, item, 1) == first
        assert read.await_count <= 1 or not needs, "die Druckdatei wird nur einmal gelesen"
        return first

    @pytest.mark.asyncio
    async def test_a_similar_shade_counts_as_loaded(self):
        assert await self._missing(_needs("PLA", "#F5F5F5"), (WHITE_PLA,)) == []

    @pytest.mark.asyncio
    async def test_the_right_colour_in_the_wrong_material_is_missing(self):
        assert await self._missing(_needs("PETG", "#FFFFFF"), (WHITE_PLA,)) == [{"type": "PETG", "color": "#FFFFFF"}]

    @pytest.mark.asyncio
    async def test_a_chosen_slot_is_checked_for_its_material_only(self):
        assert await self._missing(_needs("PLA", "#FF0000"), (WHITE_PLA,), mapping="[0]") == []
        assert await self._missing(_needs("PLA", "#FF0000"), (WHITE_PLA, BLACK_PETG), mapping="[1]") != []

    @pytest.mark.asyncio
    async def test_a_filament_changed_on_the_job_is_what_counts(self):
        overrides = '[{"slot_id": 1, "type": "PLA", "color": "#FFFFFF"}]'
        assert await self._missing(_needs("PLA", "#FF0000"), (WHITE_PLA,), overrides=overrides) == []

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("needs", "connected"), [(None, True), (_needs("PETG", "#000000"), False)])
    async def test_what_cannot_be_judged_is_not_missing(self, needs, connected):
        assert await self._missing(needs, (WHITE_PLA,), connected=connected) == []
