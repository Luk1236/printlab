"""To-do-Liste der Warteschlange: was ein Mensch tun muss, damit wartende Aufträge starten.

Nichts davon wird aus dem Text ``waiting_reason`` gelesen, sondern aus dem Stand der Drucker und der Aufträge selbst.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from sqlalchemy import select

from backend.app.models.print_queue import PrintQueueItem
from backend.app.models.printer import Printer

PLATE_CLEAR = "plate_clear"
NO_SD_CARD = "no_sd_card"
SENSOR = "sensor"
LOAD_FILAMENT = "load_filament"
SPOOL_SHORT = "spool_short"
START = "start"

# Zuerst, was den Drucker ganz aufhält, dann das Filament, zuletzt die Aufträge, die nur auf den Start warten.
_ORDER = (PLATE_CLEAR, NO_SD_CARD, SENSOR, LOAD_FILAMENT, SPOOL_SHORT, START)


def build_todo(
    jobs: list[dict],
    printer_names: Mapping[int, str],
    *,
    plate_clear: Iterable[int],
    no_card: Iterable[int],
    sensor: Mapping[int, str],
) -> list[dict]:
    """Die Einträge aus fertigen Angaben zusammenstellen (ohne Datenbank).

    ``jobs`` in Druckreihenfolge, je ``id``, ``name``, ``printer_ids``, ``manual_start``, ``filament_short`` und
    ``missing`` (Drucker -> fehlende Filamente). Ein Druckereintrag braucht mindestens einen Auftrag, der dorthin
    könnte. Fehlt ein Filament nur auf einem von mehreren möglichen Druckern, ist nichts zu tun.
    """
    entries: dict[tuple, dict] = {}

    def add(kind: str, printer_id: int | None, job: dict, *, key: tuple = (), detail=None, filaments=()) -> None:
        entry = entries.setdefault(
            (kind, printer_id, key),
            {
                "kind": kind,
                "printer_id": printer_id,
                "printer_name": printer_names.get(printer_id) if printer_id is not None else None,
                "detail": detail,
                "filaments": list(filaments),
                "jobs": [],
            },
        )
        entry["jobs"].append({"id": job["id"], "name": job["name"]})

    for job in jobs:
        targets = job["printer_ids"]
        only = targets[0] if len(targets) == 1 else None
        if job["manual_start"]:
            add(SPOOL_SHORT if job["filament_short"] else START, only, job, key=(job["id"],))
            continue
        for pid in targets:
            if pid in plate_clear:
                add(PLATE_CLEAR, pid, job)
            if pid in no_card:
                add(NO_SD_CARD, pid, job)
            if pid in sensor:
                add(SENSOR, pid, job, detail=sensor[pid])
        missing = {pid: job["missing"][pid] for pid in targets if job["missing"].get(pid)}
        if targets and len(missing) == len(targets):
            for pid, filaments in missing.items():
                add(
                    LOAD_FILAMENT,
                    pid,
                    job,
                    key=tuple(sorted((f["type"], f["color"]) for f in filaments)),
                    filaments=filaments,
                )
    return sorted(entries.values(), key=lambda e: _ORDER.index(e["kind"]))  # stabil: Druckreihenfolge bleibt


async def collect_todo(db, items: list[PrintQueueItem], scheduler, sensor: Mapping[int, str]) -> list[dict]:
    """Die Einträge für die wartenden Aufträge *items* (mit geladenen ``variants``, in Druckreihenfolge)."""
    from backend.app.services.printer_manager import printer_manager

    names = {row.id: row.name for row in (await db.execute(select(Printer.id, Printer.name))).all()}
    jobs = []
    for item in items:
        if item.printer_id:
            targets = [item.printer_id]
        elif item.variants or not item.target_model:
            targets = []
        else:
            found = await scheduler._printers_for_model(db, item.target_model, item.target_location)
            targets = [printer.id for printer in found]
        check = not (item.skip_filament_check or item.manual_start or item.variants)
        jobs.append(
            {
                "id": item.id,
                "name": await scheduler._get_job_name(db, item),
                "printer_ids": targets,
                "manual_start": bool(item.manual_start),
                "filament_short": bool(item.filament_short),
                "missing": {pid: await scheduler.missing_filaments(db, item, pid) for pid in targets} if check else {},
            }
        )
    gate = await scheduler._get_bool_setting(db, "require_plate_clear", default=False)
    plate = {pid for pid in names if gate and printer_manager.is_awaiting_plate_clear(pid)}
    return build_todo(
        jobs,
        names,
        plate_clear=plate | set(scheduler._plate_blocks),
        no_card=set(await scheduler._load_no_card_printers(db)),
        sensor=sensor,
    )
