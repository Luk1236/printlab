"""Zeitleiste der Druckerfarm für ``GET /queue/timeline`` (ausgelagert aus ``routes/print_queue.py``).

Je Drucker eine Spur mit dem, was war (Druckprotokoll), was läuft (Ende aus der Restzeit des Druckers) und was kommt.
Die Vorschau stammt aus :mod:`backend.app.services.queue_forecast`, damit Zeitleiste und Terminwarnung dasselbe sagen:
Priorität, „kürzeste zuerst", geplante Startzeiten und „irgendein Drucker dieses Modells" sind darin berücksichtigt.

Aufträge, die nicht von allein starten, bekommen keinen Balken, denn eine Uhrzeit wäre geraten: Wartegründe stehen
unter ``blockers``, manueller Start, fehlende Druckzeit und fehlender Drucker unter ``unplanned``.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from backend.app.models.archive import PrintArchive
from backend.app.models.print_log import PrintLogEntry
from backend.app.models.print_queue import PrintQueueItem, PrintQueueVariant
from backend.app.models.printer import Printer
from backend.app.services.queue_due_watch import _sjf_enabled, live_states
from backend.app.services.queue_forecast import PrinterLive, _busy_only, forecast_plan

_CANCELLED = {"stopped", "cancelled"}
_PRINTING_STATES = {"RUNNING", "PAUSE", "PREPARE"}


def _aware(moment: datetime | None) -> datetime | None:
    if moment is not None and moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment


def _iso(moment: datetime | None) -> str | None:
    moment = _aware(moment)
    return None if moment is None else moment.astimezone().isoformat(timespec="seconds")


def _minutes(seconds: float | None) -> int | None:
    return None if seconds is None else max(0, int(seconds // 60))


def _bar(kind: str, label: str, start, end, seconds, *, private: bool, **details) -> dict[str, Any]:
    """Ein Balken; bei fremden Drucken ohne Leserecht bleibt nur die belegte Zeit."""
    bar = {
        "kind": kind,
        "start": _iso(start),
        "end": _iso(end),
        "duration_minutes": _minutes(seconds),
        "private": private,
        "label": "" if private else label,
    }
    if not private:
        bar.update(details)
    return bar


def _history_bar(entry: PrintLogEntry, archive_deleted, archive_id, private: bool) -> dict[str, Any] | None:
    if entry.status in ("skipped", "printing"):  # lief nie bzw. läuft noch (kommt als laufender Balken)
        return None
    end = _aware(entry.completed_at)
    seconds = entry.duration_seconds
    start = _aware(entry.started_at)
    if start is None:
        reference = end or _aware(entry.created_at)
        if reference is None:
            return None
        start = reference - timedelta(seconds=seconds or 0)
    if end is None:
        end = start + timedelta(seconds=seconds) if seconds else (_aware(entry.created_at) or start)
    end = max(start, end)
    kind = "done" if entry.status == "completed" else "cancelled" if entry.status in _CANCELLED else "failed"
    visible_archive = archive_id if archive_deleted is None else None
    return _bar(
        kind,
        entry.print_name or "",
        start,
        end,
        seconds if seconds is not None else (end - start).total_seconds(),
        private=private,
        stopped_reason=entry.failure_reason,
        archive_id=visible_archive,
        has_thumbnail=bool(visible_archive and entry.thumbnail_path),
        filament_type=entry.filament_type,
        filament_grams=entry.filament_used_grams,
    )


def _source_details(item: PrintQueueItem) -> tuple[str, dict[str, Any]]:
    """Name und Vorschaubild-Quelle eines Warteschlangen-Auftrags."""
    archive, library = item.archive, item.library_file
    source = archive or library
    label = (archive.print_name or archive.filename) if archive else library.filename if library else f"#{item.id}"
    return label, {
        "item_id": item.id,
        "archive_id": archive.id if archive else None,
        "library_file_id": library.id if library and not archive else None,
        "has_thumbnail": bool(source is not None and source.thumbnail_path),
        "filament_type": archive.filament_type if archive else None,
        "filament_grams": archive.filament_used_grams if archive else None,
    }


def _estimate(item: PrintQueueItem) -> int | None:
    return item.print_time_seconds or (item.archive.print_time_seconds if item.archive else None)


def _active_end(start: datetime | None, seconds: int | None, live: PrinterLive | None, now: datetime) -> datetime:
    """Ende des laufenden Drucks: Restzeit des Druckers, sonst Fortschritt, sonst Druckzeit ab Beginn."""
    if live and live.state != "IDLE" and (live.remaining_minutes or 0) > 0:
        return now + timedelta(minutes=live.remaining_minutes)
    if seconds and live and live.progress:
        return now + timedelta(seconds=seconds * max(0.0, 1 - live.progress / 100))
    return max(now, (start or now) + timedelta(seconds=seconds or 0))


async def _active_archives(db, printer_ids: list[int]) -> dict[int, PrintArchive]:
    """Laufende Drucke ohne Warteschlangen-Auftrag (z. B. am Drucker gestartet), je Drucker der jüngste."""
    if not printer_ids:
        return {}
    result = await db.execute(
        select(PrintArchive)
        .where(
            PrintArchive.status == "printing",
            PrintArchive.deleted_at.is_(None),
            PrintArchive.started_at.is_not(None),
            PrintArchive.printer_id.in_(printer_ids),
        )
        .order_by(PrintArchive.started_at)
    )
    return {archive.printer_id: archive for archive in result.scalars()}


async def build_timeline(
    db,
    window_hours: int,
    only_user_id: int | None = None,
    status_of=None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Alle Spuren zusammenstellen.

    ``only_user_id`` ist gesetzt, wenn der Aufrufer nur eigene Drucke lesen darf: Fremde erscheinen dann als belegte
    Zeit ohne Namen. ``status_of`` liefert den Zustand eines Druckers (Vorgabe: Druckerverwaltung).
    """
    if status_of is None:
        from backend.app.services.printer_manager import printer_manager

        status_of = printer_manager.get_status
    now = now or datetime.now(timezone.utc)
    window_start = now - timedelta(hours=window_hours)

    def is_private(owner_id: int | None) -> bool:
        return only_user_id is not None and owner_id != only_user_id

    printers = list((await db.execute(select(Printer).order_by(Printer.name))).scalars().all())
    live = live_states(printers, status_of)
    rows: dict[int, dict[str, Any]] = {
        p.id: {
            "printer_id": p.id,
            "name": p.name,
            "location": p.location,
            "bars": [],
            "queue_depth": 0,
            "blockers": [],
            "unplanned": [],
        }
        for p in printers
    }
    unassigned = {
        "printer_id": 0,
        "name": "",
        "location": None,
        "bars": [],
        "queue_depth": 0,
        "blockers": [],
        "unplanned": [],
    }

    # --- was war: Protokoll, auch Drucke, die vor dem Fenster begannen und darin endeten ---
    result = await db.execute(
        select(PrintLogEntry, PrintArchive.deleted_at, PrintArchive.id)
        .outerjoin(PrintArchive, PrintArchive.id == PrintLogEntry.archive_id)
        .where(
            (PrintLogEntry.started_at >= window_start)
            | (PrintLogEntry.completed_at >= window_start)
            | (PrintLogEntry.created_at >= window_start)
        )
        .order_by(PrintLogEntry.started_at.is_(None), PrintLogEntry.started_at, PrintLogEntry.id)
    )
    for entry, archive_deleted, archive_id in result:
        row = rows.get(entry.printer_id)
        bar = _history_bar(entry, archive_deleted, archive_id, is_private(entry.created_by_id)) if row else None
        if bar is not None:
            row["bars"].append(bar)

    # --- was läuft ---
    result = await db.execute(
        select(PrintQueueItem)
        .where(PrintQueueItem.status.in_(("pending", "printing")))
        .options(
            selectinload(PrintQueueItem.archive),
            selectinload(PrintQueueItem.library_file),
            selectinload(PrintQueueItem.variants).selectinload(PrintQueueVariant.library_file),
        )
        .order_by(PrintQueueItem.priority.desc(), PrintQueueItem.position, PrintQueueItem.id)
    )
    items = list(result.scalars().all())

    def add_active(printer_id: int, start, seconds, label: str, owner_id, details: dict[str, Any]) -> None:
        state = live.get(printer_id)
        start = _aware(start) or now
        end = _active_end(start, seconds, state, now)
        # Dieselbe Restzeit gilt für die Vorschau, sonst läge zwischen laufendem und nächstem Druck eine Lücke.
        live[printer_id] = PrinterLive(
            remaining_minutes=(end - now).total_seconds() / 60,
            state="RUNNING",
            progress=state.progress if state else None,
        )
        bar = _bar(
            "active",
            label,
            start,
            end,
            seconds if seconds is not None else (end - start).total_seconds(),
            private=is_private(owner_id),
            progress=state.progress if state else None,
            **details,
        )
        rows[printer_id]["bars"].append(bar)

    busy: set[int] = set()
    for item in items:
        if item.status == "printing" and item.printer_id in rows and item.printer_id not in busy:
            busy.add(item.printer_id)
            label, details = _source_details(item)
            add_active(item.printer_id, item.started_at, _estimate(item), label, item.created_by_id, details)

    printing_outside = [
        pid for pid, state in live.items() if pid not in busy and (state.state or "").upper() in _PRINTING_STATES
    ]
    for printer_id, archive in (await _active_archives(db, printing_outside)).items():
        details = {
            "archive_id": archive.id,
            "has_thumbnail": bool(archive.thumbnail_path),
            "filament_type": archive.filament_type,
            "filament_grams": archive.filament_used_grams,
        }
        add_active(
            printer_id,
            archive.started_at,
            archive.print_time_seconds,
            archive.print_name or archive.filename,
            archive.created_by_id,
            details,
        )

    # --- was kommt ---
    plan = forecast_plan(items, printers, live, await _sjf_enabled(db), now)
    planned: list[tuple[datetime, int, dict[str, Any]]] = []
    for item in items:
        if item.status != "pending":
            continue
        private = is_private(item.created_by_id)
        label, details = _source_details(item)
        slot = plan.get(item.id)
        if slot is not None:
            bar = _bar(
                "queued",
                label,
                slot.start,
                slot.end,
                (slot.end - slot.start).total_seconds(),
                private=private,
                **details,
            )
            planned.append((slot.start, slot.printer_id, bar))
            continue
        row = rows.get(item.printer_id, unassigned)
        if item.waiting_reason and not _busy_only(item.waiting_reason):
            if not private:
                row["blockers"].append(item.waiting_reason)
            continue
        reason = "manual" if item.manual_start else "no_printer" if item.print_time_seconds else "no_duration"
        row["queue_depth"] += 1
        row["unplanned"].append(
            {"label": "" if private else label, "item_id": item.id, "reason": reason, "private": private}
        )
    for _start, printer_id, bar in sorted(planned, key=lambda entry: entry[0]):
        rows[printer_id]["bars"].append(bar)
        rows[printer_id]["queue_depth"] += 1

    lanes = list(rows.values())
    if unassigned["blockers"] or unassigned["unplanned"]:
        lanes.append(unassigned)
    ends = [slot.end for slot in plan.values()]
    return {
        "now": _iso(now),
        "window_start": _iso(window_start),
        "window_end": _iso(max([now + timedelta(hours=12), *ends])),
        "printers": lanes,
    }
