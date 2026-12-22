"""Kalibrierwerte fürs Slicen: Einträge verwalten und fertige Testdrucke zum Eintragen melden."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.database import get_db
from backend.app.core.permissions import Permission
from backend.app.models.archive import PrintArchive
from backend.app.models.library import LibraryFile
from backend.app.services import slice_calibration as calibration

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
        "models": {test: spec["model_id"] for test, spec in calibration.TESTS.items()},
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
