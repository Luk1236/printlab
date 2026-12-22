"""Rest drucken: Nach einem Abbruch nur den fehlenden oberen Teil eines Modells drucken.

Der gedruckte G-Code nennt die Höhe jeder Schicht, der Drucker die letzte Schicht vor dem Abbruch. Geschnitten wird das
Originalmodell, denn eine geslicte Datei enthält das Netz meistens nicht mehr. Ob es so liegt wie beim Druck, prüft
:func:`matches_print` an den Außenwänden im G-Code: Ein gedrehtes oder skaliertes Modell würde an der falschen Stelle
getrennt.
"""

from __future__ import annotations

import io
import math
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from backend.app.services import model_maker
from backend.app.utils.zip_limits import read_member

# So viel muss über und unter dem Schnitt übrig bleiben.
MIN_PART_MM = 0.4
MAX_TRIANGLES = 3_000_000

# Stifte aus 1,75-mm-Filament: Das gedruckte Loch wird etwas enger als gezeichnet.
PIN_HOLE_MM = 2.1
PIN_DEPTH_MM = 6.0
PIN_WALL_MM = 1.6
TEMPLATE_MM = 2.0
_MAX_PIN_AREAS = 4

_LAYER = re.compile(r"^; Z_HEIGHT: *([\d.]+)", re.M)
_WORD = re.compile(r"([XYIJE])(-?\d*\.?\d+)")
_WALLS = {"Outer wall", "Overhang wall"}


class RemainderError(ValueError):
    """``code`` wählt den Text für die Oberfläche."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


# --- Der abgebrochene Druck ------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Layers:
    """Schichten des gedruckten G-Codes: Oberkante und Stelle im Text."""

    text: str
    heights: tuple[float, ...]
    offsets: tuple[int, ...]
    plate: int

    @property
    def top(self) -> float:
        return self.heights[-1]

    def printed_height(self, last_layer: int | None) -> float | None:
        """Oberkante der letzten fertigen Schicht; an ``last_layer`` hat der Drucker beim Abbruch noch gearbeitet."""
        if not last_layer or last_layer < 2 or last_layer > len(self.heights):
            return None
        return self.heights[last_layer - 2]

    def layer_at(self, height: float) -> int:
        """Nummer der Schicht (ab 1), deren Oberkante ``height`` am nächsten liegt."""
        return min(range(len(self.heights)), key=lambda i: abs(self.heights[i] - height)) + 1

    def wall_length(self, layer: int) -> tuple[float, float]:
        """Länge der Außenwände und der Überhangwände (dort zählen auch innere) einer Schicht."""
        end = self.offsets[layer] if layer < len(self.offsets) else len(self.text)
        totals = dict.fromkeys(_WALLS, 0.0)
        feature, x, y = "", None, None
        for line in self.text[self.offsets[layer - 1] : end].splitlines():
            if line.startswith("; FEATURE: "):
                feature = line[11:].strip()
            if line[:3] not in ("G0 ", "G1 ", "G2 ", "G3 "):
                continue
            words = {key: float(value) for key, value in _WORD.findall(line.split(";")[0])}
            nx, ny = words.get("X", x), words.get("Y", y)
            if feature in totals and words.get("E", 0) > 0 and None not in (x, y, nx, ny):
                totals[feature] += _path_length(line[1], x, y, nx, ny, words)
            x, y = nx, ny
        return totals["Outer wall"], totals["Overhang wall"]


def _path_length(kind: str, x: float, y: float, nx: float, ny: float, words: dict[str, float]) -> float:
    if kind not in "23":
        return math.hypot(nx - x, ny - y)
    i, j = words.get("I", 0.0), words.get("J", 0.0)
    start = math.atan2(-j, -i)
    turn = math.atan2(ny - y - j, nx - x - i) - start
    if kind == "2":
        turn = -turn
    # Start = Ende ist ein voller Kreis.
    turn = turn % (2 * math.pi) or 2 * math.pi
    return math.hypot(i, j) * turn


def read_layers(path: Path, plate: int | None = None) -> Layers:
    """Schichten aus einer ``.gcode`` oder ``.gcode.3mf``; ``plate`` wählt die gedruckte Platte."""
    try:
        if path.name.lower().endswith(".3mf"):
            with zipfile.ZipFile(path) as archive:
                names = sorted(n for n in archive.namelist() if re.fullmatch(r"Metadata/plate_\d+\.gcode", n))
                if not names:
                    raise RemainderError("no_gcode")
                wanted = f"Metadata/plate_{plate}.gcode"
                name = wanted if wanted in names else names[0]
                plate = int(re.search(r"\d+", name)[0])
                data = read_member(archive, name)
        else:
            data = path.read_bytes()
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        if isinstance(exc, RemainderError):
            raise
        raise RemainderError("no_gcode", str(exc)) from exc
    text = data.decode("utf-8", "replace")
    found = [(float(match[1]), match.start()) for match in _LAYER.finditer(text)]
    if len(found) < 2 or any(b[0] < a[0] for a, b in zip(found, found[1:], strict=False)):
        # Nacheinander gedruckte Teile fangen immer wieder unten an; dort gibt es keine gemeinsame Abbruchhöhe.
        raise RemainderError("by_object" if len(found) >= 2 else "no_gcode")
    return Layers(text, tuple(z for z, _ in found), tuple(offset for _, offset in found), plate or 1)


# --- Das Originalmodell ----------------------------------------------------------------------------------------------


def load_triangles(path: Path, plate: int = 1) -> np.ndarray:
    """Dreiecke (n, 3, 3) des Modells, Unterkante auf 0."""
    import trimesh

    from backend.app.services.plate_stl_export import extract_plate_stl_bytes

    try:
        data = path.read_bytes()
        if path.name.lower().endswith(".3mf"):
            try:
                data = extract_plate_stl_bytes(data, plate, printed_only=True)
            except ValueError:
                if plate == 1:
                    raise
                data = extract_plate_stl_bytes(data, 1, printed_only=True)
        mesh = trimesh.load(io.BytesIO(data), file_type="stl", process=False)
        triangles = np.array(mesh.triangles, dtype=np.float64)
    except Exception as exc:  # beschädigte oder fremde Datei: jede Ursache heißt hier dasselbe
        raise RemainderError("unreadable", str(exc)[:200]) from exc
    if not len(triangles) or not np.isfinite(triangles).all():
        raise RemainderError("unreadable")
    if len(triangles) > MAX_TRIANGLES:
        raise RemainderError("too_large")
    triangles[..., 2] -= triangles[..., 2].min()
    return triangles


def _crossings(triangles: np.ndarray, z: float) -> tuple[np.ndarray, np.ndarray]:
    """Dreiecke, die die Ebene kreuzen, so gedreht, dass Ecke 0 allein auf ihrer Seite liegt, und die Schnittpunkte."""
    above = triangles[..., 2] > z
    count = above.sum(axis=1)
    crossing = (count == 1) | (count == 2)
    part, side = triangles[crossing], above[crossing]
    alone = np.where(count[crossing] == 1, side.argmax(axis=1), (~side).argmax(axis=1))
    order = (alone[:, None] + np.arange(3)) % 3
    part = np.take_along_axis(part, order[..., None], axis=1)
    a, b, c = part[:, 0], part[:, 1], part[:, 2]
    ab = a + (b - a) * ((z - a[:, 2]) / (b[:, 2] - a[:, 2]))[:, None]
    ac = a + (c - a) * ((z - a[:, 2]) / (c[:, 2] - a[:, 2]))[:, None]
    return part, np.stack((ab, ac), axis=1)


def outline_length(triangles: np.ndarray, z: float) -> float:
    _, cuts = _crossings(triangles, z)
    return float(np.linalg.norm(cuts[:, 0] - cuts[:, 1], axis=1).sum())


def matches_print(triangles: np.ndarray, layers: Layers, height: float) -> bool:
    """Liegt das Modell so wie beim Druck? Vergleicht Gesamthöhe und Umriss in drei Schichten.

    Die Umrisslänge ändert sich nicht, wenn das Modell nur auf der Platte verschoben oder um Z gedreht wurde.
    """
    step = layers.heights[1] - layers.heights[0]
    if abs(triangles[..., 2].max() - layers.top) > max(2.5 * step, 0.5):
        return False
    layer = layers.layer_at(height)
    good = 0
    checks = sorted({max(2, layer), max(2, layer // 2), max(2, layer // 4)})
    for number in checks:
        outline = outline_length(triangles, layers.heights[number - 1] - step / 2 + 1e-4)
        outer, overhang = layers.wall_length(number)
        good += outer <= outline * 1.1 + 2 and outer + overhang >= outline * 0.8 - 5
    return good * 2 > len(checks)


# --- Schneiden -------------------------------------------------------------------------------------------------------


@dataclass
class Remainder:
    model: model_maker.Model
    template: model_maker.Model | None
    pins: int
    closed: bool


def _solid(triangles: np.ndarray):
    """Geschlossener Körper oder ``None``, wenn das Netz Löcher hat."""
    m = model_maker._m3d()
    vertices, index = np.unique(triangles.reshape(-1, 3).astype(np.float32), axis=0, return_inverse=True)
    faces = index.reshape(-1, 3)
    faces = faces[(faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])]
    mesh = m.Mesh(vertices, faces.astype(np.uint32))
    body = m.Manifold(mesh)
    if body.status() != m.Error.NoError:
        mesh.merge()
        body = m.Manifold(mesh)
    if body.status() != m.Error.NoError or body.is_empty() or body.volume() <= 0:
        return None
    return body


def _above(body, z: float):
    """Alles über ``z``.

    Mit einem Quader statt ``trim_by_plane``: Das lieferte mit manifold3d 3.5.5 falsche, oft leere Körper.
    """
    m = model_maker._m3d()
    x0, y0, _, x1, y1, z1 = body.bounding_box()
    block = m.Manifold.cube((x1 - x0 + 20, y1 - y0 + 20, z1 - z + 10)).translate((x0 - 10, y0 - 10, z))
    return body ^ block


def _pin_points(body, z: float) -> list[tuple[float, float]]:
    """Je Teilfläche zwei weit auseinanderliegende Stellen, an denen das Loch rundum Material hat."""
    room = None
    for depth in np.linspace(0.05, PIN_DEPTH_MM + PIN_WALL_MM, 5):
        area = body.slice(float(z + depth)).offset(-(PIN_HOLE_MM / 2 + PIN_WALL_MM), model_maker._m3d().JoinType.Round)
        room = area if room is None else room ^ area
    points: list[tuple[float, float]] = []
    if room is None or room.is_empty():
        return points
    for area in sorted(room.decompose(), key=lambda a: -a.area())[:_MAX_PIN_AREAS]:
        corners = np.concatenate(area.to_polygons())
        first = corners[np.linalg.norm(corners - corners.mean(axis=0), axis=1).argmax()]
        far = np.linalg.norm(corners - first, axis=1)
        points.append(tuple(map(float, first)))
        if far.max() >= 3 * PIN_HOLE_MM:
            points.append(tuple(map(float, corners[far.argmax()])))
    return points


def _clip(triangles: np.ndarray, z: float) -> np.ndarray:
    """Dreiecke über ``z``, unten offen. Für Netze mit Löchern; der Slicer füllt Schicht für Schicht den Umriss."""
    keep = triangles[(triangles[..., 2] >= z).all(axis=1) & (triangles[..., 2] > z).any(axis=1)]
    part, cuts = _crossings(triangles, z)
    ab, ac = cuts[:, 0], cuts[:, 1]
    single = part[:, 0, 2] > z
    tip = np.stack((part[:, 0], ab, ac), axis=1)[single]
    b, c, ab, ac = part[~single, 1], part[~single, 2], ab[~single], ac[~single]
    return np.concatenate((keep, tip, np.stack((ab, b, c), axis=1), np.stack((ab, c, ac), axis=1)))


def cut(triangles: np.ndarray, height: float, *, pins: bool = False) -> Remainder:
    """Der Teil über ``height`` (mm ab Platte), auf Wunsch mit Stiftlöchern und passender Bohrschablone."""
    top = float(triangles[..., 2].max())
    if not MIN_PART_MM <= height <= top - MIN_PART_MM:
        raise RemainderError("height", f"{MIN_PART_MM:g} – {top - MIN_PART_MM:.1f}")
    body = _solid(triangles)
    try:
        if body is None:
            return Remainder(model_maker.finish_triangles(_clip(triangles, height)), None, 0, False)
        rest = _above(body, height)
        template, points = None, _pin_points(body, height) if pins else []
        if points:
            m = model_maker._m3d()
            hole = model_maker._cylinder(PIN_HOLE_MM, PIN_DEPTH_MM + 1)
            holes = m.Manifold.batch_boolean([hole.translate((x, y, height - 1)) for x, y in points], m.OpType.Add)
            rest -= holes
            # Die Schablone hat den Umriss der Trennfläche und zeigt, wo der gedruckte Teil gebohrt wird.
            sheet = body.slice(height + 0.05).extrude(TEMPLATE_MM)
            template = model_maker.finish(sheet - holes.translate((0, 0, 1 - height - PIN_DEPTH_MM / 2)))
        return Remainder(model_maker.finish(rest), template, len(points), True)
    except model_maker.ModelMakerError as exc:
        raise RemainderError("size" if exc.code == "size" else "empty", exc.detail) from exc
