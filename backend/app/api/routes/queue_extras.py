"""Zusätze zur Warteschlange: einen fertigen Auftrag erneut einreihen, To-do-Liste.

Eigene Datei, weil ``print_queue.py`` an seiner Größengrenze steht. Muss vor ``print_queue`` eingehängt werden, sonst
liest dessen ``/queue/{item_id}`` den Pfad ``/queue/todo`` als Auftragsnummer.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.app.api.routes.print_queue import (
    _assert_can_queue_archive,
    _assert_can_queue_library_file,
    _enrich_response,
    _trusted_item_estimated_cost,
)
from backend.app.core.auth import RequirePermissionIfAuthEnabled, require_ownership_permission
from backend.app.core.database import get_db
from backend.app.core.permissions import Permission
from backend.app.models.archive import PrintArchive
from backend.app.models.library import LibraryFile
from backend.app.models.print_batch import PrintBatch
from backend.app.models.print_queue import PrintQueueItem, PrintQueueVariant
from backend.app.models.user import User
from backend.app.schemas.print_queue import PrintQueueItemResponse
from backend.app.services.finance_budget import validate_print_budget
from backend.app.services.ha_sensor_manager import ha_sensor_manager
from backend.app.services.print_batch import add_queue_item_clone, load_progress
from backend.app.services.print_scheduler import scheduler
from backend.app.services.queue_position import next_queue_position
from backend.app.services.queue_todo import collect_todo

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/queue", tags=["queue"])

TODO_JOB_LIMIT = 100  # Aufträge, die eine Abfrage ansieht: jeder braucht einen Blick in seine Druckdatei


class TodoJob(BaseModel):
    id: int
    name: str


class TodoFilament(BaseModel):
    type: str
    color: str = ""


class TodoEntry(BaseModel):
    kind: str
    printer_id: int | None
    printer_name: str | None
    detail: str | None = None
    filaments: list[TodoFilament] = []
    jobs: list[TodoJob]


HISTORY_STATUSES = ("completed", "failed", "cancelled", "skipped", "aborted")


async def _assert_sources_usable(db: AsyncSession, item: PrintQueueItem, user: User | None) -> None:
    """Jede Datei des Auftrags muss es noch geben, und der Aufrufer muss sie drucken dürfen."""
    if item.cleanup_library_after_dispatch and item.archive_id is None:
        raise HTTPException(409, "The file of this job was removed after printing")
    if item.archive_id is not None:
        archive = await db.get(PrintArchive, item.archive_id)
        if archive is None:
            raise HTTPException(404, "Archive not found")
        _assert_can_queue_archive(archive, user)
    file_ids = {item.library_file_id, *(variant.library_file_id for variant in item.variants)} - {None}
    for file_id in file_ids:
        found = await db.execute(LibraryFile.active().where(LibraryFile.id == file_id))
        library_file = found.scalar_one_or_none()
        if library_file is None:
            raise HTTPException(404, "Library file not found")
        _assert_can_queue_library_file(library_file, user)


async def _still_owed_by_its_order(db: AsyncSession, item: PrintQueueItem) -> bool:
    """Schuldet der laufende Stapel dieser Platte noch einen Druck? Dann ist die Kopie dieser Druck, kein Extra."""
    batch = await db.get(PrintBatch, item.batch_id) if item.batch_id is not None else None
    if batch is None or batch.status != "active":
        return False
    progress = await load_progress(db, batch)
    return any(plate.plate_id == item.plate_id and plate.remaining > 0 for plate in progress.plates)


@router.get("/todo", response_model=list[TodoEntry])
async def queue_todo(
    db: AsyncSession = Depends(get_db),
    auth_result: tuple[User | None, bool] = Depends(
        require_ownership_permission(Permission.QUEUE_READ_ALL, Permission.QUEUE_READ_OWN)
    ),
):
    """Was zu tun ist, damit die wartenden Aufträge starten: Platte räumen, Filament einlegen, freigeben …"""
    user, can_read_all = auth_result
    now = datetime.now(timezone.utc)
    query = (
        select(PrintQueueItem)
        .where(PrintQueueItem.status == "pending")
        .where(or_(PrintQueueItem.scheduled_time.is_(None), PrintQueueItem.scheduled_time <= now))
        .options(selectinload(PrintQueueItem.variants))
        .order_by(PrintQueueItem.priority.desc(), PrintQueueItem.position, PrintQueueItem.id)
        .limit(TODO_JOB_LIMIT)
    )
    if user is not None and not can_read_all:
        query = query.where(PrintQueueItem.created_by_id == user.id)
    items = list((await db.execute(query)).scalars().all())
    if not items:
        return []
    try:
        sensor = await ha_sensor_manager.blocked_printers(db)
    except Exception as e:  # wie im Planer: eine kaputte Abfrage ist keine Sperre
        logger.warning("Home Assistant interlock check failed: %s", e)
        sensor = {}
    return await collect_todo(db, items, scheduler, sensor)


@router.post("/{item_id}/requeue", response_model=PrintQueueItemResponse)
async def requeue_item(
    item_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User | None = RequirePermissionIfAuthEnabled(Permission.QUEUE_CREATE),
):
    """Einen Auftrag aus dem Verlauf mit allen Einstellungen ans Ende der Warteschlange stellen (#4018).

    Übernommen werden Datei, Platte, Ziel, Filamentwahl, Fachzuordnung und Druckoptionen. Nicht übernommen: die
    geplante Startzeit, der vom Planer gewählte Drucker eines „beliebiger Drucker“-Auftrags samt dessen
    Fachzuordnung, und ein Startstopp, den der Planer wegen zu wenig Filament gesetzt hat.
    """
    loaded = await db.execute(
        select(PrintQueueItem)
        .where(PrintQueueItem.id == item_id)
        .options(selectinload(PrintQueueItem.variants).selectinload(PrintQueueVariant.library_file))
    )
    source = loaded.scalar_one_or_none()
    can_read_all = current_user is None or current_user.has_permission(Permission.QUEUE_READ_ALL.value)
    if source is None or not (can_read_all or source.created_by_id == getattr(current_user, "id", None)):
        raise HTTPException(404, "Queue item not found")
    if source.status not in HISTORY_STATUSES:
        raise HTTPException(400, f"Only finished jobs can be queued again, current status: '{source.status}'")
    await _assert_sources_usable(db, source, current_user)
    # Vor dem Kopieren gezählt: die Kopie selbst gilt sonst schon als eingereihter Druck des Stapels.
    owed = await _still_owed_by_its_order(db, source)

    clone = await add_queue_item_clone(
        db,
        source,
        position=await next_queue_position(db),
        created_by_id=current_user.id if current_user else None,
    )
    clone.priority = source.priority
    clone.cost_center_id = source.cost_center_id
    if source.target_model or source.variants:
        clone.printer_id = None
        clone.ams_mapping = None
        clone.nozzle_mapping = None
    if source.filament_short:
        clone.manual_start = False
    if not owed:
        clone.batch_id = None
    clone.estimated_cost = await _trusted_item_estimated_cost(
        db, clone, printer_id=clone.printer_id, plate_id=clone.plate_id, ams_mapping=clone.ams_mapping
    )
    await validate_print_budget(
        db, cost_center_id=clone.cost_center_id, estimated_cost=clone.estimated_cost, current_user=current_user
    )
    await db.commit()

    fresh = await db.execute(
        select(PrintQueueItem)
        .where(PrintQueueItem.id == clone.id)
        .options(
            selectinload(PrintQueueItem.archive),
            selectinload(PrintQueueItem.printer),
            selectinload(PrintQueueItem.library_file),
            selectinload(PrintQueueItem.created_by),
            selectinload(PrintQueueItem.batch),
            selectinload(PrintQueueItem.variants).selectinload(PrintQueueVariant.library_file),
        )
        .execution_options(populate_existing=True)
    )
    logger.info("Queue item %s queued again as %s", source.id, clone.id)
    return _enrich_response(fresh.scalar_one())
