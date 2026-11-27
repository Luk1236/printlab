"""Unit- und Routen-Tests für den echten SCARA-Hardware-Treiber (plate_changer_driver)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient

from backend.app.services import plate_changer as pc, plate_changer_arm as arm
from backend.app.services.plate_changer_driver import (
    TELESCOPIC_MAX_Y,
    TELESCOPIC_PARK_Z,
    TELESCOPIC_PLATE_X,
    TELESCOPIC_SLOT_DIP_Y,
    GcodeStepperController,
    HardwareDriverError,
    ScaraHardwareDriver,
    Sts3215Bus,
    TelescopicCabinetDriver,
    save_driver_config,
)
from backend.app.services.plate_station_service import (
    PlateSlotStatus,
    PlateStationService,
    PlateStationState,
    PlateType,
    SimulatedDriver,
    get_plate_station,
)


class FakeBusSerial:
    """Simuliert die serielle Leitung des Feetech STS3215-Busses."""

    def __init__(self, *, respond: bool = True, position_steps: int = 2048) -> None:
        self.respond = respond
        self.position_steps = position_steps
        self.packets: list[bytes] = []
        self._pending: bytes = b""
        self.is_open = True

    def reset_input_buffer(self) -> None:
        self._pending = b""

    def write(self, data: bytes) -> int:
        self.packets.append(data)
        servo_id = data[2]
        inst = data[4]
        if not self.respond or servo_id == 254:
            self._pending = b""
        elif inst == 0x02:  # READ present position (2 bytes)
            lo = self.position_steps & 0xFF
            hi = (self.position_steps >> 8) & 0xFF
            length = 4
            chk = (~(servo_id + length + 0 + lo + hi)) & 0xFF
            self._pending = bytes([0xFF, 0xFF, servo_id, length, 0, lo, hi, chk])
        else:
            length = 2
            chk = (~(servo_id + length + 0)) & 0xFF
            self._pending = bytes([0xFF, 0xFF, servo_id, length, 0, chk])
        return len(data)

    def read(self, n: int) -> bytes:
        chunk = self._pending[:n]
        self._pending = self._pending[n:]
        return chunk

    def flush(self) -> None:
        return None

    def close(self) -> None:
        self.is_open = False


class FakeStepperSerial:
    """Simuliert ein USB-G-Code-Controllerboard."""

    def __init__(self, *, reply: bytes = b"ok\n") -> None:
        self.reply = reply
        self.commands: list[str] = []
        self.is_open = True

    def write(self, data: bytes) -> int:
        self.commands.append(data.decode("ascii").strip())
        return len(data)

    def readline(self) -> bytes:
        return self.reply

    def flush(self) -> None:
        return None

    def close(self) -> None:
        self.is_open = False


class FakeGpioMechanik:
    def __init__(self, *, door_ok: bool = True, wash_ok: bool = True) -> None:
        self.door_ok = door_ok
        self.wash_ok = wash_ok
        self.calls: list[str] = []

    def door_open(self) -> bool:
        self.calls.append("door_open")
        return self.door_ok

    def door_close(self) -> bool:
        self.calls.append("door_close")
        return self.door_ok

    def wash(self) -> bool:
        self.calls.append("wash")
        return self.wash_ok

    def wash_begin(self) -> bool:
        self.calls.append("wash_begin")
        return self.wash_ok

    def wash_end(self) -> bool:
        self.calls.append("wash_end")
        return True

    def stop(self) -> None:
        self.calls.append("stop")

    def cleanup(self) -> None:
        self.calls.append("cleanup")


class TestSts3215Bus:
    def test_packet_checksum_and_position_conversion(self):
        pkt = Sts3215Bus.build_packet(1, 0x01)
        assert pkt == bytes([0xFF, 0xFF, 0x01, 0x02, 0x01, 0xFB])
        assert Sts3215Bus.verify_checksum(pkt)
        assert not Sts3215Bus.verify_checksum(pkt[:-1] + b"\x00")

    def test_ping_move_and_read_roundtrip(self):
        fake = FakeBusSerial(position_steps=2560)
        bus = Sts3215Bus("COM_TEST", serial_factory=lambda *_: fake)
        assert bus.ping(1) is True
        bus.set_torque(1, True)
        steps = bus.move_to_deg(1, 90.0)
        assert steps == 3072
        hook_steps = bus.move_hook_mm(4, arm.HOOK_STROKE)
        assert 2048 < hook_steps <= 32766
        assert bus.read_position_steps(1) == 2560
        assert all(Sts3215Bus.verify_checksum(p) for p in fake.packets)

    def test_unresponsive_or_out_of_range_raises(self):
        silent = FakeBusSerial(respond=False)
        bus = Sts3215Bus("COM_TEST", serial_factory=lambda *_: silent)
        assert bus.ping(1) is False
        with pytest.raises(HardwareDriverError):
            bus.move_to_deg(1, 185.0)
        with pytest.raises(HardwareDriverError):
            bus.set_torque(1, True)


class TestGcodeStepperController:
    def test_homing_moves_and_magnet(self):
        fake = FakeStepperSerial()
        ctrl = GcodeStepperController("COM_STEP", serial_factory=lambda *_: fake)
        ctrl.home_z_then_y()
        ctrl.move(y_mm=arm.WORK_Y, z_mm=220.0, feedrate_mm_min=3000)
        ctrl.set_magnet(True)
        ctrl.set_magnet(False)
        ctrl.disable_motors()
        assert fake.commands[:4] == ["G90", "G21", "G28 Z", "G28 Y"]
        assert f"G1 Y{arm.WORK_Y:.2f} Z220.00 F3000" in fake.commands
        assert "M106 S255" in fake.commands
        assert "M107" in fake.commands
        assert fake.commands[-1] == "M84"

    def test_soft_limits_and_board_error_raise(self):
        err = FakeStepperSerial(reply=b"error: Endstop hit\n")
        ctrl = GcodeStepperController("COM_STEP", serial_factory=lambda *_: err)
        with pytest.raises(HardwareDriverError, match="Y-Ziel"):
            ctrl.move(y_mm=200.0)
        with pytest.raises(HardwareDriverError, match="Stepper-Board"):
            ctrl.send("G28 Z")


class TestScaraHardwareDriver:
    def _make_driver(self, tmp_path: Path, *, calibrated: bool = True):
        cfg_path = tmp_path / "plate_station_config.json"
        save_driver_config(
            cfg_path,
            {
                "mode": "hardware",
                "kinematics": "scara",
                "calibrated": calibrated,
                "step_delay_s": 0.0,
                "servo_ids": {"shoulder": 1, "elbow": 2, "wrist": 3, "hook": 4},
                "zero_offsets": {"shoulder": 2048, "elbow": 2048, "wrist": 2048, "hook": 2048},
                "servo_directions": {"shoulder": 1, "elbow": 1, "wrist": 1, "hook": 1},
                "hook_steps_per_mm": 102.4,
                "y_feedrate_mm_min": 6000,
                "z_feedrate_mm_min": 900,
                "servo_speed": 1200,
                "servo_acc": 50,
                "use_gpio_mechanik": True,
            },
        )
        bus_ser = FakeBusSerial()
        stp_ser = FakeStepperSerial()
        gpio = FakeGpioMechanik()
        bus = Sts3215Bus("MEM_BUS", serial_factory=lambda *_: bus_ser)
        stepper = GcodeStepperController("MEM_STP", serial_factory=lambda *_: stp_ser)
        drv = ScaraHardwareDriver(cfg_path, bus=bus, stepper=stepper, gpio_factory=lambda: gpio)
        return drv, bus_ser, stp_ser, gpio

    @pytest.mark.asyncio
    async def test_fail_closed_without_calibration_or_homing(self, tmp_path: Path):
        uncal, *_ = self._make_driver(tmp_path, calibrated=False)
        with pytest.raises(HardwareDriverError, match="calibrated=false"):
            await uncal.home()
        with pytest.raises(HardwareDriverError, match="calibrated=false"):
            await uncal.run_phase(pc.PHASES[0])

        cal, *_ = self._make_driver(tmp_path, calibrated=True)
        with pytest.raises(HardwareDriverError, match="Referenzfahrt"):
            await cal.run_phase(pc.PHASES[2])
        with pytest.raises(HardwareDriverError, match="Referenzfahrt"):
            await cal.wash_plate(1)

    @pytest.mark.asyncio
    async def test_full_swap_wash_and_abort_sequence(self, tmp_path: Path):
        drv, bus_ser, stp_ser, gpio = self._make_driver(tmp_path, calibrated=True)
        home_res = await drv.home()
        assert home_res["is_homed"] is True
        assert "G28 Z" in stp_ser.commands and "G28 Y" in stp_ser.commands

        for phase in pc.PHASES:
            await drv.run_phase(phase, empty_slot=3, fresh_slot=0)

        assert "door_open" in gpio.calls
        assert "door_close" in gpio.calls
        assert "M106 S255" in stp_ser.commands
        assert "M107" in stp_ser.commands
        assert len(bus_ser.packets) > 40

        await drv.wash_plate(2)
        assert "wash" in gpio.calls

        # Abbruch schaltet Servos drehmomentfrei, Motoren mit M84 aus, hält aber Magnetzustand (§6.2)
        before_abort_cmds = len(stp_ser.commands)
        await drv.abort()
        assert drv.is_homed is False
        assert stp_ser.commands[-1] == "M84"
        assert "M107" not in stp_ser.commands[before_abort_cmds:]
        assert "stop" in gpio.calls

    @pytest.mark.asyncio
    async def test_service_and_driver_api_routes(self, async_client: AsyncClient, tmp_path: Path, monkeypatch):
        from backend.app.services.plate_station_service import plate_station_service

        monkeypatch.setattr(plate_station_service, "state_file", tmp_path / "plate_station_state.json")
        monkeypatch.setattr(plate_station_service, "config_file", tmp_path / "plate_station_config.json")
        monkeypatch.setattr(plate_station_service, "state", PlateStationState())
        monkeypatch.setattr(plate_station_service, "driver", SimulatedDriver())

        res_get = await async_client.get("/api/v1/fleet/plate-station/driver")
        assert res_get.status_code == 200
        assert res_get.json()["mode"] == "simulated"

        res_home = await async_client.post("/api/v1/fleet/plate-station/home")
        assert res_home.status_code == 200
        assert res_home.json()["simulated"] is True

        # Auf Hardware umstellen ohne Kalibrierung -> Home muss 400 (Fail-Closed) melden
        res_set = await async_client.post(
            "/api/v1/fleet/plate-station/driver",
            json={"mode": "hardware", "calibrated": False, "stepper_port": "/dev/ttyACM9"},
        )
        assert res_set.status_code == 200
        assert res_set.json()["mode"] == "hardware"
        assert res_set.json()["simulated"] is False

        res_blocked_home = await async_client.post("/api/v1/fleet/plate-station/home")
        assert res_blocked_home.status_code == 400
        assert "calibrated=false" in res_blocked_home.json()["detail"]

        saved = json.loads((tmp_path / "plate_station_config.json").read_text(encoding="utf-8"))
        assert saved["stepper_port"] == "/dev/ttyACM9"

        # Singleton sauber wieder zurück auf Simulation setzen
        res_reset = await async_client.post("/api/v1/fleet/plate-station/driver", json={"mode": "simulated"})
        assert res_reset.status_code == 200
        assert res_reset.json()["simulated"] is True


class TestTelescopicAndEnhancements:
    """Prüft alle 10 Software-Verbesserungen (V1–V10) inkl. TelescopicCabinetDriver."""

    def _make_telescopic(self, tmp_path: Path, *, calibrated: bool = True, verify_hook: bool = False):
        cfg_path = tmp_path / "telescopic_cfg.json"
        save_driver_config(
            cfg_path,
            {
                "mode": "hardware",
                "kinematics": "telescopic",
                "calibrated": calibrated,
                "step_delay_s": 0.0,
                "servo_ids": {"shoulder": 1, "elbow": 2, "wrist": 3, "hook": 4},
                "zero_offsets": {"shoulder": 2048, "elbow": 2048, "wrist": 2048, "hook": 2048},
                "servo_directions": {"shoulder": 1, "elbow": 1, "wrist": 1, "hook": 1},
                "hook_steps_per_mm": 102.4,
                "x_feedrate_mm_min": 6000,
                "y_feedrate_mm_min": 6000,
                "z_feedrate_mm_min": 900,
                "magnet_hold_pwm": 140,
                "verify_hook_position": verify_hook,
                "use_gpio_mechanik": True,
            },
        )
        bus_ser = FakeBusSerial(position_steps=2048)
        stp_ser = FakeStepperSerial()
        gpio = FakeGpioMechanik()
        bus = Sts3215Bus("MEM_BUS", serial_factory=lambda *_: bus_ser)
        stepper = GcodeStepperController("MEM_STP", serial_factory=lambda *_: stp_ser)
        drv = TelescopicCabinetDriver(cfg_path, bus=bus, stepper=stepper, gpio_factory=lambda: gpio)
        return drv, bus_ser, stp_ser, gpio

    def test_v4_peak_and_hold_magnet_and_safe_release(self):
        fake = FakeStepperSerial()
        ctrl = GcodeStepperController("COM_STEP", serial_factory=lambda *_: fake)
        ctrl.set_magnet(True, hold_pwm=140)
        assert fake.commands[-2:] == ["M106 S255", "M106 S140"]
        assert ctrl.release_magnet_if_safe(hook_mm=120.0) is False
        assert ctrl.release_magnet_if_safe(hook_mm=5.0) is True
        assert fake.commands[-1] == "M107"
        ctrl.quickstop()
        assert fake.commands[-2:] == ["M410", "M84"]

    def test_v5_sts3215_diagnostics_and_slip_error(self):
        fake = FakeBusSerial(position_steps=2560)
        bus = Sts3215Bus("COM_TEST", serial_factory=lambda *_: fake)
        diag = bus.read_diagnostics(4)
        assert diag["position_steps"] == 2560
        assert bus.verify_position(4, 2550, tolerance_steps=40) == 2560
        with pytest.raises(HardwareDriverError, match="Schleppfehler"):
            bus.verify_position(4, 2048, tolerance_steps=40)

    def test_v2_three_hardware_interlocks_block_unsafe_moves(self):
        fake = FakeStepperSerial()
        ctrl = GcodeStepperController("COM_STEP", serial_factory=lambda *_: fake)
        ctrl.home_telescopic()
        # 1. Z-Fahrt bei eingefahrenem Teleskop (Gabel im Parkfach)
        with pytest.raises(HardwareDriverError, match="Interlock: Z-Fahrt"):
            ctrl.move_telescopic(z_mm=220.0)
        # 2. Querfahrt bei eingefahrenem Teleskop
        with pytest.raises(HardwareDriverError, match="Interlock: Querfahrt X"):
            ctrl.move_telescopic(x_mm=100.0)
        # 3. Ausfahren, dann vor das Bett bei geschlossener Tür
        ctrl.move_telescopic(y_mm=TELESCOPIC_MAX_Y)
        with pytest.raises(HardwareDriverError, match="geöffnete Druckertür"):
            ctrl.move_telescopic(x_mm=0.0, door_open=False)
        # 4. Auf Betthöhe am Schrank tief einziehen: nur im Parkfach erlaubt
        ctrl.move_telescopic(z_mm=pc.Z_SWAP)
        with pytest.raises(HardwareDriverError, match="Interlock: Einziehen"):
            ctrl.move_telescopic(y_mm=0.0)
        # 5. Z-Fahrt in Greifstellung am Fach (Gabel steckt im Schrank)
        ctrl.move_telescopic(y_mm=TELESCOPIC_SLOT_DIP_Y)
        with pytest.raises(HardwareDriverError, match="Interlock: Z-Fahrt"):
            ctrl.move_telescopic(z_mm=pc.SLOT_Z[0])

    @pytest.mark.asyncio
    async def test_v2_v3_telescopic_full_swap_wash_and_abort(self, tmp_path: Path):
        drv, _bus_ser, stp_ser, gpio = self._make_telescopic(tmp_path)
        res = await drv.home()
        assert res["is_homed"] is True
        assert "G28 X" in stp_ser.commands and "G28 Y" in stp_ser.commands and "G28 Z" in stp_ser.commands

        for phase in pc.PHASES:
            await drv.run_phase(phase, empty_slot=0, fresh_slot=1)

        assert "M106 S255" in stp_ser.commands and "M106 S140" in stp_ser.commands
        assert "door_open" in gpio.calls and "door_close" in gpio.calls

        await drv.wash_plate(1)
        assert gpio.calls.index("wash_begin") < gpio.calls.index("wash_end") and "wash" not in gpio.calls

        # Sub-Phasen-Sofortabbruch (V3): gesetztes _abort_event blockiert direkt nächste Bewegung
        await drv.abort()
        assert drv.is_homed is False
        drv.is_homed = True
        with pytest.raises(HardwareDriverError, match="Abbruch"):
            drv._execute_waypoint_sync(
                {"x": TELESCOPIC_PLATE_X, "y": 0, "z": TELESCOPIC_PARK_Z, "hook_mm": 0, "magnet": False}
            )

    @pytest.mark.asyncio
    async def test_rollers_run_while_the_plate_oscillates_over_them(self, tmp_path: Path):
        """Früher lief das Waschprogramm schon beim Einfahren, als die Platte noch auf der Gabel lag."""
        drv, _bus_ser, _stp_ser, gpio = self._make_telescopic(tmp_path)
        await drv.home()
        original = drv._execute_waypoint_sync

        def logged(wp):
            original(wp)
            gpio.calls.append(wp["step"])

        drv._execute_waypoint_sync = logged
        await drv.wash_plate(1)
        log = gpio.calls
        begin, end = log.index("wash_begin"), log.index("wash_end")
        assert log.index("push_to_rollers") < begin < log.index("wash_osc_fwd") < log.index("wash_osc_back") < end
        assert end < log.index("pull_from_rollers")
        assert log.count("cleanup") >= 1

    @pytest.mark.asyncio
    async def test_v6_v8_unload_and_wash_and_multi_printer_registry(self, tmp_path: Path, monkeypatch):
        from backend.app.services import plate_station_service as pss

        monkeypatch.setattr(pss, "STATION_STATE_PATH", tmp_path / "plate_station_state.json")
        monkeypatch.setattr(pss, "STATION_CONFIG_PATH", tmp_path / "plate_station_config.json")
        pss._STATION_REGISTRY.clear()
        # Eigene Stationen gibt es nur, wenn sie je Drucker eingerichtet sind
        for pid in (7, 8):
            pss.station_config_path(pid).write_text("{}", encoding="utf-8")

        s7 = get_plate_station(7)
        s8 = get_plate_station(8)
        assert s7 is not s8
        s7.update_driver_config({"mode": "hardware", "kinematics": "telescopic", "calibrated": False})
        assert isinstance(s7.driver, TelescopicCabinetDriver)

        # V6: unload_parts_and_wash auf Simulation-Station
        swap = await s8.swap_plate()
        slot_id = swap["stored_dirty_slot"]
        res = await s8.unload_parts_and_wash(slot_id)
        assert res["status"] == "ok" and res["unloaded"] is True and res["washed"] is True

    def test_v1_v7_v9_auto_plate_change_bridge_to_plate_station(self, tmp_path: Path, monkeypatch):
        import asyncio
        from types import SimpleNamespace

        from backend.app.services import audit_log, auto_plate_change, hardware_extension, plate_station_service as pss

        monkeypatch.setattr(hardware_extension, "CONFIG_PATH", tmp_path / "hardware.json")
        monkeypatch.setattr(auto_plate_change, "_config_path", lambda pid=None: tmp_path / f"hw_{pid}.json")
        monkeypatch.setattr(audit_log, "LOG_PATH", tmp_path / "audit.jsonl")
        monkeypatch.setattr(pss, "STATION_STATE_PATH", tmp_path / "ps_state.json")
        monkeypatch.setattr(pss, "STATION_CONFIG_PATH", tmp_path / "ps_cfg.json")
        monkeypatch.setattr(
            pss, "plate_station_service", pss.PlateStationService(state_file=tmp_path / "ps_state.json")
        )
        pss._STATION_REGISTRY.clear()

        async def _no_notify(pid, entry):
            return None

        monkeypatch.setattr(auto_plate_change, "_notify", _no_notify)
        monkeypatch.setattr(auto_plate_change, "_broadcast", lambda p: None)
        monkeypatch.setattr(
            "backend.app.services.printer_manager.printer_manager",
            SimpleNamespace(
                get_status=lambda pid: SimpleNamespace(connected=True, state="FINISH", temperatures={"bed_temp": 32.0})
            ),
        )

        cfg = auto_plate_change.write_config(
            {"enabled": True, "use_plate_station": True, "desired_plate_type": "smooth_pei", "part_height_mm": 12.0},
            printer_id=5,
        )
        asyncio.run(auto_plate_change._run_change(5, "teleskop_job", cfg))
        last = auto_plate_change.last_run(5)
        assert last["ok"] is True
        station = pss.get_plate_station(5)
        assert station is pss.plate_station_service  # dieselbe Station wie Oberfläche und API
        assert station.state.bed_plate.plate_type == PlateType.SMOOTH_PEI

    def test_without_own_station_the_printer_uses_the_shared_one(self, tmp_path: Path, monkeypatch):
        """Früher bekam die Automatik eine zweite, simulierte Station mit eigenem Magazin (Befund 27.11.2026)."""
        from backend.app.services import plate_station_service as pss

        monkeypatch.setattr(pss, "STATION_STATE_PATH", tmp_path / "plate_station_state.json")
        monkeypatch.setattr(pss, "STATION_CONFIG_PATH", tmp_path / "plate_station_config.json")
        shared = pss.PlateStationService(state_file=tmp_path / "plate_station_state.json")
        monkeypatch.setattr(pss, "plate_station_service", shared)
        pss._STATION_REGISTRY.clear()
        shared.update_driver_config({"mode": "hardware", "kinematics": "telescopic"})
        station = get_plate_station(1)
        assert station is shared
        assert station.driver.simulated is False

    def test_automatic_swap_respects_the_emergency_stop(self, tmp_path: Path, monkeypatch):
        import asyncio
        from types import SimpleNamespace

        from backend.app.services import audit_log, auto_plate_change, gpio_hardware, plate_station_service as pss

        monkeypatch.setattr(auto_plate_change, "_config_path", lambda pid=None: tmp_path / f"hw_{pid}.json")
        monkeypatch.setattr(audit_log, "LOG_PATH", tmp_path / "audit.jsonl")
        monkeypatch.setattr(pss, "plate_station_service", pss.PlateStationService(state_file=tmp_path / "s.json"))
        pss._STATION_REGISTRY.clear()

        async def _no_notify(pid, entry):
            return None

        monkeypatch.setattr(auto_plate_change, "_notify", _no_notify)
        monkeypatch.setattr(auto_plate_change, "_broadcast", lambda p: None)
        monkeypatch.setattr(gpio_hardware.gpio_service, "is_estop_active", lambda: True)
        monkeypatch.setattr(
            "backend.app.services.printer_manager.printer_manager",
            SimpleNamespace(
                get_status=lambda pid: SimpleNamespace(connected=True, state="FINISH", temperatures={"bed_temp": 30.0})
            ),
        )
        cfg = auto_plate_change.write_config({"enabled": True, "use_plate_station": True}, printer_id=3)
        asyncio.run(auto_plate_change._run_change(3, "job", cfg))
        last = auto_plate_change.last_run(3)
        assert last["ok"] is False and "Not-Halt" in last["message"]
        assert pss.plate_station_service.state.last_swap_timestamp == ""


def test_long_moves_wait_longer_than_the_fixed_timeout():
    """M400 antwortet erst nach der Fahrt: 195 mm Z bei 900 mm/min dauern 13 s, länger als die festen 5 s."""
    from backend.app.services import plate_changer_driver as d

    stepper = d.GcodeStepperController("COMx", serial_factory=lambda *a: None)
    calls: list[tuple[str, float | None]] = []
    stepper.send = lambda cmd, **kw: calls.append((cmd, kw.get("timeout_s"))) or []
    stepper._tel_y = d.TELESCOPIC_TRAVERSE_Y
    stepper._tel_z = pc.WASH_Z
    stepper.move_telescopic(z_mm=max(pc.SLOT_Z), feedrate_mm_min=900)
    timeout = next(t for c, t in calls if c == "M400")
    assert timeout >= (max(pc.SLOT_Z) - pc.WASH_Z) / 900 * 60 + stepper.timeout
    stepper.home_telescopic()
    assert all(t == d.HOMING_TIMEOUT_S for c, t in calls if c.startswith("G28"))


def test_an_interrupted_swap_does_not_lock_the_station_forever(tmp_path: Path):
    """Nach einem Absturz mitten im Wechsel antwortete die Station für immer „läuft bereits“ (Befund 27.11.2026)."""
    import asyncio

    from backend.app.services import plate_station_service as pss

    state = tmp_path / "state.json"
    first = pss.PlateStationService(state_file=state, driver=pss.SimulatedDriver())
    first.state.is_swapping = True
    first.state.magazine_slots[0].status = pss.PlateSlotStatus.WASHING
    first._save_state()

    after = pss.PlateStationService(state_file=state, driver=pss.SimulatedDriver())
    assert after.state.is_swapping is False
    assert "unterbrochen" in (after.state.error_message or "")
    assert after.state.magazine_slots[0].status == pss.PlateSlotStatus.DIRTY
    assert asyncio.run(after.swap_plate())["status"] == "ok"


def test_a_failing_wash_switches_the_drives_off(tmp_path: Path):
    import asyncio

    from backend.app.services import plate_station_service as pss

    class Failing(pss.SimulatedDriver):
        simulated = False
        aborted = False

        async def wash_plate(self, slot_id):
            raise RuntimeError("Walze klemmt")

        async def abort(self):
            Failing.aborted = True

    station = pss.PlateStationService(state_file=tmp_path / "s.json", driver=Failing())
    station.state.magazine_slots[0].status = pss.PlateSlotStatus.DIRTY
    res = asyncio.run(station.wash_plate(slot_id=1))
    assert res["status"] == "error" and Failing.aborted is True
