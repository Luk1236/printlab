"""Verlaufs- und Laufzeitschleifen: genau ein Durchlauf gegen eine echte Datenbank."""

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import backend.app.main as main
from backend.app.models.ams_history import AMSSensorHistory
from backend.app.models.printer import Printer
from backend.app.models.printer_sensor_history import PrinterSensorHistory
from backend.app.models.settings import Settings
from backend.app.services import history_runtime as hr


@pytest.fixture(autouse=True)
def _reset_module_state(monkeypatch):
    monkeypatch.setattr(hr, "_ams_cleanup_counter", 0)
    monkeypatch.setattr(hr, "_printer_sensor_cleanup_counter", 0)
    before = dict(hr._ams_alarm_cooldown)
    hr._ams_alarm_cooldown.clear()
    yield
    hr._ams_alarm_cooldown.clear()
    hr._ams_alarm_cooldown.update(before)


@pytest.fixture
def maker(test_engine):
    return async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)


@pytest.fixture
async def printer(maker):
    async with maker() as db:
        row = Printer(name="P1", serial_number="S1", ip_address="192.0.2.1", access_code="x", is_active=True)
        db.add(row)
        await db.commit()
        return row.id


@pytest.fixture
def service():
    names = ("on_ams_humidity_high", "on_ams_ht_humidity_high", "on_ams_temperature_high", "on_ams_ht_temperature_high")
    mock = MagicMock()
    for name in names:
        setattr(mock, name, AsyncMock())
    return mock


async def _one_pass(loop, maker, state, service=None):
    """Startet ``loop``, lässt die Anlaufpause aus und bricht am Ende des ersten Durchlaufs ab."""
    calls = []

    async def fake_sleep(seconds):
        calls.append(seconds)
        if len(calls) > 1:
            raise asyncio.CancelledError

    with (
        patch.object(main, "async_session", maker),
        patch.object(main, "notification_service", service or MagicMock()),
        patch.object(main.printer_manager, "get_status", return_value=state),
        patch.object(main.asyncio, "sleep", fake_sleep),
    ):
        try:
            await loop()
        except asyncio.CancelledError:
            pass
    return calls


async def _rows(maker, model):
    async with maker() as db:
        return (await db.execute(select(model).order_by(model.id))).scalars().all()


async def _settings(maker, **values):
    async with maker() as db:
        db.add_all(Settings(key=k, value=v) for k, v in values.items())
        await db.commit()


def _ams(*units, connected=True):
    return SimpleNamespace(connected=connected, raw_data={"ams": list(units)})


def _unit(ams_id=0, humidity="70", temp="25.0", **extra):
    return {
        "id": str(ams_id),
        "humidity": "2",
        "humidity_raw": humidity,
        "temp": temp,
        "tray_exist_bits": "1",
        "tray": [{"tray_type": "PLA"}],
        **extra,
    }


class TestAmsHistory:
    async def test_reading_is_stored_and_the_alarm_sent_once_per_hour(self, maker, printer, service):
        for _ in range(2):
            assert await _one_pass(hr.record_ams_history, maker, _ams(_unit()), service) == [10, 300]
        rows = await _rows(maker, AMSSensorHistory)
        assert [(r.printer_id, r.ams_id, r.humidity, r.temperature) for r in rows] == [(printer, 0, 70, 25.0)] * 2
        service.on_ams_humidity_high.assert_awaited_once()
        assert service.on_ams_humidity_high.await_args.args[2:5] == ("AMS-A", 70, 60.0)

        key = f"{printer}:0:humidity"
        hr._ams_alarm_cooldown[key] -= timedelta(minutes=hr.AMS_ALARM_COOLDOWN_MINUTES)
        await _one_pass(hr.record_ams_history, maker, _ams(_unit()), service)
        assert service.on_ams_humidity_high.await_count == 2

    async def test_ams_ht_has_its_own_alarm_and_label(self, maker, printer, service):
        await _one_pass(hr.record_ams_history, maker, _ams(_unit(129, temp="50")), service)
        assert service.on_ams_ht_humidity_high.await_args.args[2] == "HT-B"
        assert service.on_ams_ht_temperature_high.await_args.args[2:5] == ("HT-B", 50.0, 35.0)
        service.on_ams_humidity_high.assert_not_awaited()

    async def test_empty_unit_is_recorded_without_alarm(self, maker, printer, service):
        await _one_pass(hr.record_ams_history, maker, _ams(_unit(temp="50", tray_exist_bits="0")), service)
        assert len(await _rows(maker, AMSSensorHistory)) == 1
        service.on_ams_humidity_high.assert_not_awaited()
        service.on_ams_temperature_high.assert_not_awaited()

    async def test_thresholds_come_from_the_settings(self, maker, printer, service):
        await _settings(maker, ams_humidity_fair="80", ams_temp_fair="unsinn", ams_humidity_thresholds='{"pla": 65}')
        await _one_pass(hr.record_ams_history, maker, _ams(_unit()), service)
        assert service.on_ams_humidity_high.await_args.args[4] == 65.0

    @pytest.mark.parametrize("broken", ["{kaputt", "[1]", '{"PLA": "x"}'])
    async def test_broken_overrides_fall_back_to_the_general_threshold(self, maker, printer, service, broken):
        await _settings(maker, ams_humidity_fair="80", ams_humidity_thresholds=broken)
        await _one_pass(hr.record_ams_history, maker, _ams(_unit()), service)
        service.on_ams_humidity_high.assert_not_awaited()

    async def test_failed_notification_does_not_lose_the_reading(self, maker, printer, service):
        service.on_ams_humidity_high.side_effect = RuntimeError("offline")
        assert await _one_pass(hr.record_ams_history, maker, _ams(_unit()), service) == [10, 300]
        assert len(await _rows(maker, AMSSensorHistory)) == 1

    @pytest.mark.parametrize(
        "state",
        [
            None,
            _ams(_unit(), connected=False),
            SimpleNamespace(connected=True, raw_data={}),
            SimpleNamespace(connected=True, raw_data={"ams": "x"}),
            _ams({"id": 0, "temp": "unsinn"}),
        ],
    )
    async def test_missing_or_stale_data_is_not_recorded(self, maker, printer, service, state):
        assert await _one_pass(hr.record_ams_history, maker, state, service) == [10, 300]
        assert await _rows(maker, AMSSensorHistory) == []

    async def test_old_readings_are_removed_once_a_day(self, maker, printer, monkeypatch):
        await _settings(maker, ams_history_retention_days="7")
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        async with maker() as db:
            for days in (8, 6):
                db.add(AMSSensorHistory(printer_id=printer, ams_id=0, recorded_at=now - timedelta(days=days)))
            await db.commit()
        await _one_pass(hr.record_ams_history, maker, None)
        assert len(await _rows(maker, AMSSensorHistory)) == 2
        monkeypatch.setattr(hr, "_ams_cleanup_counter", 287)
        await _one_pass(hr.record_ams_history, maker, None)
        assert len(await _rows(maker, AMSSensorHistory)) == 1
        assert hr._ams_cleanup_counter == 0

    async def test_database_failure_backs_off_instead_of_ending_the_loop(self):
        assert await _one_pass_expecting_retry(hr.record_ams_history) == [10, 60]


async def _one_pass_expecting_retry(loop):
    return await _one_pass(loop, MagicMock(side_effect=RuntimeError("Datenbank gesperrt")), None)


class TestPrinterSensorHistory:
    async def test_only_known_and_readable_sensors_are_stored(self, maker, printer):
        temps = {"nozzle": "210.5", "nozzle_target": 220, "bed": 60, "bed_target": "?", "chamber": "x", "fan": 1}
        state = SimpleNamespace(connected=True, temperatures=temps)
        assert await _one_pass(hr.record_printer_sensor_history, maker, state) == [10, 60]
        rows = await _rows(maker, PrinterSensorHistory)
        assert [(r.sensor_kind, r.value, r.target) for r in rows] == [("nozzle", 210.5, 220.0), ("bed", 60.0, None)]

    @pytest.mark.parametrize(
        "state",
        [
            None,
            SimpleNamespace(connected=False, temperatures={"bed": 60}),
            SimpleNamespace(connected=True, temperatures=None),
            SimpleNamespace(connected=True, temperatures=[1]),
        ],
    )
    async def test_nothing_is_stored_without_live_data(self, maker, printer, state):
        await _one_pass(hr.record_printer_sensor_history, maker, state)
        assert await _rows(maker, PrinterSensorHistory) == []

    async def test_default_retention_is_thirty_days(self, maker, printer, monkeypatch):
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        async with maker() as db:
            for days in (31, 29):
                db.add(
                    PrinterSensorHistory(
                        printer_id=printer, sensor_kind="bed", value=1.0, recorded_at=now - timedelta(days=days)
                    )
                )
            await db.commit()
        monkeypatch.setattr(hr, "_printer_sensor_cleanup_counter", 24 * 60 - 1)
        await _one_pass(hr.record_printer_sensor_history, maker, None)
        assert len(await _rows(maker, PrinterSensorHistory)) == 1

    async def test_failure_is_retried(self):
        assert await _one_pass_expecting_retry(hr.record_printer_sensor_history) == [10, 60]


class TestRuntime:
    @staticmethod
    async def _prepare(maker, printer_id, seconds, ago):
        async with maker() as db:
            row = await db.get(Printer, printer_id)
            row.runtime_seconds = seconds
            row.last_runtime_update = None if ago is None else datetime.now(timezone.utc) - timedelta(seconds=ago)
            await db.commit()

    @staticmethod
    async def _result(maker, printer_id):
        async with maker() as db:
            row = await db.get(Printer, printer_id)
            return row.runtime_seconds, row.last_runtime_update

    async def test_running_time_adds_up(self, maker, printer):
        await self._prepare(maker, printer, 100, 30)
        await _one_pass(hr.track_printer_runtime, maker, SimpleNamespace(connected=True, state="RUNNING"))
        seconds, last = await self._result(maker, printer)
        assert 129 <= seconds <= 140
        assert last is not None

    async def test_first_sighting_only_starts_the_clock(self, maker, printer):
        await self._prepare(maker, printer, 100, None)
        await _one_pass(hr.track_printer_runtime, maker, SimpleNamespace(connected=True, state="RUNNING"))
        seconds, last = await self._result(maker, printer)
        assert seconds == 100
        assert last is not None

    async def test_clock_set_back_never_subtracts(self, maker, printer):
        await self._prepare(maker, printer, 100, -3600)
        await _one_pass(hr.track_printer_runtime, maker, SimpleNamespace(connected=True, state="RUNNING"))
        assert (await self._result(maker, printer))[0] == 100

    async def test_end_of_print_stops_the_clock(self, maker, printer):
        await self._prepare(maker, printer, 100, 30)
        await _one_pass(hr.track_printer_runtime, maker, SimpleNamespace(connected=True, state="FINISH"))
        assert await self._result(maker, printer) == (100, None)

    @pytest.mark.parametrize("state", [None, SimpleNamespace(connected=False, state="RUNNING")])
    async def test_offline_printer_is_left_alone(self, maker, printer, state):
        await self._prepare(maker, printer, 100, 30)
        await _one_pass(hr.track_printer_runtime, maker, state)
        seconds, last = await self._result(maker, printer)
        assert seconds == 100
        assert last is not None

    async def test_failure_does_not_end_the_loop(self):
        assert await _one_pass_expecting_retry(hr.track_printer_runtime) == [15, 30]


@pytest.mark.parametrize(
    ("start", "stop", "slot", "loop"),
    [
        ("start_ams_history_recording", "stop_ams_history_recording", "_ams_history_task", "record_ams_history"),
        (
            "start_printer_sensor_history_recording",
            "stop_printer_sensor_history_recording",
            "_printer_sensor_history_task",
            "record_printer_sensor_history",
        ),
        ("start_runtime_tracking", "stop_runtime_tracking", "_runtime_tracking_task", "track_printer_runtime"),
    ],
)
async def test_start_runs_one_task_and_stop_ends_it(monkeypatch, start, stop, slot, loop):
    monkeypatch.setattr(hr, slot, None)
    monkeypatch.setattr(hr, loop, lambda: asyncio.Event().wait())
    getattr(hr, start)()
    task = getattr(hr, slot)
    getattr(hr, start)()
    assert getattr(hr, slot) is task
    getattr(hr, stop)()
    assert getattr(hr, slot) is None
    with pytest.raises(asyncio.CancelledError):
        await task
    getattr(hr, stop)()
