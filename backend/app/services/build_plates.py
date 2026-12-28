"""Eigene Druckplatten, auch Nachbauten: Name, Grundtyp, Betttemperatur, Materialien und Fehler, die zu ihr gehören.

Der Slicer kennt nur die Platten von Bambu. Eine eigene Platte steht deshalb immer für eine davon (``base``); eine
eigene Betttemperatur kommt beim Slicen in die Filamentprofile. Die ausgewählten Fehlergruppen übergeht PrintLab nur,
solange diese Platte als eingelegt gilt (services/fault_auto_ignore.py), nicht für den Drucker insgesamt.

Eingelegt ist die Platte, die jemand so angibt, oder die, für die der gestartete Druck geslicet wurde. Der Drucker
selbst meldet nicht, welche Platte liegt. Alles liegt in ``data/build_plates.json``.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import uuid
from typing import Any

from backend.app.core.config import settings
from backend.app.services import plate_type

logger = logging.getLogger(__name__)

PATH = settings.base_dir / "build_plates.json"
# Nur Meldungen, die an der Platte hängen. Alles andere gilt für den Drucker und steht in dessen Einstellungen.
IGNORABLE = ("plate_type", "plate_marker", "plate_missing")
MAX_PLATES = 50
_TEMPERATURE_KEYS = {
    "Cool Plate": "cool_plate_temp",
    "Cool Plate (SuperTack)": "supertack_plate_temp",
    "Engineering Plate": "eng_plate_temp",
    "High Temp Plate": "hot_plate_temp",
    "Smooth PEI Plate": "hot_plate_temp",
    "Textured PEI Plate": "textured_plate_temp",
}
# So lange kann es dauern, bis der gestartete Druck in der Datenbank steht
_START_TRIES, _START_WAIT = 20, 3.0


class BuildPlates:
    def __init__(self, path=PATH):
        self.path = path
        self._lock = threading.RLock()
        self._data: dict[str, Any] | None = None

    def _load(self) -> dict[str, Any]:
        if self._data is None:
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
            data = data if isinstance(data, dict) else {}
            self._data = {"plates": list(data.get("plates") or []), "loaded": dict(data.get("loaded") or {})}
        return self._data

    def _store(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)
        self._data = data

    def overview(self) -> dict[str, Any]:
        with self._lock:
            data = self._load()
            return {"plates": list(data["plates"]), "loaded": dict(data["loaded"])}

    def get(self, plate_id: str | None) -> dict[str, Any] | None:
        with self._lock:
            return next((plate for plate in self._load()["plates"] if plate["id"] == plate_id), None)

    def save(self, values: dict[str, Any], plate_id: str | None = None) -> dict[str, Any]:
        """Anlegen (ohne ``plate_id``) oder ändern. ``KeyError``, wenn es die Platte nicht gibt."""
        with self._lock:
            data = self._load()
            plates = data["plates"]
            if plate_id is None:
                if len(plates) >= MAX_PLATES:
                    raise ValueError(f"Mehr als {MAX_PLATES} Platten gehen nicht")
                plate = {**values, "id": uuid.uuid4().hex[:12]}
                plates = [*plates, plate]
            else:
                if self.get(plate_id) is None:
                    raise KeyError(plate_id)
                plate = {**values, "id": plate_id}
                plates = [plate if entry["id"] == plate_id else entry for entry in plates]
            self._store({**data, "plates": plates})
            return plate

    def delete(self, plate_id: str) -> None:
        with self._lock:
            data = self._load()
            if self.get(plate_id) is None:
                raise KeyError(plate_id)
            self._store(
                {
                    "plates": [plate for plate in data["plates"] if plate["id"] != plate_id],
                    "loaded": {printer: loaded for printer, loaded in data["loaded"].items() if loaded != plate_id},
                }
            )

    def set_loaded(self, printer_id: int, plate_id: str | None) -> None:
        with self._lock:
            data = self._load()
            if data["loaded"].get(str(printer_id)) == plate_id:
                return
            loaded = {printer: other for printer, other in data["loaded"].items() if printer != str(printer_id)}
            if plate_id is not None:
                loaded[str(printer_id)] = plate_id
            self._store({**data, "loaded": loaded})

    def loaded(self, printer_id: int) -> dict[str, Any] | None:
        with self._lock:
            return self.get(self._load()["loaded"].get(str(printer_id)))

    def ignored_groups(self, printer_id: int) -> list[str]:
        """Fehlergruppen, die zur gerade eingelegten eigenen Platte gehören."""
        plate = self.loaded(printer_id)
        return [group for group in IGNORABLE if plate and group in (plate.get("ignore") or [])]


build_plates = BuildPlates()


def apply_temperature(filament_jsons: list[str], plate: dict[str, Any] | None) -> list[str]:
    """Die Betttemperatur der Platte in alle Filamentprofile schreiben, für die erste und die übrigen Schichten."""
    if not plate or plate.get("bed_temp") is None:
        return filament_jsons
    key = _TEMPERATURE_KEYS[plate["base"]]
    result = []
    for raw in filament_jsons:
        try:
            profile = json.loads(raw)
        except ValueError:
            result.append(raw)
            continue
        for name in (key, f"{key}_initial_layer"):
            count = len(profile[name]) if isinstance(profile.get(name), list) else 1
            profile[name] = [str(plate["bed_temp"])] * max(1, count)
        result.append(json.dumps(profile))
    return result


async def _sliced_for(db, archive) -> str | None:
    """Die eigene Platte, für die dieser Druck geslicet wurde."""
    from backend.app.models.library import LibraryFile

    sources = [archive.extra_data]
    if archive.library_file_id is not None:
        file = await db.get(LibraryFile, archive.library_file_id)
        sources.append(file.file_metadata if file is not None else None)
    for metadata in sources:
        saved = (metadata or {}).get(plate_type.SLICE_REQUEST_KEY)
        if isinstance(saved, dict) and saved.get("build_plate_id"):
            return saved["build_plate_id"]
    return None


async def note_print_started(session_factory, printer_id: int, get_state) -> None:
    """Startet ein Druck, der für eine eigene Platte geslicet wurde, gilt sie ab jetzt als eingelegt."""
    try:
        for _ in range(_START_TRIES if build_plates.overview()["plates"] else 0):
            state = get_state(printer_id)
            async with session_factory() as db:
                archive = await plate_type.active_archive(db, printer_id, state) if state is not None else None
                if archive is not None:
                    plate = build_plates.get(await _sliced_for(db, archive))
                    if plate is not None:
                        build_plates.set_loaded(printer_id, plate["id"])
                        await plate_type.set_loaded_bed_type(db, printer_id, plate["base"])
                    return
            await asyncio.sleep(_START_WAIT)
    except Exception as exc:  # reine Merkhilfe, darf den Druckstart nie stören
        logger.warning("Could not note the build plate of printer %s: %s", printer_id, exc)


def forget_if_different(printer_id: int, bed_type: str | None) -> None:
    """Liegt jetzt eine Platte anderer Art, ist die eigene nicht mehr eingelegt."""
    plate = build_plates.loaded(printer_id)
    if plate is not None and plate_type.plates_differ(plate["base"], bed_type):
        build_plates.set_loaded(printer_id, None)
