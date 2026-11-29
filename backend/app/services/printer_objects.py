"""Druckbare Objekte eines laufenden Drucks laden und selektiv überspringen.

Aus ``backend/app/api/routes/printers.py`` ausgelagert (Größenbudget):
lädt Objektlisten primär aus dem lokalen Archiv und nur nachrangig per FTPS
vom Drucker und setzt ``skip_objects`` auf dem aktiven Client ab.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models.printer import Printer

logger = logging.getLogger(__name__)


async def fetch_printable_objects(
    printer: Printer,
    client: Any,
    db: AsyncSession,
    *,
    reload: bool,
    base_dir: Path,
    archive_dir: Path,
    resolve_plate_id_fn: Callable[[Any], int | None],
) -> dict[str, Any]:
    """Objektliste des laufenden Drucks aus dem Zustand, Archiv oder per FTPS ermitteln."""
    if reload or not client.state.printable_objects:
        # The archive of a running print normally holds the very file the
        # printer is executing, so ask the disk before asking the printer:
        # the fan-out below pulls the whole 3MF over FTPS from a machine that
        # is mid-print — 15 MB on the print this was written for — and on a
        # printer that kept the file on internal storage it cannot succeed at
        # all. skipped_objects is deliberately left alone: a reload is
        # not a new print, and the list of what the user already skipped only
        # lives here.
        from backend.app.models.archive import PrintArchive
        from backend.app.services.archive import extract_printable_objects_from_archive

        subtask_id = str(getattr(client.state, "subtask_id", "") or "").strip()
        if subtask_id not in ("", "0"):
            archive = await db.scalar(
                select(PrintArchive)
                .where(
                    PrintArchive.printer_id == printer.id,
                    PrintArchive.status == "printing",
                    PrintArchive.subtask_id == subtask_id,
                )
                .order_by(PrintArchive.created_at.desc())
                .limit(1)
            )
            if archive is not None:
                objects, bbox_all = extract_printable_objects_from_archive(
                    base_dir / archive.file_path,
                    plate_number=resolve_plate_id_fn(client.state),
                )
                if objects:
                    client.state.printable_objects = objects
                    client.state.printable_objects_bbox_all = bbox_all
                    logger.info(
                        "Reloaded %s objects for printer %s from archive %s",
                        len(objects),
                        printer.id,
                        archive.id,
                    )

    # Only when the disk could not answer: a `reload=true` that the archive
    # satisfied has already refreshed from the file the printer is running.
    if not client.state.printable_objects:
        subtask_name = client.state.subtask_name
        if subtask_name:
            from backend.app.services.archive import extract_printable_objects_from_3mf
            from backend.app.services.bambu_ftp import download_file_try_paths_async

            possible_filenames = []
            if subtask_name.endswith(".3mf"):
                possible_filenames.append(subtask_name)
            else:
                possible_filenames.append(f"{subtask_name}.gcode.3mf")
                possible_filenames.append(f"{subtask_name}.3mf")

            if " " in subtask_name:
                normalized = subtask_name.replace(" ", "_")
                if normalized.endswith(".3mf"):
                    possible_filenames.append(normalized)
                else:
                    possible_filenames.append(f"{normalized}.gcode.3mf")
                    possible_filenames.append(f"{normalized}.3mf")

            temp_path = archive_dir / "temp" / f"objects_{printer.id}_{possible_filenames[0]}"
            temp_path.parent.mkdir(parents=True, exist_ok=True)

            remote_paths = []
            for filename in possible_filenames:
                remote_paths.extend([f"/{filename}", f"/cache/{filename}", f"/model/{filename}"])

            try:
                downloaded = await download_file_try_paths_async(
                    printer.ip_address,
                    printer.access_code,
                    remote_paths,
                    temp_path,
                    printer_model=printer.model,
                )
                if downloaded and temp_path.exists():
                    with open(temp_path, "rb") as f:
                        data = f.read()
                    # Scope to the running plate: an all-plates 3MF lists every
                    # plate's objects, and offering plate 1's while the printer
                    # runs plate 2 makes every skip a misfire (#2522).
                    objects, bbox_all = extract_printable_objects_from_3mf(
                        data,
                        plate_number=resolve_plate_id_fn(client.state),
                        include_positions=True,
                    )
                    if objects:
                        client.state.printable_objects = objects
                        client.state.printable_objects_bbox_all = bbox_all
                        logger.info("Reloaded %s objects for printer %s", len(objects), printer.id)
            except Exception as e:
                logger.debug("Failed to reload objects from printer: %s", e)
            finally:
                if temp_path.exists():
                    temp_path.unlink()

    objects = []
    for obj_id, obj_data in client.state.printable_objects.items():
        if isinstance(obj_data, dict):
            obj_entry = {
                "id": obj_id,
                "name": obj_data.get("name", f"Object {obj_id}"),
                "x": obj_data.get("x"),
                "y": obj_data.get("y"),
                "skipped": obj_id in client.state.skipped_objects,
            }
        else:
            obj_entry = {
                "id": obj_id,
                "name": obj_data,
                "x": None,
                "y": None,
                "skipped": obj_id in client.state.skipped_objects,
            }
        objects.append(obj_entry)

    return {
        "objects": objects,
        "total": len(objects),
        "skipped_count": len(client.state.skipped_objects),
        "is_printing": client.state.state in ("RUNNING", "PAUSE"),
        "bbox_all": getattr(client.state, "printable_objects_bbox_all", None),
    }


def skip_printer_objects(client: Any, object_ids: list[int]) -> dict[str, Any]:
    """Ausgewählte Objekte auf einem verbundenen Drucker überspringen."""
    if not object_ids:
        raise HTTPException(400, "No object IDs provided")

    invalid_ids = [oid for oid in object_ids if oid not in client.state.printable_objects]
    if invalid_ids:
        raise HTTPException(400, f"Invalid object IDs: {invalid_ids}")

    if not client.skip_objects(object_ids):
        raise HTTPException(500, "Failed to skip objects")

    skipped_names = []
    for oid in object_ids:
        obj_data = client.state.printable_objects.get(oid, str(oid))
        if isinstance(obj_data, dict):
            skipped_names.append(obj_data.get("name", str(oid)))
        else:
            skipped_names.append(obj_data)

    return {
        "success": True,
        "message": f"Skipped {len(object_ids)} object(s): {', '.join(skipped_names)}",
        "skipped_objects": object_ids,
    }
