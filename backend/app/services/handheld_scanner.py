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
from urllib.parse import parse_qs, urlparse

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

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

    # 0. PrintLab QR-Deep-Links (/inventory?spool=42, /archives?id=123)
    if "://" in code or code.startswith("/"):
        parsed = urlparse(code)
        qs = parse_qs(parsed.query)
        if "spool" in qs and qs["spool"] and qs["spool"][0].strip().isdigit():
            sid = qs["spool"][0].strip()
            return {
                "action_type": "spool_identify",
                "code": code,
                "matched_entity": {"spool_id": sid},
                "message": f"PrintLab Spulen-QR #{sid} erkannt.",
            }
        if "/archives" in parsed.path and "id" in qs and qs["id"] and qs["id"][0].strip().isdigit():
            aid = qs["id"][0].strip()
            return {
                "action_type": "archive_inspect",
                "code": code,
                "matched_entity": {"archive_id": aid},
                "message": f"PrintLab Archiv-QR #{aid} erkannt.",
            }

    # 0b. Lagerort- / Box- / Regal-Etiketten (LOC-*, BIN-*, REGAL-*, SHELF-*)
    if any(code_upper.startswith(p) for p in ("LOC-", "LOC:", "BIN-", "REGAL-", "SHELF-")):
        loc_name = code.split(":", 1)[-1]
        for prefix in ("LOC-", "BIN-", "REGAL-", "SHELF-"):
            if loc_name.upper().startswith(prefix):
                loc_name = loc_name[len(prefix) :]
                break
        return {
            "action_type": "location_identify",
            "code": code,
            "matched_entity": {"location": loc_name.strip() or code},
            "message": f"Lagerort-Etikett '{loc_name.strip() or code}' erkannt.",
        }

    # 0c. Archiv-Codes (ARCHIVE-123 / ARC-123)
    if code_upper.startswith("ARCHIVE-") or code_upper.startswith("ARC-"):
        aid = code.split("-", 1)[-1].strip()
        return {
            "action_type": "archive_inspect",
            "code": code,
            "matched_entity": {"archive_id": aid},
            "message": f"Archiv-Code #{aid} erkannt.",
        }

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


def _serialize_spool_match(spool: Any) -> dict[str, Any]:
    remaining = max(0.0, round(float(spool.label_weight or 0) - float(spool.weight_used or 0), 1))
    return {
        "spool_id": spool.id,
        "material": spool.material,
        "subtype": spool.subtype,
        "brand": spool.brand,
        "color_name": spool.color_name,
        "rgba": spool.rgba,
        "remaining_grams": remaining,
        "label_weight": spool.label_weight,
        "storage_location": spool.storage_location,
        "tag_uid": spool.tag_uid,
        "tray_uuid": spool.tray_uuid,
    }


async def resolve_barcode_live(raw_barcode: str, db: AsyncSession) -> dict[str, Any]:
    """Loest gescannte 1D/2D-Barcodes & QR-Codes live gegen die PrintLab-Datenbank auf."""
    from backend.app.models.archive import PrintArchive
    from backend.app.models.print_queue import PrintQueueItem
    from backend.app.models.spool import Spool

    classified = process_barcode_input(raw_barcode, simulated=False)
    action_type = classified["action_type"]
    entity = classified.get("matched_entity") or {}

    if action_type == "spool_identify":
        raw_sid = str(entity.get("spool_id") or "").strip()
        spool = None
        if raw_sid.isdigit():
            res = await db.execute(select(Spool).where(Spool.id == int(raw_sid), Spool.archived_at.is_(None)))
            spool = res.scalar_one_or_none()
        if spool is None and raw_sid:
            needle = raw_sid.upper()
            res = await db.execute(
                select(Spool).where(
                    Spool.archived_at.is_(None),
                    (func.upper(Spool.tag_uid) == needle) | (func.upper(Spool.tray_uuid) == needle),
                )
            )
            spool = res.scalar_one_or_none()
        if spool is not None:
            info = _serialize_spool_match(spool)
            label_parts = [p for p in (spool.brand, spool.material, spool.color_name) if p]
            return {
                "found": True,
                "action_type": "spool_identify",
                "code": classified["code"],
                "matched_entity": info,
                "suggested_route": f"/inventory?spool={spool.id}",
                "actions": ["open_spool", "assign_ams", "print_label"],
                "message": f"Spule #{spool.id}: {' · '.join(label_parts)} ({info['remaining_grams']} g)",
            }
        return {
            "found": False,
            "action_type": "spool_identify",
            "code": classified["code"],
            "matched_entity": entity,
            "suggested_route": "/inventory",
            "actions": [],
            "message": f"Keine aktive Spule fuer Code '{raw_barcode.strip()}' gefunden.",
        }

    if action_type == "location_identify":
        loc = str(entity.get("location") or "").strip()
        res = await db.execute(
            select(Spool)
            .where(Spool.archived_at.is_(None), Spool.storage_location.ilike(f"%{loc}%"))
            .order_by(Spool.id.asc())
            .limit(20)
        )
        spools = res.scalars().all()
        return {
            "found": len(spools) > 0,
            "action_type": "location_identify",
            "code": classified["code"],
            "matched_entity": {
                "location": loc,
                "spool_count": len(spools),
                "spools": [_serialize_spool_match(s) for s in spools],
            },
            "suggested_route": "/inventory",
            "actions": ["open_inventory", "print_location_label"],
            "message": f"Lagerort '{loc}': {len(spools)} aktive Spule(n) gefunden.",
        }

    if action_type == "archive_inspect":
        aid = str(entity.get("archive_id") or "").strip()
        archive = None
        if aid.isdigit():
            res = await db.execute(select(PrintArchive).where(PrintArchive.id == int(aid)))
            archive = res.scalar_one_or_none()
        if archive is not None:
            return {
                "found": True,
                "action_type": "archive_inspect",
                "code": classified["code"],
                "matched_entity": {
                    "archive_id": archive.id,
                    "print_name": archive.print_name or archive.filename,
                    "filament_type": archive.filament_type,
                    "filament_used_grams": archive.filament_used_grams,
                },
                "suggested_route": f"/archives?id={archive.id}",
                "actions": ["open_archive"],
                "message": f"Druckarchiv #{archive.id}: {archive.print_name or archive.filename}",
            }

    if action_type == "job_inspect":
        jid = str(entity.get("job_id") or "").strip()
        if jid.isdigit():
            res = await db.execute(select(PrintQueueItem).where(PrintQueueItem.id == int(jid)))
            job = res.scalar_one_or_none()
            if job is not None:
                return {
                    "found": True,
                    "action_type": "job_inspect",
                    "code": classified["code"],
                    "matched_entity": {
                        "job_id": job.id,
                        "printer_id": job.printer_id,
                        "target_model": job.target_model,
                    },
                    "suggested_route": "/queue",
                    "actions": ["open_queue"],
                    "message": f"Warteschlangen-Job #{job.id} gefunden.",
                }

    # Unbekannter Hex/Text-Code: einmal noch gegen tag_uid / tray_uuid pruefen
    needle = classified["code"].upper()
    res = await db.execute(
        select(Spool).where(
            Spool.archived_at.is_(None),
            (func.upper(Spool.tag_uid) == needle) | (func.upper(Spool.tray_uuid) == needle),
        )
    )
    rfid_spool = res.scalar_one_or_none()
    if rfid_spool is not None:
        info = _serialize_spool_match(rfid_spool)
        return {
            "found": True,
            "action_type": "spool_identify",
            "code": classified["code"],
            "matched_entity": info,
            "suggested_route": f"/inventory?spool={rfid_spool.id}",
            "actions": ["open_spool", "assign_ams", "print_label"],
            "message": f"Spule #{rfid_spool.id} ueber Tag-ID erkannt ({rfid_spool.material}).",
        }

    return {
        "found": False,
        "action_type": action_type,
        "code": classified["code"],
        "matched_entity": entity,
        "suggested_route": None,
        "actions": [],
        "message": classified["message"],
    }


async def assign_spool_live(
    spool_id: int,
    printer_id: int,
    ams_id: int,
    tray_id: int,
    db: AsyncSession,
) -> dict[str, Any]:
    """Verknuepft eine reale Spule in der Datenbank mit einem Drucker-AMS-Slot."""
    from backend.app.models.printer import Printer
    from backend.app.models.spool import Spool
    from backend.app.models.spool_assignment import SpoolAssignment

    spool = (await db.execute(select(Spool).where(Spool.id == spool_id))).scalar_one_or_none()
    if spool is None:
        raise ValueError(f"Spule #{spool_id} nicht gefunden.")

    printer = (await db.execute(select(Printer).where(Printer.id == printer_id))).scalar_one_or_none()
    if printer is None:
        raise ValueError(f"Drucker #{printer_id} nicht gefunden.")

    existing = (
        await db.execute(
            select(SpoolAssignment).where(
                SpoolAssignment.printer_id == printer_id,
                SpoolAssignment.ams_id == ams_id,
                SpoolAssignment.tray_id == tray_id,
            )
        )
    ).scalar_one_or_none()

    if existing is None:
        existing = SpoolAssignment(
            spool_id=spool_id,
            printer_id=printer_id,
            ams_id=ams_id,
            tray_id=tray_id,
            fingerprint_color=spool.rgba,
            fingerprint_type=spool.material,
        )
        db.add(existing)
    else:
        existing.spool_id = spool_id
        existing.fingerprint_color = spool.rgba
        existing.fingerprint_type = spool.material

    await db.commit()
    return {
        "success": True,
        "simulated": False,
        "spool_id": spool_id,
        "printer_id": printer_id,
        "printer_name": printer.name,
        "ams_id": ams_id,
        "tray_id": tray_id,
        "message": f"Spule #{spool_id} ({spool.material}) auf {printer.name} AMS {ams_id + 1} Slot {tray_id + 1} zugewiesen.",
    }
