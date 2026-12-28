"""API für die Sicherung nach außen (USB-Stick, Festplatte, NAS)."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.config import settings
from backend.app.core.permissions import Permission
from backend.app.services import external_backup

router = APIRouter(prefix="/external-backup", tags=["external-backup"])
_running = asyncio.Lock()


class BackupDrive(BaseModel):
    # Einer der gemeldeten Datenträger; None schaltet ab
    drive: str | None = Field(default=None, max_length=500)


@router.get("")
async def get_external_backup(_=RequirePermissionIfAuthEnabled(Permission.SETTINGS_BACKUP)):
    return await asyncio.to_thread(external_backup.status, settings.base_dir)


@router.put("")
async def set_external_backup(data: BackupDrive, _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_BACKUP)):
    try:
        await asyncio.to_thread(external_backup.choose, settings.base_dir, data.drive)
    except external_backup.BackupTargetError as exc:
        raise HTTPException(400, str(exc)) from exc
    return await asyncio.to_thread(external_backup.status, settings.base_dir)


@router.post("/run")
async def run_external_backup(_=RequirePermissionIfAuthEnabled(Permission.SETTINGS_BACKUP)):
    if _running.locked():
        raise HTTPException(409, "Es läuft schon eine Sicherung.")
    async with _running:
        try:
            return await asyncio.to_thread(external_backup.run, settings.base_dir)
        except external_backup.BackupTargetError as exc:
            raise HTTPException(400, str(exc)) from exc
