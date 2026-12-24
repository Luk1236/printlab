"""Automatischer Druckbett-Auswurf & Ejektor-Steuerung für Endlos-Serienfertigung (Phase 22).

Unterstützt Werkzeugkopf-Räumen (Toolhead-Sweep-G-Code) sowie GPIO-gesteuerte
Servo- oder Pneumatik-Auswerfer. Vor jedem Auswurf prüft der Dienst selbst — nicht der
Aufrufer — Not-Halt, Verbindung, Druckerzustand und die am Drucker gemessene
Betttemperatur (thermische Ablösung auf PEI). Die Überfahrhöhe richtet sich nach der
Bauteilhöhe, damit der Werkzeugkopf nicht in hohe Teile fährt.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.app.core.config import settings

logger = logging.getLogger(__name__)

_CONFIG_FILE: Path = settings.base_dir / "auto_ejector.json"

# Standard-Grenztemperaturen für thermische Selbstablösung auf PEI
MATERIAL_EJECT_TEMPS: dict[str, float] = {
    "PLA": 32.0,
    "PLA-CF": 32.0,
    "PETG": 30.0,
    "PETG-CF": 30.0,
    "ABS": 45.0,
    "ASA": 45.0,
    "TPU": 28.0,
    "PC": 50.0,
    "PA": 40.0,
    "PA-CF": 40.0,
    "DEFAULT": 35.0,
}

# Überfahrhöhen des Werkzeugkopf-Räumens (mm über dem Bett)
MIN_TRAVEL_Z_MM = 25.0
PART_CLEARANCE_MM = 10.0  # Abstand über der bekannten Bauteilhöhe
UNKNOWN_PART_TRAVEL_Z_MM = 200.0  # Bauteilhöhe unbekannt: hoch genug für fast jedes Teil
MAX_TRAVEL_Z_MM = 240.0  # unterhalb des Z-Wegs der Bambu-Drucker (≈250 mm)

# Druckerzustände, in denen nie ausgeworfen wird (wie beim Plattenwechsel)
_BLOCKING_STATES = frozenset({"PREPARE", "SLICING", "RUNNING", "PAUSE"})

_config: dict[str, Any] = {
    # Ab Werk aus: der Auswurf bewegt den Werkzeugkopf über das Bett und muss bewusst eingeschaltet werden.
    "enabled": False,
    "mode": "toolhead_sweep",  # "toolhead_sweep", "gpio_servo", "gpio_pneumatic"
    "gpio_pin": 18,
    "gpio_pulse_seconds": 1.2,
    "max_bed_temp_c": 35.0,
    "auto_advance_queue": True,
    "cooldown_check_enabled": True,
    "post_eject_delay_seconds": 3.0,
    "sweep_passes": 1,
    "sweep_z_mm": 8.0,
    "bed_width_mm": 256.0,
    "bed_depth_mm": 256.0,
}

_VALID_KEYS = set(_config.keys())


def _load_persisted_config() -> dict[str, Any]:
    try:
        data = json.loads(_CONFIG_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        logger.warning("[AutoEjector] Konfiguration %s nicht lesbar: %s", _CONFIG_FILE.name, exc)
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if k in _VALID_KEYS}


def _save_persisted_config(cfg: dict[str, Any]) -> None:
    try:
        _CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _CONFIG_FILE.with_name(_CONFIG_FILE.name + ".tmp")
        tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(_CONFIG_FILE)
    except OSError as exc:
        logger.warning("[AutoEjector] Konfiguration konnte nicht gespeichert werden: %s", exc)


def get_ejector_config() -> dict[str, Any]:
    """Liefert die aktuelle Konfiguration des automatischen Auswerfers."""
    return dict(_config)


def update_ejector_config(new_config: dict[str, Any]) -> dict[str, Any]:
    """Aktualisiert die Konfiguration des Auswerfers und persistiert atomar."""
    for k, v in new_config.items():
        if k not in _VALID_KEYS:
            continue
        if k == "mode" and v not in ("toolhead_sweep", "gpio_servo", "gpio_pneumatic"):
            continue
        if k == "sweep_passes":
            _config[k] = max(1, min(3, int(v)))
        else:
            _config[k] = v
    _save_persisted_config(_config)
    logger.info("[AutoEjector] Konfiguration aktualisiert: mode=%s, enabled=%s", _config["mode"], _config["enabled"])
    return dict(_config)


try:
    _config.update(_load_persisted_config())
except Exception as exc:  # noqa: BLE001 — Import darf bei kaputter Datei nie scheitern
    logger.warning("[AutoEjector] Startkonfiguration übersprungen: %s", exc)


def get_material_eject_temp(filament_type: str = "PLA") -> float:
    """Ermittelt die empfohlene Höchsttemperatur für das Ablösen des Materials."""
    mat_clean = filament_type.strip().upper()
    return MATERIAL_EJECT_TEMPS.get(mat_clean, _config.get("max_bed_temp_c", MATERIAL_EJECT_TEMPS["DEFAULT"]))


def can_safely_eject(
    current_bed_temp: float,
    filament_type: str = "PLA",
    ignore_temp: bool = False,
) -> tuple[bool, str]:
    """Prüft, ob das Druckbett ausreichend abgekühlt ist, um das Bauteil zerstörungsfrei auszuwerfen."""
    if not _config["enabled"]:
        return False, "Automatischer Auswerfer ist in den Einstellungen deaktiviert."

    if ignore_temp or not _config["cooldown_check_enabled"]:
        return True, "Temperaturprüfung übersprungen (Force-Modus aktiv)."

    max_temp = get_material_eject_temp(filament_type)
    if current_bed_temp > max_temp:
        return (
            False,
            f"Bett noch zu heiß für Auswurf: Aktuell {current_bed_temp:.1f}°C, Schwellwert für {filament_type} liegt bei {max_temp:.1f}°C.",
        )

    return True, f"Bett ausreichend abgekühlt ({current_bed_temp:.1f}°C <= {max_temp:.1f}°C)."


def sweep_travel_z(part_height_mm: float | None) -> float | None:
    """Überfahrhöhe für das Räumen; ``None``, wenn das Teil für den Werkzeugkopf zu hoch ist."""
    if part_height_mm is None:
        return UNKNOWN_PART_TRAVEL_Z_MM
    travel = max(MIN_TRAVEL_Z_MM, float(part_height_mm) + PART_CLEARANCE_MM)
    return travel if travel <= MAX_TRAVEL_Z_MM else None


def _fmt_z(value: float) -> str:
    return str(int(value)) if value == int(value) else f"{value:.1f}"


def build_toolhead_sweep_gcode(
    bed_width: float = 256.0,
    bed_depth: float = 256.0,
    passes: int = 1,
    sweep_z_mm: float = 8.0,
    travel_z_mm: float = UNKNOWN_PART_TRAVEL_Z_MM,
) -> str:
    """Erzeugt den G-Code für einen sanften Werkzeugkopf-Räumzyklus (mit optionalen Mehrfach-Hüben).

    Jede XY-Fahrt über das Bett geschieht auf ``travel_z_mm``; das muss über dem Bauteil liegen
    (siehe :func:`sweep_travel_z`). Erst hinter dem Bauteil senkt sich der Kopf auf Schiebehöhe.
    """
    clamped_w = max(100.0, min(300.0, bed_width))
    clamped_d = max(100.0, min(300.0, bed_depth))
    mid_x = clamped_w * 0.5
    pass_count = max(1, min(3, int(passes)))
    z_val = max(2.0, min(30.0, float(sweep_z_mm)))
    z_str = _fmt_z(z_val)
    travel = max(MIN_TRAVEL_Z_MM, min(MAX_TRAVEL_Z_MM, float(travel_z_mm)))
    travel_str = _fmt_z(travel)
    park_z_str = _fmt_z(max(60.0, travel))

    lines = [
        "; === PrintLab Toolhead Ejector Sweep ===",
        "M104 S0 ; Düse AUS",
        "M140 S0 ; Bett AUS",
        "G90 ; Absolute Koordinaten",
        f"G1 Z{travel_str} F1200 ; Bett absenken: Überfahrt oberhalb des Bauteils",
    ]
    x_offsets = [0.0, -35.0, 35.0]
    for idx in range(pass_count):
        target_x = max(20.0, min(clamped_w - 20.0, mid_x + x_offsets[idx % len(x_offsets)]))
        lines.extend(
            [
                f"G1 X{target_x:.1f} Y{clamped_d - 10.0:.1f} F4000 ; Hinter Bauteil positionieren (Hub {idx + 1})",
                f"G1 Z{z_str} F1200 ; Werkzeugkopf auf Schiebehöhe senken",
                f"G1 X{target_x:.1f} Y20.0 F2500 ; Bauteil nach vorne in Sammelbox schieben",
                f"G1 X{target_x:.1f} Y10.0 F1500 ; Letzter Schubs über Bettkante",
                f"G1 Z{travel_str} F1200 ; Werkzeugkopf für Rückfahrt anheben",
            ]
        )
    lines.extend(
        [
            f"G1 Z{park_z_str} F2000 ; Bett für Inspektionssicht freigeben",
            "G1 X18 Y258 F4000 ; Parkposition am Schacht",
        ]
    )
    return "\n".join(lines)


def bed_temp_from_state(state: Any) -> float | None:
    temps = getattr(state, "temperatures", None)
    if isinstance(temps, dict):
        for key in ("bed_temp", "bedTemp", "bed"):
            value = temps.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return float(value)
    return None


def as_printer_key(printer_id: int | str) -> int | str:
    if isinstance(printer_id, str) and printer_id.strip().isdigit():
        return int(printer_id.strip())
    return printer_id


def _estop_active() -> bool:
    try:
        from backend.app.services.gpio_hardware import gpio_service

        return bool(gpio_service.is_estop_active())
    except Exception as exc:  # noqa: BLE001 — ohne lesbaren Not-Halt wird nicht bewegt
        logger.warning("[AutoEjector] Not-Halt-Zustand nicht lesbar: %s", exc)
        return True


def execute_part_ejection(
    printer_id: int | str,
    current_bed_temp: float | None = None,
    filament_type: str = "PLA",
    force: bool = False,
    mode_override: str | None = None,
    part_height_mm: float | None = None,
) -> dict[str, Any]:
    """Führt den Auswerfvorgang aus (Toolhead-Sweep oder GPIO) und liefert einen Statusbericht.

    Die Sperren prüft diese Funktion selbst: Not-Halt, Verbindung, laufender Druck und die am
    Drucker gemessene Betttemperatur. ``current_bed_temp`` dient nur noch der Anzeige, wenn der
    Drucker keine Temperatur liefert — freigegeben wird damit nichts. ``force`` überspringt
    ausschließlich die Temperaturprüfung. ``hardware_executed`` sagt, ob tatsächlich etwas bewegt wurde.
    """
    mode = mode_override if mode_override in ("toolhead_sweep", "gpio_servo", "gpio_pneumatic") else _config["mode"]
    target_temp = get_material_eject_temp(filament_type)

    def refused(reason: str, bed: float | None) -> dict[str, Any]:
        logger.info("[AutoEjector] Auswurf für Drucker '%s' abgelehnt: %s", printer_id, reason)
        return {
            "success": False,
            "printer_id": printer_id,
            "ejected": False,
            "hardware_executed": False,
            "mode": mode,
            "current_bed_temp_c": bed,
            "target_bed_temp_c": target_temp,
            "reason": reason,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    if not _config["enabled"]:
        return refused("Automatischer Auswerfer ist in den Einstellungen deaktiviert.", current_bed_temp)
    if _estop_active():
        return refused("Not-Halt ist aktiv — kein Auswurf.", current_bed_temp)

    from backend.app.services.printer_manager import printer_manager

    key = as_printer_key(printer_id)
    client = printer_manager.get_client(key)
    state = printer_manager.get_status(key)
    if client is None or state is None or not getattr(state, "connected", False):
        return refused("Drucker nicht verbunden — kein Auswurf.", current_bed_temp)

    printer_state = str(getattr(state, "state", "") or "").upper()
    if not printer_state or printer_state == "UNKNOWN":
        return refused("Druckerzustand ist unbekannt — kein Auswurf.", current_bed_temp)
    if printer_state in _BLOCKING_STATES:
        return refused(
            f"Drucker ist beschäftigt ({printer_state}) — kein Auswurf während eines Drucks.", current_bed_temp
        )

    bed = bed_temp_from_state(state)
    if bed is None and not force:
        return refused("Betttemperatur unbekannt — kein Auswurf (Sicherheit).", current_bed_temp)
    if bed is not None:
        safe, reason = can_safely_eject(bed, filament_type=filament_type, ignore_temp=force)
        if not safe:
            return refused(reason, bed)

    if mode != "toolhead_sweep":
        from backend.app.services.gpio_hardware import gpio_service

        pulse = max(0.1, min(10.0, float(_config.get("gpio_pulse_seconds", 1.2))))
        done, detail = gpio_service.drive_ejector(mode, int(_config.get("gpio_pin", 18)), pulse)
        if not done:
            return refused(detail, bed)
        logger.info("[AutoEjector] GPIO-Auswurf für Drucker '%s' ausgelöst (Modus: %s).", printer_id, mode)
        return {
            "success": True,
            "printer_id": printer_id,
            "ejected": True,
            "hardware_executed": True,
            "mode": mode,
            "current_bed_temp_c": bed,
            "target_bed_temp_c": target_temp,
            "gpio_triggered": True,
            "auto_advance_queue": _config["auto_advance_queue"],
            "message": f"{detail} Bitte prüfen, ob das Druckbett frei ist.",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    travel_z = sweep_travel_z(part_height_mm)
    if travel_z is None:
        return refused(
            f"Bauteil ist zu hoch für den Werkzeugkopf-Auswurf ({float(part_height_mm or 0):.0f} mm).",
            bed,
        )
    gcode_executed = build_toolhead_sweep_gcode(
        bed_width=float(_config.get("bed_width_mm", 256.0)),
        bed_depth=float(_config.get("bed_depth_mm", 256.0)),
        passes=int(_config.get("sweep_passes", 1)),
        sweep_z_mm=float(_config.get("sweep_z_mm", 8.0)),
        travel_z_mm=travel_z,
    )
    try:
        sent = client.send_gcode(gcode_executed)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[%s] Fehler beim Senden des Ejector-G-Codes: %s", printer_id, exc)
        return refused(f"Auswurf-G-Code konnte nicht gesendet werden: {exc}", bed)
    if sent is False:
        return refused("Drucker hat den Auswurf-G-Code nicht angenommen.", bed)

    logger.info("[AutoEjector] Auswurf für Drucker '%s' gesendet (Modus: %s).", printer_id, mode)

    return {
        "success": True,
        "printer_id": printer_id,
        "ejected": True,
        "hardware_executed": True,
        "mode": mode,
        "current_bed_temp_c": bed,
        "target_bed_temp_c": target_temp,
        "gcode_sent": gcode_executed,
        "gpio_triggered": False,
        "auto_advance_queue": _config["auto_advance_queue"],
        "message": f"Auswurf-Bewegung gesendet ({mode}). Bitte prüfen, ob das Druckbett frei ist.",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
