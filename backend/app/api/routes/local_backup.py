"""API routes for scheduled local backups."""

import asyncio
import logging

from fastapi import APIRouter, Path
from fastapi.responses import FileResponse, JSONResponse

from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.permissions import Permission
from backend.app.models.user import User
from backend.app.services.local_backup import local_backup_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/local-backup", tags=["local-backup"])


class _DiskBackedBackupUpload:
    """Sicherungs-ZIP stückweise **von der Platte** lesen (T8f-01).

    Bislang las die Route das ganze ZIP mit ``read_bytes()`` in den RAM — Event-Loop-Block plus
    Speicherspitze um die Größe der Sicherung auf einem Pi. Der Wrapper hält ein offenes Datei-
    handle und liest erst bei ``read()``; ``read_upload_limited`` im eigentlichen Restore ruft genau
    diese Schnittstelle auf. ``filename`` braucht der Restore nur zur Endungs-Prüfung.
    """

    def __init__(self, file_path, filename: str):
        self._path = file_path
        self._handle = None
        self.filename = filename

    async def read(self, size: int = -1) -> bytes:
        return await asyncio.to_thread(self._read_sync, size)

    def _read_sync(self, size: int) -> bytes:
        if self._handle is None:
            self._handle = self._path.open("rb")
        return self._handle.read(size)

    def close(self) -> None:
        if self._handle is not None:
            self._handle.close()
            self._handle = None


@router.get("/status")
async def get_status(
    _: User | None = RequirePermissionIfAuthEnabled(Permission.SETTINGS_BACKUP),
):
    """Get local backup scheduler status and configuration."""
    from backend.app.services.local_backup import _local_zone

    settings = await local_backup_service._load_settings()
    status = local_backup_service.get_status()
    return {
        **status,
        "enabled": settings["enabled"],
        "schedule": settings["schedule"],
        "time": settings["time"],
        "retention": settings["retention"],
        "path": settings["path"],
        "default_path": str(local_backup_service._resolve_backup_dir("")),
        # IANA zone name the HH:MM picker is interpreted in (TZ env, UTC fallback).
        # Frontend renders this next to the time field so users see the same
        # zone the backend will use. #1602 follow-up.
        "timezone": str(_local_zone()),
    }


@router.get("/path-check")
async def check_path(
    _: User | None = RequirePermissionIfAuthEnabled(Permission.SETTINGS_BACKUP),
):
    """Check that the configured output directory can actually be written to.

    Writes and removes a probe file. A path the service cannot write to — a NAS
    share outside the systemd unit's ReadWritePaths, say — otherwise only shows
    up as a failed backup hours later (#2544).
    """
    settings = await local_backup_service._load_settings()
    return local_backup_service.check_path(settings["path"])


@router.post("/run")
async def trigger_backup(
    _: User | None = RequirePermissionIfAuthEnabled(Permission.SETTINGS_BACKUP),
):
    """Trigger a local backup immediately."""
    result = await local_backup_service.run_backup()
    return result


@router.get("/backups")
async def list_backups(
    _: User | None = RequirePermissionIfAuthEnabled(Permission.SETTINGS_BACKUP),
):
    """List existing backup files."""
    settings = await local_backup_service._load_settings()
    return local_backup_service.list_backups(settings["path"])


@router.get("/backups/{filename}/download")
async def download_backup(
    filename: str = Path(..., description="Backup filename to download"),
    _: User | None = RequirePermissionIfAuthEnabled(Permission.SETTINGS_BACKUP),
):
    """Download a specific backup file."""
    settings = await local_backup_service._load_settings()
    file_path = local_backup_service.resolve_backup_file(settings["path"], filename)
    if file_path is None:
        return JSONResponse(status_code=404, content={"success": False, "message": "Backup not found"})
    return FileResponse(
        path=file_path,
        filename=filename,
        media_type="application/zip",
    )


@router.post("/backups/{filename}/restore")
async def restore_backup(
    filename: str = Path(..., description="Backup filename to restore"),
    _: User | None = RequirePermissionIfAuthEnabled(Permission.SETTINGS_RESTORE),
):
    """Restore from a scheduled backup file on the server."""
    from backend.app.api.routes.settings import restore_backup as settings_restore_backup
    from backend.app.core.database import async_session

    settings = await local_backup_service._load_settings()
    file_path = local_backup_service.resolve_backup_file(settings["path"], filename)
    if file_path is None:
        return JSONResponse(status_code=404, content={"success": False, "message": "Backup not found"})

    # T8f-01: das ZIP bleibt auf der Platte und wird in Stücken gelesen (kein read_bytes() in den RAM).
    upload = _DiskBackedBackupUpload(file_path, filename)
    try:
        async with async_session() as db:
            return await settings_restore_backup(file=upload, db=db)
    finally:
        upload.close()


@router.delete("/backups/{filename}")
async def delete_backup(
    filename: str = Path(..., description="Backup filename to delete"),
    _: User | None = RequirePermissionIfAuthEnabled(Permission.SETTINGS_BACKUP),
):
    """Delete a specific backup file."""
    settings = await local_backup_service._load_settings()
    return local_backup_service.delete_backup(settings["path"], filename)


@router.post("/backups/{filename}/verify")
async def verify_backup_integrity(
    filename: str = Path(..., description="Backup filename to verify"),
    _: User | None = RequirePermissionIfAuthEnabled(Permission.SETTINGS_BACKUP),
):
    """Prüft ZIP-CRC und SQLite ``PRAGMA integrity_check`` einer gespeicherten Sicherung."""
    from backend.app.services.backup_verify import verify_backup_zip

    settings = await local_backup_service._load_settings()
    file_path = local_backup_service.resolve_backup_file(settings["path"], filename)
    if file_path is None:
        return JSONResponse(status_code=404, content={"ok": False, "error": "Backup not found"})
    return await asyncio.to_thread(verify_backup_zip, file_path)
