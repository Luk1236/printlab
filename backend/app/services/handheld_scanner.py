"""Barcode- und QR-Code Handscanner 'Scan-to-Action' Workflow-Engine (Phase 21).

Verarbeitet Scans von Spulen-Etiketten, Bambu-RFID-Tags, Druckaufträgen
und Lieferschein-/Rechnungs-Barcodes für blitzschnelle Bedienung im Druckraum.

T7d-01: Der Scanner besitzt keine Hardware- und keine Datenbankanbindung. Ohne
den Einstellungs-Schalter ``scanner_stub_enabled`` liefert er deshalb **keine**
Erfolge und **keine** erfundenen Bestandsdaten mehr — nur noch die reine
Barcode-Klassifikation (``action_type`` + geparste ID). Mit eingeschaltetem
Schalter bleiben die Demo-Felder, aber jede Antwort enthält explizit
``"simulated": true`` und wird als Simulation protokolliert.
"""

from __future__ import annotations

import logging
import re
from typing import Any

logger = logging.getLogger(__name__)


def process_barcode_input(raw_barcode: str, *, simulated: bool = False) -> dict[str, Any]:
    """Interpretiert einen gescannten Barcode oder QR-Code (reine Klassifikation).

    Ohne ``simulated=True`` werden nur ``action_type``, der Code und die
    geparste Entität-ID zurückgegeben — keine Material-, Farb-, Restmengen-
    oder Status-Fakten, denn nichts davon wird irgendwo gelesen oder
    geschrieben. Mit ``simulated=True`` kommen zusätzlich die Demo-Felder
    samt ``"simulated": true`` in der Antwort (und im Protokoll).
    """
    code = raw_barcode.strip()
    if not code:
        raise ValueError("Barcode-Eingabe darf nicht leer sein.")

    code_upper = code.upper()

    # 1. Spulen- / Filament-Scan (Spoolman-ID, Spulen-Barcode, RFID-Tag)
    if (
        code_upper.startswith("SPOOL-")
        or code_upper.startswith("SPOOL:")
        or code_upper.startswith("FIL-")
        or re.match(r"^BAMBU-[A-Z0-9]{8,}$", code_upper)
    ):
        spool_id = code.split(":")[-1].split("-")[-1]
        if simulated:
            logger.info(
                "[HandScanner][SIMULATED] Spulen-Scan '%s' → Demo-Bestandsdaten (nicht real geprüft).",
                code,
            )
            return {
                "action_type": "spool_identify",
                "code": code,
                "simulated": True,
                "matched_entity": {
                    "spool_id": spool_id,
                    "material": "PLA Basic",
                    "color_name": "Bambu Green",
                    "color_hex": "#00AE42",
                    "remaining_grams": 780.0,
                    "spool_type": "bambu_reusable",
                },
                "message": f"[Simulation] Spule '{spool_id}' erkannt: PLA Basic (Bambu Green, ca. 780 g verbleibend).",
            }
        return {
            "action_type": "spool_identify",
            "code": code,
            "matched_entity": {"spool_id": spool_id},
            "message": f"Spulen-Barcode '{code}' erkannt (Klassifikation ohne Bestandsdaten; "
            "Simulation in den Einstellungen einschalten für Demo-Daten).",
        }

    # 2. Druckauftrag / G-Code / Job-Scan
    if (
        code_upper.startswith("JOB-")
        or code_upper.startswith("JOB:")
        or code_upper.startswith("PRINT-")
        or code_upper.startswith("TRACK-")
        or re.match(r"^[0-9a-f]{32}$", code.lower())  # 32-stelliges Tracking-Token
    ):
        job_id = code.split(":")[-1].replace("JOB-", "").replace("PRINT-", "")
        if simulated:
            logger.info(
                "[HandScanner][SIMULATED] Job-Scan '%s' → Demo-Auftragsdaten (nicht real geprüft).",
                code,
            )
            return {
                "action_type": "job_inspect",
                "code": code,
                "simulated": True,
                "matched_entity": {
                    "job_id": job_id,
                    "title": f"Druckauftrag #{job_id[:8]}",
                    "status": "QUEUED",
                    "plates_count": 2,
                    "filament_required_grams": 145.0,
                    "estimated_minutes": 185.0,
                },
                "message": f"[Simulation] Druckauftrag #{job_id[:8]} aufgerufen (145 g Filament, 2 Platten).",
            }
        return {
            "action_type": "job_inspect",
            "code": code,
            "matched_entity": {"job_id": job_id},
            "message": f"Job-Barcode '{code}' erkannt (Klassifikation ohne Auftragsdaten; "
            "Simulation in den Einstellungen einschalten für Demo-Daten).",
        }

    # 3. Bestellung / Lieferschein / Versandetikett
    if (
        code_upper.startswith("ORD-")
        or code_upper.startswith("ORDER-")
        or code_upper.startswith("INV-")
        or code_upper.startswith("RE-")
        or code_upper.startswith("1Z")  # UPS
        or (code.isdigit() and len(code) in (12, 14, 20))  # DHL / DPD Sendungsnummer
    ):
        order_id = code.replace("ORDER-", "").replace("ORD-", "")
        if simulated:
            logger.info(
                "[HandScanner][SIMULATED] Bestellungs-Scan '%s' → Demo-Statuswechsel (nirgends gespeichert).",
                code,
            )
            return {
                "action_type": "order_update",
                "code": code,
                "simulated": True,
                "matched_entity": {
                    "order_id": order_id,
                    "previous_status": "PRINTED",
                    "new_status": "PACKED",
                    "ready_for_dispatch": True,
                },
                "message": f"[Simulation] Bestellung #{order_id} gescannt: Status auf 'PACKED' gesetzt (nicht gespeichert).",
            }
        return {
            "action_type": "order_update",
            "code": code,
            "matched_entity": {"order_id": order_id},
            "message": f"Bestellungs-Barcode '{code}' erkannt (Klassifikation ohne Statuschange; "
            "Simulation in den Einstellungen einschalten für Demo-Daten).",
        }

    # 4. Numerischer Fallback: Spoolman-ID
    if code.isdigit():
        if simulated:
            logger.info(
                "[HandScanner][SIMULATED] Spulen-Scan '%s' → Demo-Bestandsdaten (nicht real geprüft).",
                code,
            )
            return {
                "action_type": "spool_identify",
                "code": code,
                "simulated": True,
                "matched_entity": {
                    "spool_id": code,
                    "material": "PETG",
                    "color_name": "Black",
                    "color_hex": "#111111",
                    "remaining_grams": 920.0,
                    "spool_type": "generic_plastic",
                },
                "message": f"[Simulation] Spoolman-ID #{code} erkannt (PETG Schwarz, 920 g verbleibend).",
            }
        return {
            "action_type": "spool_identify",
            "code": code,
            "matched_entity": {"spool_id": code},
            "message": f"Numerischer Code '{code}' als Spoolman-ID erkannt (Klassifikation ohne Bestandsdaten; "
            "Simulation in den Einstellungen einschalten für Demo-Daten).",
        }

    return {
        "action_type": "unknown",
        "code": code,
        "matched_entity": {},
        "message": f"Unbekanntes Barcode-Format: '{code}'.",
    }


def assign_spool_to_printer_slot(
    spool_id: str,
    printer_id: str,
    tray_slot: int,
    *,
    simulated: bool = False,
) -> dict[str, Any]:
    """Spule einem AMS-Tray-Slot zuweisen — nur als Simulationsstub.

    Diese Funktion schreibt nichts in die Datenbank (kein SpoolAssignment,
    keine Existenzprüfung). Ohne ``simulated=True`` wird der Aufruf
    abgewiesen; mit dem Schalter antwortet sie, markiert die Antwort und das
    Protokoll ausdrücklich als Simulation.
    """
    clamped_slot = max(0, min(15, int(tray_slot)))
    if not simulated:
        raise ValueError(
            "Der Handscanner-Slot-Zuweisungsschritt ist eine Simulation ohne Datenbank-Auswirkung. "
            "Echte Scanner-Hardware anschließen oder die Simulation in den Einstellungen einschalten "
            "(scanner_stub_enabled)."
        )
    logger.info(
        "[HandScanner][SIMULATED] Spule '%s' an Drucker '%s' (Slot %d) zugewiesen — kein Datenbank-Eintrag.",
        spool_id,
        printer_id,
        clamped_slot,
    )
    return {
        "success": True,
        "simulated": True,
        "printer_id": printer_id,
        "tray_slot": clamped_slot,
        "spool": {
            "spool_id": spool_id,
            "assigned_slot": clamped_slot,
            "status": "LOADED",
        },
        "message": f"[Simulation] Spule '{spool_id}' Slot {clamped_slot + 1} an Drucker '{printer_id}' zugewiesen (nicht gespeichert).",
    }
