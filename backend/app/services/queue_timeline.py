"""Queue-Gantt-Lese-Logik (ausgelagert aus ``routes/print_queue.py``, damit die
Routen-Datei unter ihrem Größenbudget bleibt — einfach wie die Scheduler-Auszüge).

``build_timeline`` liefert die Lane-Struktur für ``GET /queue/timeline``:
Log-Rückblick (done/failed, tatsächliche Spannen), der laufende Auftrag mit
geschätztem Ende (``print_time_seconds`` aus dem Item bzw. Archive), die
gestapelte Pending-Queue und Blocker-Lanes (``waiting_reason`` an gebundenen
Warteschlangen-Zeilen zählen als Blocker, nicht als Balken).
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from backend.app.models.print_log import PrintLogEntry
from backend.app.models.printer import Printer

logger = logging.getLogger(__name__)


def _iso(moment) -> str | None:
    from datetime import timezone

    if moment is None:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone().isoformat(timespec="minutes")


async def build_timeline(db, window_hours: int) -> dict[str, Any]:
    """Montiert die Gantt-Lanes (siehe Modul-Dokumentation)."""
    now = _utcnow()
    window_start = now - timedelta(hours=window_hours)

    # --- history: every log entry inside the window, grouped per printer ----
    result = await db.execute(
        select(PrintLogEntry)
        .where((PrintLogEntry.started_at >= window_start) | (PrintLogEntry.created_at >= window_start))
        .order_by(PrintLogEntry.started_at.is_(None), PrintLogEntry.started_at)
    )
    done_by_printer: dict[int | None, list] = {}
    for log_entry in result.scalars():
        start = log_entry.started_at or log_entry.created_at or log_entry.completed_at
        end = log_entry.completed_at
        minutes = log_entry.duration_seconds
        duration = None if minutes is None else max(0, int(minutes // 60))
        if start is None:
            continue
        done_by_printer.setdefault(log_entry.printer_id, []).append(
            {
                "label": log_entry.print_name or "Druck",
                "start": _iso(start),
                "end": _iso(end),
                "duration_minutes": duration,
                "kind": "done" if log_entry.status == "completed" else "failed",
                "stopped_reason": log_entry.failure_reason,
                "item_id": None,
            }
        )

    # --- printers: one lane per active printer, plus the unassigned pool ---
    result = await db.execute(select(Printer).order_by(Printer.name))
    printers = result.scalars().all()
    unassigned = None

    def _row(printer):
        if printer is not None:
            return {"printer_id": printer.id, "name": printer.name, "location": printer.location}
        return {"printer_id": 0, "name": "Zuweisen offen"}

    printer_map: dict[int, Any] = {p.id: p for p in printers}

    # --- pending + printing: the queue, stacked per lane --------------------
    from backend.app.models.print_queue import PrintQueueItem

    result = await db.execute(
        select(PrintQueueItem)
        .options(
            selectinload(PrintQueueItem.archive),
            selectinload(PrintQueueItem.library_file),
        )
        .order_by(PrintQueueItem.position)
    )
    items = result.scalars().all()

    active_by_printer: dict[int | None, dict] = {}
    queues: dict[int | None, list[dict]] = {}
    blockers: dict[int | None, list[str]] = {}
    for item in items:
        label = (
            (item.archive.print_name or item.archive.filename)
            if item.archive is not None
            else (item.library_file.filename if item.library_file is not None else f"Auftrag #{item.id}")
        )
        if item.status == "printing":
            lane = item.printer_id
            est = item.print_time_seconds
            if est is None and item.archive_id is not None:
                est = item.archive.print_time_seconds if item.archive is not None else None
            active_by_printer[lane] = {
                "label": label,
                "start": _iso(item.started_at),
                "duration_minutes": None if est is None else max(0, int(est // 60)),
                "kind": "active",
                "stopped_reason": None,
                "item_id": item.id,
            }
        elif item.status == "pending":
            if item.waiting_reason and item.printer_id is not None:
                blockers.setdefault(item.printer_id, []).append(item.waiting_reason)
                continue
            lane = item.printer_id if item.printer_id is not None else None
            est = item.print_time_seconds
            if est is None and item.archive_id is not None:
                est = item.archive.print_time_seconds if item.archive is not None else None
            queues.setdefault(lane, []).append(
                {
                    "label": label,
                    "duration_minutes": None if est is None else max(0, int(est // 60)),
                    "start": _iso(item.scheduled_time or item.created_at),
                    "kind": "queued",
                    "stopped_reason": None,
                    "item_id": item.id,
                }
            )

    rows_out: list[dict] = []
    for lane_id in [p.id for p in printers] + [None]:
        row = _row(printer_map.get(lane_id) if lane_id in printer_map else None)
        row["bars"] = list(done_by_printer.get(lane_id, []))
        active = active_by_printer.get(lane_id)
        if active is not None:
            row["bars"].append(active)
        row["bars"].extend(queues.get(lane_id, []))
        row["queue_depth"] = len(queues.get(lane_id, []))
        row["blockers"] = blockers.get(lane_id, [])
        if lane_id is None:
            if not row["bars"]:
                continue
            unassigned = row
            continue
        rows_out.append(row)
    if unassigned is not None:
        rows_out.append(unassigned)

    return {
        "now": _iso(now) or now.isoformat(),
        "window_start": _iso(window_start) or window_start.isoformat(),
        "window_end": (now + timedelta(hours=12)).isoformat(timespec="minutes"),
        "printers": rows_out,
    }


def _utcnow():
    from datetime import datetime, timezone

    return datetime.now(timezone.utc)
