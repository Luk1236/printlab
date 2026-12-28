"""Falsche Druckplatte: woraus sich der Auftrag neu slicen lässt und welche Platte im Drucker liegt."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.api.routes.archives import _ensure_archive_visible
from backend.app.api.routes.library_helpers import _ensure_library_file_visible
from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.database import get_db
from backend.app.core.permissions import Permission
from backend.app.models.archive import PrintArchive
from backend.app.models.library import LibraryFile
from backend.app.models.printer import Printer
from backend.app.models.user import User
from backend.app.services import build_plates, plate_type
from backend.app.services.printer_manager import printer_manager, resolve_plate_id

router = APIRouter(prefix="/printers", tags=["printers"])


class LoadedPlateRequest(BaseModel):
    bed_type: str | None = None

    @field_validator("bed_type")
    @classmethod
    def _known_plate(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = plate_type.normalize_bed_type(value)
        if normalized is None:
            raise ValueError("unknown build plate type")
        return normalized


async def _printer(db: AsyncSession, printer_id: int) -> Printer:
    printer = await db.get(Printer, printer_id)
    if printer is None:
        raise HTTPException(404, "Printer not found")
    return printer


def _visible(check, user: User | None, permission: Permission):
    can_read_all = user is None or user.has_permission(permission.value)

    def allowed(row) -> bool:
        try:
            check(row, user, can_read_all)
        except HTTPException:
            return False
        return True

    return allowed


@router.get("/{printer_id}/plate-reslice")
async def get_plate_reslice(
    printer_id: int,
    archive_id: int | None = None,
    library_file_id: int | None = None,
    plate_id: int | None = None,
    db: AsyncSession = Depends(get_db),
    # Dasselbe Recht wie das Slicen selbst: die Antwort taugt nur als Vorlage dafür.
    user: User | None = RequirePermissionIfAuthEnabled(Permission.LIBRARY_UPLOAD),
):
    """Ohne ``archive_id``/``library_file_id`` geht es um den Druck, der gerade auf dem Drucker läuft oder pausiert."""
    printer = await _printer(db, printer_id)
    archive_ok = _visible(_ensure_archive_visible, user, Permission.ARCHIVES_READ_ALL)
    library_ok = _visible(_ensure_library_file_visible, user, Permission.LIBRARY_READ_ALL)

    archive: PrintArchive | None = None
    library_file: LibraryFile | None = None
    is_active_print = archive_id is None and library_file_id is None
    if is_active_print:
        state = printer_manager.get_status(printer_id)
        if state is not None and state.state in ("RUNNING", "PAUSE", "PREPARE"):
            archive = await plate_type.active_archive(db, printer_id, state)
            plate_id = resolve_plate_id(state) or plate_id
    elif archive_id is not None:
        archive = await db.get(PrintArchive, archive_id)
        if not archive_ok(archive):
            raise HTTPException(404, "Archive not found")
    else:
        library_file = (
            await db.execute(LibraryFile.active().where(LibraryFile.id == library_file_id))
        ).scalar_one_or_none()
        if not library_ok(library_file):
            raise HTTPException(404, "File not found")

    sliced_for: str | None = None
    if archive is not None:
        sliced_for = await plate_type.archive_bed_type(archive, plate_id)
    elif library_file is not None:
        metadata = library_file.file_metadata or {}
        sliced_for = await plate_type.file_bed_type(library_file.file_path, plate_id, metadata.get("bed_type"))

    # Der laufende Druck kann einem anderen Benutzer gehören: Platte ja, Datei und Einstellungen nein.
    if archive is not None and not archive_ok(archive):
        archive = None
    reslice = await plate_type.find_reslice(
        db, archive=archive, library_file=library_file, can_use_library=library_ok, can_use_archive=archive_ok
    )
    name = (archive.print_name or archive.filename) if archive else library_file.filename if library_file else None
    return {
        "name": name,
        "sliced_for": sliced_for,
        "loaded_bed_type": plate_type.normalize_bed_type(printer.loaded_bed_type),
        "is_active_print": is_active_print,
        **reslice,
    }


@router.put("/{printer_id}/loaded-plate")
async def set_loaded_plate(
    printer_id: int,
    data: LoadedPlateRequest,
    db: AsyncSession = Depends(get_db),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CLEAR_PLATE),
):
    """Welche Platte im Drucker liegt. Nur ein Merker in PrintLab, an den Drucker geht nichts."""
    if not await plate_type.set_loaded_bed_type(db, printer_id, data.bed_type):
        raise HTTPException(404, "Printer not found")
    build_plates.forget_if_different(printer_id, data.bed_type)
    return {"loaded_bed_type": data.bed_type}
