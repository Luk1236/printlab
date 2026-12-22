"""Niedriger Spülturm: Er wächst nur in Schichten mit Filamentwechsel und bleibt damit viel kleiner als das Modell.

Die gleichnamige Option von OrcaSlicer 2.4.2 ist unbrauchbar: Sie druckt die Spülbahnen in der Luft, fährt beim letzten
Wechsel senkrecht durch das Modell und bricht ab, wenn der erste Wechsel weit oben liegt (alles gemessen). Der Slicer
baut hier deshalb einen normalen Turm. Dieses Modul nimmt die leeren Schichten heraus und setzt den Rest tiefer.

Die Düse fährt dafür neben dem schon gedruckten Modell nach unten. Ob der Druckkopf dort Platz hat, prüft
``measure``/``problem`` am fertigen G-Code; bei Bedarf rücken Turm und Modell auseinander.
"""

from __future__ import annotations

import json
import logging
import re
import struct
import zipfile
from bisect import bisect_right
from collections.abc import Iterable
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path

logger = logging.getLogger(__name__)

SETTING = "wipe_tower_no_sparse_layers"
# Passt der niedrige Turm nicht, wird der normale schmaler: So viel verlangen die Filamentprofile mindestens (mm³).
SLIM_PRIME_VOLUME = 15
# Fällt weniger als dieser Anteil der Turmschichten weg, spart der schmale Turm mehr.
_WORTHWHILE = 0.45
_OUTCOME_FILE = "Metadata/printlab_prime_tower.json"
_PROJECT_SETTINGS = "Metadata/project_settings.config"

_MARGIN = 1.0  # zusätzlich zu den Maßen des Druckkopfs
_BED_MARGIN = 3.0
_LOW = 0.5  # ab so viel mm unter der höchsten gedruckten Stelle zählt eine Bewegung als Abstieg
_EPS = 0.011
_TOWER = "Prime tower"
_MOVES = ("G0 ", "G1 ", "G2 ", "G3 ")

Box = tuple[float, float, float, float]


class LowTowerError(ValueError):
    """Der niedrige Turm ist mit diesem G-Code nicht sicher; der Text erklärt dem Nutzer, warum."""


@dataclass(frozen=True)
class Head:
    """Maße des Druckkopfs aus dem Druckerprofil."""

    radius: float
    rod: float
    lid: float


@dataclass(frozen=True)
class Placement:
    """Verschiebung von Modell und Turm in mm."""

    model: tuple[float, float] = (0.0, 0.0)
    tower: tuple[float, float] = (0.0, 0.0)


@dataclass(frozen=True)
class Visit:
    """Ein Abstieg zum Turm."""

    z: float
    top: float
    path: Box
    obstacle: Box | None


@dataclass
class Plate:
    """Maße einer geslicten Platte."""

    text: str
    head: Head
    bed: Box
    excluded: Box | None
    tower: Box | None = None
    model: Box | None = None
    visits: list[Visit] = field(default_factory=list)
    layers: dict[float, Box] = field(default_factory=dict)  # Höhe -> Umriss des Modells samt Stützen


@dataclass
class _TowerLayer:
    height: float
    changes: bool = False
    removable: bool = True  # die Düse verlässt den Turm so, wie sie kam
    # Zeilenbereiche von der Anfahrt bis zum Verlassen des Turms, mit der Höhe danach
    cuts: list[tuple[int, int, float]] = field(default_factory=list)


@dataclass(frozen=True)
class Plan:
    """Welche Turmschichten wegfallen und auf welcher Höhe die übrigen liegen."""

    skipped: frozenset[float]
    heights: dict[float, float]
    share: float


def _union(boxes: Iterable[Box | None]) -> Box | None:
    known = [box for box in boxes if box is not None]
    if not known:
        return None
    return (
        min(b[0] for b in known),
        min(b[1] for b in known),
        max(b[2] for b in known),
        max(b[3] for b in known),
    )


def _shift(box: Box, by: tuple[float, float]) -> Box:
    return (box[0] + by[0], box[1] + by[1], box[2] + by[0], box[3] + by[1])


def _grow(box: Box, by: float) -> Box:
    return (box[0] - by, box[1] - by, box[2] + by, box[3] + by)


def _within(box: Box, x: float, y: float) -> bool:
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def _gaps(a: Box, b: Box) -> tuple[float, float]:
    return max(a[0] - b[2], b[0] - a[2], 0.0), max(a[1] - b[3], b[1] - a[3], 0.0)


def _setting(text: str, key: str) -> str:
    match = re.search(rf"^; {key} = (.*)$", text, re.M)
    return match.group(1).strip() if match else ""


def _polygon(value: str) -> Box | None:
    points = [(float(x), float(y)) for x, y in re.findall(r"(-?[\d.]+)x(-?[\d.]+)", value)]
    if len(points) < 3:
        return None
    return (
        min(p[0] for p in points),
        min(p[1] for p in points),
        max(p[0] for p in points),
        max(p[1] for p in points),
    )


def _words(line: str) -> dict[str, float]:
    words = {}
    for word in line.split(";", 1)[0].split()[1:]:
        try:
            words[word[0]] = float(word[1:])
        except ValueError:
            continue
    return words


def _extend(box: list[float] | None, *points: tuple[float, float]) -> list[float]:
    box = box or [points[0][0], points[0][1], points[0][0], points[0][1]]
    for x, y in points:
        box[0], box[1] = min(box[0], x), min(box[1], y)
        box[2], box[3] = max(box[2], x), max(box[3], y)
    return box


def _box(values: list[float]) -> Box:
    return (values[0], values[1], values[2], values[3])


def requested(process_json: str | None) -> bool:
    try:
        value = json.loads(process_json or "{}").get(SETTING)
    except (ValueError, AttributeError):
        return False
    return str(value[0] if isinstance(value, list) and value else value) in ("1", "True", "true")


def without_setting(process_json: str) -> str:
    """Der Slicer selbst soll immer einen normalen Turm bauen."""
    return json.dumps({**json.loads(process_json), SETTING: "0"})


def take_project_setting(path: Path) -> bool:
    """Schaltet die Option in den Einstellungen einer 3MF aus und meldet, ob sie an war."""
    try:
        with zipfile.ZipFile(path) as source:
            if _PROJECT_SETTINGS not in source.namelist():
                return False
            text = source.read(_PROJECT_SETTINGS).decode("utf-8")
            if not requested(text):
                return False
            target = BytesIO()
            with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
                for info in source.infolist():
                    out.writestr(
                        info, without_setting(text) if info.filename == _PROJECT_SETTINGS else source.read(info)
                    )
    except (zipfile.BadZipFile, ValueError):
        return False
    path.write_bytes(target.getvalue())
    return True


def has_tower(text: str) -> bool:
    return f"; FEATURE: {_TOWER}" in text


def measure(text: str) -> Plate:
    """Fährt den G-Code nach und erfasst Umrisse und jeden Abstieg neben dem Modell."""
    try:
        head = Head(
            *(float(_setting(text, f"extruder_clearance_{k}")) for k in ("radius", "height_to_rod", "height_to_lid"))
        )
    except ValueError:
        head = Head(0, 0, 0)
    bed = _polygon(_setting(text, "printable_area"))
    if bed is None or min(head.radius, head.rod, head.lid) <= 0:
        raise LowTowerError("Das Druckerprofil nennt die Maße des Druckkopfs nicht.")
    if _setting(text, "print_sequence") == "by object":
        raise LowTowerError("Die Objekte werden nacheinander gedruckt.")

    x = y = z = top = built = low_z = 0.0
    layer_height = 0.2
    absolute = True
    feature = ""
    layers: dict[float, list[float]] = {}
    tower: list[float] | None = None
    low: list[float] | None = None  # Umriss des laufenden Abstiegs
    visits: list[Visit] = []

    def close_visit() -> None:
        nonlocal low
        if low is not None:
            obstacle = _union(_box(b) for height, b in layers.items() if height > low_z + _EPS)
            visits.append(Visit(low_z, top, _box(low), obstacle))
            low = None

    for line in text.split("\n"):
        code = line[:3]
        if code not in _MOVES:
            if line.startswith("; FEATURE: "):
                feature = line[11:].strip()
            elif line.startswith("; LAYER_HEIGHT: "):
                layer_height = float(line[16:])
            elif code == "G90":
                absolute = True
            elif code == "G91":
                absolute = False
            continue
        words = _words(line)
        if not absolute:
            x, y, z = x + words.get("X", 0), y + words.get("Y", 0), z + words.get("Z", 0)
            continue
        nx, ny, nz = words.get("X", x), words.get("Y", y), words.get("Z", z)
        prints = words.get("E", 0) > 0 and (nx != x or ny != y) and feature != ""
        if nz < top - _LOW:
            low_z = nz if low is None else min(low_z, nz)
            low = _extend(low, (x, y), (nx, ny))
            if prints and feature != _TOWER:
                raise LowTowerError("Der G-Code des Slicers hat einen unerwarteten Aufbau.")
        elif low is not None:
            low = _extend(low, (nx, ny))
            close_visit()
        if prints and feature == _TOWER:
            if not built - _EPS <= nz <= built + layer_height + _EPS:
                raise LowTowerError("Der Turm wäre nicht lückenlos aufgebaut.")
            built = max(built, nz)
            tower = _extend(tower, (x, y), (nx, ny))
        elif prints and feature != "Custom":
            layers[nz] = _extend(layers.get(nz), (x, y), (nx, ny))
            top = max(top, nz)
        x, y, z = nx, ny, nz
    close_visit()

    outlines = {height: _box(b) for height, b in layers.items()}
    return Plate(
        text,
        head,
        bed,
        _polygon(_setting(text, "bed_exclude_area")),
        _box(tower) if tower else None,
        _union(outlines.values()),
        visits,
        outlines,
    )


def _tower_layers(plate: Plate) -> dict[float, _TowerLayer]:
    """Findet je Druckhöhe die Abschnitte am Turm."""
    if plate.tower is None:
        raise LowTowerError("Es gibt keinen Spülturm.")
    box = _grow(plate.tower, 3.0)
    result: dict[float, _TowerLayer] = {}
    x = y = z = 0.0
    retracted = 0.0
    layer_height = 0.2
    feature = ""
    arrival: tuple[int, float] | None = None  # Zeile und Rückzug vor der Anfahrt
    section: float | None = None  # Druckhöhe des laufenden Abschnitts
    changing = False

    for index, line in enumerate(plate.text.split("\n")):
        if line[:3] not in _MOVES:
            if line.startswith("; FEATURE: "):
                feature = line[11:].strip()
            elif line.startswith("; LAYER_HEIGHT: "):
                layer_height = float(line[16:])
            elif line.startswith("; CP TOOLCHANGE START"):
                changing = True
            continue
        words = _words(line)
        nx, ny, nz = words.get("X", x), words.get("Y", y), words.get("Z", z)
        moves = nx != x or ny != y
        was_inside, is_inside = _within(box, x, y), _within(box, nx, ny)
        extrusion = words.get("E", 0.0)
        prints = extrusion > 0 and moves and feature != ""

        if section is not None and moves and not is_inside and not changing:
            if arrival is None or abs(retracted - arrival[1]) > 0.02:
                result[section].removable = False
            else:
                result[section].cuts.append((arrival[0], index, z))
            section = arrival = None
        if moves and is_inside and not was_inside and section is None:
            arrival = (index, retracted)
        if prints and feature == _TOWER:
            height = round(nz, 3)
            layer = result.setdefault(height, _TowerLayer(layer_height))
            layer.changes = layer.changes or changing
            section = height
        elif prints:
            section, changing = None, False
        if extrusion < 0:
            retracted += extrusion
        elif extrusion > 0 and not moves:
            retracted = min(0.0, retracted + extrusion)
        x, y, z = nx, ny, nz
    return result


def make_plan(layers: dict[float, _TowerLayer], max_drop: float) -> Plan:
    """Lässt leere Turmschichten weg, aber nur so viele, dass die Düse nie tiefer als ``max_drop`` muss."""
    changes = [z for z, layer in layers.items() if layer.changes]
    if not changes:
        raise LowTowerError("Es gibt keinen Filamentwechsel.")
    last = max(changes)
    order = sorted(layers)
    skipped, heights = set(), {}
    stacked = 0.0
    # Leere Schichten unten behalten: Dort ist der Turm noch auf Modellhöhe und kostet keine Abstiege.
    spare = sum(layers[z].height for z in order if not layers[z].changes and z != order[0]) - max_drop
    for z in order:
        layer = layers[z]
        # Die erste Schicht mit dem Rand hält den Turm auf der Platte.
        if z != order[0] and not layer.changes:
            if z > last or spare <= 0:
                skipped.add(z)
                continue
            spare -= layer.height
        stacked = z if not skipped else stacked + layer.height
        heights[z] = round(stacked, 3)
    if any(not layers[z].cuts or not layers[z].removable for z in skipped):
        raise LowTowerError("Der G-Code des Slicers hat einen unerwarteten Aufbau.")
    return Plan(frozenset(skipped), heights, len(skipped) / len(order))


def planned(plate: Plate, plan: Plan) -> Plate:
    """Dieselbe Platte mit den Abstiegen, die der Plan auslöst."""
    if plate.tower is None:
        raise LowTowerError("Es gibt keinen Spülturm.")
    path = _grow(plate.tower, 3.0)
    known = sorted(plate.layers)
    visits = []
    for top, z in plan.heights.items():
        if top - z > _LOW:
            taller = known[bisect_right(known, z + _EPS) : bisect_right(known, top + _EPS)]
            visits.append(Visit(z, top, path, _union(plate.layers[height] for height in taller)))
    return Plate(plate.text, plate.head, plate.bed, plate.excluded, plate.tower, plate.model, visits, plate.layers)


@dataclass
class Saving:
    seconds: float = 0.0
    filament_mm: dict[int, float] = field(default_factory=dict)


def lower(plate: Plate, layers: dict[float, _TowerLayer], plan: Plan) -> tuple[str, Saving]:
    """Schreibt den G-Code mit niedrigem Turm. Die Höhe wechselt nur senkrecht über dem Turm."""
    if plate.tower is None:
        raise LowTowerError("Es gibt keinen Spülturm.")
    box = _grow(plate.tower, 3.0)
    cuts = {start: (end, z) for height in plan.skipped for start, end, z in layers[height].cuts}
    out: list[str] = []
    progress: list[tuple[int, float]] = []  # Fortschrittszeilen und die bis dahin gesparte Zeit
    saving = Saving()
    x = y = z = 0.0
    speed = 36000.0
    tool = 0
    feature = ""
    lowered: float | None = None  # Druckhöhe, von der aus abgesenkt wurde
    z_line = -1  # letzte reine Höhenfahrt, solange die Düse seither nicht seitlich fuhr
    cut_end, cut_z = -1, 0.0

    for index, line in enumerate(plate.text.split("\n")):
        if index in cuts:
            cut_end, cut_z = cuts[index]
        if index == cut_end:
            # Lage und Rückzug sind hier dieselben wie vor dem Schnitt, nur Höhe und Tempo gehören nachgezogen.
            out += [f"G1 Z{cut_z:g} F36000", f"G1 F{speed:g}"]
            z_line = -1
        cutting = index < cut_end
        if line[:3] not in _MOVES:
            if line.startswith("; FEATURE: "):
                feature = line[11:].strip()
                if lowered is not None and feature != _TOWER:
                    out += [f"G1 Z{lowered:g} F36000", f"G1 F{speed:g}"]
                    lowered = None
                if cutting:
                    continue
            elif re.fullmatch(r"T\d{1,2}\s*", line):
                tool = int(line[1:])
            elif line.startswith("M73 P"):
                progress.append((len(out), saving.seconds))
            elif cutting and line.startswith(("; WIPE", "; CP ")):
                continue
            out.append(line)
            continue

        words = _words(line)
        nx, ny, nz = words.get("X", x), words.get("Y", y), words.get("Z", z)
        speed = words.get("F", speed)
        moves = nx != x or ny != y
        if cutting:
            distance = ((nx - x) ** 2 + (ny - y) ** 2 + (nz - z) ** 2) ** 0.5
            saving.seconds += (distance or abs(words.get("E", 0.0))) / max(speed / 60, 1.0)
            if moves and words.get("E", 0.0) > 0:
                saving.filament_mm[tool] = saving.filament_mm.get(tool, 0.0) + words["E"]
            x, y, z = nx, ny, nz
            continue

        inside = _within(box, x, y) and _within(box, nx, ny)
        if lowered is not None and ("Z" in words or not inside):
            out += [f"G1 Z{lowered:g} F36000", f"G1 F{speed:g}"]
            lowered, z_line = None, -1
        elif lowered is None and moves and inside and feature == _TOWER and "Z" not in words:
            target = plan.heights.get(round(z, 3))
            # Ohne Eintrag fährt der Drucker gerade angehoben zur Spülstelle.
            if target is not None and target < z - _EPS:
                if z_line >= 0:
                    out[z_line] = f"G1 Z{target:g} F36000"
                else:
                    out += [f"G1 Z{target:g} F36000", f"G1 F{speed:g}"]
                lowered = z
                saving.seconds -= 2 * (z - target) / 20
        if moves:
            z_line = -1
        elif words.keys() <= {"Z", "F"} and "Z" in words:
            z_line = len(out)
        out.append(line)
        x, y, z = nx, ny, nz

    total = _total_seconds(plate.text)
    if total:
        for position, saved in progress:
            match = re.match(r"M73 P(\d+) R(\d+)", out[position])
            if match:
                left = max(int(match.group(2)) * 60 - (saving.seconds - saved), 0)
                done = 100 - 100 * left / max(total - saving.seconds, 1)
                out[position] = f"M73 P{min(max(done, 0), 100):.0f} R{left / 60:.0f}"
    return _correct_summary("\n".join(out), total, saving), saving


_TIME = r"(?:(\d+)d\s*)?(?:(\d+)h\s*)?(?:(\d+)m\s*)?(?:(\d+)s)?"


def _seconds(parts: Iterable[str | None]) -> int:
    days, hours, minutes, seconds = (int(part or 0) for part in parts)
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def _total_seconds(text: str) -> int:
    match = re.search(rf"total estimated time:\s*{_TIME}", text)
    if not match:
        return 0
    return _seconds(match.groups())


def _duration(seconds: float) -> str:
    minutes, rest = divmod(max(int(seconds), 0), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes}m {rest}s" if hours else f"{minutes}m {rest}s"


def _correct_summary(text: str, total: int, saving: Saving) -> str:
    """Zieht Zeit und Verbrauch in den Kommentaren des Slicers nach."""
    used = re.search(r"^; filament used \[mm\]\s*=\s*([\d., ]+)", text, re.M)
    before = [float(v) for v in used.group(1).split(",") if v.strip()] if used else []
    factors = [1 - min(saving.filament_mm.get(i, 0.0) / v, 1.0) if v > 0 else 1.0 for i, v in enumerate(before)]

    def scale(match: re.Match[str]) -> str:
        values = [v.strip() for v in match.group(2).split(",")]
        if len(values) != len(factors):
            return match.group(0)
        return match.group(1) + ", ".join(f"{float(v) * f:.2f}" for v, f in zip(values, factors, strict=True))

    text = re.sub(
        r"^(; (?:filament used \[(?:mm|cm3|g)\]\s*=|total filament (?:length|volume|weight) \[[^\]]+\]\s*:)\s*)([\d., ]+)$",
        scale,
        text,
        flags=re.M,
    )
    if total:
        text = re.sub(
            rf"((?:model printing|total estimated) time:\s*){_TIME}",
            lambda m: m.group(1) + _duration(_seconds(m.groups()[1:]) - saving.seconds),
            text,
        )
    return text


def correct_result(path: Path, text: str) -> None:
    """Zieht ``result.json`` des Slicers nach; daraus kommen Druckzeit und Gewicht der Datei."""
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        grams = re.search(r"^; filament used \[g\]\s*=\s*([\d., ]+)", text, re.M)
        weights = [float(v) for v in grams.group(1).split(",") if v.strip()] if grams else []
        (sliced,) = data["sliced_plates"]
        sliced["total_predication"] = _total_seconds(text) or sliced["total_predication"]
        for item in sliced.get("filaments", []):
            number = int(item.get("id", -1))
            if 0 <= number < len(weights):
                item["total_used_g"] = weights[number]
        path.write_text(json.dumps(data), encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError):
        logger.debug("result.json nicht angepasst", exc_info=True)


def build(text: str, *, move_model: bool) -> tuple[str | None, Plate, Placement | None, str]:
    """Baut den niedrigen Turm.

    Liefert den fertigen G-Code, wenn er so sicher ist. Sonst ``None`` und, falls es einen gibt, einen besseren Platz
    für Turm und Modell; zuletzt der Grund für den Nutzer.
    """
    plate = measure(text)
    layers = _tower_layers(plate)
    reason = ""
    for limit in (plate.head.lid, plate.head.rod):
        plan = make_plan(layers, limit - 2 * _MARGIN)
        if plan.share < _WORTHWHILE:
            reason = reason or "Das Filament wechselt in zu vielen Schichten."
            continue
        candidate = planned(plate, plan)
        obstacle = problem(candidate)
        if obstacle is None:
            result, _saving = lower(plate, layers, plan)
            # Zählt allein: der fertige G-Code, noch einmal von vorn nachgefahren.
            check = measure(result)
            # Kleine Abstiege aus den Abläufen des Druckers standen schon im Original.
            own = {(v.z, v.top, v.path) for v in plate.visits}
            check.visits = [v for v in check.visits if (v.z, v.top, v.path) not in own]
            final = problem(check)
            if final:
                raise LowTowerError(final)
            return result, plate, None, ""
        reason = obstacle
        placement = find_placement(candidate, move_model=move_model)
        if placement is not None:
            return None, plate, placement, reason
    return None, plate, None, reason


def problem(plate: Plate, placement: Placement = Placement()) -> str | None:
    """Warum der Druckkopf beim Abstieg anstoßen könnte; ``None``, wenn überall genug Platz ist."""
    for visit in plate.visits:
        if visit.obstacle is None:
            continue
        drop = visit.top - visit.z
        if drop > plate.head.lid - _MARGIN:
            return f"Das Modell ist zu hoch: Neben dem Turm passt der Druckkopf nur {plate.head.lid:.0f} mm tief."
        gap_x, gap_y = _gaps(_shift(visit.path, placement.tower), _shift(visit.obstacle, placement.model))
        needed = plate.head.radius + _MARGIN
        # Ab dieser Tiefe ist auch die Querstange im Weg. Sie reicht über die ganze Breite, es zählt nur die Tiefe.
        distance = gap_y if drop > plate.head.rod - _MARGIN else (gap_x**2 + gap_y**2) ** 0.5
        if distance < needed:
            return f"Zwischen Turm und Modell sind {needed:.0f} mm Abstand nötig, dafür ist auf der Platte kein Platz."
    return None


def _inside(box: Box, plate: Plate) -> bool:
    bed = plate.bed
    if box[0] < bed[0] or box[1] < bed[1] or box[2] > bed[2] or box[3] > bed[3]:
        return False
    return plate.excluded is None or max(_gaps(box, plate.excluded)) > 0


def find_placement(plate: Plate, *, move_model: bool) -> Placement | None:
    """Sucht die kleinste Verschiebung, mit der der Druckkopf überall Platz hat."""
    if plate.tower is None or plate.model is None:
        return None
    needed = plate.head.radius + 2 * _MARGIN
    path = _union([plate.tower, *(v.path for v in plate.visits)])
    obstacle = _union(v.obstacle for v in plate.visits)
    if path is None or obstacle is None:
        return None
    bed, best = plate.bed, None
    corners = [
        (tx - ref_x, ty - ref_y)
        for tx, ref_x in ((bed[0] + _BED_MARGIN, path[0]), (bed[2] - _BED_MARGIN, path[2]))
        for ty, ref_y in ((bed[1] + _BED_MARGIN, path[1]), (bed[3] - _BED_MARGIN, path[3]))
    ]
    for tower in [(0.0, 0.0), *corners]:
        spot = _shift(path, tower)
        shifts = [(0.0, 0.0)]
        if move_model:
            shifts += [
                (0.0, spot[1] - needed - obstacle[3]),
                (0.0, spot[3] + needed - obstacle[1]),
                (spot[0] - needed - obstacle[2], 0.0),
                (spot[2] + needed - obstacle[0], 0.0),
            ]
        for model in shifts:
            candidate = Placement(model, tower)
            moved = _shift(plate.model, model)
            grown = (moved[0] - _MARGIN, moved[1] - _MARGIN, moved[2] + _MARGIN, moved[3] + _MARGIN)
            if (model != (0.0, 0.0) and not _inside(grown, plate)) or (
                tower != (0.0, 0.0) and not _inside(spot, plate)
            ):
                continue
            if max(_gaps(spot, moved)) <= _MARGIN or problem(plate, candidate):
                continue
            # Lieber den Turm versetzen als das Modell.
            cost = 10 * (abs(model[0]) + abs(model[1])) + abs(tower[0]) + abs(tower[1])
            if best is None or cost < best[0]:
                best = (cost, candidate)
    return best[1] if best else None


def move_tower(process_json: str, plate: Plate, placement: Placement, plate_number: int) -> str:
    """Trägt den neuen Platz des Turms in das Prozessprofil ein."""
    process = json.loads(process_json)
    for key, by in (("wipe_tower_x", placement.tower[0]), ("wipe_tower_y", placement.tower[1])):
        values = [float(v) for v in _setting(plate.text, key).split(",") if v.strip()] or [15.0]
        value = values[min(plate_number, len(values)) - 1] + by
        process[key] = [f"{value:.3f}"] * max(len(values), plate_number)
    return json.dumps(process)


def move_stl(data: bytes, plate: Plate, by: tuple[float, float]) -> bytes:
    """Legt eine STL an ihren neuen Platz. Der Slicer hatte sie zuvor in die Mitte der Platte gesetzt."""
    if len(data) < 84 or len(data) != 84 + 50 * struct.unpack_from("<I", data, 80)[0]:
        raise LowTowerError("Diese STL-Datei lässt sich nicht verschieben.")
    import numpy as np

    layout = np.dtype([("normal", "<f4", 3), ("points", "<f4", (3, 3)), ("extra", "<u2")])
    faces = np.frombuffer(data, dtype=layout, offset=84).copy()
    points = faces["points"].reshape(-1, 3)
    low, high = points.min(axis=0), points.max(axis=0)
    middle = ((plate.bed[0] + plate.bed[2]) / 2 + by[0], (plate.bed[1] + plate.bed[3]) / 2 + by[1])
    faces["points"][..., 0] += middle[0] - (low[0] + high[0]) / 2
    faces["points"][..., 1] += middle[1] - (low[1] + high[1]) / 2
    faces["points"][..., 2] -= low[2]
    # OrcaSlicer hält eine STL für Text, wenn die ersten Bytes nach dem Kopf alle unter 128 liegen; -0.0 enthält 0x80.
    # Die Normalen selbst rechnet er neu aus.
    faces["normal"][0] = -0.0
    return data[:84] + faces.tobytes()


def move_3mf(data: bytes, by: tuple[float, float]) -> bytes:
    """Verschiebt alle Objekte einer 3MF."""

    def item(match: re.Match[str]) -> str:
        tag = match.group(0)
        transform = re.search(r'transform="([^"]*)"', tag)
        if not transform:
            return re.sub(r"\s*/?>$", f' transform="1 0 0 0 1 0 0 0 1 {by[0]:.4f} {by[1]:.4f} 0"/>', tag)
        values = transform.group(1).split()
        if len(values) != 12:
            raise LowTowerError("Diese 3MF-Datei lässt sich nicht verschieben.")
        values[9], values[10] = f"{float(values[9]) + by[0]:.4f}", f"{float(values[10]) + by[1]:.4f}"
        return tag.replace(transform.group(0), f'transform="{" ".join(values)}"')

    target = BytesIO()
    with (
        zipfile.ZipFile(BytesIO(data)) as source,
        zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out,
    ):
        for info in source.infolist():
            content = source.read(info)
            if info.filename == "3D/3dmodel.model":
                content = re.sub(r"<item\b[^>]*/>", item, content.decode("utf-8")).encode("utf-8")
            out.writestr(info, content)
    return target.getvalue()


def slim(process_json: str) -> str:
    """Normaler Turm bis oben, aber so schmal wie die Filamentprofile erlauben."""
    process = json.loads(process_json)
    process[SETTING] = "0"
    try:
        volume = float(process.get("prime_volume") or 45)
    except (TypeError, ValueError):
        volume = 45.0
    process["prime_volume"] = f"{min(volume, SLIM_PRIME_VOLUME):g}"
    return json.dumps(process)


def store_outcome(path: Path, kind: str, reason: str = "") -> None:
    """Vermerkt in der Druckdatei, welcher Turm es geworden ist: ``low`` oder ``slim``."""
    with zipfile.ZipFile(path, "a", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(_OUTCOME_FILE, json.dumps({"kind": kind, "reason": reason}, ensure_ascii=False))


def raw_option_active(content: bytes) -> bool:
    """Ob ein fremder Slicer-Dienst die fehlerhafte Option des Slicers selbst benutzt hat (siehe Modulbeschreibung)."""
    try:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            for name in archive.namelist():
                if re.fullmatch(r"Metadata/plate_\d+\.gcode", name):
                    with archive.open(name) as gcode:
                        if f"; {SETTING} = 1".encode() in gcode.read(400_000):
                            return True
    except zipfile.BadZipFile:
        return f"; {SETTING} = 1".encode() in content
    return False


def read_outcome(content: bytes) -> dict[str, str] | None:
    try:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            data = json.loads(archive.read(_OUTCOME_FILE))
    except (KeyError, ValueError, zipfile.BadZipFile):
        return None
    return {"kind": str(data.get("kind")), "reason": str(data.get("reason") or "")} if isinstance(data, dict) else None
