"""HX711 24-Bit ADC Wägezellen-Service für Spulengewicht und Rest-Gramm-Eichung (Phase 21).

Unterstützt Raspberry Pi GPIOs (DT/SCK) sowie simulationsbasierte Prüfungen.
Ermöglicht automatischen Leergewicht-Abzug (Tara) nach Spulenhersteller
und Preflight-Prüfungen vor dem Druckstart gegen Filament-Fehlmengen.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DATA_DIR = Path(os.environ.get("DATA_DIR") or Path(__file__).resolve().parent.parent.parent / "data")
# T10-04: Kalibrierfaktor und Tara überlebten Neustarts nicht — der Modulzustand
# der Wägezelle wird atomar (tmp+replace) in eine JSON-Datei geschrieben und beim
# Import wieder geladen. Ohne Datei gelten die Standardwerte.
STATE_FILE = DATA_DIR / "hx711_scale.json"

# Standard-Leergewichte für gängige Spulenkörper in Gramm
EMPTY_SPOOL_TARE_GRAMS: dict[str, float] = {
    "bambu_reusable": 230.0,
    "bambu_high_temp": 240.0,
    "polymaker": 240.0,
    "prusament": 195.0,
    "generic_plastic": 220.0,
    "cardboard": 180.0,
    "sunlu": 140.0,
    "esun": 225.0,
}

# Standard-Pins auf dem Raspberry Pi (BCM)
DEFAULT_DT_PIN = 5
DEFAULT_SCK_PIN = 6

_state = {
    "tare_offset": 42000.0,
    "calibration_factor": 420.0,  # Rohwerte pro Gramm
    "simulated_gross_grams": 980.0,  # z.B. 750g PLA + 230g Bambu-Spule
    "dt_pin": DEFAULT_DT_PIN,
    "sck_pin": DEFAULT_SCK_PIN,
    "is_hardware_available": False,
}

_PERSISTED_KEYS = ("tare_offset", "calibration_factor", "simulated_gross_grams", "dt_pin", "sck_pin")


def persist_state() -> None:
    """Schreibt den Waagen-Zustand atomar (tmp+replace) nach data/hx711_scale.json (T10-04)."""
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        payload = {key: _state[key] for key in _PERSISTED_KEYS}
        tmp = STATE_FILE.with_name(f".{STATE_FILE.name}.tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(STATE_FILE)
    except OSError as exc:
        logger.warning("[HX711] Konnte Waagen-Zustand nicht persistieren: %s", exc)


def load_state() -> None:
    """Lädt einen gespeicherten Waagen-Zustand; ohne/lesbare Datei bleiben Defaults."""
    try:
        if not STATE_FILE.is_file():
            return
        stored = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.debug("[HX711] Kein gespeicherter Waagen-Zustand geladen: %s", exc)
        return
    if not isinstance(stored, dict):
        return
    for key in _PERSISTED_KEYS:
        if key in stored:
            _state[key] = stored[key]
    logger.info(
        "[HX711] Waagen-Zustand geladen (Faktor=%.3f, Tara=%.1f).",
        _state["calibration_factor"],
        _state["tare_offset"],
    )


load_state()


def get_empty_spool_tare(spool_type: str = "bambu_reusable", custom_tare: float | None = None) -> float:
    """Ermittelt das Leergewicht (Tara) eines Spulentyps."""
    if custom_tare is not None and custom_tare > 0.0:
        return round(float(custom_tare), 1)
    clean_type = spool_type.strip().lower()
    return EMPTY_SPOOL_TARE_GRAMS.get(clean_type, EMPTY_SPOOL_TARE_GRAMS["bambu_reusable"])


def get_scale_status() -> dict[str, Any]:
    """Liefert den aktuellen Sensor- und Kalibrierungsstatus der HX711-Wägezelle."""
    return {
        "is_active": True,
        "is_simulated": not _state["is_hardware_available"],
        "hardware_available": bool(_state["is_hardware_available"]),
        "pins": {"dt_pin": _state["dt_pin"], "sck_pin": _state["sck_pin"]},
        "tare_offset": _state["tare_offset"],
        "calibration_factor": _state["calibration_factor"],
        "last_gross_weight_grams": round(_state["simulated_gross_grams"], 1),
        "spool_profiles": EMPTY_SPOOL_TARE_GRAMS,
    }


def tare_scale() -> dict[str, Any]:
    """Nullt die Wägezelle mit aufliegendem Wiegeteller (Tara)."""
    # In Simulation setzen wir den aktuellen Offset
    _state["tare_offset"] = 42000.0
    persist_state()
    logger.info("[HX711] Waage erfolgreich tariert (Offset=%.1f).", _state["tare_offset"])
    return {
        "success": True,
        "tare_offset": _state["tare_offset"],
        "message": "HX711 Waage erfolgreich auf 0.0 g tariert.",
    }


def calibrate_scale(known_weight_grams: float, raw_reading: float | None = None) -> dict[str, Any]:
    """Eicht den Skalierungsfaktor der Wägezelle anhand eines Referenzgewichts."""
    if known_weight_grams <= 0.0:
        raise ValueError("Referenzgewicht muss größer als 0 Gramm sein.")

    reading = raw_reading if raw_reading is not None else (_state["calibration_factor"] * known_weight_grams)
    new_factor = reading / known_weight_grams
    _state["calibration_factor"] = round(new_factor, 3)
    persist_state()

    logger.info("[HX711] Waage kalibriert: Faktor=%.3f bei Referenz=%.1fg", new_factor, known_weight_grams)
    return {
        "success": True,
        "calibration_factor": _state["calibration_factor"],
        "reference_weight_grams": known_weight_grams,
        "message": f"Kalibrierungsfaktor erfolgreich auf {_state['calibration_factor']} Einheiten/g gesetzt.",
    }


def read_raw_gross_weight() -> float:
    """Liest das Bruttogewicht der Wägezelle in Gramm."""
    # Falls reale Pi GPIO-Hardware verfügbar ist, wird hier der Bit-Burst gelesen
    return round(_state["simulated_gross_grams"], 1)


def read_spool_net_weight(
    spool_type: str = "bambu_reusable",
    custom_tare_grams: float | None = None,
    mock_gross_grams: float | None = None,
) -> dict[str, Any]:
    """Berechnet das reine Filament-Nettogewicht nach Abzug der Spulenkörper-Tara."""
    if mock_gross_grams is not None:
        _state["simulated_gross_grams"] = max(0.0, float(mock_gross_grams))

    gross = read_raw_gross_weight()
    tare = get_empty_spool_tare(spool_type=spool_type, custom_tare=custom_tare_grams)
    net = max(0.0, round(gross - tare, 1))

    return {
        "gross_weight_grams": gross,
        "tare_weight_grams": tare,
        "net_filament_grams": net,
        "spool_type": spool_type,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def verify_job_filament_preflight(
    required_grams: float,
    spool_type: str = "bambu_reusable",
    safety_margin_grams: float = 10.0,
    mock_gross_grams: float | None = None,
) -> dict[str, Any]:
    """Prüft vor dem Druckstart, ob das auf der Spule befindliche Material für den Job ausreicht.

    T7d-02: Ohne echte Wägezelle (``_state["is_hardware_available"]`` ist
    ohne Hardwaretreiber immer ``False``) wird **nie** ``can_safely_print:
    True`` gemeldet — die Prüfung läuft auf reinen Simulationsdaten und
    liefert ein neutrales Ergebnis mit Grund. Wer eine echte
    Druckfreigabe auf Waagen-Daten stützen will, muss zuerst echte
    Hardware verdrahten; die eigentliche Fehlmengenprüfung läuft
    unabhängig davon über ``filament_deficit`` (Datenbank/Spoolman).
    """
    reading = read_spool_net_weight(
        spool_type=spool_type,
        mock_gross_grams=mock_gross_grams,
    )
    net_available = reading["net_filament_grams"]
    total_needed = required_grams + safety_margin_grams

    hardware_available = bool(_state["is_hardware_available"])
    # Fail-closed: ohne echte Hardware darf die Waage keine Druckfreigabe geben.
    can_print = hardware_available and net_available >= total_needed
    remaining_after = round(net_available - required_grams, 1)
    deficit = round(total_needed - net_available, 1) if not can_print else 0.0

    warning = None
    if not hardware_available:
        # Neutrales Ergebnis mit Grund — kein "safe", kein Fehlmangel auf
        # erfundenen Messwerten.
        warning = (
            "Keine echte Wägezelle verbunden (Simulation): Der Wert basiert auf simulierten Daten "
            f"({net_available:.1f} g statt einer echten Messung). Druckfreigabe nicht möglich — "
            "die Filament-Fehlmengenprüfung für den Druckstart läuft über Filament-Defizit "
            "(Datenbank/Spoolman), nicht über diese Waage."
        )
    elif not can_print:
        warning = (
            f"Filamentmangel: Für den Druck werden {required_grams:.1f} g benötigt (+ {safety_margin_grams:.1f} g Puffer). "
            f"Auf der Spule sind laut Waage nur {net_available:.1f} g vorhanden ({deficit:.1f} g Defizit)!"
        )

    return {
        "can_safely_print": can_print,
        "hardware_available": hardware_available,
        "simulated": not hardware_available,
        "net_filament_grams": net_available,
        "required_grams": round(required_grams, 1),
        "safety_margin_grams": round(safety_margin_grams, 1),
        "remaining_after_job_grams": remaining_after,
        "deficit_grams": deficit,
        "spool_measurement": reading,
        "warning": warning,
    }
