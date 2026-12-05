"""Scheduler-Anbindung fuer die Multi-Brand-Queue (Moonraker/Klipper, PrusaLink, Creality, OctoPrint)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path

import httpx
from sqlalchemy import select

from backend.app.core.config import settings
from backend.app.models.archive import PrintArchive
from backend.app.models.library import LibraryFile
from backend.app.models.print_queue import PrintQueueItem
from backend.app.services import external_queue_dispatch
from backend.app.services.printer_backends import registry
from backend.app.utils.safe_path import safe_join_under

logger = logging.getLogger(__name__)

_EXTERNAL_TARGET_MODELS = frozenset({"external", "moonraker", "prusalink", "octoprint", "creality"})


def _resolve_source_path(raw_path: str | None) -> Path | None:
    if not raw_path:
        return None
    p = Path(raw_path)
    if p.is_file():  # SEC-PATH-OK: lokale Archiv-/Bibliotheks-Datei vor Safe-Join
        return p
    try:
        candidate = safe_join_under(settings.base_dir, raw_path, http=False)
    except ValueError:
        return None
    if candidate.is_file():
        return candidate
    return None


async def dispatch_external_queue_items(
    session_factory,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> int:
    """Startet ausstehende Queue-Eintraege mit ``target_model`` fuer externe Backends."""
    async with session_factory() as db:
        result = await db.execute(
            select(PrintQueueItem)
            .where(
                PrintQueueItem.status == "pending",
                PrintQueueItem.printer_id.is_(None),
                PrintQueueItem.manual_start.is_(False),
                PrintQueueItem.target_model.is_not(None),
            )
            .order_by(PrintQueueItem.position.asc(), PrintQueueItem.id.asc())
        )
        candidates = [
            item
            for item in result.scalars().all()
            if (item.target_model or "").strip().lower() in _EXTERNAL_TARGET_MODELS
        ]
        if not candidates:
            return 0

        statuses = await registry.fetch_fleet_statuses(transport=transport)
        dispatched = 0
        used_printer_ids: set[str] = set()

        for item in candidates:
            target = (item.target_model or "").strip().lower()
            preferred = None if target == "external" else target
            available_statuses = [s for s in statuses if str(s.get("id") or "") not in used_printer_ids]
            chosen = external_queue_dispatch.find_ready_external_printer(
                available_statuses,
                preferred_backend=preferred,
            )
            if not chosen or not chosen.get("id"):
                item.waiting_reason = "Waiting for an idle external printer"
                continue

            chosen_id = str(chosen["id"])
            printer_raw = registry.get_external_printer_raw(chosen_id)
            if printer_raw is None:
                continue

            src_path: Path | None = None
            filename = "job.gcode"
            if item.library_file_id:
                lf = await db.get(LibraryFile, item.library_file_id)
                if lf is not None:
                    src_path = _resolve_source_path(lf.file_path)
                    filename = lf.filename or filename
            elif item.archive_id:
                ar = await db.get(PrintArchive, item.archive_id)
                if ar is not None:
                    src_path = _resolve_source_path(ar.file_path)
                    filename = ar.filename or filename

            if src_path is None:
                item.waiting_reason = "Source file for external dispatch not found"
                continue

            file_bytes = src_path.read_bytes()
            res = await external_queue_dispatch.dispatch_file_to_external_printer(
                printer_raw,
                filename,
                file_bytes,
                transport=transport,
            )
            if res.get("dispatched"):
                item.status = "printing"
                item.started_at = datetime.now(timezone.utc)
                item.waiting_reason = None
                used_printer_ids.add(chosen_id)
                dispatched += 1
            else:
                item.waiting_reason = f"Dispatch to {printer_raw.get('name', chosen_id)} failed"

        await db.commit()
        return dispatched
