"""Alle Filamentprofile, die der installierte Slicer mitbringt, auch die anderer Hersteller (SUNLU, eSUN, Polymaker …).

OrcaSlicer verteilt sie auf zwei Ordner: ``BBL`` (Profile für ein bestimmtes Druckermodell) und
``OrcaFilamentLibrary`` (Profile „@System“ für alle Drucker). Beide liegen teils in Unterordnern, und Dateiname und
Profilname weichen manchmal ab. Verlässlich ist nur das Verzeichnis ``<Ordner>.json`` daneben.
"""

from __future__ import annotations

import json
import logging
from functools import lru_cache
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

BBL = "BBL"
LIBRARY = "OrcaFilamentLibrary"


def _read(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logger.debug("Filamentprofil nicht lesbar: %s", path, exc_info=True)
        return {}
    return data if isinstance(data, dict) else {}


def _stamp(profiles_root: Path, vendor: str) -> float:
    """Ändert sich, wenn der Slicer installiert oder aktualisiert wird; damit veralten die Zwischenspeicher nicht."""
    try:
        return (profiles_root / f"{vendor}.json").stat().st_mtime
    except OSError:
        return 0.0


def _index(profiles_root: Path, vendor: str) -> dict[str, Path]:
    """Profilname → Datei."""
    return _read_index(profiles_root, vendor, _stamp(profiles_root, vendor))


@lru_cache(maxsize=4)
def _read_index(profiles_root: Path, vendor: str, _version: float) -> dict[str, Path]:
    folder = (profiles_root / vendor).resolve()
    found = {}
    for item in _read(profiles_root / f"{vendor}.json").get("filament_list") or []:
        if isinstance(item, dict) and item.get("name") and item.get("sub_path"):
            path = (folder / str(item["sub_path"])).resolve()
            if path.is_relative_to(folder):
                found[str(item["name"])] = path
    return found


def load(profiles_root: Path, name: str, vendor: str = BBL) -> tuple[dict[str, Any], str] | None:
    """Profil und der Ordner, aus dem es stammt. Gleichnamige Eltern gibt es in beiden, der eigene Ordner geht vor."""
    for candidate in (vendor, LIBRARY if vendor == BBL else BBL):
        path = _index(profiles_root, candidate).get(name)
        if path is not None and (data := _read(path)):
            return data, candidate
    return None


def _inherited(profiles_root: Path, name: str, vendor: str, key: str) -> Any:
    for _ in range(16):
        found = load(profiles_root, name, vendor)
        if found is None:
            return None
        data, vendor = found
        if data.get(key):
            return data[key]
        parent = str(data.get("inherits") or "")
        if not parent or parent == name:
            return None
        name = parent
    return None


@lru_cache(maxsize=2)
def _catalog(
    profiles_root: Path, printers: tuple[str, ...], _version: tuple[float, float]
) -> tuple[dict[str, Any], ...]:
    entries = []
    # Grundname → Drucker, für die es ein eigenes Profil gibt; dort wäre das allgemeine „@System“ nur ein Doppel.
    specific: dict[str, set[str]] = {}
    for vendor in (BBL, LIBRARY):
        for name, path in _index(profiles_root, vendor).items():
            data = _read(path)
            if str(data.get("instantiation")).lower() != "true":
                continue
            base = name.split("@")[0].strip()
            if vendor == BBL:
                listed = _inherited(profiles_root, name, vendor, "compatible_printers") or []
                fitting = [printer for printer in printers if printer in listed]
                specific.setdefault(base, set()).update(fitting)
            else:
                fitting = [printer for printer in printers if printer not in specific.get(base, ())]
            if not fitting:
                continue
            kind = _inherited(profiles_root, name, vendor, "filament_type")
            entries.append(
                {
                    "name": name,
                    "base_id": name,
                    "filament_type": str(kind[0] if isinstance(kind, list) else kind or ""),
                    "compatible_printers": fitting,
                }
            )
    return tuple(sorted(entries, key=lambda entry: entry["name"].lower()))


def catalog(profiles_root: Path, printers: list[str]) -> list[dict[str, Any]]:
    """Filamentprofile, die zu mindestens einem der ``printers`` passen, nach Namen sortiert."""
    version = (_stamp(profiles_root, BBL), _stamp(profiles_root, LIBRARY))
    return [dict(entry) for entry in _catalog(profiles_root, tuple(printers), version)]
