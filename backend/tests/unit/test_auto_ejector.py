"""Unit-Tests für automatischen Druckbett-Auswurf (Phase 22)."""

from types import SimpleNamespace

import pytest
from httpx import AsyncClient

from backend.app.services import auto_ejector
from backend.app.services.auto_ejector import (
    build_toolhead_sweep_gcode,
    can_safely_eject,
    execute_part_ejection,
    get_ejector_config,
    get_material_eject_temp,
    sweep_travel_z,
    update_ejector_config,
)

_FACTORY_CONFIG = dict(auto_ejector._config)


@pytest.fixture(autouse=True)
def _isolated_ejector_cfg(tmp_path, monkeypatch):
    monkeypatch.setattr(auto_ejector, "_CONFIG_FILE", tmp_path / "auto_ejector.json")
    # Modul-Global: jede Prüfung startet mit einer frischen Kopie der Werkseinstellungen.
    monkeypatch.setattr(auto_ejector, "_config", dict(_FACTORY_CONFIG))
    monkeypatch.setattr(auto_ejector, "_estop_active", lambda: False)


class _Printer:
    """Druckerattrappe für ``printer_manager`` mit gesendeten G-Codes."""

    def __init__(self, *, state="FINISH", bed=28.0, connected=True, accept=True):
        self.sent: list[str] = []
        self.state = SimpleNamespace(
            connected=connected,
            state=state,
            temperatures={} if bed is None else {"bed_temp": bed},
        )
        self._accept = accept

    def send_gcode(self, gcode: str) -> bool:
        self.sent.append(gcode)
        return self._accept


def _use_printer(monkeypatch, printer: _Printer | None) -> None:
    pm = SimpleNamespace(
        get_client=lambda _pid: printer,
        get_status=lambda _pid: printer.state if printer else None,
    )
    monkeypatch.setattr("backend.app.services.printer_manager.printer_manager", pm)


def test_ejector_config_defaults_and_updates() -> None:
    cfg = get_ejector_config()
    # Ab Werk aus: der Auswurf bewegt den Werkzeugkopf und muss bewusst eingeschaltet werden.
    assert cfg["enabled"] is False
    assert cfg["mode"] == "toolhead_sweep"
    assert cfg["max_bed_temp_c"] == 35.0

    updated = update_ejector_config({"mode": "gpio_servo", "gpio_pin": 23, "max_bed_temp_c": 30.0})
    assert updated["mode"] == "gpio_servo"
    assert updated["gpio_pin"] == 23
    assert updated["max_bed_temp_c"] == 30.0


def test_material_eject_temperatures() -> None:
    assert get_material_eject_temp("PLA") == 32.0
    assert get_material_eject_temp("PETG") == 30.0
    assert get_material_eject_temp("ABS") == 45.0
    assert get_material_eject_temp("UNKNOWN_MATERIAL") == 35.0


def test_can_safely_eject_conditions() -> None:
    update_ejector_config({"enabled": True})
    # 1. Bett zu heiß für PLA (55°C > 32°C)
    safe, reason = can_safely_eject(current_bed_temp=55.0, filament_type="PLA", ignore_temp=False)
    assert safe is False
    assert "zu heiß" in reason

    # 2. Bett ausreichend abgekühlt (28°C <= 32°C)
    safe_cold, reason_cold = can_safely_eject(current_bed_temp=28.0, filament_type="PLA", ignore_temp=False)
    assert safe_cold is True
    assert "abgekühlt" in reason_cold

    # 3. Force-Override (Bett 60°C, aber ignore_temp=True)
    safe_force, reason_force = can_safely_eject(current_bed_temp=60.0, filament_type="PLA", ignore_temp=True)
    assert safe_force is True
    assert "übersprungen" in reason_force


def test_build_toolhead_sweep_gcode() -> None:
    gcode = build_toolhead_sweep_gcode(bed_width=256.0, bed_depth=256.0, travel_z_mm=40.0)
    assert "M104 S0" in gcode
    assert "G1 Z8 F1200" in gcode
    assert "Y20.0" in gcode
    assert "G1 X18 Y258" in gcode
    lines = gcode.splitlines()
    # Vor der ersten XY-Fahrt über das Bett steht der Kopf auf Überfahrhöhe.
    first_xy = next(i for i, line in enumerate(lines) if line.startswith("G1 X"))
    assert lines[first_xy - 1].startswith("G1 Z40 ")


def test_sweep_travel_height_follows_part_height() -> None:
    assert sweep_travel_z(None) == auto_ejector.UNKNOWN_PART_TRAVEL_Z_MM
    assert sweep_travel_z(5.0) == auto_ejector.MIN_TRAVEL_Z_MM
    assert sweep_travel_z(80.0) == 90.0
    assert sweep_travel_z(235.0) is None

    tall = build_toolhead_sweep_gcode(travel_z_mm=sweep_travel_z(80.0))
    assert "G1 Z25 " not in tall
    assert tall.count("G1 Z90 F1200") >= 2
    assert "G1 Z90 F2000" in tall  # Parkhöhe nie unter der Überfahrhöhe


def test_execute_refuses_when_disabled(monkeypatch) -> None:
    printer = _Printer()
    _use_printer(monkeypatch, printer)
    res = execute_part_ejection(printer_id=1, filament_type="PLA")
    assert res["success"] is False
    assert res["hardware_executed"] is False
    assert "deaktiviert" in res["reason"]
    assert printer.sent == []


def test_execute_uses_measured_bed_temperature(monkeypatch) -> None:
    update_ejector_config({"enabled": True})
    hot = _Printer(bed=60.0)
    _use_printer(monkeypatch, hot)
    # Ein mitgeschickter Wunschwert gibt nichts frei: gemessen sind 60 °C.
    res = execute_part_ejection(printer_id=1, current_bed_temp=20.0, filament_type="PLA")
    assert res["success"] is False
    assert "zu heiß" in res["reason"]
    assert res["current_bed_temp_c"] == 60.0
    assert hot.sent == []

    cold = _Printer(bed=28.0)
    _use_printer(monkeypatch, cold)
    res_ok = execute_part_ejection(printer_id=1, filament_type="PLA", part_height_mm=30.0)
    assert res_ok["success"] is True
    assert res_ok["ejected"] is True
    assert res_ok["hardware_executed"] is True
    assert len(cold.sent) == 1
    assert "G1 Z40 F1200" in cold.sent[0]


@pytest.mark.parametrize("printer_state", ["RUNNING", "PREPARE", "PAUSE", "UNKNOWN", ""])
def test_execute_refuses_while_printing_or_unknown(monkeypatch, printer_state) -> None:
    update_ejector_config({"enabled": True})
    printer = _Printer(state=printer_state, bed=25.0)
    _use_printer(monkeypatch, printer)
    res = execute_part_ejection(printer_id=1, force=True)
    assert res["success"] is False
    assert printer.sent == []


def test_execute_refuses_on_estop_even_with_force(monkeypatch) -> None:
    update_ejector_config({"enabled": True})
    monkeypatch.setattr(auto_ejector, "_estop_active", lambda: True)
    printer = _Printer()
    _use_printer(monkeypatch, printer)
    res = execute_part_ejection(printer_id=1, force=True)
    assert res["success"] is False
    assert "Not-Halt" in res["reason"]
    assert printer.sent == []


def test_execute_refuses_offline_unknown_temp_and_tall_parts(monkeypatch) -> None:
    update_ejector_config({"enabled": True})

    _use_printer(monkeypatch, None)
    assert "nicht verbunden" in execute_part_ejection(printer_id=1)["reason"]

    offline = _Printer(connected=False)
    _use_printer(monkeypatch, offline)
    assert "nicht verbunden" in execute_part_ejection(printer_id=1)["reason"]

    no_temp = _Printer(bed=None)
    _use_printer(monkeypatch, no_temp)
    res = execute_part_ejection(printer_id=1)
    assert res["success"] is False
    assert "unbekannt" in res["reason"]
    assert no_temp.sent == []

    printer = _Printer()
    _use_printer(monkeypatch, printer)
    res_tall = execute_part_ejection(printer_id=1, part_height_mm=235.0)
    assert res_tall["success"] is False
    assert "zu hoch" in res_tall["reason"]
    assert printer.sent == []


def test_execute_reports_failure_when_printer_rejects_gcode(monkeypatch) -> None:
    update_ejector_config({"enabled": True})
    printer = _Printer(accept=False)
    _use_printer(monkeypatch, printer)
    res = execute_part_ejection(printer_id=1)
    assert res["success"] is False
    assert res["ejected"] is False


def test_gpio_modes_do_not_claim_success(monkeypatch) -> None:
    update_ejector_config({"enabled": True})
    printer = _Printer()
    _use_printer(monkeypatch, printer)
    res = execute_part_ejection(printer_id=1, mode_override="gpio_servo")
    assert res["success"] is False
    assert res["hardware_executed"] is False
    assert "nicht an die Hardware angebunden" in res["reason"]


@pytest.mark.asyncio
async def test_auto_ejector_api_endpoints(async_client: AsyncClient, monkeypatch) -> None:
    printer = _Printer(bed=26.0)
    _use_printer(monkeypatch, printer)

    # 1. Config GET — ab Werk aus
    cfg_resp = await async_client.get("/api/v1/automation/ejector/config")
    assert cfg_resp.status_code == 200
    assert cfg_resp.json()["enabled"] is False

    # 2. Config PUT
    put_resp = await async_client.put(
        "/api/v1/automation/ejector/config",
        json={"max_bed_temp_c": 33.0, "enabled": True},
    )
    assert put_resp.status_code == 200
    assert put_resp.json()["max_bed_temp_c"] == 33.0
    assert put_resp.json()["enabled"] is True

    # 3. Status GET — Temperatur kommt vom Drucker, nicht aus der Anfrage
    st_resp = await async_client.get("/api/v1/automation/ejector/status/1?current_bed_temp_c=99&filament_type=PLA")
    assert st_resp.status_code == 200
    assert st_resp.json()["can_eject"] is True
    assert st_resp.json()["current_bed_temp_c"] == 26.0

    # 4. Trigger POST — ein mitgeschicktes current_bed_temp_c älterer Clients wird ignoriert
    trig_resp = await async_client.post(
        "/api/v1/automation/ejector/trigger",
        json={"printer_id": "1", "current_bed_temp_c": 99.0, "filament_type": "PLA", "part_height_mm": 20},
    )
    assert trig_resp.status_code == 200
    assert trig_resp.json()["ejected"] is True
    assert len(printer.sent) == 1
