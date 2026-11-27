"""Echter Hardware-Treiber für den SCARA-Plattenwechsler (4× STS3215 + 2× NEMA17 + GPIO).

Standard-Beschaltung (wirtschaftlichste Aufteilung ohne Konflikt an den Pi-Pins):
- 4× Feetech STS3215 (12 V) über einen USB-UART-Bus-Adapter (Daisy-Chain, 1 Mbit/s):
  ID 1 Schulter, ID 2 Ellbogen, ID 3 Handgelenk, ID 4 Hakenschlitten (Mehrfachdrehung).
- 2× NEMA17 (Y-Tischschiene, Z-Spindel) + 12V-Haftmagnet + Endschalter Y/Z über ein
  USB-G-Code-Controllerboard mit TMC2209 (z. B. BTT SKR Pico / MKS per /dev/ttyACM0).
- Tür-Servo MG90S, Tür-Endschalter und IPA-Waschstation über Pi-GPIO (``gpio_mechanik.py``).

Fail-Closed-Sicherheit: Solange ``calibrated`` in ``plate_station_config.json`` nicht
gesetzt und keine Referenzfahrt (``home``) gelaufen ist, fährt der Treiber keinen Motor.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from backend.app.services import plate_changer as pc, plate_changer_arm as arm, plate_changer_telescope as tel

logger = logging.getLogger(__name__)

# Feetech SCS/STS Serienbus-Protokoll (STS3215 arbeitet im Little-Endian-Format)
_STS_HEADER = b"\xff\xff"
_INST_PING = 0x01
_INST_READ = 0x02
_INST_WRITE = 0x03
_ADDR_MIN_ANGLE_LIMIT_L = 9
_ADDR_MAX_ANGLE_LIMIT_L = 11
_ADDR_MODE = 33
_ADDR_TORQUE_ENABLE = 40
_ADDR_ACC = 41
_ADDR_PRESENT_POSITION_L = 56
_ADDR_PRESENT_LOAD_L = 60
_ADDR_PRESENT_VOLTAGE = 62
_ADDR_PRESENT_TEMPERATURE = 63
_STEPS_PER_REV = 4096
_STEPS_PER_DEG = _STEPS_PER_REV / 360.0
_MULTITURN_MAX_STEPS = 32766  # Bit 15 ist beim STS3215 das Vorzeichenbit
HOMING_TIMEOUT_S = 120.0  # Referenzfahrt einer Achse über den ganzen Weg mit Suchgeschwindigkeit
MOVE_TIMEOUT_MARGIN = 1.5  # Reserve auf die rechnerische Fahrzeit (Beschleunigung, Board-Puffer)


def move_timeout_s(distance_mm: float, feedrate_mm_min: float, base_s: float) -> float:
    """Wie lange auf das ``ok`` nach ``M400`` gewartet wird: Fahrzeit mit Reserve plus das normale Zeitlimit.

    ``M400`` antwortet erst, wenn die Bewegung fertig ist. Mit festen 5 s brachen lange Z-Fahrten ab (195 mm bei
    900 mm/min dauern 13 s).
    """
    return base_s + MOVE_TIMEOUT_MARGIN * abs(distance_mm) / max(1.0, float(feedrate_mm_min)) * 60.0


# Maße des Schrank-Teleskops aus dem Maßmodell ``plate_changer_telescope``. ``Y`` ist der Weg der Brücke ab dem Parkfach,
# ``X`` die Plattenmitte (Gabelmitte), ``Z`` die Plattenoberkante.
TELESCOPIC_PLATE_X = tel.PLATE_X
TELESCOPIC_PARK_Z = tel.PARK_Z
TELESCOPIC_Z_SAFE_Y = tel.TEL_Z_SAFE
TELESCOPIC_X_SAFE_Y = tel.TEL_X_SAFE
TELESCOPIC_TRAVERSE_Y = tel.TEL_TRAVERSE
TELESCOPIC_MAX_Y = tel.TEL_MAX
TELESCOPIC_BED_DIP_Y = tel.TEL_BED_GRIP
TELESCOPIC_SLOT_DIP_Y = tel.TEL_SLOT_GRIP
TELESCOPIC_DEEP_MIN_Y = tel.TEL_DEEP_MIN
TELESCOPIC_DOOR_SAFE_X = tel.DOOR_SAFE_X

DEFAULT_DRIVER_CONFIG: dict[str, Any] = {
    "mode": "simulated",  # "simulated" | "hardware"
    "kinematics": "telescopic",  # "telescopic" (Schrank-Teleskop, Standard) | "scara" (Arm, Option)
    "stepper_port": "/dev/ttyACM0",
    "stepper_baud": 115200,
    "servo_port": "/dev/ttyUSB0",
    "servo_baud": 1_000_000,
    "use_gpio_mechanik": True,
    "calibrated": False,
    "servo_ids": {
        "shoulder": 1,
        "elbow": 2,
        "wrist": 3,
        "hook": 4,
    },
    "zero_offsets": {
        "shoulder": 2048,
        "elbow": 2048,
        "wrist": 2048,
        "hook": 2048,
    },
    "servo_directions": {
        "shoulder": 1,
        "elbow": 1,
        "wrist": 1,
        "hook": 1,
    },
    "hook_steps_per_mm": round(_STEPS_PER_REV / 40.0, 3),  # GT2 20 Zähne (40 mm/U)
    "x_feedrate_mm_min": 6000,
    "y_feedrate_mm_min": 6000,
    "z_feedrate_mm_min": 900,
    "servo_speed": 1200,
    "servo_acc": 50,
    "step_delay_s": 0.05,
    "magnet_hold_pwm": None,  # z. B. 140 (~55 %) nach dem Ansaugen; None = dauerhaft S255
    "verify_hook_position": False,
}


class HardwareDriverError(RuntimeError):
    """Fehler in Kommunikation, Konfiguration oder Sicherheitssperre der Hardware."""


def _open_serial(port: str, baud: int, timeout: float) -> Any:
    try:
        import serial  # type: ignore[import-not-found]
    except ImportError as exc:
        raise HardwareDriverError("Paket 'pyserial' fehlt (pip install pyserial).") from exc
    try:
        return serial.Serial(port, baudrate=baud, timeout=timeout)
    except OSError as exc:
        raise HardwareDriverError(f"Serielle Schnittstelle {port} nicht erreichbar: {exc}") from exc


def load_driver_config(path: Path) -> dict[str, Any]:
    """Liest ``plate_station_config.json`` und ergänzt fehlende Standardwerte."""
    cfg: dict[str, Any] = {
        **DEFAULT_DRIVER_CONFIG,
        "servo_ids": dict(DEFAULT_DRIVER_CONFIG["servo_ids"]),
        "zero_offsets": dict(DEFAULT_DRIVER_CONFIG["zero_offsets"]),
        "servo_directions": dict(DEFAULT_DRIVER_CONFIG["servo_directions"]),
    }
    if not path.is_file():
        return cfg
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("Konnte Treiberkonfiguration %s nicht lesen: %s", path, exc)
        return cfg
    if not isinstance(raw, dict):
        return cfg
    for key, val in raw.items():
        if key in ("servo_ids", "zero_offsets", "servo_directions") and isinstance(val, dict):
            cfg[key].update(val)
        elif key in DEFAULT_DRIVER_CONFIG:
            cfg[key] = val
    if cfg.get("mode") not in ("simulated", "hardware"):
        cfg["mode"] = "simulated"
    if cfg.get("kinematics") not in ("scara", "telescopic"):
        cfg["kinematics"] = DEFAULT_DRIVER_CONFIG["kinematics"]
    return cfg


def save_driver_config(path: Path, cfg: dict[str, Any]) -> None:
    """Speichert die Treiberkonfiguration atomar."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


class Sts3215Bus:
    """Serieller Bus für 4× Feetech STS3215 über einen USB-UART-Adapter."""

    def __init__(
        self,
        port: str,
        baud: int = 1_000_000,
        timeout: float = 0.25,
        serial_factory: Callable[[str, int, float], Any] | None = None,
    ) -> None:
        self.port = port
        self.baud = baud
        self.timeout = timeout
        self._serial_factory = serial_factory or _open_serial
        self._serial: Any = None
        self._lock = threading.Lock()

    @staticmethod
    def build_packet(servo_id: int, instruction: int, params: Sequence[int] = ()) -> bytes:
        if not 0 <= servo_id <= 254:
            raise ValueError(f"Ungültige Servo-ID {servo_id} (erlaubt: 0..254).")
        payload = [p & 0xFF for p in params]
        length = len(payload) + 2
        checksum = (~(servo_id + length + instruction + sum(payload))) & 0xFF
        return bytes([0xFF, 0xFF, servo_id, length, instruction, *payload, checksum])

    @staticmethod
    def verify_checksum(packet: bytes) -> bool:
        if len(packet) < 6 or packet[:2] != _STS_HEADER:
            return False
        if packet[3] != len(packet) - 4:
            return False
        expected = (~sum(packet[2:-1])) & 0xFF
        return expected == packet[-1]

    def _ensure_open(self) -> Any:
        if self._serial is None or not getattr(self._serial, "is_open", True):
            self._serial = self._serial_factory(self.port, self.baud, self.timeout)
        return self._serial

    def _transact(self, servo_id: int, instruction: int, params: Sequence[int] = (), read_params: int = 0) -> bytes:
        packet = self.build_packet(servo_id, instruction, params)
        with self._lock:
            ser = self._ensure_open()
            reset_in = getattr(ser, "reset_input_buffer", None)
            if callable(reset_in):
                reset_in()
            ser.write(packet)
            flush = getattr(ser, "flush", None)
            if callable(flush):
                flush()
            if servo_id == 254:
                return b""
            expected_len = 6 + read_params
            resp = ser.read(expected_len)
            if not resp:
                raise HardwareDriverError(f"STS3215 ID {servo_id} antwortet nicht auf {self.port}.")
            if not self.verify_checksum(resp):
                raise HardwareDriverError(f"STS3215 ID {servo_id}: ungültige Prüfsumme ({resp.hex()}).")
            if resp[2] != servo_id:
                raise HardwareDriverError(f"STS3215 ID-Abweichung: erwartet {servo_id}, erhalten {resp[2]}.")
            if resp[4] != 0:
                raise HardwareDriverError(f"STS3215 ID {servo_id} meldet Statusfehler 0x{resp[4]:02x}.")
            return resp

    def ping(self, servo_id: int) -> bool:
        try:
            self._transact(servo_id, _INST_PING)
            return True
        except HardwareDriverError:
            return False

    def set_torque(self, servo_id: int, enabled: bool) -> None:
        self._transact(servo_id, _INST_WRITE, (_ADDR_TORQUE_ENABLE, 1 if enabled else 0))

    def configure_multiturn(self, servo_id: int) -> None:
        """Schaltet Min-/Max-Winkellimit auf 0 für Mehrfachdrehung am Hakenschlitten."""
        self._transact(servo_id, _INST_WRITE, (_ADDR_MIN_ANGLE_LIMIT_L, 0, 0, 0, 0))
        self._transact(servo_id, _INST_WRITE, (_ADDR_MODE, 0))

    def move_to_steps(self, servo_id: int, steps: int, *, speed: int = 1200, acc: int = 50) -> None:
        if not 0 <= steps <= _MULTITURN_MAX_STEPS:
            raise HardwareDriverError(
                f"STS3215 ID {servo_id}: Schrittwert {steps} außerhalb 0..{_MULTITURN_MAX_STEPS}."
            )
        spd = max(0, min(4095, int(speed)))
        acc_b = max(0, min(254, int(acc)))
        params = (
            _ADDR_ACC,
            acc_b,
            steps & 0xFF,
            (steps >> 8) & 0xFF,
            0,
            0,
            spd & 0xFF,
            (spd >> 8) & 0xFF,
        )
        self._transact(servo_id, _INST_WRITE, params)

    def move_to_deg(
        self,
        servo_id: int,
        deg: float,
        *,
        zero_steps: int = 2048,
        direction: int = 1,
        speed: int = 1200,
        acc: int = 50,
    ) -> int:
        steps = round(zero_steps + direction * deg * _STEPS_PER_DEG)
        if not 0 <= steps <= _STEPS_PER_REV - 1:
            raise HardwareDriverError(
                f"STS3215 ID {servo_id}: Winkel {deg:.1f}° ergibt Schritt {steps} außerhalb 0..4095."
            )
        self.move_to_steps(servo_id, steps, speed=speed, acc=acc)
        return steps

    def move_hook_mm(
        self,
        servo_id: int,
        mm: float,
        *,
        zero_steps: int = 2048,
        steps_per_mm: float = 102.4,
        direction: int = 1,
        speed: int = 1600,
        acc: int = 60,
    ) -> int:
        steps = round(zero_steps + direction * mm * steps_per_mm)
        self.move_to_steps(servo_id, steps, speed=speed, acc=acc)
        return steps

    def read_position_steps(self, servo_id: int) -> int:
        resp = self._transact(servo_id, _INST_READ, (_ADDR_PRESENT_POSITION_L, 2), read_params=2)
        if len(resp) < 8:
            raise HardwareDriverError(f"STS3215 ID {servo_id}: Positionsantwort zu kurz.")
        return resp[5] | (resp[6] << 8)

    def read_diagnostics(self, servo_id: int) -> dict[str, int | float]:
        """Liest Ist-Position, Last, Spannung und Temperatur vom STS3215 (jeweils 2-Byte-Lesen)."""
        pos_steps = self.read_position_steps(servo_id)
        load_resp = self._transact(servo_id, _INST_READ, (_ADDR_PRESENT_LOAD_L, 2), read_params=2)
        vt_resp = self._transact(servo_id, _INST_READ, (_ADDR_PRESENT_VOLTAGE, 2), read_params=2)
        load_raw = (load_resp[5] | (load_resp[6] << 8)) if len(load_resp) >= 8 else 0
        voltage_v = round(vt_resp[5] * 0.1, 1) if len(vt_resp) >= 7 else 0.0
        temp_c = int(vt_resp[6]) if len(vt_resp) >= 8 else 0
        return {
            "position_steps": pos_steps,
            "load_raw": load_raw,
            "voltage_v": voltage_v,
            "temperature_c": temp_c,
        }

    def verify_position(self, servo_id: int, target_steps: int, *, tolerance_steps: int = 40) -> int:
        """Prüft Closed-Loop-Schleppfehler nach einer Verfahrbewegung des Hakenschlittens."""
        pos = self.read_position_steps(servo_id)
        if abs(pos - target_steps) > tolerance_steps:
            raise HardwareDriverError(
                f"STS3215 ID {servo_id}: Schleppfehler {abs(pos - target_steps)} Steps "
                f"(Ist {pos}, Soll {target_steps}, Toleranz {tolerance_steps})."
            )
        return pos

    def close(self) -> None:
        with self._lock:
            if self._serial is not None:
                close_fn = getattr(self._serial, "close", None)
                if callable(close_fn):
                    close_fn()
                self._serial = None


class GcodeStepperController:
    """USB-G-Code-Controller für Stepper-Achsen (SCARA 2× / Teleskop 3× NEMA17) und 12V-Haftmagnet."""

    def __init__(
        self,
        port: str,
        baud: int = 115200,
        timeout: float = 5.0,
        serial_factory: Callable[[str, int, float], Any] | None = None,
    ) -> None:
        self.port = port
        self.baud = baud
        self.timeout = timeout
        self._serial_factory = serial_factory or _open_serial
        self._serial: Any = None
        self._lock = threading.Lock()
        self._tel_x: float = TELESCOPIC_PLATE_X
        self._tel_y: float = 0.0
        self._tel_z: float = TELESCOPIC_PARK_Z

    def _ensure_open(self) -> Any:
        if self._serial is None or not getattr(self._serial, "is_open", True):
            self._serial = self._serial_factory(self.port, self.baud, self.timeout)
        return self._serial

    def send(
        self,
        command: str,
        *,
        wait_ok: bool = True,
        abort_event: threading.Event | None = None,
        timeout_s: float | None = None,
    ) -> list[str]:
        if abort_event is not None and abort_event.is_set():
            raise HardwareDriverError("Stepper-Befehl durch Abbruch/Not-Halt gestoppt.")
        line = command.strip()
        if not line:
            return []
        with self._lock:
            ser = self._ensure_open()
            ser.write((line + "\n").encode("ascii"))
            flush = getattr(ser, "flush", None)
            if callable(flush):
                flush()
            if not wait_ok:
                return []
            lines: list[str] = []
            deadline = time.monotonic() + (self.timeout if timeout_s is None else float(timeout_s))
            while time.monotonic() < deadline:
                if abort_event is not None and abort_event.is_set():
                    raise HardwareDriverError("Stepper-Antwort durch Abbruch/Not-Halt unterbrochen.")
                raw = ser.readline()
                if not raw:
                    continue
                text = raw.decode("utf-8", errors="replace").strip()
                if not text:
                    continue
                lines.append(text)
                lower = text.lower()
                if lower == "ok" or lower.startswith("ok "):
                    return lines
                if lower.startswith("error:") or lower.startswith("!!"):
                    raise HardwareDriverError(f"Stepper-Board Fehler bei '{line}': {text}")
            raise HardwareDriverError(f"Zeitüberschreitung beim Warten auf 'ok' nach '{line}'.")

    def home_z_then_y(self) -> None:
        """Referenzfahrt SCARA in sicherer Reihenfolge: erst Z ganz nach oben, dann Y zur Home-Station."""
        self.send("G90")
        self.send("G21")
        self.send("G28 Z", timeout_s=HOMING_TIMEOUT_S)
        self.send("G28 Y", timeout_s=HOMING_TIMEOUT_S)
        self.send(f"G92 Y{arm.HOME_Y:.1f} Z{max(pc.SLOT_Z) + 2.0:.1f}")

    def home_telescopic(self) -> None:
        """Sichere Referenzfahrt für das Schrank-Teleskop (X -> Y -> vorfahren -> Z oben -> Parkfach)."""
        self.send("G90")
        self.send("G21")
        self.send("G28 X", timeout_s=HOMING_TIMEOUT_S)
        self.send("G28 Y", timeout_s=HOMING_TIMEOUT_S)
        self.send(f"G92 X{TELESCOPIC_PLATE_X:.1f} Y0.0 Z{TELESCOPIC_PARK_Z:.1f}")
        # Erst ganz vorfahren, damit G28 Z frei vor allen Fächern verfährt
        self.send(f"G1 Y{TELESCOPIC_MAX_Y:.2f} F6000")
        self.send("M400", timeout_s=move_timeout_s(TELESCOPIC_MAX_Y, 6000, self.timeout))
        self.send("G28 Z", timeout_s=HOMING_TIMEOUT_S)
        z_top = max(pc.SLOT_Z) + 2.0
        self.send(f"G92 X{TELESCOPIC_PLATE_X:.1f} Y{TELESCOPIC_MAX_Y:.1f} Z{z_top:.1f}")
        self.send(f"G1 Z{TELESCOPIC_PARK_Z:.2f} F900")
        self.send("M400", timeout_s=move_timeout_s(z_top - TELESCOPIC_PARK_Z, 900, self.timeout))
        self.send("G1 Y0.00 F6000")
        self.send("M400", timeout_s=move_timeout_s(TELESCOPIC_MAX_Y, 6000, self.timeout))
        self._tel_x, self._tel_y, self._tel_z = TELESCOPIC_PLATE_X, 0.0, TELESCOPIC_PARK_Z

    def move(
        self,
        *,
        y_mm: float | None = None,
        z_mm: float | None = None,
        feedrate_mm_min: int = 3000,
        wait: bool = True,
        abort_event: threading.Event | None = None,
    ) -> None:
        parts = ["G1"]
        if y_mm is not None:
            if not (arm.HOME_Y - 5.0 <= y_mm <= arm.WORK_Y + 5.0):
                raise HardwareDriverError(f"Y-Ziel {y_mm:.1f} mm außerhalb [{arm.HOME_Y}, {arm.WORK_Y}].")
            parts.append(f"Y{y_mm:.2f}")
        if z_mm is not None:
            z_max = max(pc.SLOT_Z) + 5.0
            if not (pc.WASH_Z - 5.0 <= z_mm <= z_max):
                raise HardwareDriverError(f"Z-Ziel {z_mm:.1f} mm außerhalb [{pc.WASH_Z}, {z_max}].")
            parts.append(f"Z{z_mm:.2f}")
        if len(parts) == 1:
            return
        parts.append(f"F{max(60, int(feedrate_mm_min))}")
        self.send(" ".join(parts), abort_event=abort_event)
        if wait:
            # Die Ist-Lage führt dieser Weg nicht mit: mit dem längsten möglichen Weg rechnen.
            longest = max(arm.WORK_Y - arm.HOME_Y if y_mm is not None else 0.0, max(pc.SLOT_Z) - pc.WASH_Z)
            self.send("M400", abort_event=abort_event, timeout_s=move_timeout_s(longest, feedrate_mm_min, self.timeout))

    def move_telescopic(
        self,
        *,
        x_mm: float | None = None,
        y_mm: float | None = None,
        z_mm: float | None = None,
        door_open: bool = True,
        feedrate_mm_min: int = 3000,
        wait: bool = True,
        abort_event: threading.Event | None = None,
    ) -> None:
        """Verfährt X/Y/Z am Schrank-Teleskop nur nach Prüfung der 3 mechanischen Hardware-Interlocks."""
        tgt_x = self._tel_x if x_mm is None else float(x_mm)
        tgt_y = self._tel_y if y_mm is None else float(y_mm)
        tgt_z = self._tel_z if z_mm is None else float(z_mm)

        if not (-5.0 <= tgt_x <= TELESCOPIC_PLATE_X + 5.0):
            raise HardwareDriverError(f"Teleskop X-Ziel {tgt_x:.1f} mm außerhalb [0, {TELESCOPIC_PLATE_X:.0f}].")
        if not (-5.0 <= tgt_y <= TELESCOPIC_MAX_Y + 5.0):
            raise HardwareDriverError(f"Teleskop Y-Ziel {tgt_y:.1f} mm außerhalb [0, {TELESCOPIC_MAX_Y:.0f}].")
        if not (pc.WASH_Z - 5.0 <= tgt_z <= max(pc.SLOT_Z) + 5.0):
            raise HardwareDriverError(f"Teleskop Z-Ziel {tgt_z:.1f} mm außerhalb [{pc.WASH_Z}, {max(pc.SLOT_Z):.0f}].")

        # Harte Kollisions-Interlocks, Grenzen aus dem Maßmodell
        if abs(tgt_z - self._tel_z) > 0.5 and min(self._tel_y, tgt_y) < TELESCOPIC_Z_SAFE_Y:
            raise HardwareDriverError(
                f"Interlock: Z-Fahrt ({self._tel_z:.1f} -> {tgt_z:.1f} mm) erfordert ausgefahrenes Teleskop "
                f"Y >= {TELESCOPIC_Z_SAFE_Y:.0f} mm (aktuell {min(self._tel_y, tgt_y):.1f} mm)."
            )
        if abs(tgt_x - self._tel_x) > 0.5 and min(self._tel_y, tgt_y) < TELESCOPIC_X_SAFE_Y:
            raise HardwareDriverError(
                f"Interlock: Querfahrt X ({self._tel_x:.1f} -> {tgt_x:.1f} mm) erfordert ausgefahrenes Teleskop "
                f"Y >= {TELESCOPIC_X_SAFE_Y:.0f} mm (aktuell {min(self._tel_y, tgt_y):.1f} mm)."
            )
        if tgt_y < TELESCOPIC_DEEP_MIN_Y:
            # Tiefer als Fach und Wäsche geht es nur ins Parkfach (Schrankmitte) oder unter die Platte am Bett.
            in_park = abs(tgt_z - TELESCOPIC_PARK_Z) <= 1.0 and abs(tgt_x - TELESCOPIC_PLATE_X) <= 0.5
            at_bed = abs(tgt_z - pc.Z_SWAP) <= 1.0 and abs(tgt_x) <= 0.5
            if not (in_park or at_bed):
                raise HardwareDriverError(
                    f"Interlock: Einziehen unter Y={TELESCOPIC_DEEP_MIN_Y:.0f} mm (Ziel {tgt_y:.1f} mm) ist nur ins "
                    f"Parkfach (X={TELESCOPIC_PLATE_X:.1f}, Z={TELESCOPIC_PARK_Z:.1f}) oder am Bett (X=0, "
                    f"Z={pc.Z_SWAP:.0f}) erlaubt (Ziel X={tgt_x:.1f}, Z={tgt_z:.1f})."
                )
        if tgt_x < TELESCOPIC_DOOR_SAFE_X and not door_open:
            raise HardwareDriverError(
                f"Interlock: Querfahrt vor das Heizbett (X={tgt_x:.1f} < {TELESCOPIC_DOOR_SAFE_X:.0f} mm) "
                "erfordert geöffnete Druckertür."
            )

        parts = ["G1"]
        if x_mm is not None:
            parts.append(f"X{tgt_x:.2f}")
        if y_mm is not None:
            parts.append(f"Y{tgt_y:.2f}")
        if z_mm is not None:
            parts.append(f"Z{tgt_z:.2f}")
        if len(parts) == 1:
            return
        parts.append(f"F{max(60, int(feedrate_mm_min))}")
        self.send(" ".join(parts), abort_event=abort_event)
        if wait:
            dist = max(abs(tgt_x - self._tel_x), abs(tgt_y - self._tel_y), abs(tgt_z - self._tel_z))
            self.send("M400", abort_event=abort_event, timeout_s=move_timeout_s(dist, feedrate_mm_min, self.timeout))
        self._tel_x, self._tel_y, self._tel_z = tgt_x, tgt_y, tgt_z

    def set_magnet(self, enabled: bool, *, hold_pwm: int | None = None) -> None:
        if not enabled:
            self.send("M107")
            return
        self.send("M106 S255")
        if hold_pwm is not None and 1 <= int(hold_pwm) < 255:
            self.send(f"M106 S{int(hold_pwm)}")

    def release_magnet_if_safe(self, *, hook_mm: float, max_safe_hook_mm: float = 10.0) -> bool:
        """Schaltet den Magneten nach Not-Halt nur ab, wenn die Platte sicher auf der Alugabel ruht."""
        if hook_mm <= max_safe_hook_mm:
            self.set_magnet(False)
            return True
        return False

    def quickstop(self) -> None:
        """Sofortiger Bewegungsstopp (M410) mit anschließendem Stromlos-Schalten (M84)."""
        self.send("M410", wait_ok=False)
        self.send("M84", wait_ok=False)

    def disable_motors(self) -> None:
        """Motortreiber stromlos (Not-Halt); Magnet bleibt bewusst unverändert (§6.2)."""
        self.send("M84", wait_ok=False)

    def close(self) -> None:
        with self._lock:
            if self._serial is not None:
                close_fn = getattr(self._serial, "close", None)
                if callable(close_fn):
                    close_fn()
                self._serial = None


def _default_gpio_mechanik() -> Any:
    try:
        from werkzeuge.gpio_mechanik import GpioError, Mechanik, load_config
    except ImportError as exc:
        raise HardwareDriverError(f"gpio_mechanik-Modul nicht verfügbar: {exc}") from exc
    try:
        return Mechanik(config=load_config())
    except GpioError as exc:
        raise HardwareDriverError(str(exc)) from exc


class _BasePlateHardwareDriver:
    """Gemeinsame Basis für SCARA- und Schrank-Teleskop-Treiber (Serial, Tür-GPIO, Abbruch)."""

    simulated = False

    def __init__(
        self,
        config_path: Path,
        *,
        bus: Sts3215Bus | None = None,
        stepper: GcodeStepperController | None = None,
        gpio_factory: Callable[[], Any] | None = None,
    ) -> None:
        self.config_path = config_path
        self.config = load_driver_config(config_path)
        self._bus = bus
        self._stepper = stepper
        self._gpio_factory = gpio_factory or _default_gpio_mechanik
        self.is_homed = False
        self._last_magnet: bool | None = None
        self._door_open = False
        self._last_hook_mm: float = 0.0
        self._abort_event = threading.Event()

    def reload_config(self) -> dict[str, Any]:
        self.config = load_driver_config(self.config_path)
        return dict(self.config)

    def _get_bus(self) -> Sts3215Bus:
        if self._bus is None:
            self._bus = Sts3215Bus(str(self.config["servo_port"]), int(self.config["servo_baud"]))
        return self._bus

    def _get_stepper(self) -> GcodeStepperController:
        if self._stepper is None:
            self._stepper = GcodeStepperController(str(self.config["stepper_port"]), int(self.config["stepper_baud"]))
        return self._stepper

    def _check_not_aborted(self) -> None:
        if self._abort_event.is_set():
            raise HardwareDriverError("Bewegung durch Abbruch/Not-Halt gestoppt.")

    def _require_calibrated(self) -> None:
        if not self.config.get("calibrated", False):
            raise HardwareDriverError(
                "Plattenwechsler ist nicht freigegeben (calibrated=false). Erst einmessen und freigeben."
            )

    def _require_ready(self) -> None:
        self._require_calibrated()
        if not self.is_homed:
            raise HardwareDriverError("Keine Referenzfahrt aktiv: zuerst /plate-station/home ausführen.")

    def _move_hook(self, bus: Sts3215Bus, hook_mm: float) -> int:
        ids = self.config["servo_ids"]
        zeros = self.config["zero_offsets"]
        dirs = self.config["servo_directions"]
        speed = int(self.config.get("servo_speed", 1200))
        acc = int(self.config.get("servo_acc", 50))
        steps = bus.move_hook_mm(
            int(ids["hook"]),
            float(hook_mm),
            zero_steps=int(zeros["hook"]),
            steps_per_mm=float(self.config.get("hook_steps_per_mm", 102.4)),
            direction=int(dirs["hook"]),
            speed=speed,
            acc=acc,
        )
        if self.config.get("verify_hook_position", False):
            bus.verify_position(int(ids["hook"]), steps)
        self._last_hook_mm = float(hook_mm)
        return steps

    def _run_door_sync(self, open_flag: bool) -> None:
        self._check_not_aborted()
        if not self.config.get("use_gpio_mechanik", True):
            self._door_open = bool(open_flag)
            return
        mech = self._gpio_factory()
        try:
            ok = mech.door_open() if open_flag else mech.door_close()
            if not ok:
                raise HardwareDriverError("Tür-Endschalter hat die Bewegung nicht bestätigt.")
            self._door_open = bool(open_flag)
        finally:
            mech.cleanup()

    async def open_door(self) -> None:
        self._abort_event.clear()
        await asyncio.to_thread(self._run_door_sync, True)

    async def close_door(self) -> None:
        self._abort_event.clear()
        await asyncio.to_thread(self._run_door_sync, False)

    def _run_wash_cycle_gpio(self) -> None:
        if not self.config.get("use_gpio_mechanik", True):
            return
        mech = self._gpio_factory()
        try:
            if not mech.wash():
                raise HardwareDriverError("Waschstation meldet Fehler beim Reinigen.")
        finally:
            mech.cleanup()

    def _abort_sync(self) -> None:
        self._abort_event.set()
        self.is_homed = False
        if self._bus is not None:
            for sid in self.config["servo_ids"].values():
                try:
                    self._bus.set_torque(int(sid), False)
                except Exception:
                    logger.debug("STS3215 Drehmoment-Abschaltung für ID %s fehlgeschlagen", sid, exc_info=True)
        if self._stepper is not None:
            try:
                self._stepper.disable_motors()
            except Exception:
                logger.debug("Stepper-Notabschaltung fehlgeschlagen", exc_info=True)
        if self.config.get("use_gpio_mechanik", True):
            try:
                mech = self._gpio_factory()
                try:
                    mech.stop()
                finally:
                    mech.cleanup()
            except Exception:
                logger.debug("GPIO-Notstopp beim Abbruch nicht verfügbar", exc_info=True)

    async def abort(self) -> None:
        await asyncio.to_thread(self._abort_sync)


class ScaraHardwareDriver(_BasePlateHardwareDriver):
    """Echter Treiber für den SCARA-Plattenwechsler (ersetzt ``SimulatedDriver``)."""

    def _move_scara_joints(self, wp: dict[str, Any]) -> None:
        bus = self._get_bus()
        ids = self.config["servo_ids"]
        zeros = self.config["zero_offsets"]
        dirs = self.config["servo_directions"]
        speed = int(self.config.get("servo_speed", 1200))
        acc = int(self.config.get("servo_acc", 50))
        for joint, key in (("shoulder", "shoulder_deg"), ("elbow", "elbow_deg"), ("wrist", "wrist_deg")):
            bus.move_to_deg(
                int(ids[joint]),
                float(wp[key]),
                zero_steps=int(zeros[joint]),
                direction=int(dirs[joint]),
                speed=speed,
                acc=acc,
            )
        self._move_hook(bus, float(wp["hook_mm"]))

    def _execute_waypoint_sync(self, wp: dict[str, Any]) -> None:
        self._check_not_aborted()
        stepper = self._get_stepper()
        magnet = bool(wp["magnet"])
        if magnet != self._last_magnet:
            stepper.set_magnet(magnet, hold_pwm=self.config.get("magnet_hold_pwm"))
            self._last_magnet = magnet
        stepper.move(
            y_mm=float(wp["wagon_y"]),
            feedrate_mm_min=int(self.config.get("y_feedrate_mm_min", 6000)),
            abort_event=self._abort_event,
        )
        stepper.move(
            z_mm=float(wp["z"]),
            feedrate_mm_min=int(self.config.get("z_feedrate_mm_min", 900)),
            abort_event=self._abort_event,
        )
        self._move_scara_joints(wp)
        delay = float(self.config.get("step_delay_s", 0.05))
        if delay > 0:
            time.sleep(delay)

    def _home_sync(self) -> dict[str, Any]:
        self._abort_event.clear()
        self._require_calibrated()
        bus = self._get_bus()
        stepper = self._get_stepper()
        ids = self.config["servo_ids"]

        for joint in ("shoulder", "elbow", "wrist", "hook"):
            bus.set_torque(int(ids[joint]), True)
        bus.configure_multiturn(int(ids["hook"]))
        self._move_hook(bus, 0.0)
        stepper.home_z_then_y()
        park = arm._park_kinematics()  # noqa: SLF001 - gleiche Park-Kinematik wie im Zyklus
        self._move_scara_joints({**park, "hook_mm": 0.0})
        stepper.move(z_mm=pc.Z_SWAP, feedrate_mm_min=int(self.config.get("z_feedrate_mm_min", 900)))
        self.is_homed = True
        return {"status": "ok", "message": "Referenzfahrt abgeschlossen (Z, Y, SCARA geparkt).", "is_homed": True}

    async def home(self) -> dict[str, Any]:
        return await asyncio.to_thread(self._home_sync)

    def _run_phase_sync(self, phase: pc.Phase, empty_slot: int, fresh_slot: int) -> None:
        self._abort_event.clear()
        self._require_ready()
        if phase.id == "door_open":
            self._run_door_sync(True)
        plan = arm.pose_for_phase(phase.id, empty_slot=empty_slot, fresh_slot=fresh_slot)
        for wp in plan["waypoints"]:
            self._execute_waypoint_sync(wp)
        if phase.id == "park_close":
            self._run_door_sync(False)

    async def run_phase(self, phase: pc.Phase, *, empty_slot: int = 0, fresh_slot: int = 1) -> None:
        await asyncio.to_thread(self._run_phase_sync, phase, empty_slot, fresh_slot)

    def _wash_plate_sync(self, slot_id: int) -> None:
        self._abort_event.clear()
        self._require_ready()
        waypoints = arm.wash_waypoints(slot_id - 1)
        for wp in waypoints:
            self._execute_waypoint_sync(wp)
            if wp["step"] == "enter_wash":
                self._run_wash_cycle_gpio()

    async def wash_plate(self, slot_id: int) -> None:
        await asyncio.to_thread(self._wash_plate_sync, slot_id)


def telescopic_waypoints_for_phase(phase_id: str, *, empty_slot: int = 0, fresh_slot: int = 1) -> list[dict[str, Any]]:
    """Kollisionsfreie Ein-Achs-Wegpunkte (X, Y, Z, Haken, Magnet) für das Schrank-Teleskop-System."""
    z_empty = float(pc.SLOT_Z[empty_slot])
    z_fresh = float(pc.SLOT_Z[fresh_slot])

    def wp(x: float, y: float, z: float, hook: float, magnet: bool, step: str = "") -> dict[str, Any]:
        return {"step": step, "x": float(x), "y": float(y), "z": float(z), "hook_mm": float(hook), "magnet": magnet}

    if phase_id == "door_open":
        return [wp(TELESCOPIC_PLATE_X, 0.0, TELESCOPIC_PARK_Z, 0.0, False, "door_open")]
    if phase_id == "bed_down":
        return [
            wp(TELESCOPIC_PLATE_X, TELESCOPIC_TRAVERSE_Y, TELESCOPIC_PARK_Z, 0.0, False, "extend_y_park"),
            wp(TELESCOPIC_PLATE_X, TELESCOPIC_TRAVERSE_Y, pc.Z_SWAP, 0.0, False, "lift_to_bed"),
        ]
    if phase_id == "to_printer":
        return [
            wp(0.0, TELESCOPIC_TRAVERSE_Y, pc.Z_SWAP, 0.0, False, "cross_to_bed"),
            wp(0.0, TELESCOPIC_BED_DIP_Y, pc.Z_SWAP, 0.0, False, "dip_under_bed"),
            wp(0.0, TELESCOPIC_BED_DIP_Y, pc.Z_SWAP, arm.HOOK_STROKE, False, "hook_approach"),
        ]
    if phase_id == "pull_old":
        return [
            wp(0.0, TELESCOPIC_BED_DIP_Y, pc.Z_SWAP, arm.HOOK_STROKE, True, "magnet_on_old"),
            wp(0.0, TELESCOPIC_BED_DIP_Y, pc.Z_SWAP, 0.0, True, "pull_old_onto_fork"),
            wp(0.0, TELESCOPIC_TRAVERSE_Y, pc.Z_SWAP, 0.0, True, "exit_bed_old"),
        ]
    if phase_id == "to_rack":
        return [wp(TELESCOPIC_PLATE_X, TELESCOPIC_TRAVERSE_Y, pc.Z_SWAP, 0.0, True, "cross_to_rack")]
    if phase_id == "store_old":
        return [
            wp(TELESCOPIC_PLATE_X, TELESCOPIC_TRAVERSE_Y, z_empty, 0.0, True, "lift_empty_slot"),
            wp(TELESCOPIC_PLATE_X, TELESCOPIC_SLOT_DIP_Y, z_empty, 0.0, True, "dip_empty_slot"),
            wp(TELESCOPIC_PLATE_X, TELESCOPIC_SLOT_DIP_Y, z_empty, arm.HOOK_STROKE, True, "push_old_in"),
            wp(TELESCOPIC_PLATE_X, TELESCOPIC_SLOT_DIP_Y, z_empty, arm.HOOK_STROKE, False, "release_old"),
            wp(TELESCOPIC_PLATE_X, TELESCOPIC_SLOT_DIP_Y, z_empty, 0.0, False, "hook_retreat_old"),
            wp(TELESCOPIC_PLATE_X, TELESCOPIC_TRAVERSE_Y, z_empty, 0.0, False, "exit_empty_slot"),
        ]
    if phase_id == "lift_fresh":
        return [wp(TELESCOPIC_PLATE_X, TELESCOPIC_TRAVERSE_Y, z_fresh, 0.0, False, "move_to_fresh_slot")]
    if phase_id == "pull_fresh":
        return [
            wp(TELESCOPIC_PLATE_X, TELESCOPIC_SLOT_DIP_Y, z_fresh, 0.0, False, "dip_fresh_slot"),
            wp(TELESCOPIC_PLATE_X, TELESCOPIC_SLOT_DIP_Y, z_fresh, arm.HOOK_STROKE, False, "hook_to_fresh"),
            wp(TELESCOPIC_PLATE_X, TELESCOPIC_SLOT_DIP_Y, z_fresh, arm.HOOK_STROKE, True, "magnet_on_fresh"),
            wp(TELESCOPIC_PLATE_X, TELESCOPIC_SLOT_DIP_Y, z_fresh, 0.0, True, "pull_fresh_onto_fork"),
            wp(TELESCOPIC_PLATE_X, TELESCOPIC_TRAVERSE_Y, z_fresh, 0.0, True, "exit_fresh_slot"),
        ]
    if phase_id == "to_printer_fresh":
        return [
            wp(TELESCOPIC_PLATE_X, TELESCOPIC_TRAVERSE_Y, pc.Z_SWAP, 0.0, True, "level_bed_height"),
            wp(0.0, TELESCOPIC_TRAVERSE_Y, pc.Z_SWAP, 0.0, True, "cross_to_bed_fresh"),
        ]
    if phase_id == "place_fresh":
        return [
            wp(0.0, TELESCOPIC_BED_DIP_Y, pc.Z_SWAP, 0.0, True, "dip_fresh_on_bed"),
            wp(0.0, TELESCOPIC_BED_DIP_Y, pc.Z_SWAP, arm.HOOK_STROKE, True, "push_fresh_on_bed"),
            wp(0.0, TELESCOPIC_BED_DIP_Y, pc.Z_SWAP, arm.HOOK_STROKE, False, "release_fresh"),
            wp(0.0, TELESCOPIC_BED_DIP_Y, pc.Z_SWAP, 0.0, False, "hook_retreat_fresh"),
            wp(0.0, TELESCOPIC_TRAVERSE_Y, pc.Z_SWAP, 0.0, False, "exit_bed_fresh"),
        ]
    if phase_id == "park_close":
        return [
            wp(TELESCOPIC_PLATE_X, TELESCOPIC_TRAVERSE_Y, pc.Z_SWAP, 0.0, False, "cross_back_to_rack"),
            wp(TELESCOPIC_PLATE_X, TELESCOPIC_TRAVERSE_Y, TELESCOPIC_PARK_Z, 0.0, False, "lower_to_park_z"),
            wp(TELESCOPIC_PLATE_X, 0.0, TELESCOPIC_PARK_Z, 0.0, False, "retract_into_park_bay"),
        ]
    raise ValueError(f"Unbekannte Plattenwechsel-Phase: {phase_id!r}")


def telescopic_wash_waypoints(slot_index: int) -> list[dict[str, Any]]:
    """Kollisionsfreie Wegpunkte für den 10-Phasen-IPA-Waschzyklus am Schrank-Teleskop (Z=95)."""
    z_slot = float(pc.SLOT_Z[slot_index])

    def wp(step: str, y: float, z: float, hook: float, magnet: bool) -> dict[str, Any]:
        return {
            "step": step,
            "x": float(TELESCOPIC_PLATE_X),
            "y": float(y),
            "z": float(z),
            "hook_mm": float(hook),
            "magnet": magnet,
        }

    return [
        wp("extend_park", TELESCOPIC_TRAVERSE_Y, TELESCOPIC_PARK_Z, 0.0, False),
        wp("lift_slot", TELESCOPIC_TRAVERSE_Y, z_slot, 0.0, False),
        wp("approach_slot", TELESCOPIC_SLOT_DIP_Y, z_slot, arm.HOOK_STROKE, False),
        wp("grip_dirty", TELESCOPIC_SLOT_DIP_Y, z_slot, arm.HOOK_STROKE, True),
        wp("pull_dirty", TELESCOPIC_SLOT_DIP_Y, z_slot, 0.0, True),
        wp("clear_slot", TELESCOPIC_TRAVERSE_Y, z_slot, 0.0, True),
        wp("lower_wash", TELESCOPIC_TRAVERSE_Y, float(pc.WASH_Z), 0.0, True),
        wp("enter_wash", TELESCOPIC_SLOT_DIP_Y, float(pc.WASH_Z), 0.0, True),
        # Der Haken schiebt die Platte über die Walzen und hält sie dort; auf der Gabel läge sie vor dem Schrank.
        wp("push_to_rollers", TELESCOPIC_SLOT_DIP_Y, float(pc.WASH_Z), arm.HOOK_STROKE, True),
        wp("wash_osc_fwd", TELESCOPIC_SLOT_DIP_Y + tel.WASH_OSC[1], float(pc.WASH_Z), arm.HOOK_STROKE, True),
        wp("wash_osc_back", TELESCOPIC_SLOT_DIP_Y + tel.WASH_OSC[0], float(pc.WASH_Z), arm.HOOK_STROKE, True),
        wp("wash_center", TELESCOPIC_SLOT_DIP_Y, float(pc.WASH_Z), arm.HOOK_STROKE, True),
        wp("pull_from_rollers", TELESCOPIC_SLOT_DIP_Y, float(pc.WASH_Z), 0.0, True),
        wp("exit_wash", TELESCOPIC_TRAVERSE_Y, float(pc.WASH_Z), 0.0, True),
        wp("lift_clean", TELESCOPIC_TRAVERSE_Y, z_slot, 0.0, True),
        wp("dip_clean", TELESCOPIC_SLOT_DIP_Y, z_slot, 0.0, True),
        wp("place_clean", TELESCOPIC_SLOT_DIP_Y, z_slot, arm.HOOK_STROKE, False),
        wp("hook_back", TELESCOPIC_SLOT_DIP_Y, z_slot, 0.0, False),
        wp("retreat_slot", TELESCOPIC_TRAVERSE_Y, z_slot, 0.0, False),
        wp("lower_park", TELESCOPIC_TRAVERSE_Y, TELESCOPIC_PARK_Z, 0.0, False),
        wp("park", 0.0, TELESCOPIC_PARK_Z, 0.0, False),
    ]


class TelescopicCabinetDriver(_BasePlateHardwareDriver):
    """Hardware-Treiber für das Schrank-Teleskop-System (3× NEMA17 X/Y/Z + 1× STS3215 Haken ID 4 + GPIO)."""

    def _execute_waypoint_sync(self, wp: dict[str, Any]) -> None:
        self._check_not_aborted()
        stepper = self._get_stepper()
        bus = self._get_bus()
        magnet = bool(wp["magnet"])
        if magnet != self._last_magnet:
            stepper.set_magnet(magnet, hold_pwm=self.config.get("magnet_hold_pwm"))
            self._last_magnet = magnet

        tx, ty, tz = float(wp["x"]), float(wp["y"]), float(wp["z"])
        fx = int(self.config.get("x_feedrate_mm_min", 6000))
        fy = int(self.config.get("y_feedrate_mm_min", 6000))
        fz = int(self.config.get("z_feedrate_mm_min", 900))

        # Reihenfolge: Aus dem Bett/Fach (Y größer) zuerst; sonst Z -> X -> Eintauchen (Y kleiner)
        if ty > stepper._tel_y:
            stepper.move_telescopic(
                y_mm=ty, door_open=self._door_open, feedrate_mm_min=fy, abort_event=self._abort_event
            )
        if abs(tz - stepper._tel_z) > 1e-3:
            stepper.move_telescopic(
                z_mm=tz, door_open=self._door_open, feedrate_mm_min=fz, abort_event=self._abort_event
            )
        if abs(tx - stepper._tel_x) > 1e-3:
            stepper.move_telescopic(
                x_mm=tx, door_open=self._door_open, feedrate_mm_min=fx, abort_event=self._abort_event
            )
        if abs(ty - stepper._tel_y) > 1e-3:
            stepper.move_telescopic(
                y_mm=ty, door_open=self._door_open, feedrate_mm_min=fy, abort_event=self._abort_event
            )

        self._check_not_aborted()
        self._move_hook(bus, float(wp["hook_mm"]))
        delay = float(self.config.get("step_delay_s", 0.05))
        if delay > 0:
            time.sleep(delay)

    def _home_sync(self) -> dict[str, Any]:
        self._abort_event.clear()
        self._require_calibrated()
        bus = self._get_bus()
        stepper = self._get_stepper()
        hook_id = int(self.config["servo_ids"]["hook"])
        bus.set_torque(hook_id, True)
        bus.configure_multiturn(hook_id)
        self._move_hook(bus, 0.0)
        stepper.home_telescopic()
        self.is_homed = True
        return {
            "status": "ok",
            "message": (
                f"Referenzfahrt Teleskop abgeschlossen (X={TELESCOPIC_PLATE_X:.1f}, Y=0, "
                f"Parkfach Z={TELESCOPIC_PARK_Z:.1f} mm)."
            ),
            "is_homed": True,
        }

    async def home(self) -> dict[str, Any]:
        return await asyncio.to_thread(self._home_sync)

    def _run_phase_sync(self, phase: pc.Phase, empty_slot: int, fresh_slot: int) -> None:
        self._abort_event.clear()
        self._require_ready()
        if phase.id == "door_open":
            self._run_door_sync(True)
        for wp in telescopic_waypoints_for_phase(phase.id, empty_slot=empty_slot, fresh_slot=fresh_slot):
            self._execute_waypoint_sync(wp)
        if phase.id == "park_close":
            self._run_door_sync(False)

    async def run_phase(self, phase: pc.Phase, *, empty_slot: int = 0, fresh_slot: int = 1) -> None:
        await asyncio.to_thread(self._run_phase_sync, phase, empty_slot, fresh_slot)

    def _wash_plate_sync(self, slot_id: int) -> None:
        """Waschgang: Pumpe und Walzen laufen, solange der Haken die Platte über den Walzen hin und her fährt.

        Früher lief das ganze GPIO-Programm schon beim Einfahren, als die Platte noch auf der Gabel vor dem Schrank lag.
        """
        self._abort_event.clear()
        self._require_ready()
        mech = None
        try:
            for wp in telescopic_wash_waypoints(slot_id - 1):
                if wp["step"] == "pull_from_rollers" and mech is not None:
                    done, mech = mech, None
                    self._wash_end(done)
                self._execute_waypoint_sync(wp)
                if wp["step"] == "push_to_rollers":
                    mech = self._wash_begin()
        finally:
            if mech is not None:  # Fehler oder Abbruch über den Walzen: Relais aus, keine Trocknung
                mech.cleanup()

    def _wash_begin(self) -> Any:
        if not self.config.get("use_gpio_mechanik", True):
            return None
        mech = self._gpio_factory()
        if not mech.wash_begin():
            mech.cleanup()
            raise HardwareDriverError("Waschstation meldet Fehler beim Start (Pumpe/Walzen).")
        return mech

    @staticmethod
    def _wash_end(mech: Any) -> None:
        try:
            ok = mech.wash_end()
        finally:
            mech.cleanup()
        if not ok:
            raise HardwareDriverError("Waschstation meldet Fehler beim Trocknen.")

    async def wash_plate(self, slot_id: int) -> None:
        await asyncio.to_thread(self._wash_plate_sync, slot_id)
