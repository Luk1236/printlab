"""Kalibrierwerte fürs Slicen: Einträge verwalten und fertige Testdrucke zum Eintragen melden."""

from __future__ import annotations

import asyncio
import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.auth import RequirePermissionIfAuthEnabled, require_permission_if_auth_enabled
from backend.app.core.database import get_db
from backend.app.core.permissions import Permission
from backend.app.models.archive import PrintArchive
from backend.app.models.library import LibraryFile
from backend.app.models.user import User
from backend.app.services import calibration_models, slice_calibration as calibration

router = APIRouter(prefix="/slice-calibration", tags=["slice-calibration"])

# So lange fragt PrintLab nach einem fertigen Testdruck noch nach dem Ergebnis.
PENDING_DAYS = 7


class CalibrationSave(BaseModel):
    test: Literal["temperature", "first_layer", "block", "ironing"]
    values: dict[str, float | None] = Field(max_length=10)
    material: str = Field(min_length=1, max_length=50)
    filament: str = Field(default="", max_length=200)
    nozzle: float = Field(default=0.4, ge=0.1, le=2.0)
    printer_model: str = Field(default="", max_length=100)
    bed_type: str = Field(default="", max_length=64)
    archive_id: int | None = None
    replace_id: str = Field(default="", max_length=20)


class ActiveUpdate(BaseModel):
    active: bool


class EnabledUpdate(BaseModel):
    enabled: bool


def _state() -> dict[str, Any]:
    data = calibration.load()
    return {
        "enabled": data["enabled"],
        "entries": data["entries"],
        "hints": calibration.hints(data["entries"]),
    }


@router.get("")
async def get_calibrations(_=RequirePermissionIfAuthEnabled(Permission.SETTINGS_READ)) -> dict[str, Any]:
    return _state()


@router.post("")
async def save_calibration(
    body: CalibrationSave, _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE)
) -> dict[str, Any]:
    try:
        calibration.save_entry(**body.model_dump())
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return _state()


class ModelRequest(BaseModel):
    # Zählt nur beim Temperaturturm: Er trägt die Temperaturen dieses Materials.
    material: Literal["PLA", "PETG", "ABS", "ASA"] = "PLA"


@router.post("/models/{test}")
async def provide_model(
    test: Literal["temperature", "first_layer", "block", "ironing"],
    body: ModelRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(require_permission_if_auth_enabled(Permission.LIBRARY_UPLOAD)),
) -> dict[str, Any]:
    """Den mitgelieferten Testdruck in den Dateien ablegen; liegt er dort schon, wird er wieder benutzt."""
    from backend.app.api.routes.library_helpers import save_3mf_bytes_to_library, to_absolute_path

    filename, content = await asyncio.to_thread(calibration_models.make_file, test, body.material)
    owner_id = current_user.id if current_user else None
    known = await db.execute(
        LibraryFile.active()
        .where(
            LibraryFile.file_hash == hashlib.sha256(content).hexdigest(),
            LibraryFile.created_by_id == owner_id,
        )
        .order_by(LibraryFile.id.desc())
        .limit(1)
    )
    file = known.scalar_one_or_none()
    path = to_absolute_path(file.file_path) if file else None
    if file is None or path is None or not path.is_file():
        file, _ = await save_3mf_bytes_to_library(
            db, file_bytes=content, filename=filename, source_type="calibration", owner_id=owner_id
        )
    return {"id": file.id, "filename": file.filename}


@router.put("/enabled")
async def set_enabled(
    body: EnabledUpdate, _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE)
) -> dict[str, Any]:
    calibration.set_enabled(body.enabled)
    return _state()


@router.put("/entries/{entry_id}")
async def set_active(
    entry_id: str, body: ActiveUpdate, _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE)
) -> dict[str, Any]:
    if not calibration.set_active(entry_id, body.active):
        raise HTTPException(404, "Eintrag nicht gefunden.")
    return _state()


@router.delete("/entries/{entry_id}")
async def delete_entry(entry_id: str, _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE)) -> dict[str, Any]:
    if not calibration.delete_entry(entry_id):
        raise HTTPException(404, "Eintrag nicht gefunden.")
    return _state()


@router.get("/pending")
async def pending_results(
    db: AsyncSession = Depends(get_db), _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE)
) -> list[dict[str, Any]]:
    """Fertige Testdrucke der letzten Tage, zu denen noch kein Ergebnis eingetragen ist (neueste zuerst)."""
    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=PENDING_DAYS)
    rows = await db.execute(
        select(PrintArchive, LibraryFile.file_metadata)
        .outerjoin(LibraryFile, LibraryFile.id == PrintArchive.library_file_id)
        .where(PrintArchive.status == "completed", PrintArchive.completed_at >= since)
        .order_by(PrintArchive.completed_at.desc())
        .limit(100)
    )
    handled = set(calibration.load()["handled_archives"])
    result = []
    for archive, metadata in rows:
        if archive.id in handled:
            continue
        test = (
            (metadata.get("calibration_test") if isinstance(metadata, dict) else None)
            or calibration.test_for_url(archive.makerworld_url)
            or calibration.test_for_name(archive.print_name or archive.filename)
        )
        if test not in calibration.TESTS:
            continue
        result.append(
            {
                "archive_id": archive.id,
                "test": test,
                "name": archive.print_name or archive.filename,
                "material": calibration.material_key(archive.filament_type),
                "nozzle": float(calibration.nozzle_key(archive.nozzle_diameter)),
                "printer_model": calibration.printer_key(archive.sliced_for_model),
                "bed_type": archive.bed_type or "",
            }
        )
    return result


@router.post("/pending/{archive_id}/dismiss", status_code=204)
async def dismiss_pending(archive_id: int, _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE)) -> None:
    calibration.mark_handled(archive_id)
