"""API für die Ersatzrolle je AMS-Fach."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.database import get_db
from backend.app.core.permissions import Permission
from backend.app.models.printer import Printer
from backend.app.services import spool_backup

router = APIRouter(prefix="/printers", tags=["spool-backup"])


class SlotRef(BaseModel):
    ams_id: int = Field(ge=0, le=253)
    tray_id: int = Field(ge=0, le=3)

    def slot(self) -> tuple[int, int]:
        return self.ams_id, self.tray_id


class SpoolBackupRequest(BaseModel):
    primary: SlotRef
    backup: SlotRef


async def _require_printer(db: AsyncSession, printer_id: int) -> None:
    if await db.get(Printer, printer_id) is None:
        raise HTTPException(404, "Printer not found")


def _http(error: spool_backup.SpoolBackupError) -> HTTPException:
    status = 502 if error.code == "no_answer" else 409
    return HTTPException(status, {"code": error.code, "message": f"Spool backup failed: {error.code}"})


@router.get("/{printer_id}/spool-backup")
async def get_spool_backup(
    printer_id: int,
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
    db: AsyncSession = Depends(get_db),
):
    await _require_printer(db, printer_id)
    return spool_backup.overview(printer_id)


@router.put("/{printer_id}/spool-backup")
async def set_spool_backup(
    printer_id: int,
    data: SpoolBackupRequest,
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
    db: AsyncSession = Depends(get_db),
):
    await _require_printer(db, printer_id)
    try:
        await spool_backup.assign(db, printer_id, data.primary.slot(), data.backup.slot())
    except spool_backup.SpoolBackupError as error:
        raise _http(error) from error
    return spool_backup.overview(printer_id)


@router.delete("/{printer_id}/spool-backup/{ams_id}/{tray_id}")
async def delete_spool_backup(
    printer_id: int,
    ams_id: int,
    tray_id: int,
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
    db: AsyncSession = Depends(get_db),
):
    await _require_printer(db, printer_id)
    try:
        await spool_backup.remove(db, printer_id, (ams_id, tray_id))
    except spool_backup.SpoolBackupError as error:
        raise _http(error) from error
    return spool_backup.overview(printer_id)
