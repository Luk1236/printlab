"""Die vier Kalibrierdrucke als fertige 3MF: Temperaturturm, erste Schicht, Testblock und Glätten.

Die Modelle entstehen hier im Code. Die bekannten Vorlagen von MakerWorld dürfen nicht weitergegeben werden, und zum
Holen bräuchte man dort ein Konto. Beim Fluss der ersten Schicht und beim Glätten ist jedes Feld ein eigenes Objekt
mit eigenen Slicer-Werten, der Wert steht als Zahl auf dem Feld.

Alles liegt um (90, 90) und bleibt unter 120 mm Kantenlänge. So passt es auch auf 180er-Platten; auf größere Betten
rückt der Slicer es selbst in die Mitte.
"""

from __future__ import annotations

import io
import json
import math
import zipfile
from dataclasses import dataclass, field
from typing import Any
from xml.sax.saxutils import escape, quoteattr

from backend.app.services import model_maker as maker
from backend.app.services.slice_calibration import (
    MARKER,
    TOWER_BASE_MM,
    TOWER_RANGES,
    TOWER_STEP_C,
    TOWER_STEP_MM,
)

FIRST_LAYER_FLOWS = (0.88, 0.91, 0.94, 0.97, 1.0, 1.03, 1.06, 1.09, 1.12)
IRONING_FLOWS = (10, 15, 20, 25)
IRONING_SPEEDS = (20, 40, 60, 80)
OVERHANG_ANGLES = (20, 25, 30, 35, 40, 45, 50)
BRIDGES_MM = (10, 20, 30)
HOLES_MM = (4, 5, 6, 8, 10)

NAMES = {
    "temperature": "Temperaturturm",
    "first_layer": "Fluss der ersten Schicht",
    "block": "Testblock",
    "ironing": "Glätten",
}
_CENTER_MM = 90.0
# Ohne Druckbett und Düse stürzt der Slicer beim Einlesen ab. Gedruckt wird mit den Profilen aus dem Slice-Fenster;
# das kleinste Bett steht hier, weil die Lage des Objekts dazu passt.
_PROJECT = {
    "from": "project",
    "name": "project_settings",
    "version": "02.00.00.00",
    "printer_settings_id": "Bambu Lab A1 mini 0.4 nozzle",
    "print_settings_id": "0.20mm Standard @BBL A1M",
    "filament_settings_id": ["Bambu PLA Basic @BBL A1M"],
    "filament_colour": ["#FFFFFF"],
    "filament_type": ["PLA"],
    "different_settings_to_system": ["", "", ""],
    "inherits_group": ["", "", ""],
    "printer_model": "Bambu Lab A1 mini",
    "printer_variant": "0.4",
    "nozzle_diameter": ["0.4"],
    "printable_area": ["0x0", "180x0", "180x180", "0x180"],
    "printable_height": "180",
}


@dataclass
class Part:
    name: str
    body: Any
    settings: dict[str, str] = field(default_factory=dict)


def _bar(x: float, y: float, z: float, w: float, d: float, h: float):
    """Quader ab der Ecke (x, y, z)."""
    return maker._m3d().Manifold.cube((w, d, h)).translate((x, y, z))


def _label(text: str, height: float, thickness: float):
    return maker._letters(text, height).extrude(thickness)


def _engrave(text: str, height: float, x: float, y: float, z: float):
    """Schrift zum Abziehen, 0,6 mm tief in der Vorderseite (y = Ebene der Fläche), lesbar von vorn."""
    return maker._place(_label(text, height, 1.6), (90, 0, 0), (x, y + 0.6, z))


def _side(points: list[tuple[float, float]], x: float, width: float):
    """Profil in Y/Z, ab ``x`` in X-Richtung ausgezogen."""
    # Drehung um X, dann Z: Profil-X → Y, Profil-Y → Z, Höhe → X.
    return maker._place(maker._prism(points, width), (90, 0, 90), (x, 0, 0))


def tower_steps(material: str) -> list[int]:
    start, end = TOWER_RANGES[material]
    return list(range(start, end - 1, -TOWER_STEP_C))


def _tower(material: str) -> list[Part]:
    """Je Stufe zwei Säulen (Fäden), eine 30-mm-Brücke, ein 45°-Überhang und die Temperatur auf der Vorderseite."""
    solids = [_bar(-4, -4, 0, 73, 18, TOWER_BASE_MM)]
    cuts = []
    for index, temperature in enumerate(tower_steps(material)):
        z = TOWER_BASE_MM + index * TOWER_STEP_MM
        solids += [
            _bar(0, 0, z, 18, 10, TOWER_STEP_MM),
            _bar(48, 0, z, 12, 10, TOWER_STEP_MM),
            _bar(0, 0, z + TOWER_STEP_MM - 1.2, 60, 10, 1.2),
        ]
        wedge = [(60, z + 1), (65, z + 6), (65, z + 6.8), (60, z + 6.8)]
        # Profil in X/Z: um X aufrichten, die Tiefe zeigt danach nach -Y.
        solids.append(maker._place(maker._prism(wedge, 10), (90, 0, 0), (0, 10, 0)))
        cuts.append(_engrave(str(temperature), 4.4, 9, 0, z + 3.6))
    m = maker._m3d()
    body = m.Manifold.batch_boolean(solids, m.OpType.Add) - m.Manifold.batch_boolean(cuts, m.OpType.Add)
    return [Part(f"{material} {tower_steps(material)[0]}-{tower_steps(material)[-1]}", body)]


def _first_layer() -> list[Part]:
    """Neun Felder, eine Schicht hoch. Der Fluss steht in Prozent in der Ecke."""
    parts = []
    for index, flow in enumerate(FIRST_LAYER_FLOWS):
        # Von oben links zeilenweise, wie man liest.
        x, y = (index % 3) * 36.0, (2 - index // 3) * 36.0
        percent = f"{flow * 100:.0f}"
        body = _bar(x, y, 0, 32, 32, 0.2)
        body += _label(percent, 5, 0.6).translate((x + 9, y + 5, 0))
        parts.append(Part(f"{percent} %", body, {"initial_layer_flow_ratio": f"{flow:g}"}))
    return parts


def _block() -> list[Part]:
    """Überhänge, Brücken, Löcher und Spitzen (Fäden) auf einer gemeinsamen Platte."""
    base = 1.6
    solids = [maker._rounded_plate(104, 66, base, 3).translate((52, 33, 0))]
    cuts = []

    wall_y, start, reach = 12.0, 12.0, 8.0
    top = start + reach * math.tan(math.radians(max(OVERHANG_ANGLES))) + 1
    solids.append(_bar(5, wall_y, 0, 94, 4, top))
    for index, angle in enumerate(OVERHANG_ANGLES):
        x = 6 + index * 13.4
        rise = reach * math.tan(math.radians(angle))
        # Winkel zur Waagerechten, wie beim Slicer-Wert „Stützen ab Winkel“.
        wedge = [(wall_y + 0.1, start), (wall_y - reach, start + rise), (wall_y - reach, top), (wall_y + 0.1, top)]
        solids.append(_side(wedge, x, 11))
        cuts.append(_engrave(str(angle), 5, x + 5.5, wall_y, 6))

    x, bridge_y, height = 12.0, 22.0, 10.0
    solids.append(_bar(x, bridge_y, 0, 3, 8, height))
    for span in BRIDGES_MM:
        solids.append(_bar(x, bridge_y, height - 1.2, span + 6, 8, 1.2))
        solids.append(_bar(x + 3 + span, bridge_y, 0, 3, 8, height))
        solids.append(_label(str(span), 4, base + 0.6).translate((x + 3 + span / 2, bridge_y - 3, 0)))
        x += 3 + span

    solids.append(_bar(6, 36, 0, 92, 14, 6))
    for index, diameter in enumerate(HOLES_MM):
        x = 15 + index * 18.5
        cuts.append(maker._cylinder(diameter, 10).translate((x, 43, -1)))
        solids.append(_label(str(diameter), 4, 6.6).translate((x + 9, 43, 0)))

    for index in range(6):
        solids.append(maker._cylinder(7, 20, 1.6).translate((12 + index * 16, 58, base - 0.2)))
    m = maker._m3d()
    body = m.Manifold.batch_boolean(solids, m.OpType.Add) - m.Manifold.batch_boolean(cuts, m.OpType.Add)
    return [Part(NAMES["block"], body)]


def _ironing() -> list[Part]:
    """16 Felder: nach rechts mehr Fluss, nach oben mehr Tempo. Geglättet wird nur die oberste Fläche."""
    parts = []
    for row, speed in enumerate(IRONING_SPEEDS):
        for column, flow in enumerate(IRONING_FLOWS):
            x, y = column * 27.0, row * 27.0
            body = _bar(x, y, 0, 24, 24, 0.8) + _bar(x, y + 7, 0, 24, 17, 1.4)
            body += _label(f"{flow}/{speed}", 3.6, 1.2).translate((x + 12, y + 3.5, 0))
            settings = {"ironing_type": "topmost", "ironing_flow": f"{flow}%", "ironing_speed": str(speed)}
            parts.append(Part(f"{flow} % / {speed} mm/s", body, settings))
    return parts


def build(test: str, material: str = "PLA") -> list[Part]:
    if test == "temperature":
        return _tower(material)
    return {"first_layer": _first_layer, "block": _block, "ironing": _ironing}[test]()


# --- 3MF -------------------------------------------------------------------------------------------------------------

_TYPES = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>'
)
_RELS = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Target="/3D/3dmodel.model" Id="rel-1" '
    'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>'
)


def _meta(key: str, value: str) -> str:
    return f"<metadata key={quoteattr(key)} value={quoteattr(value)}/>"


def to_3mf(name: str, marker: str, parts: list[Part]) -> bytes:
    """Jedes Teil ist ein eigenes Objekt mit eigenen Werten in ``model_settings.config``, wie bei Bambu Studio.

    Teile innerhalb *eines* Objekts reichen nicht: OrcaSlicer 2.4.2 benutzt den Fluss der ersten Schicht dann überall
    gleich (gemessen), nur die Glättwerte kämen an.
    """
    boxes = [part.body.bounding_box() for part in parts]
    cx = _CENTER_MM - (min(b[0] for b in boxes) + max(b[3] for b in boxes)) / 2
    cy = _CENTER_MM - (min(b[1] for b in boxes) + max(b[4] for b in boxes)) / 2

    objects, items, config, instances = [], [], [], []
    for number, part in enumerate(parts, 1):
        vertices, faces = maker.mesh_arrays(part.body.translate((cx, cy, 0)))
        points = "".join(f'<vertex x="{x:.4f}" y="{y:.4f}" z="{z:.4f}"/>' for x, y, z in vertices.tolist())
        triangles = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in faces.tolist())
        objects.append(
            f'<object id="{number}" type="model"><mesh><vertices>{points}</vertices>'
            f"<triangles>{triangles}</triangles></mesh></object>"
        )
        items.append(f'<item objectid="{number}" printable="1"/>')
        # Stützen und Rand würden das Ergebnis verdecken.
        values = {"name": part.name, "extruder": "1", "enable_support": "0", "brim_type": "no_brim", **part.settings}
        config.append(
            f'<object id="{number}">{"".join(_meta(k, v) for k, v in values.items())}'
            f'<part id="{number}" subtype="normal_part">{_meta("name", part.name)}</part></object>'
        )
        instances.append(
            f"<model_instance>{_meta('object_id', str(number))}{_meta('instance_id', '0')}</model_instance>"
        )

    model = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<model unit="millimeter" xml:lang="en-US" '
        'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
        'xmlns:BambuStudio="http://schemas.bambulab.com/package/2021">'
        # Ohne diese Kennung liest der Slicer die Werte je Objekt nicht.
        '<metadata name="Application">BambuStudio-02.00.00.00</metadata>'
        '<metadata name="BambuStudio:3mfVersion">1</metadata>'
        f'<metadata name="Title">{escape(name)}</metadata>'
        f'<metadata name="{MARKER}">{escape(marker)}</metadata>'
        f"<resources>{''.join(objects)}</resources><build>{''.join(items)}</build></model>"
    )
    settings = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f"<config>{''.join(config)}<plate>{_meta('plater_id', '1')}{_meta('plater_name', '')}"
        f"{_meta('locked', 'false')}{''.join(instances)}</plate></config>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, text in (
            ("[Content_Types].xml", _TYPES),
            ("_rels/.rels", _RELS),
            ("3D/3dmodel.model", model),
            ("Metadata/model_settings.config", settings),
            ("Metadata/project_settings.config", json.dumps(_PROJECT)),
        ):
            # Ohne feste Zeit wäre jede Datei anders und läge nach jedem Start noch einmal in den Dateien.
            archive.writestr(zipfile.ZipInfo(path), text, zipfile.ZIP_DEFLATED)
    return buffer.getvalue()


def make_file(test: str, material: str = "PLA") -> tuple[str, bytes]:
    """Dateiname und Inhalt des Kalibrierdrucks. ``material`` zählt nur beim Temperaturturm."""
    tower = test == "temperature"
    name = f"Kalibrierung {NAMES[test]}{f' {material}' if tower else ''}"
    return f"{name}.3mf", to_3mf(name, f"{test}:{material}" if tower else test, build(test, material))
