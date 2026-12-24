"""Statusfluss und Druckabschluss mit echter Datenbank (mqtt_status_flow, mqtt_print_complete).

Nur die Ränder sind Attrappen: Drucker, Benachrichtigung, WebSocket, MQTT-Relay. Was dazwischen geschrieben und
gemeldet wird, läuft wie im Betrieb.
"""

import asyncio
from contextlib import ExitStack
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.app.core.tasks import _background_tasks
from backend.app.models.settings import Settings
from backend.app.models.spool import Spool
from backend.app.models.spool_assignment import SpoolAssignment
from backend.app.models.spool_k_profile import SpoolKProfile
from backend.app.services import mqtt_status_flow as flow
from backend.app.services.bambu_mqtt import BambuMQTTClient, HMSError
from backend.app.services.mqtt_print_complete import on_print_complete

pytestmark = [pytest.mark.asyncio, pytest.mark.integration]
UUID = "A" * 32
TAG = "0123456789ABCDEF"


@pytest.fixture
async def world(test_engine, tmp_path):
    """Echte Datenbank, nachgestellte Ränder."""
    sessions = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    client = BambuMQTTClient(ip_address="10.0.0.1", serial_number="S", access_code="c", model="X1C")
    remembered = (
        flow._unknown_tag_last_broadcast,
        flow._notified_hms_errors,
        flow._hms_last_seen,
        flow._printer_offline_notify_tasks,
        flow._ams_assignment_locks,
    )
    for store in remembered:
        store.clear()
    from backend.app.main import _last_status_broadcast

    _last_status_broadcast.clear()
    with ExitStack() as stack:
        stack.enter_context(patch("backend.app.core.database.async_session", sessions))
        stack.enter_context(patch("backend.app.main.async_session", sessions))
        manager = stack.enter_context(patch("backend.app.main.printer_manager"))
        manager.get_status.return_value = client.state
        manager.get_model.return_value = "X1C"
        manager.get_drying_targets.return_value = {}
        manager.get_client.return_value = commands = MagicMock()
        manager.get_printer.return_value = SimpleNamespace(name="Werkbank", serial_number="S")
        fakes = {}
        for name in ("ws_manager", "mqtt_relay", "notification_service", "smart_plug_manager"):
            fakes[name] = stack.enter_context(patch(f"backend.app.main.{name}", AsyncMock()))
        stack.enter_context(patch("backend.app.main._capture_snapshot_for_notification", AsyncMock(return_value=None)))
        yield SimpleNamespace(sessions=sessions, state=client.state, manager=manager, commands=commands, **fakes)
        # Auslaufen lassen statt abbrechen: ein Abbruch mitten in einer Abfrage ließe die Verbindung offen.
        running = [t for t in _background_tasks if t.get_loop() is asyncio.get_running_loop()]
        if running:
            _, pending = await asyncio.wait(running, timeout=20)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
    for store in remembered:
        store.clear()


def _tray(**kwargs):
    return {"id": "1", "tray_type": "PLA", "tray_color": "FF0000FF", "tray_sub_brands": "PLA Basic", **kwargs}


def _ams(*trays):
    return [{"id": "0", "tray": list(trays)}]


async def _spool_in_slot(db, printer, **kwargs):
    spool = Spool(
        material="PLA",
        label_weight=1000,
        tag_uid=TAG,
        tray_uuid=UUID,
        weight_used=kwargs.pop("weight_used", 100),
        **kwargs,
    )
    db.add(spool)
    await db.flush()
    db.add(SpoolAssignment(spool_id=spool.id, printer_id=printer.id, ams_id=0, tray_id=1))
    await db.commit()
    return spool.id


def _sent(world, kind):
    return [c.args[0] for c in world.ws_manager.broadcast.await_args_list if c.args[0].get("type") == kind]


class TestAmsChange:
    async def _used(self, world, spool_id):
        async with world.sessions() as db:
            return (await db.get(Spool, spool_id)).weight_used

    @pytest.mark.parametrize(
        ("remain", "locked", "expected"),
        [
            (40, False, 600),  # AMS sieht mehr Verbrauch: übernehmen
            (95, False, 100),  # AMS sieht weniger: der genauere eigene Wert bleibt
            (40, True, 100),  # von Hand gesperrt
            (-1, False, 100),  # Drucker kennt den Rest nicht
            ("?", False, 100),
        ],
    )
    async def test_remaining_filament_only_raises_the_used_weight(
        self, world, db_session, printer_factory, remain, locked, expected
    ):
        printer = await printer_factory()
        spool = await _spool_in_slot(db_session, printer, weight_locked=locked)
        await flow.on_ams_change(printer.id, _ams(_tray(remain=remain, tag_uid=TAG, tray_uuid=UUID)))
        assert await self._used(world, spool) == expected

    async def test_remaining_filament_is_ignored_while_printing(self, world, db_session, printer_factory):
        """Während des Drucks rechnet der Verbrauchszähler; beides zusammen zöge doppelt ab (#880)."""
        from backend.app.services.usage_tracker import _active_sessions

        printer = await printer_factory()
        spool = await _spool_in_slot(db_session, printer)
        _active_sessions[printer.id] = MagicMock()
        await flow.on_ams_change(printer.id, _ams(_tray(remain=40, tag_uid=TAG, tray_uuid=UUID)))
        assert await self._used(world, spool) == 100

    @pytest.mark.parametrize(("live", "calls"), [(3, 1), (7, 0)])
    async def test_a_lost_k_profile_is_selected_again(self, world, db_session, printer_factory, live, calls):
        printer = await printer_factory()
        spool = await _spool_in_slot(db_session, printer, slicer_filament="GFA00")
        db_session.add(
            SpoolKProfile(spool_id=spool, printer_id=printer.id, nozzle_diameter="0.4", k_value=0.02, cali_idx=7)
        )
        await db_session.commit()
        await flow.on_ams_change(
            printer.id, _ams(_tray(cali_idx=live, tag_uid=TAG, tray_uuid=UUID, tray_info_idx="GFA00"))
        )
        assert world.commands.extrusion_cali_sel.call_count == calls
        if calls:
            assert world.commands.extrusion_cali_sel.call_args.kwargs["cali_idx"] == 7

    async def test_a_new_bambu_spool_is_created_and_assigned(self, world, printer_factory):
        printer = await printer_factory()
        await flow.on_ams_change(printer.id, _ams(_tray(tag_uid=TAG, tray_uuid=UUID, tray_info_idx="GFA00")))
        async with world.sessions() as db:
            slot = (await db.execute(select(SpoolAssignment))).scalar_one()
            spool = await db.get(Spool, slot.spool_id)
        assert (slot.printer_id, slot.ams_id, slot.tray_id) == (printer.id, 0, 1)
        assert (spool.material, spool.tray_uuid) == ("PLA", UUID)
        assert _sent(world, "spool_auto_assigned")[0]["spool_id"] == spool.id

    async def test_with_auto_add_off_the_user_is_asked_once(self, world, db_session, printer_factory):
        printer = await printer_factory()
        db_session.add(Settings(key="auto_add_unknown_rfid", value="false"))
        await db_session.commit()
        frame = _ams(_tray(tag_uid=TAG, tray_uuid=UUID, tray_info_idx="GFA00"))
        await flow.on_ams_change(printer.id, frame)
        await flow.on_ams_change(printer.id, frame)
        assert len(_sent(world, "unknown_tag")) == 1
        # Spule heraus und wieder hinein: dann wird erneut gefragt.
        await flow.on_ams_change(printer.id, _ams({"id": "1", "tray_type": ""}))
        await flow.on_ams_change(printer.id, frame)
        assert len(_sent(world, "unknown_tag")) == 2
        async with world.sessions() as db:
            assert (await db.execute(select(Spool))).scalars().all() == []

    async def test_a_foreign_tag_asks_and_an_untagged_slot_stays_quiet(self, world, printer_factory):
        printer = await printer_factory()
        await flow.on_ams_change(printer.id, _ams(_tray(tag_uid=TAG, tray_uuid="")))
        await flow.on_ams_change(printer.id, _ams(_tray(id="2", tag_uid="", tray_uuid="")))
        assert [m["tray_id"] for m in _sent(world, "unknown_tag")] == [1]


class TestInletMove:
    @pytest.mark.parametrize(("live", "calls"), [(3, 1), (9, 0)])
    async def test_moved_ams_gets_the_profile_of_its_new_nozzle(self, world, printer_factory, live, calls):
        printer = await printer_factory()
        world.state.raw_data = {"ams": {"ams": _ams(_tray(cali_idx=live, tray_info_idx="GFA00"), {"id": "2"})}}
        profile = SimpleNamespace(cali_idx=9, name="links", k_value=0.018, filament_id="GFA00")
        inlet = next(i for i in ("A", "B", "IN-A", "IN_A") if flow.extruder_for_inlet(i) is not None)
        with patch("backend.app.main.find_slot_kprofile_for_extruder", AsyncMock(return_value=profile)) as find:
            await flow.on_fts_inlet_change(printer.id, 0, inlet)
        assert find.await_count == 1, "der leere Platz hat kein Profil"
        assert world.commands.extrusion_cali_sel.call_count == calls

    async def test_unknown_inlet_or_unit_changes_nothing(self, world):
        world.state.raw_data = {"ams": []}
        await flow.on_fts_inlet_change(1, 0, "??")
        await flow.on_fts_inlet_change(1, 0, "A")
        world.commands.extrusion_cali_sel.assert_not_called()


class TestOfflineNotice:
    @pytest.mark.parametrize(("back_online", "sent"), [(False, 1), (True, 0)])
    async def test_only_a_lasting_outage_is_reported(self, world, printer_factory, back_online, sent):
        printer = await printer_factory(name="Werkbank")
        world.manager.is_connected.return_value = back_online
        with patch("backend.app.main.asyncio.sleep", AsyncMock()):
            await flow._maybe_notify_printer_offline(printer.id)
        calls = world.notification_service.on_printer_offline.await_args_list
        assert len(calls) == sent
        if sent:
            assert calls[0].args[:2] == (printer.id, "Werkbank")

    async def test_a_deleted_printer_is_not_reported(self, world):
        world.manager.is_connected.return_value = False
        with patch("backend.app.main.asyncio.sleep", AsyncMock()):
            await flow._maybe_notify_printer_offline(999)
        world.notification_service.on_printer_offline.assert_not_awaited()


class TestFaultNotice:
    def _fault(self, attr=0x05000200, code="0x8010", text="Düse prüfen"):
        return HMSError(code=code, attr=attr, module=5, severity=2, description=text)

    async def test_a_fault_is_reported_once_and_again_after_it_was_gone(self, world, printer_factory):
        printer = await printer_factory()
        world.state.hms_errors = [self._fault()]
        await flow.on_printer_status_change(printer.id, world.state)
        await flow.on_printer_status_change(printer.id, world.state)
        assert world.notification_service.on_printer_error.await_count == 1
        assert world.mqtt_relay.on_printer_error.await_count == 1

        # Kurz weg (Flackern): keine zweite Meldung. Länger als die Schonzeit weg: neue Meldung.
        for pause, expected in ((1, 1), (flow._HMS_CLEAR_GRACE_SECONDS + 1, 2)):
            world.state.hms_errors = []
            flow._hms_last_seen[printer.id] -= pause
            for _ in range(2):  # der Drucker sendet laufend denselben Stand
                await flow.on_printer_status_change(printer.id, world.state)
            world.state.hms_errors = [self._fault()]
            await flow.on_printer_status_change(printer.id, world.state)
            assert world.notification_service.on_printer_error.await_count == expected

    @pytest.mark.parametrize(
        "fault", [{"text": ""}, {"attr": 0x05000000, "code": "0x400E"}], ids=["ohne Text", "selbst abgebrochen"]
    )
    async def test_faults_without_news_value_are_not_reported(self, world, printer_factory, fault):
        printer = await printer_factory()
        world.state.hms_errors = [self._fault(**fault)]
        await flow.on_printer_status_change(printer.id, world.state)
        world.notification_service.on_printer_error.assert_not_awaited()


class TestPrintComplete:
    async def _finish(self, world, printer, status, **data):
        with (
            patch("backend.app.services.bambu_ftp.delete_file_async", AsyncMock()),
            patch("backend.app.services.camera.capture_finish_photo", AsyncMock(return_value=None)),
            patch("backend.app.main._FINISH_PHOTO_PRODUCER_WAIT_SECONDS", 0.05),
        ):
            await on_print_complete(
                printer.id,
                {"status": status, "filename": "wuerfel.gcode.3mf", "subtask_name": "wuerfel", **data},
            )
            async with asyncio.timeout(30):
                while not world.notification_service.on_print_complete.await_count:
                    await asyncio.sleep(0.05)
        return world.notification_service.on_print_complete.await_args

    async def _archive(self, archive_factory, printer):
        return await archive_factory(
            printer.id,
            filename="wuerfel.gcode.3mf",
            print_name="wuerfel",
            status="printing",
            started_at=datetime.now(),
            extra_data={"filament_slots": [{"slot_id": 1, "used_g": 50.0}]},
            with_run=False,
        )

    async def test_completed_print_closes_the_archive_and_reports_it(self, world, printer_factory, archive_factory):
        printer = await printer_factory(name="Werkbank")
        archive = await self._archive(archive_factory, printer)
        call = await self._finish(world, printer, "completed")
        async with world.sessions() as db:
            stored = await db.get(type(archive), archive.id)
        assert stored.status == "completed" and stored.completed_at is not None
        assert call.args[:3] == (printer.id, "Werkbank", "completed")
        assert call.kwargs["archive_data"]["actual_filament_grams"] == 50.0

    async def test_aborted_print_reports_only_the_used_share(self, world, printer_factory, archive_factory):
        printer = await printer_factory()
        archive = await self._archive(archive_factory, printer)
        call = await self._finish(world, printer, "failed", progress=20)
        async with world.sessions() as db:
            assert (await db.get(type(archive), archive.id)).status == "failed"
        report = call.kwargs["archive_data"]
        assert report["actual_filament_grams"] == 10.0
        assert report["filament_slots"][0]["used_g"] == 10.0
        assert report["progress"] == 20

    async def test_smart_plug_learns_the_result(self, world, printer_factory, archive_factory):
        printer = await printer_factory()
        await self._archive(archive_factory, printer)
        await self._finish(world, printer, "completed")
        args = world.smart_plug_manager.on_print_complete.await_args.args
        assert args[:2] == (printer.id, "completed")
