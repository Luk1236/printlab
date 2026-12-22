"""Rest drucken: den fehlenden oberen Teil eines abgebrochenen Drucks erzeugen (Archiv → Modell → Slicen)."""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.api.routes.archives import _ensure_archive_visible
from backend.app.api.routes.library_helpers import _ensure_library_file_visible
from backend.app.api.routes.model_maker_route import remember
from backend.app.api.routes.plate_type_route import _visible
from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.database import get_db
from backend.app.core.permissions import Permission
from backend.app.models.archive import PrintArchive
from backend.app.models.library import LibraryFile
from backend.app.models.user import User
from backend.app.services import plate_type, print_remainder

router = APIRouter(prefix="/archives", tags=["archives"])


class RemainderRequest(BaseModel):
    height: float = Field(gt=0, lt=2000, allow_inf_nan=False)
    pins: bool = False
    # Selbst gewähltes Original, wenn PrintLab keines findet oder das falsche.
    source_file_id: int | None = None


def _error(exc: print_remainder.RemainderError, status: int = 422) -> HTTPException:
    return HTTPException(status, {"code": f"remainder_{exc.code}", "message": str(exc), "detail": exc.detail})


async def _archive(db: AsyncSession, archive_id: int, user: User | None) -> PrintArchive:
    can_read_all = user is None or user.has_permission(Permission.ARCHIVES_READ_ALL.value)
    return _ensure_archive_visible(await db.get(PrintArchive, archive_id), user, can_read_all)


async def _layers(archive: PrintArchive) -> print_remainder.Layers:
    path = plate_type._path(archive.file_path)
    if path is None or not path.is_file():
        raise _error(print_remainder.RemainderError("no_gcode"), 409)
    try:
        return await asyncio.to_thread(print_remainder.read_layers, path, archive.plate_id)
    except print_remainder.RemainderError as exc:
        raise _error(exc, 409) from exc


async def _candidates(db: AsyncSession, archive: PrintArchive, user: User | None) -> AsyncIterator[tuple[str, str]]:
    """Mögliche Originale als ``(Name, Pfad)``, die sicherste Zuordnung zuerst."""
    library_ok = _visible(_ensure_library_file_visible, user, Permission.LIBRARY_READ_ALL)
    archive_ok = _visible(_ensure_archive_visible, user, Permission.ARCHIVES_READ_ALL)

    # Steckt das Netz noch in der gedruckten Datei, liegt es dort genau so wie beim Druck.
    yield archive.filename, archive.file_path
    if archive.source_3mf_path:
        yield Path(archive.source_3mf_path).name, archive.source_3mf_path
    printed = await plate_type._library_file(db, archive.library_file_id)
    if printed is not None and library_ok(printed):
        yield printed.filename, printed.file_path
        origin = await plate_type._library_file(db, (printed.file_metadata or {}).get("sliced_from_library_file_id"))
        if origin is not None and library_ok(origin):
            yield origin.filename, origin.file_path
    parent = await plate_type._archive(db, (archive.extra_data or {}).get("sliced_from_archive_id"))
    if parent is not None and archive_ok(parent):
        for path in (parent.source_3mf_path, parent.file_path):
            if path:
                yield Path(path).name, path

    stems = {re.sub(r"(\.gcode)?(\.3mf)?$", "", n, flags=re.I) for n in (archive.filename, archive.print_name) if n}
    names = [stem + ending for stem in stems if stem for ending in (".3mf", ".stl", ".STL")]
    same_name = LibraryFile.active().where(LibraryFile.filename.in_(names)).order_by(LibraryFile.created_at.desc())
    for row in (await db.execute(same_name.limit(10))).scalars():
        if library_ok(row):
            yield row.filename, row.file_path


async def _source(db: AsyncSession, archive: PrintArchive, user: User | None) -> tuple[str, Path] | None:
    async for name, relative in _candidates(db, archive, user):
        path = plate_type._path(relative)
        if await plate_type._usable(path):
            return name, path
    return None


@router.get("/{archive_id}/remainder")
async def get_remainder(
    archive_id: int,
    db: AsyncSession = Depends(get_db),
    user: User | None = RequirePermissionIfAuthEnabled(Permission.LIBRARY_UPLOAD),
) -> dict[str, Any]:
    """Wie weit der Druck kam und ob das Originalmodell da ist."""
    archive = await _archive(db, archive_id, user)
    layers = await _layers(archive)
    last_layer = (archive.extra_data or {}).get("last_layer")
    source = await _source(db, archive, user)
    return {
        "last_layer": last_layer,
        "total_layers": len(layers.heights),
        "height": layers.printed_height(last_layer),
        "total_height": layers.top,
        "source": source[0] if source else None,
    }


@router.post("/{archive_id}/remainder")
async def build_remainder(
    archive_id: int,
    body: RemainderRequest,
    db: AsyncSession = Depends(get_db),
    user: User | None = RequirePermissionIfAuthEnabled(Permission.LIBRARY_UPLOAD),
) -> dict[str, Any]:
    """Das Modell in ``height`` trennen. Ansehen und Speichern laufen über die Modell-Werkstatt (``id``)."""
    archive = await _archive(db, archive_id, user)
    layers = await _layers(archive)
    if body.source_file_id is not None:
        can_read_all = user is None or user.has_permission(Permission.LIBRARY_READ_ALL.value)
        chosen = _ensure_library_file_visible(await db.get(LibraryFile, body.source_file_id), user, can_read_all)
        path = plate_type._path(chosen.file_path)
        source = (chosen.filename, path) if await plate_type._usable(path) else None
    else:
        source = await _source(db, archive, user)
    if source is None:
        raise _error(print_remainder.RemainderError("no_source"), 404)

    def work() -> tuple[print_remainder.Remainder, bool]:
        triangles = print_remainder.load_triangles(source[1], layers.plate)
        result = print_remainder.cut(triangles, body.height, pins=body.pins)
        return result, print_remainder.matches_print(triangles, layers, body.height)

    try:
        result, matches = await asyncio.to_thread(work)
    except print_remainder.RemainderError as exc:
        raise _error(exc) from exc
    return {
        "model": remember(result.model),
        "template": remember(result.template) if result.template else None,
        "pins": result.pins,
        "matches": matches,
        "source": source[0],
    }
