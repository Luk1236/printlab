"""Ersatzrolle und vorab ignorierte Fehler über die echte Schnittstelle und den echten Statusablauf."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.app import main as main_module
from backend.app.services import mqtt_status_flow, spool_backup
from backend.app.services.bambu_mqtt_types import HMSError, PrinterState
from backend.app.services.fault_auto_ignore import FaultAutoIgnore
from backend.app.services.printer_manager import printer_manager, printer_state_to_dict

PLATE = "05008051"


def _tray(index, color, preset="GFL99", material="PLA"):
    return {"id": index, "tray_type": material, "tray_color": color, "tray_info_idx": preset}


@pytest.fixture
async def printer(printer_factory, tmp_path, monkeypatch):
    row = await printer_factory()
    state = PrinterState()
    state.connected = True
    state.ams_filament_backup = True
    state.raw_data = {"ams": [{"id": 0, "tray": [_tray(0, "FFFFFFFF"), _tray(1, "000000FF", "GFL96")]}]}
    client = MagicMock(state=state)

    def write(ams_id, tray_id, setting_id="", **values):
        state.raw_data["ams"][0]["tray"][tray_id].update(values)
        return True

    client.ams_set_filament_setting.side_effect = write
    monkeypatch.setitem(printer_manager._clients, row.id, client)
    monkeypatch.setattr(spool_backup, "store", spool_backup._Store(tmp_path / "spool_backup.json"))
    monkeypatch.setattr(spool_backup, "CONFIRM_SECONDS", 0.05)
    return SimpleNamespace(id=row.id, state=state, client=client)


@pytest.fixture
def service(tmp_path, monkeypatch):
    fresh = FaultAutoIgnore(tmp_path / "fault_auto_ignore.json")
    for target in (
        "backend.app.services.fault_auto_ignore.fault_auto_ignore",
        "backend.app.services.mqtt_status_flow.fault_auto_ignore",
        "backend.app.api.routes.fault_auto_ignore_route.fault_auto_ignore",
        "backend.app.api.routes.printers.fault_auto_ignore",
    ):
        monkeypatch.setattr(target, fresh)
    return fresh


async def test_backup_spool_round_trip(async_client, printer):
    url = f"/api/v1/printers/{printer.id}/spool-backup"
    before = (await async_client.get(url)).json()
    assert before["free_choice"] is False
    assert [slot["preset"] for slot in before["slots"]] == ["GFL99", "GFL96"]

    body = {"primary": {"ams_id": 0, "tray_id": 0}, "backup": {"ams_id": 0, "tray_id": 1}}
    answer = await async_client.put(url, json=body)
    assert answer.status_code == 200
    link = answer.json()["links"][0]
    assert (link["active"], link["original"]["color"]) == (True, "000000FF")

    answer = await async_client.delete(f"{url}/0/1")
    assert answer.json()["links"] == []
    assert printer.state.raw_data["ams"][0]["tray"][1]["tray_color"] == "000000FF"


async def test_backup_spool_refusal_names_the_reason(async_client, printer):
    printer.state.raw_data["ams"][0]["tray"][1]["tray_type"] = "PETG"
    body = {"primary": {"ams_id": 0, "tray_id": 0}, "backup": {"ams_id": 0, "tray_id": 1}}
    answer = await async_client.put(f"/api/v1/printers/{printer.id}/spool-backup", json=body)
    assert answer.status_code == 409
    assert answer.json()["detail"]["code"] == "material"


async def test_unknown_printer(async_client):
    assert (await async_client.get("/api/v1/printers/9999/spool-backup")).status_code == 404
    assert (await async_client.put("/api/v1/printers/9999/fault-auto-ignore", json={"groups": []})).status_code == 404


async def test_only_listed_groups_can_be_released(async_client, printer, service):
    url = f"/api/v1/printers/{printer.id}/fault-auto-ignore"
    assert not any(group["enabled"] for group in (await async_client.get(url)).json()["groups"])
    assert (await async_client.put(url, json={"groups": ["heating"]})).status_code == 422
    saved = (await async_client.put(url, json={"groups": ["plate_type"]})).json()
    assert [group["key"] for group in saved["groups"] if group["enabled"]] == ["plate_type"]


async def _report(printer):
    """Eine Druckermeldung durch den echten Ablauf schicken und zurückgeben, was als neue Störung gemeldet würde."""
    taken = AsyncMock(return_value=[])
    websocket = MagicMock(send_printer_status=AsyncMock())
    relay = MagicMock(on_printer_status=AsyncMock())
    with (
        patch.object(mqtt_status_flow, "_take_new_hms_faults_and_save", taken),
        patch.object(main_module, "ws_manager", websocket),
        patch.object(main_module, "mqtt_relay", relay),
        patch.object(main_module, "spawn_background_task", lambda coro, **_: coro.close()),
        patch("backend.app.services.fault_auto_ignore.spawn_background_task", lambda coro, **_: coro.close()),
    ):
        await main_module.on_printer_status_change(printer.id, printer.state)
    notified = [error.full_code for call in taken.await_args_list for error in call.args[1]]
    return notified, websocket.send_printer_status.await_count


async def test_released_fault_neither_notifies_nor_prompts(async_client, printer, service):
    main_module._last_status_broadcast.pop(printer.id, None)
    fault = HMSError("0x8051", 0x05008051, 5, 2, description="Wrong plate.", actions=["IGNORE_RESUME"], full_code=PLATE)
    printer.state.state, printer.state.hms_errors = "PAUSE", [fault]

    service.configure(printer.id, ["plate_type"])
    assert await _report(printer) == ([], 1)
    assert printer_state_to_dict(printer.state, printer.id)["hms_errors"][0]["auto_ignored"] is True
    status = (await async_client.get(f"/api/v1/printers/{printer.id}/status")).json()
    assert status["hms_errors"][0]["auto_ignored"] is True

    # Aufgegeben: dieselbe Störung muss jetzt doch ankommen, obwohl sich am Drucker nichts geändert hat.
    service._runs[printer.id].given_up.add(PLATE)
    assert await _report(printer) == ([PLATE], 1)
    assert printer_state_to_dict(printer.state, printer.id)["hms_errors"][0]["auto_ignored"] is False
