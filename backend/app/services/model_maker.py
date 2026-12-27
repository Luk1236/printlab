"""Modell-Werkstatt: druckbare Teile aus Maßen oder aus einer geprüften Bauliste erzeugen (STL).

Zwei Wege führen zum Modell: Generatoren mit festen Maßen (``GENERATORS``) und eine Bauliste aus Grundkörpern
(``build_parts``), wie sie das Sprachmodell liefert. Das Modell schreibt nur Daten, nie Code: Jeder Wert läuft durch
``clean_params`` bzw. ``clean_parts``, gerechnet wird mit manifold3d. Das Ergebnis ist damit immer ein geschlossener
Körper.
"""

from __future__ import annotations

import math
import struct
import threading
from dataclasses import dataclass
from typing import Any

import numpy as np

# Regelgewinde nach ISO: Steigung, Schlüsselweite, Kopfhöhe, Mutterhöhe, Scheibe (innen, außen, Dicke).
METRIC: dict[str, tuple[float, ...]] = {
    "M3": (0.5, 5.5, 2, 2.4, 3.2, 7, 0.5),
    "M4": (0.7, 7, 2.8, 3.2, 4.3, 9, 0.8),
    "M5": (0.8, 8, 3.5, 4.7, 5.3, 10, 1),
    "M6": (1, 10, 4, 5.2, 6.4, 12, 1.6),
    "M8": (1.25, 13, 5.3, 6.8, 8.4, 16, 1.6),
    "M10": (1.5, 16, 6.4, 8.4, 10.5, 20, 2),
    "M12": (1.75, 18, 7.5, 10.8, 13, 24, 2.5),
    "M16": (2, 24, 10, 14.8, 17, 30, 3),
    "M20": (2.5, 30, 12.5, 18, 21, 37, 3),
    "M24": (3, 36, 15, 21.5, 25, 44, 4),
    "M30": (3.5, 46, 18.7, 25.6, 31, 56, 4),
}
MAX_PARTS = 40
MAX_MM = 500.0
MAX_TEXT = 40
_SEGMENTS = 64
_FONT_LOCK = threading.Lock()


class ModelMakerError(ValueError):
    """``code`` wählt den Text für die Oberfläche, ``detail`` nennt die betroffene Stelle."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def _num(key: str, default: float, low: float, high: float, step: float = 1) -> dict[str, Any]:
    return {"key": key, "type": "number", "default": default, "min": low, "max": high, "step": step}


def _size(default: str = "M8") -> dict[str, Any]:
    return {"key": "size", "type": "choice", "default": default, "options": list(METRIC)}


def _flag(key: str, default: bool) -> dict[str, Any]:
    return {"key": key, "type": "bool", "default": default}


GENERATORS: dict[str, list[dict[str, Any]]] = {
    "bolt": [_size(), _num("length", 30, 5, 120), _num("clearance", 0.2, 0, 1, 0.05)],
    "nut": [_size(), _num("clearance", 0.2, 0, 1, 0.05)],
    "washer": [_size()],
    "spacer": [
        _num("outer", 12, 2, 200, 0.5),
        _num("inner", 5, 0, 190, 0.1),
        _num("height", 10, 0.4, 300, 0.2),
    ],
    "box": [
        _num("width", 80, 5, 300),
        _num("depth", 60, 5, 300),
        _num("height", 40, 3, 300),
        _num("wall", 2, 0.8, 10, 0.2),
        _flag("lid", True),
    ],
    "sign": [
        {"key": "text", "type": "text", "default": "PrintLab", "max": MAX_TEXT},
        _num("letter_height", 12, 4, 100),
        _num("thickness", 2, 0.6, 20, 0.2),
        _num("relief", 1, 0.2, 10, 0.2),
        _flag("hole", True),
    ],
    "hook": [
        _num("depth", 35, 10, 150),
        _num("height", 60, 25, 200),
        _num("width", 20, 8, 100),
        _num("thickness", 5, 2, 20, 0.5),
        _num("screw", 4.5, 2, 12, 0.1),
    ],
    "bracket": [
        _num("leg_a", 50, 15, 250),
        _num("leg_b", 50, 15, 250),
        _num("width", 25, 8, 150),
        _num("thickness", 4, 2, 20, 0.5),
        _num("screw", 4.5, 2, 12, 0.1),
    ],
}


@dataclass
class Model:
    stl: bytes
    size: tuple[float, float, float]
    volume_cm3: float
    pieces: int
    triangles: int


def _number(value: Any, low: float, high: float, where: str) -> float:
    if isinstance(value, bool):
        raise ModelMakerError("value", where)
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ModelMakerError("value", where) from exc
    if not math.isfinite(number) or not low <= number <= high:
        raise ModelMakerError("range", f"{where}: {low:g} – {high:g}")
    return number


def _text(value: Any, where: str) -> str:
    text = " ".join(str(value if value is not None else "").split())
    if not text or len(text) > MAX_TEXT:
        raise ModelMakerError("text", where)
    return text


def clean_params(generator: str, params: dict[str, Any]) -> dict[str, Any]:
    """Unbekanntes fällt weg, Fehlendes bekommt den Standardwert, Falsches ist ein Fehler."""
    if generator not in GENERATORS:
        raise ModelMakerError("generator", str(generator)[:40])
    clean: dict[str, Any] = {}
    for field in GENERATORS[generator]:
        key, value = field["key"], params.get(field["key"])
        if value is None:
            clean[key] = field["default"]
        elif field["type"] == "number":
            clean[key] = _number(value, field["min"], field["max"], key)
        elif field["type"] == "choice":
            if value not in field["options"]:
                raise ModelMakerError("value", key)
            clean[key] = value
        elif field["type"] == "bool":
            if not isinstance(value, bool):
                raise ModelMakerError("value", key)
            clean[key] = value
        else:
            clean[key] = _text(value, key)
    return clean


# --- Grundkörper -----------------------------------------------------------------------------------------------------


def _m3d():
    try:
        import manifold3d
    except ImportError as exc:
        raise ModelMakerError("library", "manifold3d") from exc
    return manifold3d


def _place(body, rot: tuple[float, ...] | list[float], pos: tuple[float, ...] | list[float]):
    """Erst um X, Y, Z drehen (Grad), dann verschieben.

    Mit eigener Matrix statt ``Manifold.rotate``: Das lieferte mit manifold3d 3.5.5 falsche Körper (ein um 30°
    gedrehter Würfel hatte das doppelte Volumen).
    """
    matrix = np.eye(3)
    for axis, degrees in enumerate(rot):
        c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
        turn = np.eye(3)
        i, j = (axis + 1) % 3, (axis + 2) % 3
        turn[i, i], turn[i, j], turn[j, i], turn[j, j] = c, -s, s, c
        matrix = turn @ matrix
    return body.transform(np.column_stack((matrix, pos)))


def _circle(radius: float, corners: int = _SEGMENTS):
    """Regelmäßiges Vieleck mit der ersten Ecke auf der X-Achse.

    Mit eigenen Punkten statt ``Manifold.cylinder`` und ``CrossSection.circle``: manifold3d 3.5 rechnet den Sinus von
    0° mit x64-Python auf ARM-Windows falsch (``remquo`` setzt dort den Quotienten nicht). ``Manifold.cylinder`` legte
    die erste Ecke dadurch auf (r, r). Das Volumen blieb richtig.
    """
    angle = 2 * math.pi * np.arange(corners) / corners
    m = _m3d()
    return m.CrossSection([radius * np.column_stack((np.cos(angle), np.sin(angle)))], m.FillRule.NonZero)


def _cylinder(d: float, h: float, d_top: float | None = None):
    scale = 1.0 if d_top is None else d_top / d
    return _circle(d / 2).extrude(h, scale_top=(scale, scale))


def _hexagon(across_flats: float, h: float):
    # Sechseck über Eck: der Umkreis ist um 1/cos(30°) größer als die halbe Schlüsselweite.
    return _circle(across_flats / 2 / math.cos(math.pi / 6), 6).extrude(h)


def _rounded_plate(w: float, d: float, h: float, radius: float):
    m = _m3d()
    radius = min(radius, w / 2 - 0.01, d / 2 - 0.01)
    if radius <= 0.05:
        return m.Manifold.cube((w, d, h)).translate((-w / 2, -d / 2, 0))
    corners = [
        _circle(radius).translate((x * (w / 2 - radius), y * (d / 2 - radius))) for x in (-1, 1) for y in (-1, 1)
    ]
    return m.CrossSection.batch_hull(corners).extrude(h)


def _prism(points: list[tuple[float, float]], h: float):
    m = _m3d()
    return m.CrossSection([np.array(points, dtype=np.float64)], m.FillRule.NonZero).extrude(h)


def _letters(text: str, height: float):
    """Fette Buchstaben als Fläche, ``height`` ist die Höhe eines Großbuchstabens; mittig um den Ursprung."""
    from matplotlib.font_manager import FontProperties, findfont, get_font
    from matplotlib.textpath import TextPath

    m = _m3d()
    font = FontProperties(family="DejaVu Sans", weight="bold")
    with _FONT_LOCK:
        face = get_font(findfont(font))
        missing = [c for c in text if not c.isspace() and not face.get_char_index(ord(c))]
        if missing:
            raise ModelMakerError("glyph", "".join(dict.fromkeys(missing)))
        cap = TextPath((0, 0), "H", size=100, prop=font).get_extents().height
        # ``$`` würde matplotlib sonst als Formel lesen.
        path = TextPath((0, 0), text.replace("$", r"\$"), size=100, prop=font)
        polygons = [p[:-1] for p in path.to_polygons() if len(p) > 3]
    if not polygons:
        raise ModelMakerError("text", "text")
    area = m.CrossSection([np.asarray(p, dtype=np.float64) for p in polygons], m.FillRule.NonZero)
    scale = height / cap
    x0, y0, x1, y1 = area.bounds()
    return area.translate((-(x0 + x1) / 2, -(y0 + y1) / 2)).scale((scale, scale))


def _thread(d: float, pitch: float, length: float, tip: float = 0.0, flare: float | None = None):
    """Rechtsgewinde nach ISO-Grundprofil als Raster aus Winkel und Höhe.

    Der Radius hängt nur von der Lage im Gang ab. Ein solches Raster kann sich nicht selbst schneiden, anders als ein
    verdreht hochgezogener Querschnitt; auf ihn wären spätere Schnitte nicht verlässlich. ``n`` ist ein Vielfaches von
    16, damit die Kanten des Profils genau auf Rasterpunkten liegen. ``tip`` ist die Höhe der 45°-Fase am Ende.
    ``flare`` weitet beide Enden trichterförmig auf (für Muttern) und nennt den Überstand über das Werkstück.
    """
    m = _m3d()
    turns = length / pitch
    n = 16 if turns > 60 else 32 if d <= 12 else 48
    rows = np.append(np.arange(0, length - pitch / n / 2, pitch / n), length)
    column = np.arange(n)
    share = (rows[:, None] / pitch - column[None, :] / n) % 1.0
    # Anteile einer Steigung: Spitze 1/8, Flanke 5/16, Grund 1/4, Flanke 5/16.
    radius = d / 2 - 0.54127 * pitch * np.interp(share, [0, 1 / 16, 6 / 16, 10 / 16, 15 / 16, 1], [0, 0, 1, 1, 0, 0])
    if tip:
        radius = np.minimum(radius, d / 2 - np.maximum(0, rows - (length - tip))[:, None])
    if flare is not None:
        inside = np.maximum(0, np.minimum(rows, length - rows) - flare)
        radius = np.maximum(radius, d / 2 + 0.1 - inside[:, None])
    angle = 2 * math.pi * column / n
    grid = np.stack((radius * np.cos(angle), radius * np.sin(angle), np.repeat(rows[:, None], n, axis=1)), axis=-1)
    vertices = np.vstack((grid.reshape(-1, 3), [[0, 0, 0], [0, 0, length]]))
    row = np.arange(len(rows) - 1)[:, None] * n
    a, b = row + column, row + (column + 1) % n
    # Die Diagonale a → e folgt dem Gewindegang, so bleibt die Spitze eine glatte Linie.
    c, e = a + n, b + n
    bottom, top = len(vertices) - 2, len(vertices) - 1
    last = (len(rows) - 1) * n
    following = (column + 1) % n
    faces = np.vstack(
        (
            np.stack((a, b, e), axis=-1).reshape(-1, 3),
            np.stack((a, e, c), axis=-1).reshape(-1, 3),
            np.column_stack((np.full(n, bottom), following, column)),
            np.column_stack((np.full(n, top), last + column, last + following)),
        )
    )
    return m.Manifold(m.Mesh(vertices.astype(np.float32), faces.astype(np.uint32)))


# --- Generatoren -----------------------------------------------------------------------------------------------------


def _bolt(p: dict[str, Any]):
    d = float(p["size"][1:])
    pitch, flats, head = METRIC[p["size"]][:3]
    outer, length = d - p["clearance"], p["length"]
    # Der Schaft beginnt im Kopf, damit beide sicher ein Körper sind.
    sunk = head / 2
    shaft = _thread(outer, pitch, length + sunk, min(pitch, length / 2)).translate((0, 0, head - sunk))
    return _hexagon(flats, head) + shaft


def _nut(p: dict[str, Any]):
    d = float(p["size"][1:]) + p["clearance"]
    pitch, flats, _head, height = METRIC[p["size"]][:4]
    # Der Trichter an beiden Enden hilft beim Ansetzen und gleicht eine breitgedrückte erste Schicht aus.
    return _hexagon(flats, height) - _thread(d, pitch, height + 2, flare=1.0).translate((0, 0, -1))


def _washer(p: dict[str, Any]):
    inner, outer, thickness = METRIC[p["size"]][4:7]
    return _spacer({"outer": outer, "inner": inner, "height": thickness})


def _spacer(p: dict[str, Any]):
    if p["inner"] > p["outer"] - 0.8:
        raise ModelMakerError("wall", "inner < outer")
    body = _cylinder(p["outer"], p["height"])
    return body - _cylinder(p["inner"], p["height"] + 2).translate((0, 0, -1)) if p["inner"] > 0 else body


def _box(p: dict[str, Any]):
    w, d, h, wall = p["width"], p["depth"], p["height"], p["wall"]
    outer_w, outer_d = w + 2 * wall, d + 2 * wall
    box = _rounded_plate(outer_w, outer_d, h + wall, 3 + wall)
    box -= _rounded_plate(w, d, h + 1, 3).translate((0, 0, wall))
    if not p["lid"]:
        return box
    # Der Deckel liegt mit dem Rand nach oben daneben; 0,2 mm Luft je Seite.
    gap, rim = 0.4, min(4.0, h / 2)
    lid = _rounded_plate(outer_w, outer_d, wall, 3 + wall)
    lid += _rounded_plate(w - gap, d - gap, wall + rim, 2.8)
    if min(w, d) > 6 * wall:
        lid -= _rounded_plate(w - gap - 2 * wall, d - gap - 2 * wall, rim + 1, 1.5).translate((0, 0, wall))
    return box + lid.translate((outer_w + 8, 0, 0))


def _sign(p: dict[str, Any]):
    height, base = p["letter_height"], p["thickness"]
    letters = _letters(p["text"], height)
    x0, y0, x1, y1 = letters.bounds()
    margin = max(2.0, height * 0.35)
    hole = max(3.5, height * 0.3) if p["hole"] else 0.0
    extra = hole + margin if hole else 0.0
    w, d = x1 - x0 + 2 * margin + extra, y1 - y0 + 2 * margin
    if hole:
        d = max(d, hole + 2 * margin)
    if max(w, d) > MAX_MM:
        raise ModelMakerError("size", f"{w:.0f} mm")
    plate = _rounded_plate(w, d, base, margin)
    # Der Text steckt 0,2 mm in der Platte, damit beides ein Körper wird.
    text = letters.extrude(p["relief"] + 0.2).translate((extra / 2, 0, base - 0.2))
    model = plate + text
    if hole:
        model -= _cylinder(hole, base + 2).translate((-w / 2 + margin + hole / 2, 0, -1))
    return model


def _drill(d: float, length: float, x: float, y: float, z: float, along: str):
    return _place(_cylinder(d, length), (0, 90, 0) if along == "x" else (-90, 0, 0), (x, y, z))


def _check_screw(p: dict[str, Any]) -> None:
    if p["screw"] > p["width"] - 4:
        raise ModelMakerError("wall", "screw < width - 4 mm")


def _hook(p: dict[str, Any]):
    """Wandhaken als liegendes Profil: So laufen die Lagen längs durch den Arm, gedruckt wird ohne Stützen."""
    _check_screw(p)
    depth, height, t, screw = p["depth"], p["height"], p["thickness"], p["screw"]
    lip = min(height * 0.35, depth * 0.6) + t
    free = height - lip - t
    if free < 2 * screw + 6:
        raise ModelMakerError("wall", "height")
    outline = [(0, 0), (t + depth, 0), (t + depth, lip), (depth, lip), (depth, t), (t, t), (t, height), (0, height)]
    body = _prism(outline, p["width"])
    brace = min(depth, lip) * 0.4
    body += _prism([(t - 0.1, t - 0.1), (t + brace, t - 0.1), (t - 0.1, t + brace)], p["width"])
    for y in (height - screw - 2, lip + t + screw / 2):
        body -= _drill(screw, t + 2, -1, y, p["width"] / 2, "x")
    return body


def _bracket(p: dict[str, Any]):
    _check_screw(p)
    a, b, t, screw = p["leg_a"], p["leg_b"], p["thickness"], p["screw"]
    if min(a, b) < 2 * t + 2 * screw:
        raise ModelMakerError("wall", "leg_a, leg_b")
    body = _prism([(0, 0), (a, 0), (a, t), (t, t), (t, b), (0, b)], p["width"])
    # Rippe in der Mitte nur, wenn daneben noch der Schraubenkopf Platz hat; sonst kleine Kehle.
    brace = min(a, b) * 0.25
    body += _prism([(t - 0.1, t - 0.1), (t + brace, t - 0.1), (t - 0.1, t + brace)], p["width"])
    middle = p["width"] / 2
    body -= _drill(screw, t + 2, (a + t + brace) / 2, -1, middle, "y")
    body -= _drill(screw, t + 2, -1, (b + t + brace) / 2, middle, "x")
    return body


_BUILDERS = {
    "bolt": _bolt,
    "nut": _nut,
    "washer": _washer,
    "spacer": _spacer,
    "box": _box,
    "sign": _sign,
    "hook": _hook,
    "bracket": _bracket,
}


def build_generator(generator: str, params: dict[str, Any]) -> Model:
    clean = clean_params(generator, params)
    return finish(_BUILDERS[generator](clean))


# --- Bauliste --------------------------------------------------------------------------------------------------------

# Maße je Grundkörper; ``pos`` ist immer Mitte in X/Y und Unterkante in Z.
SHAPES: dict[str, tuple[str, ...]] = {
    "box": ("x", "y", "z"),
    "cylinder": ("d", "h"),
    "cone": ("d", "d_top", "h"),
    "sphere": ("d",),
    "hex": ("s", "h"),
    "text": ("size", "h"),
}


def _triple(value: Any, low: float, high: float, where: str) -> list[float]:
    if value is None:
        return [0.0, 0.0, 0.0]
    if not isinstance(value, list) or len(value) != 3:
        raise ModelMakerError("value", where)
    return [_number(v, low, high, where) for v in value]


def clean_parts(parts: Any) -> list[dict[str, Any]]:
    """Bauliste prüfen: nur bekannte Körper, Maße in Grenzen, mindestens ein Körper, der Material hinzufügt."""
    if not isinstance(parts, list) or not parts:
        raise ModelMakerError("parts")
    if len(parts) > MAX_PARTS:
        raise ModelMakerError("too_many", str(MAX_PARTS))
    clean = []
    for number, part in enumerate(parts, 1):
        if not isinstance(part, dict) or part.get("shape") not in SHAPES:
            raise ModelMakerError("shape", f"#{number}")
        op = part.get("op", "add")
        if op not in ("add", "cut"):
            raise ModelMakerError("value", f"#{number} op")
        entry: dict[str, Any] = {"op": op, "shape": part["shape"]}
        for key in SHAPES[part["shape"]]:
            low = 0.0 if key == "d_top" else 0.1
            entry[key] = _number(part.get(key), low, MAX_MM, f"#{number} {key}")
        if part["shape"] == "text":
            entry["text"] = _text(part.get("text"), f"#{number} text")
        entry["pos"] = _triple(part.get("pos"), -MAX_MM, MAX_MM, f"#{number} pos")
        entry["rot"] = _triple(part.get("rot"), -360, 360, f"#{number} rot")
        clean.append(entry)
    if all(p["op"] == "cut" for p in clean):
        raise ModelMakerError("parts")
    return clean


def _solid(part: dict[str, Any]):
    shape = part["shape"]
    if shape == "box":
        body = _rounded_plate(part["x"], part["y"], part["z"], 0)
    elif shape == "cylinder":
        body = _cylinder(part["d"], part["h"])
    elif shape == "cone":
        body = _cylinder(part["d"], part["h"], part["d_top"])
    elif shape == "sphere":
        body = _m3d().Manifold.sphere(part["d"] / 2, _SEGMENTS).translate((0, 0, part["d"] / 2))
    elif shape == "hex":
        body = _hexagon(part["s"], part["h"])
    else:
        body = _letters(part["text"], part["size"]).extrude(part["h"])
    return _place(body, part["rot"], part["pos"])


def build_parts(parts: Any) -> Model:
    """Erst alles Hinzugefügte vereinen, dann alles Abgezogene abziehen (unabhängig von der Reihenfolge)."""
    m = _m3d()
    clean = clean_parts(parts)
    solid = m.Manifold.batch_boolean([_solid(p) for p in clean if p["op"] == "add"], m.OpType.Add)
    cuts = [_solid(p) for p in clean if p["op"] == "cut"]
    if cuts:
        solid -= m.Manifold.batch_boolean(cuts, m.OpType.Add)
    return finish(solid)


def mesh_arrays(body) -> tuple[np.ndarray, np.ndarray]:
    """Punkte und Dreiecke; gleiche Punkte sind zusammengelegt, entartete Dreiecke fallen weg."""
    mesh = body.simplify(0.002).to_mesh()
    vertices, index = np.unique(np.asarray(mesh.vert_properties, dtype="<f4")[:, :3], axis=0, return_inverse=True)
    faces = index.reshape(-1)[np.asarray(mesh.tri_verts)]
    distinct = (faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])
    return vertices, faces[distinct]


def finish(body) -> Model:
    """Auf die Platte stellen, mittig ausrichten, als binäre STL ausgeben."""
    if body.is_empty() or body.volume() < 0.5:
        raise ModelMakerError("empty")
    x0, y0, z0, x1, y1, z1 = body.bounding_box()
    size = (x1 - x0, y1 - y0, z1 - z0)
    if max(size) > MAX_MM * 1.5:
        raise ModelMakerError("size", f"{max(size):.0f} mm")
    body = body.translate((-(x0 + x1) / 2, -(y0 + y1) / 2, -z0))
    vertices, faces = mesh_arrays(body)
    return Model(
        stl=stl_bytes(vertices[faces]),
        size=tuple(round(v, 1) for v in size),
        volume_cm3=round(body.volume() / 1000, 2),
        pieces=len(body.decompose()),
        triangles=len(faces),
    )


def finish_triangles(corners: np.ndarray) -> Model:
    """Wie :func:`finish` für ein Netz, das kein geschlossener Körper ist; ein Volumen gibt es dann nicht."""
    if not len(corners):
        raise ModelMakerError("empty")
    low, high = corners.min(axis=(0, 1)), corners.max(axis=(0, 1))
    if max(high - low) > MAX_MM * 1.5:
        raise ModelMakerError("size", f"{max(high - low):.0f} mm")
    corners = (corners - [*(low + high)[:2] / 2, low[2]]).astype("<f4")
    return Model(stl_bytes(corners), tuple(round(float(v), 1) for v in high - low), 0.0, 1, len(corners))


def stl_bytes(corners: np.ndarray) -> bytes:
    """Dreiecke (n, 3, 3) als binäre STL."""
    normals = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    lengths = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.divide(normals, lengths, out=np.zeros_like(normals), where=lengths > 0)
    records = np.zeros(len(corners), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    records["n"], records["v"] = normals, corners
    # OrcaSlicer hält eine binäre STL für Text, wenn die ersten Bytes nach dem Kopf alle unter 128 liegen.
    records["n"][:1][records["n"][:1] == 0] = -0.0
    return b"PrintLab Modell-Werkstatt".ljust(80, b" ") + struct.pack("<I", len(corners)) + records.tobytes()
