"""Meldung, wenn während eines Drucks die Ersatzrolle übernimmt: im Browser und über die Meldewege.

Den Wechsel macht der Drucker ohne Pause. Ohne Meldung fiele erst beim nächsten Druck auf, dass eine Rolle leer ist.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.websocket import ws_manager
from backend.app.services import spool_backup
from backend.app.services.filament_deficit import build_slot_materials
from backend.app.services.notification_service import notification_service
from backend.app.services.printer_manager import printer_manager
from backend.app.services.scheduler.filament import _ams_slot_label
from backend.app.utils.tray_split import backup_switch, tray_filaments_from_raw

logger = logging.getLogger(__name__)


def _label(tray: int) -> str:
    return _ams_slot_label(tray, 0) if tray >= 128 else _ams_slot_label(tray // 4, tray % 4)


async def _remaining_grams(db: AsyncSession, printer_id: int, tray: int) -> int | None:
    """Rest laut Lager. ``None`` ohne zugewiesene Rolle oder wenn das Lager nicht antwortet."""
    try:
        materials = await build_slot_materials(db, printer_id)
    except Exception:
        logger.warning("[Ersatzrolle] Restmenge für Drucker %s nicht lesbar", printer_id, exc_info=True)
        return None
    return next((round(m.remaining_grams) for m in materials if m.global_tray_id == tray), None)


async def announce(db: AsyncSession, printer_id: int, log: list, slot_to_tray: list[Any] | None) -> bool:
    """Meldet den letzten Eintrag des Fachprotokolls, falls dort eine Ersatzrolle übernommen hat."""
    state = printer_manager.get_status(printer_id)
    filaments = tray_filaments_from_raw(getattr(state, "raw_data", None))
    empty = backup_switch(log, slot_to_tray, filaments, spool_backup.backup_trays(printer_id))
    if empty is None:
        return False
    backup = log[-1][0]
    info = printer_manager.get_printer(printer_id)
    name = info.name if info else f"Printer {printer_id}"
    grams = await _remaining_grams(db, printer_id, backup)
    logger.info("[Ersatzrolle] Drucker %s: Fach %s leer, Fach %s übernimmt", printer_id, empty, backup)
    await ws_manager.broadcast(
        {
            "type": "spool_switched",
            "printer_id": printer_id,
            "printer_name": name,
            "slot": _label(empty),
            "backup_slot": _label(backup),
            "remaining_grams": grams,
        }
    )
    await notification_service.on_spool_switched(printer_id, name, _label(empty), _label(backup), grams, db)
    return True
