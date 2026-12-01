"""Unit-Tests für den 24/7 AutoFarm3D-Auswurf- und Plattenwechsel-Zyklus."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from httpx import AsyncClient

from backend.app.services import audit_log, auto_ejector, auto_plate_change, farm_loop_guard, hardware_extension


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    cfg = tmp_path / "hardware.json"
    monkeypatch.setattr(hardware_extension, "CONFIG_PATH", cfg)
    monkeypatch.setattr(
        auto_plate_change,
        "_config_path",
        lambda printer_id=None: cfg if printer_id is None else tmp_path / f"hardware_{printer_id}.json",
    )
    monkeypatch.setattr(audit_log, "LOG_PATH", tmp_path / "audit_log.jsonl")
    monkeypatch.setattr(farm_loop_guard, "_STATE_FILE", tmp_path / "farm_loop_state.json")
    monkeypatch.setattr(auto_ejector, "_CONFIG_FILE", tmp_path / "auto_ejector.json")
    # Eigene Kopie der Auswerfer-Einstellungen (Modul-Global); Auswerfer für diese Tests eingeschaltet.
    monkeypatch.setattr(auto_ejector, "_config", {**auto_ejector._config, "enabled": True})
    monkeypatch.setattr(auto_ejector, "_estop_active", lambda: False)

    async def _no_notify(_pid, _entry):
        return None

    monkeypatch.setattr(auto_plate_change, "_notify", _no_notify)
    monkeypatch.setattr(auto_plate_change, "_broadcast", lambda _payload: None)
    auto_plate_change._TASKS.clear()
    auto_plate_change._LAST.clear()


def test_auto_ejector_multipass_and_persistence(tmp_path):
    auto_ejector.update_ejector_config({"sweep_passes": 2, "sweep_z_mm": 7.5})
    assert (tmp_path / "auto_ejector.json").is_file()
    gcode = auto_ejector.build_toolhead_sweep_gcode(passes=2, sweep_z_mm=7.5)
    assert "(Hub 1)" in gcode
    assert "(Hub 2)" in gcode
    assert "G1 Z7.5 F1200" in gcode
    # Reset global default
    auto_ejector.update_ejector_config({"sweep_passes": 1, "sweep_z_mm": 8.0})


def test_cooldown_dwell_and_toolhead_sweep_mode(monkeypatch):
    sent_gcodes: list[str] = []
    client = SimpleNamespace(
        state=SimpleNamespace(connected=True),
        send_gcode=lambda g: sent_gcodes.append(g),
    )
    pm = SimpleNamespace(
        get_status=lambda _pid: SimpleNamespace(connected=True, state="FINISH", temperatures={"bed_temp": 29.0}),
        get_client=lambda _pid: client,
    )
    monkeypatch.setattr("backend.app.services.printer_manager.printer_manager", pm)

    sleeps: list[float] = []

    async def fake_sleep(sec):
        sleeps.append(sec)

    monkeypatch.setattr(auto_plate_change.asyncio, "sleep", fake_sleep)
    cfg = dict(
        auto_plate_change.DEFAULTS,
        enabled=True,
        mode="toolhead_sweep",
        cooldown_bed_temp=35.0,
        cooldown_dwell_seconds=20,
        poll_seconds=10,
        filament_type="PLA",
        auto_confirm_plate_clear=False,
        notify=False,
    )
    asyncio.run(auto_plate_change._run_change(11, "job_sweep", cfg))
    last = auto_plate_change.last_run(11)
    assert last["ok"] is True
    assert len(sent_gcodes) == 1
    assert sum(sleeps) == 20
    stats = farm_loop_guard.get_printer_stats(11)
    assert stats["total_cycles"] == 1
    assert stats["successful_cycles"] == 1


def test_closed_loop_retries_until_bed_clear(monkeypatch):
    eject_calls = 0

    class RetryHw:
        def status(self):
            return {"door": "closed", "busy": False, "supply_ready": 4, "storage_empty": 3}

        def verify_door_closed(self):
            return True, "Endschalter: geschlossen"

        def change_plate(self, _job):
            nonlocal eject_calls
            eject_calls += 1
            return True, f"eject #{eject_calls}"

    monkeypatch.setattr(
        "backend.app.services.printer_manager.printer_manager",
        SimpleNamespace(
            get_status=lambda _pid: SimpleNamespace(connected=True, state="FINISH", temperatures={"bed_temp": 30.0})
        ),
    )
    monkeypatch.setattr("backend.app.services.hardware_extension.get_hardware", lambda *a, **k: RetryHw())

    checks = iter([(False, "Objekt noch sichtbar."), (True, "Platte frei (96%).")])

    async def fake_confirm(_pid, _minc):
        return next(checks)

    monkeypatch.setattr(auto_plate_change, "_confirm_plate_clear", fake_confirm)

    async def instant_sleep(_sec):
        return None

    monkeypatch.setattr(auto_plate_change.asyncio, "sleep", instant_sleep)

    cfg = dict(
        auto_plate_change.DEFAULTS,
        enabled=True,
        auto_confirm_plate_clear=True,
        max_eject_retries=2,
        retry_delay_seconds=5,
        notify=False,
    )
    asyncio.run(auto_plate_change._run_change(12, "retry_job", cfg))
    last = auto_plate_change.last_run(12)
    assert last["ok"] is True
    assert eject_calls == 2
    assert "Platte frei (96%)." in last["message"]


def test_circuit_breaker_lockout_blocks_and_recovers(monkeypatch):
    class FailingHw:
        def status(self):
            return {"door": "closed", "busy": False, "supply_ready": 2, "storage_empty": 2}

        def verify_door_closed(self):
            return True, "Endschalter: geschlossen"

        def change_plate(self, _job):
            return False, "Servo blockiert"

    monkeypatch.setattr(
        "backend.app.services.printer_manager.printer_manager",
        SimpleNamespace(
            get_status=lambda _pid: SimpleNamespace(connected=True, state="FINISH", temperatures={"bed_temp": 30.0})
        ),
    )
    monkeypatch.setattr("backend.app.services.hardware_extension.get_hardware", lambda *a, **k: FailingHw())

    cfg = dict(auto_plate_change.DEFAULTS, enabled=True, max_consecutive_failures=3, notify=False)
    for _ in range(3):
        asyncio.run(auto_plate_change._run_change(13, "fail_job", cfg))

    locked, reason = farm_loop_guard.is_locked_out(13)
    assert locked is True
    assert "3 Fehlversuchen" in reason

    # Nächster Lauf wird sofort geblockt ohne Hardware anzufassen
    asyncio.run(auto_plate_change._run_change(13, "blocked_job", cfg))
    assert "24/7-Schutzsperre aktiv" in auto_plate_change.last_run(13)["message"]

    farm_loop_guard.reset_lockout(13)
    assert farm_loop_guard.is_locked_out(13)[0] is False


@pytest.mark.asyncio
async def test_hardware_24_7_preset_and_reset_lockout_endpoints(async_client: AsyncClient):
    farm_loop_guard.record_cycle(9, ok=False, duration_seconds=2.0, max_consecutive_failures=1, reason="Test-Jam")
    assert farm_loop_guard.is_locked_out(9)[0] is True

    preset_resp = await async_client.post("/api/v1/printers/9/hardware/auto-plate-change/preset/farm-24-7")
    assert preset_resp.status_code == 200
    ap = preset_resp.json()["auto_plate_change"]
    assert ap["cooldown_dwell_seconds"] == 20
    assert ap["max_eject_retries"] == 2
    assert ap["auto_confirm_plate_clear"] is True
    assert ap["loop_stats"]["locked_out"] is True

    reset_resp = await async_client.post("/api/v1/printers/9/hardware/auto-plate-change/reset-lockout")
    assert reset_resp.status_code == 200
    assert reset_resp.json()["auto_plate_change"]["loop_stats"]["locked_out"] is False
