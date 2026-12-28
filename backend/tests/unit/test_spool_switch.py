"""Meldung, wenn während eines Drucks die Ersatzrolle übernimmt."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from backend.app.models.active_print_session import ActivePrintSession
from backend.app.models.notification_template import DEFAULT_TEMPLATES, NotificationTemplate
from backend.app.models.spool import Spool
from backend.app.models.spool_assignment import SpoolAssignment
from backend.app.services import printer_telemetry_flow, spool_switch
from backend.app.services.bambu_mqtt_types import PrinterState
from backend.app.services.notification_service import notification_service

RAW = {
    "ams": [
        {
            "id": "0",
            "tray": [
                {"id": "0", "tray_type": "PLA", "tray_color": "000000FF"},
                {"id": "1", "tray_type": "PLA", "tray_color": "FF0000FF"},
            ],
        }
    ]
}


@pytest.fixture
async def running(test_engine, db_session, printer_factory):
    """Druck aus Fach A1, Ersatzrolle rot in A2 mit 640 g Rest."""
    printer = await printer_factory(name="Werkstatt", model="P2S")
    db_session.add(
        ActivePrintSession(
            printer_id=printer.id,
            print_name="halter",
            started_at=datetime.now(timezone.utc),
            ams_mapping=[0],
            tray_change_log=[[0, 0]],
        )
    )
    template = next(entry for entry in DEFAULT_TEMPLATES if entry["event_type"] == "spool_switched")
    db_session.add(NotificationTemplate(**template, is_default=True))
    spool = Spool(material="PLA", label_weight=1000, weight_used=360)
    db_session.add(spool)
    await db_session.flush()
    db_session.add(SpoolAssignment(printer_id=printer.id, ams_id=0, tray_id=1, spool_id=spool.id))
    await db_session.commit()
    notification_service.clear_template_cache()

    state = PrinterState(raw_data=RAW, ams_filament_backup=True)
    with (
        patch("backend.app.main.async_session", async_sessionmaker(test_engine, expire_on_commit=False)),
        patch.object(spool_switch.printer_manager, "get_status", return_value=state),
        patch.object(spool_switch.printer_manager, "get_printer", return_value=SimpleNamespace(name="Werkstatt")),
        patch.object(spool_switch.spool_backup, "backup_trays", return_value={1: 0}),
        patch.object(spool_switch.ws_manager, "broadcast", new=AsyncMock()) as broadcast,
        patch.object(notification_service, "_send_to_providers", new=AsyncMock()) as send,
        patch.object(notification_service, "_get_providers_for_event", new=AsyncMock(return_value=["x"])) as providers,
    ):
        yield SimpleNamespace(printer=printer, broadcast=broadcast, send=send, providers=providers)
    notification_service.clear_template_cache()


async def test_the_switch_is_reported_once(running):
    await printer_telemetry_flow.on_tray_change(running.printer.id, 1, 40)
    await printer_telemetry_flow.on_tray_change(running.printer.id, 1, 40)

    running.broadcast.assert_awaited_once()
    event = running.broadcast.await_args.args[0]
    assert event["type"] == "spool_switched"
    assert (event["slot"], event["backup_slot"], event["remaining_grams"]) == ("A1", "A2", 640)

    running.send.assert_awaited_once()
    _providers, _title, message = running.send.await_args.args[:3]
    assert "A1" in message and "A2" in message and "640 g" in message
    assert running.providers.await_args.args[1:] == ("on_filament_low", running.printer.id)


async def test_a_colour_change_is_not_reported(running, db_session):
    row = await db_session.get(ActivePrintSession, running.printer.id)
    row.ams_mapping = [0, 1]
    await db_session.commit()

    await printer_telemetry_flow.on_tray_change(running.printer.id, 1, 40)

    running.broadcast.assert_not_awaited()
    running.send.assert_not_awaited()


async def test_an_unreadable_inventory_still_reports_the_switch(running):
    with patch.object(spool_switch, "build_slot_materials", new=AsyncMock(side_effect=RuntimeError("Lager weg"))):
        await printer_telemetry_flow.on_tray_change(running.printer.id, 1, 40)

    assert running.broadcast.await_args.args[0]["remaining_grams"] is None
    assert running.send.await_args.args[2].endswith("–")
