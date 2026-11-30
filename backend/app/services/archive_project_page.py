"""Filament-Bedarfsermittlung und 3MF ProjectPage-Helfer für Druckarchive (Paket 3D).

Aus ``backend/app/api/routes/archives.py`` ausgelagert, um den Router unter dem
Dateigrößen-Budget zu halten.
"""

from __future__ import annotations

import logging
import zipfile
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models.archive import PrintArchive
from backend.app.services.filament_requirements import annotate_rack_groups
from backend.app.utils.safe_path import safe_join_under
from backend.app.utils.threemf_tools import (
    expand_to_project_slots,
    extract_nozzle_mapping_from_3mf,
    extract_project_filaments_from_3mf,
)
from backend.app.utils.zip_limits import read_member

logger = logging.getLogger(__name__)


async def try_preview_slice_filaments(
    db: AsyncSession,
    *,
    kind: str,
    source_id: int,
    plate_id: int,
    file_path: Path,
    base_dir_settings: Any,
    request_id: str | None = None,
) -> list[dict] | None:
    """Führt einen Vorschau-Slice über den konfigurierten Slicer-Sidecar aus (Fallback None)."""
    from backend.app.api.routes.settings import get_setting
    from backend.app.services.slice_preview import get_preview_filaments
    from backend.app.services.slicer_api import get_stall_timeout_seconds

    preferred = (await get_setting(db, "preferred_slicer")) or "bambu_studio"
    if preferred == "orcaslicer":
        configured = await get_setting(db, "orcaslicer_api_url")
        api_url = (configured or base_dir_settings.slicer_api_url).strip()
    elif preferred == "bambu_studio":
        configured = await get_setting(db, "bambu_studio_api_url")
        api_url = (configured or base_dir_settings.bambu_studio_api_url).strip()
    else:
        return None
    if not api_url:
        return None

    try:
        file_bytes = file_path.read_bytes()
    except OSError:
        return None
    return await get_preview_filaments(
        kind=kind,
        source_id=source_id,
        plate_id=plate_id,
        file_bytes=file_bytes,
        file_name=file_path.name,
        api_url=api_url,
        request_id=request_id,
        timeout_seconds=await get_stall_timeout_seconds(db),
    )


def _extract_filaments_from_elem(container: Any) -> list[dict[str, Any]]:
    filaments: list[dict[str, Any]] = []
    for filament_elem in container.findall("filament" if container.tag == "plate" else ".//filament"):
        filament_id = filament_elem.get("id")
        used_g = filament_elem.get("used_g", "0")
        used_m = filament_elem.get("used_m", "0")
        try:
            used_grams = float(used_g)
        except (ValueError, TypeError):
            used_grams = 0
        if used_grams > 0 and filament_id:
            filaments.append(
                {
                    "slot_id": int(filament_id),
                    "type": filament_elem.get("type", ""),
                    "color": filament_elem.get("color", ""),
                    "used_grams": round(used_grams, 1),
                    "used_meters": float(used_m) if used_m else 0,
                    "tray_info_idx": filament_elem.get("tray_info_idx", ""),
                    "used_in_plate": True,
                }
            )
    return filaments


async def extract_archive_filament_requirements(
    archive: PrintArchive,
    archive_id: int,
    plate_id: int | None,
    request_id: str | None,
    full_slots: bool,
    db: AsyncSession,
    app_settings: Any,
) -> dict[str, Any]:
    """Liest den benötigten Filamentbedarf inkl. Düsen- & Rack-Zuordnung aus der Archiv-3MF."""
    import defusedxml.ElementTree as ET

    file_path = safe_join_under(app_settings.base_dir, str(archive.file_path))
    if not file_path.is_file():
        raise HTTPException(404, "Archive file not found")

    filaments: list[dict[str, Any]] = []
    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            if "Metadata/slice_info.config" in zf.namelist():
                content = read_member(zf, "Metadata/slice_info.config").decode()
                root = ET.fromstring(content)

                if plate_id is not None:
                    for plate_elem in root.findall(".//plate"):
                        plate_index = None
                        for meta in plate_elem.findall("metadata"):
                            if meta.get("key") == "index":
                                try:
                                    plate_index = int(meta.get("value", "0"))
                                except ValueError:
                                    plate_index = None
                                break
                        if plate_index == plate_id:
                            filaments = _extract_filaments_from_elem(plate_elem)
                            break
                else:
                    filaments = _extract_filaments_from_elem(root)

            if full_slots and filaments:
                filaments = expand_to_project_slots(zf, filaments)

            if not filaments:
                project_filaments = extract_project_filaments_from_3mf(zf)
                used_slot_ids: set[int] = set()
                if project_filaments and plate_id is not None:
                    preview = await try_preview_slice_filaments(
                        db,
                        kind="archive",
                        source_id=archive_id,
                        plate_id=plate_id,
                        file_path=file_path,
                        base_dir_settings=app_settings,
                        request_id=request_id,
                    )
                    if preview is not None:
                        used_slot_ids = {f["slot_id"] for f in preview}
                fallback_all_used = not used_slot_ids
                for f in project_filaments:
                    f["used_in_plate"] = fallback_all_used or f["slot_id"] in used_slot_ids
                filaments = project_filaments

            filaments.sort(key=lambda x: x["slot_id"])
            nozzle_mapping = extract_nozzle_mapping_from_3mf(zf)
            if nozzle_mapping:
                for filament in filaments:
                    filament["nozzle_id"] = nozzle_mapping.get(filament["slot_id"])
            annotate_rack_groups(filaments, file_path, plate_id)
    except Exception as exc:  # noqa: BLE001 — defekte 3MF darf Übersicht nicht mit 500 abbrechen
        logger.warning("Failed to parse filament requirements from archive %s: %s", archive_id, exc)

    return {
        "archive_id": archive_id,
        "filename": archive.filename,
        "plate_id": plate_id,
        "filaments": filaments,
    }


def read_project_page_data(archive: PrintArchive, archive_id: int, base_dir: Path) -> dict[str, Any]:
    """Parst die Project-Page-Metadaten aus der archivierten 3MF-Datei."""
    from backend.app.services.archive import ProjectPageParser

    file_path = safe_join_under(base_dir, str(archive.file_path))
    if not file_path.is_file():
        raise HTTPException(404, "Archive file not found")
    return ProjectPageParser(file_path).parse(archive_id)


def update_project_page_data(
    archive: PrintArchive,
    archive_id: int,
    update_data: dict[str, Any],
    base_dir: Path,
) -> dict[str, Any]:
    """Aktualisiert die Project-Page-Metadaten in der archivierten 3MF-Datei."""
    from backend.app.services.archive import ProjectPageParser

    file_path = safe_join_under(base_dir, str(archive.file_path))
    if not file_path.is_file():
        raise HTTPException(404, "Archive file not found")
    parser = ProjectPageParser(file_path)
    if not parser.update_metadata(update_data):
        raise HTTPException(500, "Failed to update project page")
    return parser.parse(archive_id)


def read_project_page_image(archive: PrintArchive, image_path: str, base_dir: Path) -> tuple[bytes, str]:
    """Liest ein Bild aus der embedded 3MF Project Page."""
    from backend.app.services.archive import ProjectPageParser

    file_path = safe_join_under(base_dir, str(archive.file_path))
    if not file_path.is_file():
        raise HTTPException(404, "Archive file not found")
    result = ProjectPageParser(file_path).get_image(image_path)
    if not result:
        raise HTTPException(404, "Image not found in 3MF file")
    return result
