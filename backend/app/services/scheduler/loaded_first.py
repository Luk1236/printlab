"""Aufträge zuerst drucken, deren Filament schon eingelegt ist.

Mit der Einstellung ``queue_loaded_filament_first`` hält der Planer einen Auftrag zurück, dem im Drucker ein Filament
fehlt, statt ihn mit falscher Farbe zu starten oder den Drucker zu blockieren. Der nächste passende Auftrag geht vor;
der gehaltene startet, sobald das Filament eingelegt ist. Dieselbe Prüfung speist die To-do-Liste, auch ohne die
Einstellung.
"""

from __future__ import annotations

import copy
import importlib
import json
from typing import TYPE_CHECKING

from backend.app.utils.filament_types import canonical_filament_type

if TYPE_CHECKING:
    from backend.app.models.print_queue import PrintQueueItem
    from backend.app.services.scheduler.queue_pass import QueuePass

_CACHE_LIMIT = 256


def _rt():
    """Das Fassadenmodul, damit Patches an ``print_scheduler.<name>`` greifen."""
    return importlib.import_module("backend.app.services.print_scheduler")


def _stored_mapping(item: PrintQueueItem) -> list:
    """Die gespeicherte Fachzuordnung als Liste; leer, wenn keine da ist."""
    raw = item.ams_mapping
    try:
        mapping = json.loads(raw) if isinstance(raw, str) else raw
    except json.JSONDecodeError:
        return []
    return mapping if isinstance(mapping, list) else []


class LoadedFilamentMixin:
    """Prüft, ob einem Drucker für einen Auftrag Filament fehlt; Teil von ``PrintScheduler``."""

    async def missing_filaments(self, db, item: PrintQueueItem, printer_id: int) -> list[dict]:
        """Die Filamente (``type``, ``color``), die *item* braucht und die auf *printer_id* nicht eingelegt sind.

        Leer heißt „fehlt nichts“ oder „nicht zu beurteilen“ (Drucker nicht verbunden, Datei ohne Angaben). Ein
        Auftrag mit eigener Fachzuordnung wird an diesen Fächern gemessen, und nur am Material: wer ein Fach selbst
        gewählt hat, hat auch die Farbe gewählt.
        """
        manager = _rt().printer_manager
        status = manager.get_status(printer_id)
        if not status or not manager.is_connected(printer_id) or not isinstance(status.raw_data, dict):
            return []
        requirements = await self._cached_requirements(db, item)
        if not requirements:
            return []
        self._apply_filament_overrides(item, requirements)
        loaded = self._build_loaded_filaments(status)
        mapping = _stored_mapping(item)
        missing: list[dict] = []
        for req in requirements:
            wanted = canonical_filament_type(req.get("type") or "")
            index = int(req.get("slot_id") or 0) - 1
            tray = mapping[index] if 0 <= index < len(mapping) else None
            if isinstance(tray, int) and tray >= 0:
                found = any(
                    f["global_tray_id"] == tray and canonical_filament_type(f["type"]) == wanted for f in loaded
                )
            else:
                color = req.get("color")
                found = any(
                    canonical_filament_type(f["type"]) == wanted
                    and (not color or self._colors_are_similar(color, f["color"]))
                    for f in loaded
                )
            entry = {"type": wanted, "color": req.get("color") or ""}
            if not found and entry not in missing:
                missing.append(entry)
        return missing

    async def _cached_requirements(self, db, item: PrintQueueItem) -> list[dict]:
        """Filamentbedarf der Platte; je Datei nur einmal aus der 3MF gelesen, als Kopie zum Verändern."""
        cache: dict[tuple, list[dict]] = self.__dict__.setdefault("_requirements_cache", {})
        key = (item.archive_id, item.library_file_id, item.plate_id)
        if key not in cache:
            requirements = await self._get_filament_requirements(db, item)
            if not requirements:
                return []  # nicht merken: die Datei kann noch kommen
            if len(cache) >= _CACHE_LIMIT:
                cache.clear()
            cache[key] = requirements
        return copy.deepcopy(cache[key])


def missing_label(missing: list[dict]) -> str:
    """„PETG (#FFFFFF), PLA (#000000)“ für den Wartegrund."""
    return ", ".join(f"{m['type']} ({m['color']})" if m["color"] else m["type"] for m in missing)


async def hold_for_missing_filament(run: QueuePass, item: PrintQueueItem) -> bool:
    """Hält *item* zurück, wenn sein Filament nirgends eingelegt ist; True, wenn gehalten.

    Der Drucker bleibt frei für den nächsten Auftrag. Bei „beliebiger Drucker“ fallen nur die Drucker ohne das
    Filament weg (``run.filament_lacking``). Aufträge mit mehreren Dateien entscheidet weiter die Modell-Auswahl.
    """
    run.filament_lacking = set()
    if item.skip_filament_check or item.variants or not (item.printer_id or item.target_model):
        return False
    if item.printer_id:
        if item.printer_id in run.busy_printers:
            return False  # Druckt gerade: der Grund „Busy“ sagt mehr, und die Fächer ändern sich noch.
        printers = [(item.printer_id, run.printer_label(item.printer_id))]
    else:
        found = await run._s._printers_for_model(run.db, item.target_model, item.target_location)
        printers = [(printer.id, printer.name) for printer in found]
    lacking: list[tuple[str, list[dict]]] = []
    for printer_id, name in printers:
        missing = await run._s.missing_filaments(run.db, item, printer_id)
        if missing:
            run.filament_lacking.add(printer_id)
            lacking.append((name, missing))
    if not lacking or len(lacking) < len(printers):
        return False
    text = "; ".join(f"{name} (needs {missing_label(missing)})" for name, missing in lacking)
    await run.hold_item(item, f"Waiting for filament: {text}")
    run.skip_reasons["filament_not_loaded"] = run.skip_reasons.get("filament_not_loaded", 0) + 1
    return True
