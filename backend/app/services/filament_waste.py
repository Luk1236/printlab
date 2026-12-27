"""Abfallbilanz: wie viel Filament beim Farbwechsel im Müll landet.

Gemessen wird am G-Code selbst, nicht geschätzt. Vor jedem Wechsel nennt er die Spüllänge
(``M620.10 A1 F… L<mm> … T…``); fehlt sie, gilt die Spülmatrix des Slicers. Dazu kommt, was in den Spülturm geht
(``; FEATURE: Prime tower``). Nachgemessen am 27.12.2026 mit OrcaSlicer 2.4.2 am P2S: Bauteil + Turm + Spülmenge ergibt
genau die Filamentmenge, die der Slicer je Farbe angibt.

Eine Schleife im Hintergrund misst neue und alte Drucke nach, einen nach dem anderen und mit Pausen: große Dateien
haben Millionen Zeilen, und der Raspberry Pi soll nebenher drucken.
"""

from __future__ import annotations

import asyncio
import itertools
import logging
import re
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass, field
from math import pi
from pathlib import Path

from sqlalchemy import and_, select

from backend.app.core.config import settings
from backend.app.models.archive import PrintArchive
from backend.app.models.print_log import PrintLogEntry
from backend.app.models.print_waste import PrintWaste
from backend.app.utils.threemf_tools import default_plate_gcode_name, select_plate_gcode_name

logger = logging.getLogger(__name__)

START_DELAY_SECONDS = 120
IDLE_SECONDS = 300
PAUSE_SECONDS = 2
_MAX_ORDER_COLORS = 6  # 720 Reihenfolgen; darüber wird kein Vorschlag gerechnet

_SAME_FILE = and_(PrintWaste.archive_id == PrintArchive.id, PrintWaste.file_path == PrintArchive.file_path)

_TOOL = re.compile(rb"T(\d{1,2})\s*(?:;.*)?$")
_FLUSH = re.compile(rb"M620\.10 A1 .*?L([\d.]+)")
_EXTRUDE = re.compile(rb" E(-?[\d.]+)")
_CONFIG = re.compile(
    rb"; (filament_density|filament_diameter|filament_colou?r|flush_volumes_matrix|flush_multiplier)\s*[=:]\s*(.*)"
)


@dataclass
class Waste:
    """Ergebnis einer Messung in Gramm."""

    changes: int = 0
    flush_grams: float = 0.0
    tower_grams: float = 0.0
    order_saving_grams: float = 0.0
    worst_change: str | None = None
    worst_change_grams: float = 0.0


@dataclass
class _Scan:
    """Was eine Datei über ihre Wechsel sagt, vor dem Umrechnen in Gramm."""

    config: dict[str, list[str]] = field(default_factory=dict)
    first_tool: int | None = None
    # (von, nach, Spüllänge in mm oder None)
    swaps: list[tuple[int, int, float | None]] = field(default_factory=list)
    layers: list[list[int]] = field(default_factory=lambda: [[]])
    tower_mm: dict[int, float] = field(default_factory=dict)


def _values(raw: bytes) -> list[str]:
    return [part.strip().strip('"') for part in re.split(r"[,;]", raw.decode("utf-8", "replace")) if part.strip()]


def _scan(lines: Iterable[bytes]) -> _Scan:
    """Die G-Code-Zeilen einmal durchgehen; hält nie die ganze Datei im Speicher."""
    scan = _Scan()
    tool: int | None = None
    flush: float | None = None
    in_tower = False
    for line in lines:
        start = line[:1]
        if start == b" ":  # Vorlagen rücken ihre Befehle ein, auch das "T0" des Startcodes
            line = line.lstrip()
            start = line[:1]
        if start == b"G":
            if in_tower and (match := _EXTRUDE.search(line)):
                scan.tower_mm[tool or 0] = scan.tower_mm.get(tool or 0, 0.0) + float(match.group(1))
        elif start == b";":
            if line.startswith(b"; FEATURE:"):
                in_tower = b"Prime tower" in line
            elif line.startswith((b"; CHANGE_LAYER", b";LAYER_CHANGE")):
                scan.layers.append([])
            elif match := _CONFIG.match(line):
                scan.config.setdefault(match.group(1).decode(), _values(match.group(2)))
        elif start == b"M":
            if match := _FLUSH.match(line):
                flush = float(match.group(1))
            elif line.startswith(b"M620 S"):
                flush = None
        elif start == b"T" and (match := _TOOL.match(line.strip())):
            new = int(match.group(1))
            if tool is None:
                scan.first_tool = new
            elif new != tool:
                scan.swaps.append((tool, new, flush))
            if new != tool:
                scan.layers[-1].append(new)
            tool, flush = new, None
    return scan


def _numbers(values: list[str] | None, default: float) -> list[float]:
    numbers = []
    for value in values or []:
        try:
            numbers.append(float(value))
        except ValueError:
            numbers.append(default)
    return numbers or [default]


def _pick(values: list, index: int):
    return values[index] if index < len(values) else values[0]


def _order_saving(layers: list[list[int]], first: int, cost: dict[tuple[int, int], float]) -> float:
    """Gramm, die eine je Schicht günstigste Farbreihenfolge gegenüber der gedruckten spart."""
    actual, last = 0.0, first
    best = {first: 0.0}  # zuletzt benutzte Farbe -> geringste Spülmenge bis hierher
    for used in layers:
        entered = last  # die Farbe, mit der die Schicht beginnt, druckt dort ebenfalls
        for tool in used:
            actual += cost[last, tool]
            last = tool
        colors = sorted({entered, *used})
        if len(colors) == 1:
            continue
        if len(colors) > _MAX_ORDER_COLORS:
            return 0.0
        following: dict[int, float] = {}
        for before, spent in best.items():
            for order in itertools.permutations(colors):
                total = spent + sum(cost[pair] for pair in itertools.pairwise((before, *order)))
                if total < following.get(order[-1], float("inf")):
                    following[order[-1]] = total
        best = following
    return max(0.0, actual - min(best.values()))


def _evaluate(scan: _Scan) -> Waste:
    """Aus Längen und Volumen Gramm machen."""
    if not scan.swaps:
        return Waste()
    density = _numbers(scan.config.get("filament_density"), 1.24)
    diameter = _numbers(scan.config.get("filament_diameter"), 1.75)
    colors = scan.config.get("filament_colour") or scan.config.get("filament_color") or []
    matrix = _numbers(scan.config.get("flush_volumes_matrix"), 0.0)
    multiplier = _numbers(scan.config.get("flush_multiplier"), 1.0)[0]
    size = len(density)
    # Zwei Düsen: je Düse eine Matrix. Ohne Wissen, welche druckte, gibt es keinen Vorschlag zur Reihenfolge.
    square = len(matrix) == size * size

    def grams(tool: int, millimetres: float) -> float:
        area = pi * (_pick(diameter, tool) / 2) ** 2
        return millimetres * area * _pick(density, tool) / 1000

    def by_matrix(old: int, new: int) -> float:
        index = old * size + new
        volume = matrix[index] if square and old < size and new < size else 0.0
        return volume * multiplier * _pick(density, new) / 1000

    flush = 0.0
    per_pair: dict[tuple[int, int], float] = {}
    for old, new, length in scan.swaps:
        amount = by_matrix(old, new) if length is None else grams(new, length)
        flush += amount
        per_pair[old, new] = per_pair.get((old, new), 0.0) + amount
    (old, new), worst = max(per_pair.items(), key=lambda pair: pair[1])
    tools = {tool for swap in scan.swaps for tool in swap[:2]}
    saving = 0.0
    if square and scan.first_tool is not None and max(tools) < size:
        cost = {(a, b): 0.0 if a == b else by_matrix(a, b) for a in tools for b in tools}
        saving = _order_saving(scan.layers, scan.first_tool, cost)
    name = f"{colors[old][:7]}>{colors[new][:7]}" if max(old, new) < len(colors) else None
    return Waste(
        changes=len(scan.swaps),
        flush_grams=round(flush, 2),
        tower_grams=round(sum(grams(tool, mm) for tool, mm in scan.tower_mm.items()), 2),
        # Unter einem halben Gramm lohnt kein neues Slicen
        order_saving_grams=round(saving, 2) if saving >= 0.5 else 0.0,
        worst_change=name,
        worst_change_grams=round(worst, 2),
    )


def measure(path: Path, plate_id: int | None) -> Waste:
    """Den Spülabfall einer Platte messen; ohne G-Code oder ohne Farbwechsel ist er 0."""
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            member = select_plate_gcode_name(names, plate_id) or default_plate_gcode_name(names)
            if member is None:
                return Waste()
            with archive.open(member) as lines:
                return _evaluate(_scan(lines))
    except (OSError, zipfile.BadZipFile, KeyError, ValueError) as exc:
        logger.info("Spülabfall von %s nicht messbar: %s", path.name, exc)
        return Waste()


async def measure_next(session_factory) -> bool:
    """Einen Druck ohne Messung nachholen, die neuesten zuerst; False, wenn keiner fehlt."""
    async with session_factory() as db:
        row = (
            await db.execute(
                select(PrintArchive.id, PrintArchive.file_path, PrintArchive.plate_id)
                .outerjoin(PrintWaste, _SAME_FILE)
                .where(PrintWaste.archive_id.is_(None), PrintArchive.status != "printing")
                .order_by(PrintArchive.id.desc())
                .limit(1)
            )
        ).first()
    if row is None:
        return False
    path = settings.base_dir / row.file_path if row.file_path else None
    found = path is not None and path.is_file()
    waste = await asyncio.to_thread(measure, path, row.plate_id) if found else Waste()
    async with session_factory() as db:
        if await db.get(PrintArchive, row.id) is not None:
            await db.merge(PrintWaste(archive_id=row.id, file_path=row.file_path, **vars(waste)))
            await db.commit()
    return True


async def run(session_factory) -> None:
    """Dauerschleife für den Hintergrund; ein Fehler wird protokolliert und beendet sie nicht."""
    await asyncio.sleep(START_DELAY_SECONDS)
    while True:
        try:
            busy = await measure_next(session_factory)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Abfallmessung fehlgeschlagen")
            busy = False
        await asyncio.sleep(PAUSE_SECONDS if busy else IDLE_SECONDS)


async def balance(db, conditions: list, cost_per_kg: float, top: int = 8) -> dict:
    """Die Bilanz über alle Drucke, die *conditions* (auf ``PrintLogEntry``) treffen: gesamt, je Monat, je Druck.

    Ein abgebrochener Druck zählt mit dem Anteil, den er verbraucht hat. Preis je Gramm ist der des Drucks, sonst der
    eingestellte Standardpreis.
    """
    rows = (
        await db.execute(
            select(PrintLogEntry, PrintWaste, PrintArchive.filament_used_grams)
            .join(PrintArchive, PrintArchive.id == PrintLogEntry.archive_id)
            .join(PrintWaste, _SAME_FILE)
            .where(PrintWaste.changes > 0, *conditions)
            .order_by(PrintLogEntry.created_at)
        )
    ).all()
    months: dict[str, dict] = {}
    prints: list[dict] = []
    used = 0.0
    for entry, waste, planned in rows:
        spent = entry.filament_used_grams
        share = min(1.0, spent / planned) if spent is not None and planned else 1.0
        grams = (waste.flush_grams + waste.tower_grams) * share
        per_gram = entry.cost / spent if entry.cost and spent else cost_per_kg / 1000
        moment = entry.completed_at or entry.created_at
        month = months.setdefault(moment.strftime("%Y-%m"), {"grams": 0.0, "cost": 0.0, "prints": 0})
        month["grams"] += grams
        month["cost"] += grams * per_gram
        month["prints"] += 1
        used += spent if spent is not None else (planned or 0.0)
        prints.append(
            {
                "archive_id": entry.archive_id,
                "name": entry.print_name or f"#{entry.archive_id}",
                "date": moment,
                "changes": waste.changes,
                "grams": round(grams, 1),
                "cost": round(grams * per_gram, 2),
                "share_percent": round(100 * grams / spent, 1) if spent else None,
                "order_saving_grams": waste.order_saving_grams,
                "worst_change": waste.worst_change,
                "worst_change_grams": round(waste.worst_change_grams * share, 1),
            }
        )
    total = sum(month["grams"] for month in months.values())
    unmeasured = await db.scalar(
        select(PrintLogEntry.id)
        .join(PrintArchive, PrintArchive.id == PrintLogEntry.archive_id)
        .outerjoin(PrintWaste, _SAME_FILE)
        .where(PrintWaste.archive_id.is_(None), PrintArchive.status != "printing", *conditions)
        .limit(1)
    )
    return {
        "total_grams": round(total, 1),
        "total_cost": round(sum(month["cost"] for month in months.values()), 2),
        "share_percent": round(100 * total / used, 1) if used else 0.0,
        "prints": len(prints),
        "measuring": unmeasured is not None,
        "months": [
            {"month": key, "grams": round(m["grams"], 1), "cost": round(m["cost"], 2), "prints": m["prints"]}
            for key, m in sorted(months.items())
        ],
        "top": sorted(prints, key=lambda p: p["grams"], reverse=True)[:top],
    }
