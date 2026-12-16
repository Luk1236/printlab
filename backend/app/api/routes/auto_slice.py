"""Auto-Slice: Modell auf eine Druckerkarte legen → slicen → in die Warteschlange (Start per Klick)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.auth import require_permission_if_auth_enabled
from backend.app.core.config import settings as app_settings
from backend.app.core.database import get_db
from backend.app.core.permissions import Permission
from backend.app.models.user import User
from backend.app.services import assistant_config, auto_slice

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auto-slice", tags=["auto-slice"])

_MESSAGES = {
    "de": {
        "printer": "Drucker nicht gefunden.",
        "type": "Auto-Slice nimmt nur STL- und 3MF-Modelle. Fertig geslicte Dateien bitte direkt drucken.",
        "no_base": "Für {model} gibt es noch keine gespeicherten Slice-Einstellungen. Slice ein Modell einmal von "
        "Hand für diesen Drucker, danach übernimmt Auto-Slice dessen Profile.",
    },
    "en": {
        "printer": "Printer not found.",
        "type": "Auto-slice takes STL and 3MF models only. Print already sliced files directly.",
        "no_base": "There are no saved slice settings for {model} yet. Slice a model for this printer by hand once; "
        "auto-slice then reuses its profiles.",
    },
}


def _can_read_all(user: User | None) -> bool:
    return user is None or user.has_permission(Permission.LIBRARY_READ_ALL.value)


@router.post("", status_code=202)
@router.post("/", status_code=202, include_in_schema=False)
async def start_auto_slice(
    file: UploadFile = File(...),
    printer_id: int = Form(...),
    notes: str = Form(default="", max_length=1000),
    lang: Literal["de", "en"] = Form(default="de"),
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(
        require_permission_if_auth_enabled(Permission.LIBRARY_UPLOAD, Permission.QUEUE_CREATE)
    ),
):
    """Modell hochladen und im Hintergrund slicen; danach steht der Druck mit „Start per Klick“ in der Warteschlange.

    Die Profile kommen vom letzten Slicen für dasselbe Druckermodell. Die Antwort ist ein Slice-Auftrag wie beim
    Slice-Dialog (``GET /slice-jobs/{id}``); sein Ergebnis nennt zusätzlich ``queue_item_id`` und ``advice``.
    """
    from backend.app.api.routes.library import upload_file

    text = _MESSAGES[lang]
    printer = await auto_slice.printer_by_id(db, printer_id)
    if printer is None:
        raise HTTPException(404, text["printer"])
    name = (file.filename or "").lower()
    if name.endswith((".gcode", ".gcode.3mf")) or not name.endswith((".stl", ".3mf")):
        raise HTTPException(400, text["type"])

    owner_filter = None if _can_read_all(current_user) else current_user.id
    base = await auto_slice.find_base_request(db, printer.model, owner_id=owner_filter)
    if base is None:
        raise HTTPException(409, text["no_base"].format(model=printer.model or printer.name))

    uploaded = await upload_file(
        file=file, folder_id=None, generate_stl_thumbnails=True, db=db, current_user=current_user
    )
    source_id = uploaded.id
    job = await _enqueue(
        source_id=source_id,
        source_name=uploaded.filename,
        printer_id=printer.id,
        printer_name=printer.name,
        base=base,
        notes=notes.strip(),
        lang=lang,
        user_id=current_user.id if current_user else None,
    )
    return {
        "job_id": job.id,
        "status": job.status,
        "status_url": f"/api/v1/slice-jobs/{job.id}",
        "library_file_id": source_id,
    }


async def _enqueue(
    *,
    source_id: int,
    source_name: str,
    printer_id: int,
    printer_name: str,
    base: dict,
    notes: str,
    lang: str,
    user_id: int | None,
):
    from backend.app.core.database import async_session
    from backend.app.services.slice_dispatch import slice_dispatch

    async def _run(job_id: int) -> dict:
        async with async_session() as task_db:
            return await _slice_and_queue(
                task_db,
                job_id=job_id,
                source_id=source_id,
                printer_id=printer_id,
                printer_name=printer_name,
                base=base,
                notes=notes,
                lang=lang,
                user_id=user_id,
            )

    return await slice_dispatch.enqueue(
        kind="library_file", source_id=source_id, source_name=source_name, owner_id=user_id, run=_run
    )


async def _slice_and_queue(
    db: AsyncSession,
    *,
    job_id: int,
    source_id: int,
    printer_id: int,
    printer_name: str,
    base: dict,
    notes: str,
    lang: str,
    user_id: int | None,
) -> dict:
    from sqlalchemy import select

    from backend.app.api.routes.library_slicing import slice_and_persist
    from backend.app.api.routes.print_queue import add_to_queue
    from backend.app.api.routes.slicer_presets import get_preset_values
    from backend.app.models.library import LibraryFile
    from backend.app.schemas.print_queue import PrintQueueItemCreate
    from backend.app.schemas.slicer import SliceRequest
    from backend.app.services.slice_dispatch import http_exception_to_job_error

    user = None
    if user_id is not None:
        user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    source = (await db.execute(LibraryFile.active().where(LibraryFile.id == source_id))).scalar_one_or_none()
    if source is None:
        raise RuntimeError("Das hochgeladene Modell ist nicht mehr in der Bibliothek.")
    model_bytes = (Path(app_settings.base_dir) / source.file_path).read_bytes()

    traits, ai = await auto_slice.classify(notes, assistant_config.read(app_settings.base_dir))

    async def values(slot: str) -> dict | None:
        ref = base.get(f"{slot}_preset")
        if not isinstance(ref, dict) or not traits:
            return None
        found = await get_preset_values(
            source=str(ref.get("source")), id=str(ref.get("id")), slot=slot, db=db, current_user=user
        )
        return found["values"] if found.get("resolved") else None

    request_data, advice = auto_slice.advised_request(
        base, traits, await values("process"), nozzle=auto_slice.nozzle_of(await values("printer")), lang=lang
    )
    try:
        request = SliceRequest.model_validate(request_data)
        response = await slice_and_persist(
            db,
            model_bytes=model_bytes,
            model_filename=source.filename,
            folder_id=source.folder_id,
            extra_metadata={
                "sliced_from_library_file_id": source_id,
                auto_slice.AUTO_SLICE_KEY: {
                    "base_request": base,
                    "printer_id": printer_id,
                    "notes": notes,
                    "ai": ai,
                },
            },
            request=request,
            current_user_id=user_id,
            job_id=job_id,
        )
        item = await add_to_queue(
            PrintQueueItemCreate(printer_id=printer_id, library_file_id=response.library_file_id, manual_start=True),
            db,
            user,
        )
    except HTTPException as exc:
        raise http_exception_to_job_error(exc) from exc
    item_id = item.id if hasattr(item, "id") else item["id"]
    return {
        **response.model_dump(),
        "queue_item_id": item_id,
        "printer_id": printer_id,
        "printer_name": printer_name,
        "advice": advice,
        "ai": ai,
    }
