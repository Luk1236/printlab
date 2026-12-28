"""Unit-Tests für Touchscreen Kiosk-Modus & SD-Card Wear Guard (Phase 17)."""

import json
from unittest.mock import MagicMock

import pytest
from httpx import AsyncClient

from backend.app.models.group import Group
from backend.app.models.printer import Printer
from backend.app.models.user import User
from backend.app.services.bambu_mqtt import BambuMQTTClient
from backend.app.services.pi_sd_wear_guard import sd_wear_guard
from backend.app.services.printer_manager import printer_manager


def test_sd_wear_guard_buffering():
    """Prüft das Schreiben und Lesen von Kamera-Snapshots in den RAM-Puffer."""
    dummy_jpg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x01" + b"\x00" * 50
    path = sd_wear_guard.buffer_snapshot(printer_id=99, image_bytes=dummy_jpg)

    assert path.is_file()
    assert path.name == "cam_99.jpg"

    read_back = sd_wear_guard.get_buffered_snapshot(printer_id=99)
    assert read_back == dummy_jpg

    stats = sd_wear_guard.get_stats()
    assert stats["sd_writes_saved"] >= 1
    assert stats["buffered_size_bytes"] > 0
    assert "ram_disk_free_mb" in stats


def test_sd_wear_guard_cleanup():
    """Prüft das Bereinigen der Pufferdateien."""
    cleaned = sd_wear_guard.cleanup_old_buffers()
    assert cleaned >= 0


@pytest.mark.asyncio
async def test_kiosk_api_routes(async_client: AsyncClient, db_session):
    """Prüft die Touchscreen-Endpunkte unter /api/v1/kiosk/."""
    # Drucker anlegen für Tests
    printer = Printer(
        name="Kiosk-X1C",
        model="X1-Carbon",
        serial_number="SN-KIOSK-001",
        ip_address="192.168.1.150",
        access_code="12345678",
    )
    db_session.add(printer)
    await db_session.commit()

    # 1. Kiosk Status
    status_resp = await async_client.get("/api/v1/kiosk/status")
    assert status_resp.status_code == 200
    sdata = status_resp.json()
    assert "printers" in sdata
    assert "sd_wear_guard" in sdata
    assert sdata["total_printers"] >= 1

    # 2. SD Guard Stats & Cleanup
    stats_resp = await async_client.get("/api/v1/kiosk/sd-guard/stats")
    assert stats_resp.status_code == 200
    assert "sd_writes_saved" in stats_resp.json()

    clean_resp = await async_client.post("/api/v1/kiosk/sd-guard/cleanup")
    assert clean_resp.status_code == 200
    assert clean_resp.json()["success"] is True


# ----------------------------------------------------------------------------
# Schnellaktionen: Geprüft wird, was wirklich an den Drucker ginge.
# ----------------------------------------------------------------------------


def _kiosk_item(payload: dict, printer_id: int) -> dict:
    return next(item for item in payload["printers"] if item["id"] == printer_id)


@pytest.mark.asyncio
async def test_status_shows_the_running_print(async_client: AsyncClient, kiosk_printer):
    printer, client = kiosk_printer
    client.state.state = "RUNNING"
    client.state.progress = 42.0
    client.state.layer_num, client.state.total_layers = 30, 120
    client.state.subtask_name = "Halter"
    client.state.temperatures = {"nozzle": 219.6, "bed": 55.0}

    data = (await async_client.get("/api/v1/kiosk/status")).json()

    item = _kiosk_item(data, printer.id)
    assert (item["state"], item["progress_percent"], item["current_job"]) == ("RUNNING", 42, "Halter")
    assert (item["nozzle_temp"], item["bed_temp"]) == (219.6, 55.0)
    assert (item["current_layer"], item["total_layers"]) == (30, 120)
    assert (data["active_printing_count"], data["attention_needed_count"]) == (1, 0)


@pytest.mark.asyncio
@pytest.mark.parametrize(("connected", "expected"), [(True, "PAUSE"), (False, "OFFLINE")])
async def test_status_flags_what_needs_attention(async_client: AsyncClient, kiosk_printer, connected, expected):
    printer, client = kiosk_printer
    client.state.state = "PAUSE"
    client.state.connected = connected
    client.state.temperatures = {"nozzle": 200.0}

    data = (await async_client.get("/api/v1/kiosk/status")).json()

    item = _kiosk_item(data, printer.id)
    assert item["state"] == expected
    assert item["nozzle_temp"] == (200.0 if connected else None)
    assert (data["active_printing_count"], data["attention_needed_count"]) == (0, 1)


ALL_PRINTER_ACTIONS = [
    {"action": "e_stop", "confirmed": True},
    {"action": "toggle_light"},
    {"action": "preheat", "preset": "PLA"},
    {"action": "ams_sync"},
]


@pytest.fixture
async def kiosk_printer(printer_factory, monkeypatch):
    """Drucker mit echtem MQTT-Client, dessen Netzverbindung eine Attrappe ist."""
    from backend.app import main

    monkeypatch.setattr(main, "_user_stopped_printers", set())
    printer = await printer_factory(name="Kiosk-P2S", model="P2S")
    client = BambuMQTTClient("192.0.2.1", printer.serial_number, "12345678", model="P2S")
    client._client = MagicMock()
    client.state.connected = True
    client.state.state = "IDLE"
    monkeypatch.setitem(printer_manager._clients, printer.id, client)
    yield printer, client
    printer_manager._awaiting_plate_clear.discard(printer.id)


def sent(client: BambuMQTTClient) -> list[dict]:
    """Alle Nachrichten, die an den Drucker gegangen wären."""
    return [json.loads(call.args[1]) for call in client._client.publish.call_args_list]


async def act(async_client: AsyncClient, printer_id: int, headers: dict | None = None, **body):
    return await async_client.post(f"/api/v1/kiosk/printers/{printer_id}/quick-action", json=body, headers=headers)


@pytest.mark.asyncio
async def test_e_stop_sends_stop_not_pause(async_client: AsyncClient, kiosk_printer):
    from backend.app import main

    printer, client = kiosk_printer
    client.state.state = "RUNNING"

    resp = await act(async_client, printer.id, action="e_stop", confirmed=True)

    assert resp.status_code == 200, resp.text
    assert [m["print"]["command"] for m in sent(client)] == ["stop"]
    assert printer.id in main._user_stopped_printers
    message = resp.json()["message"]
    assert "Stopp-Befehl" in message
    assert "NOT-HALT" not in message.upper()
    assert "Heizelemente" not in message


@pytest.mark.asyncio
async def test_e_stop_needs_confirmation(async_client: AsyncClient, kiosk_printer):
    printer, client = kiosk_printer
    resp = await act(async_client, printer.id, action="e_stop")
    assert resp.status_code == 400
    assert sent(client) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("connection", ["no client", "disconnected"])
@pytest.mark.parametrize("body", ALL_PRINTER_ACTIONS, ids=lambda b: b["action"])
async def test_unreachable_printer_is_an_error(async_client: AsyncClient, kiosk_printer, monkeypatch, body, connection):
    from backend.app import main

    printer, client = kiosk_printer
    if connection == "no client":
        monkeypatch.delitem(printer_manager._clients, printer.id)
    else:
        client.state.connected = False

    resp = await act(async_client, printer.id, **body)

    assert resp.status_code >= 400, resp.text
    assert "success" not in resp.json()
    detail = resp.json()["detail"]
    assert ("NICHT gestoppt" if body["action"] == "e_stop" else "nicht verbunden") in detail
    assert sent(client) == []
    assert printer.id not in main._user_stopped_printers


@pytest.mark.asyncio
@pytest.mark.parametrize("connected", [True, False])
async def test_plate_clear_releases_the_gate(async_client: AsyncClient, kiosk_printer, monkeypatch, connected):
    """Wie auf der echten Route geht das auch bei ausgeschaltetem Drucker (#2864)."""
    printer, client = kiosk_printer
    client.state.connected = connected
    printer_manager._awaiting_plate_clear.add(printer.id)

    resp = await act(async_client, printer.id, action="plate_clear")

    assert resp.status_code == 200, resp.text
    assert not printer_manager.is_awaiting_plate_clear(printer.id)
    assert sent(client) == []


@pytest.mark.asyncio
async def test_plate_clear_without_waiting_plate_is_an_error(async_client: AsyncClient, kiosk_printer):
    printer, _ = kiosk_printer
    resp = await act(async_client, printer.id, action="plate_clear")
    assert resp.status_code == 400
    assert "wartet gerade nicht" in resp.json()["detail"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("was_on", "mode", "word"), [(False, "on", "ein"), (True, "off", "aus")])
async def test_toggle_light_switches_both_ways(async_client: AsyncClient, kiosk_printer, was_on, mode, word):
    printer, client = kiosk_printer
    client.state.chamber_light = was_on

    resp = await act(async_client, printer.id, action="toggle_light")

    assert resp.status_code == 200, resp.text
    assert {m["system"]["led_mode"] for m in sent(client)} == {mode}
    assert resp.json()["light_on"] is not was_on
    assert f"{word}geschaltet" in resp.json()["message"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("preset", "bed", "nozzle"), [("PLA", 55, 220), ("petg", 70, 250), ("COOLDOWN", 0, 0)])
async def test_preheat_sends_both_temperatures(async_client: AsyncClient, kiosk_printer, preset, bed, nozzle):
    printer, client = kiosk_printer

    resp = await act(async_client, printer.id, action="preheat", preset=preset)

    assert resp.status_code == 200, resp.text
    assert [m["print"]["param"] for m in sent(client)] == [f"M140 S{bed}", f"M104 T0 S{nozzle}"]
    assert (resp.json()["bed_temp"], resp.json()["nozzle_temp"]) == (bed, nozzle)


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["RUNNING", "PAUSE", "PREPARE"])
@pytest.mark.parametrize("preset", ["PLA", "COOLDOWN"])
async def test_preheat_is_refused_during_a_print(async_client: AsyncClient, kiosk_printer, state, preset):
    printer, client = kiosk_printer
    client.state.state = state
    resp = await act(async_client, printer.id, action="preheat", preset=preset)
    assert resp.status_code == 409
    assert sent(client) == []


@pytest.mark.asyncio
async def test_preheat_reports_a_half_sent_command(async_client: AsyncClient, kiosk_printer, monkeypatch):
    printer, client = kiosk_printer
    monkeypatch.setattr(client, "set_nozzle_temperature", lambda *_: False)
    resp = await act(async_client, printer.id, action="preheat", preset="PLA")
    assert resp.status_code == 500
    assert "die Düse nicht" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_ams_sync_requests_a_full_status(async_client: AsyncClient, kiosk_printer):
    printer, client = kiosk_printer
    resp = await act(async_client, printer.id, action="ams_sync")
    assert resp.status_code == 200, resp.text
    assert "pushall" in [m.get("pushing", {}).get("command") for m in sent(client)]


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [{"action": "fly"}, {"action": "preheat", "preset": "HOLZ"}])
async def test_unknown_action_or_preset_is_an_error(async_client: AsyncClient, kiosk_printer, body):
    printer, client = kiosk_printer
    resp = await act(async_client, printer.id, **body)
    assert resp.status_code == 400
    assert sent(client) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [*ALL_PRINTER_ACTIONS, {"action": "plate_clear"}], ids=lambda b: b["action"])
async def test_unknown_printer_is_404(async_client: AsyncClient, body):
    assert (await act(async_client, 99999, **body)).status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("permission", "plate_status", "light_status"),
    [("printers:clear_plate", 200, 403), ("printers:control", 403, 200), ("printers:read", 403, 403)],
)
async def test_same_permissions_as_the_printer_routes(
    async_client: AsyncClient, kiosk_printer, db_session, permission, plate_status, light_status
):
    from backend.app.core.auth import get_password_hash

    printer, _ = kiosk_printer
    printer_manager._awaiting_plate_clear.add(printer.id)
    setup = await async_client.post(
        "/api/v1/auth/setup",
        json={"auth_enabled": True, "admin_username": "kioskadmin", "admin_password": "AdminPass1!"},
    )
    assert setup.status_code == 200, setup.text
    user = User(username="kioskuser", password_hash=get_password_hash("KioskPass1!"), role="user", is_active=True)
    user.groups = [Group(name="Kiosk", permissions=[permission], is_system=False)]
    db_session.add(user)
    await db_session.commit()
    login = await async_client.post("/api/v1/auth/login", json={"username": "kioskuser", "password": "KioskPass1!"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    assert (await act(async_client, printer.id, headers, action="toggle_light")).status_code == light_status
    assert (await act(async_client, printer.id, headers, action="plate_clear")).status_code == plate_status
    async_client.cookies.clear()
    assert (await act(async_client, printer.id, action="toggle_light")).status_code == 401
