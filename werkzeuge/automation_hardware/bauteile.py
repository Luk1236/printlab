"""Druckteile des Plattenwechslers (Baugruppen 1 bis 4) als druckfertige STL-Dateien, mit Material und Druckeinstellungen.

Erzeugt jedes Teil mit Bohrungen, Taschen und Einsätzen als geschlossenen Volumenkörper (CSG mit ``manifold3d``), legt es
in Drucklage (flache Seite unten) und prüft, dass es auf das Druckbett des Bambu Lab P2S passt (256 × 256 × 256 mm, hier mit
3 mm Rand). Die Fachkämme und die Waschwanne werden in Aufbaukoordinaten konstruiert (Ursprung Bodenmitte des Druckers wie in
``backend/app/services/plate_changer.py``), damit der Generator nachrechnen kann, dass die Platte frei durch Regal und Wanne fährt.

Aufruf (``manifold3d`` ist keine Projektabhängigkeit, einmalig ``pip install manifold3d numpy``)::

    python werkzeuge/automation_hardware/bauteile.py             # STL-Dateien und models_stl/bauteile/bauteile.json
    python werkzeuge/automation_hardware/bauteile.py --tabelle   # Teiletabelle für TUER_MAGAZIN_WASCHSTATION.md

Alle Maße sind Auslegung, nichts ist am Gerät gemessen. Werte, die auf einer Annahme beruhen, stehen in ``ANNAHMEN`` und im
Hinweis des Teils; vor dem Druck am Aufbau gegenprüfen.
"""

from __future__ import annotations

import json
import math
import struct
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from functools import reduce
from pathlib import Path

from manifold3d import CrossSection, Manifold

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app.services import (  # noqa: E402
    plate_changer as pc,
    plate_changer_arm as arm,
    plate_changer_telescope as tel,
)

OUT_DIR = Path(__file__).resolve().parent / "models_stl" / "bauteile"
BED = 256.0
BED_MARGIN = 3.0  # Rand auf dem Druckbett
SEG = 64  # Kreisauflösung

# Bohrungen (Durchmesser in mm)
M2_TAP = 2.2  # selbstschneidend M2 / M2,5
M3_CLEAR = 3.4
M3_TAP = 2.5
M3_INSERT = 4.0  # Ruthex M3 (Herstellerangabe 4,0 mm, Tiefe 5,7 mm)
M3_HEAD = 6.2
M4_CLEAR = 4.5
M5_CLEAR = 5.5
M5_CSK = 10.4  # Senkkopf M5 (DIN 7991)
NEMA17_WIDTH = 42.3  # Kantenlänge des Motorgehäuses

ANNAHMEN = {
    "glass_thickness": 4.0,  # Glasdicke der P2S-Tür (nicht veröffentlicht, messen)
    "servo_ear_height": 16.0,  # Unterkante der Befestigungslaschen über dem Boden des MG90S (Datenblätter 15,5 bis 16,5)
}

# Material: Dichte g/cm³ und Begründung
MATERIAL = {
    "ASA": (1.07, "UV- und wärmefest bis etwa 95 °C, für Teile am Drucker und am warmen Motor/Magneten"),
    "PETG": (1.27, "zäh, beständig gegen Isopropanol, für Halter, Klemmen und alles im Waschbereich"),
    "PETG-CF": (1.30, "steif, für tragende Teile des Shuttles; gehärtete Düse (beim P2S Serie)"),
}


@dataclass
class Teil:
    id: str
    name: str
    baugruppe: int
    datei: str
    menge: int
    material: str
    waende: int
    infill: int  # Prozent
    muster: str
    stuetzen: str
    drucklage: str
    hinweis: str
    groesse_mm: list[float] = field(default_factory=list)
    volumen_cm3: float = 0.0
    gewicht_g: float = 0.0
    dreiecke: int = 0


# --- Grundkörper ----------------------------------------------------------------------------------------------------------
def box(x0: float, y0: float, z0: float, x1: float, y1: float, z1: float) -> Manifold:
    return Manifold.cube((x1 - x0, y1 - y0, z1 - z0)).translate((x0, y0, z0))


def _cos_sin(deg: float) -> tuple[float, float]:
    """cos/sin in Grad, für Vielfache von 90° exakt (keine Rundungsreste in den Flächen)."""
    if deg % 90 == 0:
        k = int(deg // 90) % 4
        return ((1.0, 0.0), (0.0, 1.0), (-1.0, 0.0), (0.0, -1.0))[k]
    a = math.radians(deg)
    return math.cos(a), math.sin(a)


def rotate(m: Manifold, v: tuple[float, float, float]) -> Manifold:
    """Drehung um die globale X-, dann Y-, dann Z-Achse (Grad), wie ``Manifold.rotate`` dokumentiert.

    ``Manifold.rotate`` selbst liefert in manifold3d 3.5.4 (Windows-Wheel) falsche Geometrie (verzerrt, doppeltes
    Volumen, nicht einmal reproduzierbar); ``transform`` mit einer Matrix ist korrekt. Deshalb nie ``.rotate`` verwenden.
    """
    cx, sx = _cos_sin(v[0])
    cy, sy = _cos_sin(v[1])
    cz, sz = _cos_sin(v[2])
    rx = [[1, 0, 0], [0, cx, -sx], [0, sx, cx]]
    ry = [[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]
    rz = [[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]]

    def mat(a: list[list[float]], b: list[list[float]]) -> list[list[float]]:
        return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]

    r = mat(rz, mat(ry, rx))
    return m.transform([[*row, 0.0] for row in r])


def cylinder(height: float, r_low: float, r_high: float, segments: int) -> Manifold:
    """Zylinder oder Kegelstumpf auf Z 0 bis ``height`` (``segments`` = Ecken, 6 für Muttertaschen).

    Ersetzt ``Manifold.cylinder``: In manifold3d 3.5.5 (Windows-Wheel) liegt dort eine Ecke auf (r, r) statt auf dem
    Kreis, jede Bohrung bekäme einen Keil und jede Sechskanttasche eine verzogene Ecke. ``extrude`` ist korrekt.
    Runde Zylinder sind um eine halbe Teilung gedreht: Eine Ecke genau auf einer Achse läge sonst auf Flächen, die eine
    Bohrung tangential berührt, und die STL hätte dort mehrfach belegte Kanten. Sechskanttaschen behalten die Ecke auf X.
    """
    start = 0.0 if segments <= 8 else math.pi / segments
    pts = [
        (r_low * math.cos(start + 2 * math.pi * i / segments), r_low * math.sin(start + 2 * math.pi * i / segments))
        for i in range(segments)
    ]
    k = r_high / r_low
    return Manifold.extrude(CrossSection([pts]), height, 0, 0.0, (k, k))


def cyl(axis: str, cx: float, cy: float, cz: float, length: float, d: float, *, segments: int = SEG) -> Manifold:
    """Zylinder entlang ``axis`` mit Mittelpunkt (cx, cy, cz) der Grundfläche, Länge in Achsrichtung positiv."""
    body = cylinder(length, d / 2, d / 2, segments)
    if axis == "x":
        body = rotate(body, (0, 90, 0))
    elif axis == "y":
        body = rotate(body, (-90, 0, 0))
    return body.translate((cx, cy, cz))


def hex_z(cx: float, cy: float, z0: float, height: float, across_flats: float) -> Manifold:
    """Sechskant-Muttertasche (Schlüsselweite ``across_flats``)."""
    return cylinder(height, across_flats / math.sqrt(3), across_flats / math.sqrt(3), 6).translate((cx, cy, z0))


def union(parts: list[Manifold]) -> Manifold:
    return reduce(lambda a, b: a + b, parts)


def drill_z(cx: float, cy: float, d: float, z0: float = -1.0, z1: float = 500.0) -> Manifold:
    return cyl("z", cx, cy, z0, z1 - z0, d)


def counterbore_z(cx: float, cy: float, z_top: float, d_head: float = M3_HEAD, depth: float = 3.2) -> Manifold:
    return cyl("z", cx, cy, z_top - depth, depth + 1.0, d_head)


def slot_z(cx: float, cy: float, d: float, length: float, along: str = "x") -> Manifold:
    """Langloch senkrecht durch das Teil, ``length`` = Weg der Schraube."""
    a = drill_z(cx - (length / 2 if along == "x" else 0), cy - (length / 2 if along == "y" else 0), d)
    b = drill_z(cx + (length / 2 if along == "x" else 0), cy + (length / 2 if along == "y" else 0), d)
    if along == "x":
        mid = box(cx - length / 2, cy - d / 2, -1, cx + length / 2, cy + d / 2, 500)
    else:
        mid = box(cx - d / 2, cy - length / 2, -1, cx + d / 2, cy + length / 2, 500)
    return a + b + mid


def lay_flat(m: Manifold) -> Manifold:
    """Teil auf das Druckbett legen: kleinste Ecke auf (0, 0, 0)."""
    x0, y0, z0, *_ = m.bounding_box()
    return m.translate((-x0, -y0, -z0))


def rot_to_bed(m: Manifold, matrix: list[list[float]]) -> Manifold:
    """Affine Abbildung (3×4) aus Aufbau- in Druckkoordinaten, danach auf das Bett legen."""
    return lay_flat(m.transform(matrix))


# --- Baugruppe 1: Türöffner -----------------------------------------------------------------------------------------------
SERVO_BODY = (23.2, 12.6)  # Tasche für den MG90S (22,8 × 12,2 mit Spiel)
SERVO_EAR_PITCH = 27.6  # Lochabstand der Befestigungslaschen


def tuer_servohalter() -> Manifold:
    """1a: Platte auf der Druckeroberseite (VHB), Servo MG90S steht senkrecht, Abtrieb oben.

    Nichts ragt über die Vorderkante (lokal y = 42 liegt auf der Druckerfront): Nur das Servohorn schwenkt über die Kante
    hinaus. Die erste Auslegung ließ den Servo im 18-mm-Überstand hängen, direkt vor dem Touchscreen.
    Die Tasche liegt längs zur Front, damit die Abtriebswelle (am vorderen Ende des Servos) nahe an der Kante sitzt.
    """
    w, d, t = 54.0, 42.0, 6.0
    ear_z = t + ANNAHMEN["servo_ear_height"]  # Laschen liegen auf dem Gehäuse auf
    body = box(-w / 2, 0, 0, w / 2, d, t)
    pocket_y1 = d - 5.0  # 5 mm Wand zur Vorderkante, die vordere Lasche bleibt auf der Platte
    pocket_y0 = pocket_y1 - SERVO_BODY[0]
    housing = box(-SERVO_BODY[1] / 2 - 3, pocket_y0 - 3, t, SERVO_BODY[1] / 2 + 3, d, ear_z)
    body = body + housing
    pocket = box(-SERVO_BODY[1] / 2, pocket_y0, t, SERVO_BODY[1] / 2, pocket_y1, ear_z + 1)  # Boden bleibt geschlossen
    mid = (pocket_y0 + pocket_y1) / 2
    ears = [drill_z(0, mid + s * SERVO_EAR_PITCH / 2, M2_TAP, z0=ear_z - 8) for s in (-1, 1)]
    cable = box(-3, pocket_y0 - 4, t, 3, pocket_y0 + 1, t + 6)  # Kabel nach hinten hinaus
    slots = [slot_z(x, 10.0, M4_CLEAR, 6.0, along="y") for x in (-18.0, 18.0)]
    assert mid + SERVO_EAR_PITCH / 2 + 1.5 < d, "vordere Lasche muss auf der Platte liegen, nichts ragt über die Front"
    return body - pocket - union(ears) - cable - union(slots)


def tuer_schubstange() -> Manifold:
    """1b: Kniehebel-Schubstange, 90 mm von Auge zu Auge, für M3-Kugelgelenke."""
    pitch, eye_d, t = 90.0, 12.0, 7.0
    bar = box(-pitch / 2, -4, 0, pitch / 2, 4, 5)
    eyes = [cyl("z", x, 0, 0, t, eye_d) for x in (-pitch / 2, pitch / 2)]
    holes = [drill_z(x, 0, M3_CLEAR) for x in (-pitch / 2, pitch / 2)]
    return union([bar, *eyes]) - union(holes)


def tuer_klemmclip() -> Manifold:
    """1c: Winkel-Clip außen auf die Glastür (mit VHB), Lasche für das M3-Kugelgelenk der Schubstange.

    Lokal: y = 0 ist die Außenseite des Glases, y < 0 liegt über der Glaskante. Keine Innenwand: Zwischen Glas und Rahmen
    ist nur ein schmaler Spalt (nicht gemessen), eine 3-mm-Wand hätte dort angestoßen. Die obere Leiste deckt die Glaskante
    bis 1 mm vor der Innenseite ab, damit sie auch bei dünnerem Glas nicht nach innen übersteht.
    """
    wall, depth, length = 3.0, 14.0, 30.0
    top_w = ANNAHMEN["glass_thickness"] - 1.0
    leg = box(-length / 2, 0, 0, length / 2, wall, depth + wall)  # liegt außen am Glas
    top = box(-length / 2, -top_w, depth, length / 2, wall, depth + wall)  # liegt auf der Glaskante
    lug = box(-6, wall, depth - 3, 6, wall + 12, depth + wall)
    hole = cyl("z", 0, wall + 7, depth - 4, 10, M3_CLEAR)
    return union([leg, top, lug]) - hole


def tuer_endschalterhalter() -> Manifold:
    """1d: Halter für den Mikroschalter KW12 „Tür offen“ am Scharnier (VHB-Fuß)."""
    base = box(0, 0, 0, 30, 15, 3)
    upright = box(0, 11, 3, 30, 15, 15)
    holes = [cyl("y", x, 10, 10, 6, M2_TAP) for x in (15 - 4.75, 15 + 4.75)]  # Lochabstand KW12 9,5 mm
    return (base + upright) - union(holes)


# --- Baugruppe 2: Plattenregal (Aufbaukoordinaten, rechte Seite; links gespiegelt) -----------------------------------------
GUIDE_X = pc.MAG_X + 129.5  # Führungsfläche der Fachkämme (lichte Weite 259 mm)
POST_FACE_X = pc.TOWER_X[1] - pc.PROFILE  # Innenfläche der rechten Steher (493)
LEDGE_IN = pc.MAG_X + pc.PLATE_HALF - 6.0  # Leiste reicht 6 mm unter die Plattenkante
COMB_Z = (min(pc.SLOT_Z) - 10.0, max(pc.SLOT_Z) + 10.0)


def _comb_right(front: bool, sensors: bool) -> Manifold:
    y0, y1 = (40.0, pc.TOWER_Y[1]) if front else (pc.TOWER_Y[0], -40.0)
    z0, z1 = COMB_Z
    wall = box(GUIDE_X, y0, z0, POST_FACE_X, y1, z1)
    parts = [wall]
    for z in pc.SLOT_Z:
        top = z - 1.5  # Leistenoberkante 1,5 mm unter der Plattenoberkante (Platte 0,6 mm, Rest Spiel)
        parts.append(box(LEDGE_IN, y0, top - 3.0, GUIDE_X + 0.5, y1, top))
        if not front:
            # Anschlag hinter der Plattenhinterkante
            stop_y = -pc.PLATE_HALF - 0.5
            parts.append(box(LEDGE_IN, y0, top - 3.0, GUIDE_X + 0.5, stop_y, top + 6.0))
            if sensors:
                parts.append(box(LEDGE_IN - 14.0, y0, top - 9.0, GUIDE_X + 0.5, stop_y - 2.0, top + 8.0))
    comb = union(parts)
    cuts = []
    # Senkschrauben M5 in die Nut des Stehers (Steher liegt bei Y ±(125..145))
    post_y = pc.TOWER_Y[1] - pc.PROFILE / 2 if front else pc.TOWER_Y[0] + pc.PROFILE / 2
    for z in (z0 + 15.0, z1 - 15.0):
        cuts.append(cyl("x", GUIDE_X - 1, post_y, z, 10, M5_CLEAR))
        # Senkung von der Führungsseite, bündig
        # Kegel wie bisher (Ø10,4 an der Führungsfläche, nach 2,75 mm Ø5,5), aber 0,5 mm vor der Fläche begonnen,
        # 0,5 mm enger in die Bohrung weitergeführt und mit anderer Teilung als die Bohrung: Sonst schnitten sich
        # Kegel- und Bohrungskanten genau auf einem Ring, und die STL hätte dort doppelte Ecken.
        slope = (M5_CSK - M5_CLEAR) / 2 / 2.75
        r0, r1 = M5_CSK / 2 + 0.5 * slope, M5_CLEAR / 2 - 0.5
        cuts.append(
            rotate(cylinder((r0 - r1) / slope, r0, r1, SEG - 1), (0, 90, 0)).translate((GUIDE_X - 0.5, post_y, z))
        )
    if front:
        # Einlaufschräge vorne an jeder Leiste: 45°-Fase über die Vorderkante (Würfel um die Kante gedreht)
        for z in pc.SLOT_Z:
            top = z - 1.5
            cuts.append(
                rotate(Manifold.cube((GUIDE_X - LEDGE_IN + 2, 4.3, 4.3)), (45, 0, 0)).translate(
                    (LEDGE_IN - 1, y1, top - 3.0)
                )
            )
    if sensors:
        # Taschen für die Gabellichtschranken TCST2103 (24,5 × 6,3 × 10,8), Gabel waagerecht auf Plattenhöhe
        for z in pc.SLOT_Z:
            top = z - 1.5
            sy = -pc.PLATE_HALF - 2.5
            cuts.append(box(LEDGE_IN - 14.5, sy - 6.5, top - 8.0, LEDGE_IN + 10.0, sy, top + 6.5))
            for dx in (-9.5, 9.5):
                cuts.append(cyl("y", LEDGE_IN - 2.0 + dx, pc.TOWER_Y[0] - 1, top - 1.0, 30, M3_CLEAR))
    return comb - union(cuts) if cuts else comb


def _mirror_left(m: Manifold) -> Manifold:
    return m.mirror((1, 0, 0)).translate((2 * pc.MAG_X, 0, 0))


def _comb_print(m: Manifold, right: bool) -> Manifold:
    """Kamm auf die Außenseite (Anlage am Steher) legen: Druck-Z = Abstand von der Steherfläche."""
    if right:  # x' = y, y' = z, z' = POST_FACE_X - x
        matrix = [[0, 1, 0, 0], [0, 0, 1, 0], [-1, 0, 0, POST_FACE_X]]
    else:  # linke Seite: Steherfläche bei 2·MAG_X − POST_FACE_X
        matrix = [[0, -1, 0, 0], [0, 0, 1, 0], [1, 0, 0, -(2 * pc.MAG_X - POST_FACE_X)]]
    return rot_to_bed(m, matrix)


def fachkaemme_aufbau() -> dict[str, Manifold]:
    right_front = _comb_right(front=True, sensors=False)
    right_rear = _comb_right(front=False, sensors=True)
    left_rear = _mirror_left(_comb_right(front=False, sensors=False))
    return {
        "fachkamm_vorne_rechts": right_front,
        "fachkamm_vorne_links": _mirror_left(right_front),
        "fachkamm_hinten_rechts": right_rear,
        "fachkamm_hinten_links": left_rear,
    }


# --- Baugruppe 3: Kleinteile für Riemenantrieb, Schalter und Kette (Teleskop; die Arm-Teile sind entfallen) -----------------
def _mgn_holes(cx: float, cy: float, pitch_x: float, pitch_y: float, top: float) -> list[Manifold]:
    out = []
    for sx in (-1, 1):
        for sy in (-1, 1):
            x, y = cx + sx * pitch_x / 2, cy + sy * pitch_y / 2
            out += [drill_z(x, y, M3_CLEAR), counterbore_z(x, y, top)]
    return out


def riemenklemme() -> Manifold:
    """3h: Klemme für GT2-Riemen 6 mm, Zahnprofil 2 mm, zwei M3 im Abstand 14 mm."""
    body = box(-10, -6, 0, 10, 6, 8)
    cuts = [box(-11, -3.25, -1, 11, 3.25, 1.2)]
    # Zähne ragen über den Kanal hinaus, damit keine deckungsgleichen Flächen entstehen
    teeth = [box(x - 0.5, -4.0, 0.45, x + 0.5, 4.0, 1.5) for x in [i * 2.0 for i in range(-4, 5)]]
    channel = cuts[0] - union(teeth)
    holes = [drill_z(x, 0, M3_CLEAR) for x in (-7, 7)] + [counterbore_z(x, 0, 8.0) for x in (-7, 7)]
    return body - channel - union(holes)


def riemenspanner() -> Manifold:
    """3i: Gabel für die GT2-Umlenkrolle (Bohrung 5 mm), M3-Spannschraube mit Muttertasche, Langlöcher M5 für den Steher."""
    body = box(0, -13, 0, 30, 13, 14)
    cuts = [
        box(8, -4.75, -1, 31, 4.75, 15),  # Gabel 9,5 mm
        cyl("y", 20, -14, 7, 28, 5.2),  # Achse der Umlenkrolle
        cyl("x", -1, 0, 7, 10, M3_CLEAR),  # Spannschraube
        rotate(cylinder(3.0, 5.7 / math.sqrt(3), 5.7 / math.sqrt(3), 6), (0, 90, 0)).translate((5.5, 0, 7)),
        *[slot_z(4.0, y, M5_CLEAR, 8.0, along="x") for y in (-9.5, 9.5)],
    ]
    return body - union(cuts)


def motorhalter() -> Manifold:
    """3j: L-Halter NEMA17 (Lochbild 31 mm, Zentrierbund Ø22) mit Fuß für das 2020-Profil.

    Die Rippen stehen außen neben dem Motor: 44 mm lichte Weite für den 42,3 mm breiten NEMA17.
    """
    w = 52.0
    face = box(0, 0, 0, w, 5, 53)
    foot = box(0, 0, 0, w, 30, 5)
    gussets = [
        Manifold.cube((4, 25, 25)).translate((x, 0, 0))
        ^ rotate(Manifold.cube((4, 40, 40)), (45, 0, 0)).translate((x, 5, -28.3 + 5 + 25))
        for x in (0, w - 4)
    ]
    body = union([face, foot, *gussets])
    cx, cz = w / 2, 29.0
    assert w - 8 > NEMA17_WIDTH, "Motor muss zwischen die Rippen passen"
    cuts = [cyl("y", cx, -1, cz, 7, 22.5)]
    cuts += [cyl("y", cx + dx, -1, cz + dz, 7, M3_CLEAR) for dx in (-15.5, 15.5) for dz in (-15.5, 15.5)]
    cuts += [slot_z(x, 19.0, M5_CLEAR, 8.0, along="y") for x in (cx - 12.0, cx + 12.0)]
    return body - union(cuts)


def endschalterhalter() -> Manifold:
    """3k: Halter KW12 für X, Y und Z, Langloch M5 für die Profilnut."""
    base = box(0, 0, 0, 30, 15, 4)
    upright = box(0, 0, 4, 30, 4, 14)
    cuts = [slot_z(8, 9, M5_CLEAR, 6.0, along="x")]
    cuts += [cyl("y", x, -1, 10, 6, M2_TAP) for x in (18.25, 27.75)]
    return (base + upright) - union(cuts)


def schaltfahne() -> Manifold:
    """3k: Fahne, die den Endschalter beim Anfahren auslöst (Langloch zum Einstellen)."""
    return box(0, 0, 0, 25, 10, 3) - slot_z(7, 5, M3_CLEAR, 6.0, along="x")


def kettenaufnahme() -> Manifold:
    """3l: Endstück-Aufnahme der Energiekette 10 × 15 (zwei M3) mit M5 für die Profilnut."""
    body = box(0, 0, 0, 25, 30, 8)
    cuts = [drill_z(12.5, y, M3_TAP) for y in (6, 16)] + [drill_z(12.5, 24.5, M5_CLEAR)]
    return body - union(cuts)


def z_reibbremse() -> Manifold:
    """3l (M18): Reibbremse an der Z-Spindel, an der Seitenfläche der Säule (2040, Nuten bei ±10).

    Lokal: x = 0 ist die Säulenfläche, die Spindel läuft bei x = 36 durch. Filz-/PTFE-Klotz Ø6 mit Feder, Andruck über
    eine M4-Madenschraube von außen. Der Flansch trägt zwei M5 in die beiden Nuten.
    """
    reach = arm.SPINDLE_DX - arm.RAIL_DX - arm.COLUMN[0] / 2  # Säulenfläche bis Spindel
    flange = box(0, -20, -14, 6, 20, 30)
    body = box(0, -16, 0, reach + 12, 16, 16)
    cuts = [
        drill_z(reach, 0, 8.8),  # Spindel Tr8 läuft durch
        cyl("x", reach + 4.0, 0, 8, 9, 6.5),  # Bohrung für Klotz und Feder
        rotate(cylinder(3.5, 7.2 / math.sqrt(3), 7.2 / math.sqrt(3), 6), (0, 90, 0)).translate((reach + 7.5, 0, 8)),
        cyl("x", -1, 10, -7, 8, M5_CLEAR),
        cyl("x", -1, -10, 23, 8, M5_CLEAR),
    ]
    return (flange + body) - union(cuts)


# --- Baugruppe 4: Waschstation ------------------------------------------------------------------------------------------
# X und Y in Aufbaukoordinaten, Z bezogen auf den Wannenboden (Füße auf Z 0). Im Aufbau steht die Wanne auf dem Sockel
# (4g/4h) um ``pc.WASH_BASE_LIFT`` höher, siehe ``wanne_aufbau``.
WASH_X = (pc.MAG_X - tel.WASH_W / 2, pc.MAG_X + tel.WASH_W / 2)  # 260 mm: Luft zu den Y-Teleskopen im Schrank
WASH_Y = (-tel.WASH_D / 2, tel.WASH_D / 2)
WASH_LOCAL_Z = pc.WASH_Z - pc.WASH_BASE_LIFT  # Plattenoberkante über dem Wannenboden (44)
WASH_TOP = WASH_LOCAL_Z - 2.0  # 2 mm unter der Walzenoberkante: Die Platte läuft über die Wände hinweg
WASH_FLOOR = (4.0, 9.0)
WASH_WALL = 6.0
ROLLER_Y = (-45.0, 45.0)
ROLLER_AXIS_Z = WASH_LOCAL_Z - tel.ROLLER_AXIS_BELOW
JOINT_X = pc.MAG_X
# Antrieb hinter der Wanne (Maße aus ``plate_changer_telescope``): Bad | Trennwand | Getriebekammer | Stirnwand rechts.
CHAMBER_X = (WASH_X[1] - tel.WASH_END_RIGHT - tel.WASH_CHAMBER, WASH_X[1] - tel.WASH_END_RIGHT)
PARTITION_X = (CHAMBER_X[0] - tel.WASH_PARTITION, CHAMBER_X[0])
SHAFT_X = (CHAMBER_X[0] + CHAMBER_X[1]) / 2  # Querwelle Ø5
SHAFT_Z = ROLLER_AXIS_Z - tel.GEAR_CENTER
GEAR_FACE = 6.0  # Zahnbreite der Schrägräder
BEARING_608 = (22.2, 7.2)  # Sitz Ø × Tiefe
BEARING_625 = (16.2, 5.2)
SEAL = (14.0, 4.0)  # Wellendichtring 8 × 14 × 4: Sitz Ø × Tiefe
BOSS_BACK = 4.0  # Lagerbock außen an der Rückwand (625ZZ und Inserts für den N20-Halter)
BOSS_FRONT = 3.0  # Verstärkung vorne am blinden 625ZZ-Sitz
DRAIN_X = pc.MAG_X - 60.0  # Ablauf in der Rückwand, links der Fuge
N20_HOLE_DY = 14.0  # Befestigung des N20-Halters neben der Motorachse
N20_HOLE_DZ = 6.0  # über der Motorachse
N20_AXIS_Z = 12.0  # Motorachse über der Unterkante des Halters
N20_HOLDER_D = 26.0  # Motorplatte bis Flansch


def _wanne_voll() -> Manifold:
    x0, x1 = WASH_X
    y0, y1 = WASH_Y
    outer = box(x0, y0, WASH_FLOOR[0], x1, y1, WASH_TOP)
    bath = box(x0 + tel.WASH_END_LEFT, y0 + WASH_WALL, WASH_FLOOR[1], PARTITION_X[0], y1 - WASH_WALL, WASH_TOP + 1)
    chamber = box(CHAMBER_X[0], y0 + WASH_WALL, tel.WASH_CHAMBER_FLOOR, CHAMBER_X[1], y1 - WASH_WALL, WASH_TOP + 1)
    m = outer - bath - chamber
    boss_x = (SHAFT_X - 19.0, x1)
    m = m + box(boss_x[0], y0 - BOSS_BACK, WASH_FLOOR[0], boss_x[1], y0, ROLLER_AXIS_Z)
    m = m + box(SHAFT_X - 11.0, y1, WASH_FLOOR[0], SHAFT_X + 11.0, y1 + BOSS_FRONT, SHAFT_Z + 11.0)
    feet = [box(x, y, 0, x + 14, y + 14, WASH_FLOOR[0] + 0.5) for x in (x0, x1 - 14) for y in (y0, y1 - 14)]
    feet += [box(JOINT_X - 14, y, 0, JOINT_X + 14, y + 14, WASH_FLOOR[0] + 0.5) for y in (y0, y1 - 14)]
    m = m + union(feet)
    cuts = []
    seat_d, seat_t = BEARING_608
    for y in ROLLER_Y:
        # Links: Lagersitz 608ZZ innen in der Stirnwand, oben offen zum Einlegen
        sx = x0 + tel.WASH_END_LEFT - seat_t
        cuts.append(cyl("x", sx, y, ROLLER_AXIS_Z, seat_t, seat_d))
        cuts.append(box(sx, y - seat_d / 2, ROLLER_AXIS_Z, sx + seat_t, y + seat_d / 2, WASH_TOP + 1))
        # Rechts: Lagersitz außen in der Stirnwand, Durchgang Ø11 für den Bund des Walzenrads; die Welle wird von
        # rechts durch Lager, Walzenrad und Dichtring geschoben.
        cuts.append(cyl("x", x1 - seat_t, y, ROLLER_AXIS_Z, seat_t + 1, seat_d))
        cuts.append(box(x1 - seat_t, y - seat_d / 2, ROLLER_AXIS_Z, x1 + 1, y + seat_d / 2, WASH_TOP + 1))
        cuts.append(cyl("x", CHAMBER_X[1] - 1, y, ROLLER_AXIS_Z, tel.WASH_END_RIGHT + 2, 11.0))
        # Trennwand: Dichtring von der Badseite (Lippe zum IPA), dahinter 1 mm Schulter mit Wellendurchgang Ø9
        cuts.append(cyl("x", PARTITION_X[0] - 1, y, ROLLER_AXIS_Z, SEAL[1] + 1, SEAL[0]))
        cuts.append(cyl("x", PARTITION_X[0] - 1, y, ROLLER_AXIS_Z, tel.WASH_PARTITION + 2, 9.0))
    # Querwelle: 625ZZ außen im Lagerbock hinten, blind innen vorne; Durchgang Ø6 durch die Rückwand
    b_d, b_t = BEARING_625
    cuts.append(cyl("y", SHAFT_X, y0 - BOSS_BACK - 1, SHAFT_Z, b_t + 1, b_d))
    cuts.append(cyl("y", SHAFT_X, y0 - BOSS_BACK - 1, SHAFT_Z, BOSS_BACK + WASH_WALL + 2, 6.0))
    cuts.append(cyl("y", SHAFT_X, y1 - WASH_WALL - 1, SHAFT_Z, b_t + 1, b_d))
    for dx in (-N20_HOLE_DY, N20_HOLE_DY):  # Inserts für den N20-Halter
        cuts.append(cyl("y", SHAFT_X + dx, y0 - BOSS_BACK - 1, SHAFT_Z + N20_HOLE_DZ, 8.0, M3_INSERT))
    # Ablauf hinten unten, Schlauchtülle außen an der Rückwand (seitlich laufen die Y-Teleskope)
    drain_z = WASH_FLOOR[1] + 3.0
    cuts.append(cyl("y", DRAIN_X, y0 - 1, drain_z, WASH_WALL + 2, 5.0))
    # Halterung für den IPA-Schlauch 2 × 4 an der Rückwand
    cuts.append(cyl("z", pc.MAG_X + 40, y0 + WASH_WALL / 2, WASH_TOP - 8, 10, 4.2))
    m = m - union(cuts)
    length = tel.WASH_DRAIN_LEN
    barb = cyl("y", DRAIN_X, y0 - length, drain_z, length + 1, 8.0) - cyl(
        "y", DRAIN_X, y0 - length - 1, drain_z, length + 3, 5.0
    )
    return m + barb


def _wanne_haelften() -> tuple[Manifold, Manifold]:
    """Zwei Hälften mit Überlappung (Zunge der linken Hälfte liegt innen auf der rechten), 2× M4 durch den Boden."""
    full = _wanne_voll()
    x0, x1 = WASH_X
    y0, y1 = WASH_Y
    lap = 12.0
    # Zunge: innere 3 mm von Boden und Seitenwänden im Bereich X = Fuge .. Fuge + 12
    skin_outer = box(JOINT_X, y0 + WASH_WALL - 3, WASH_FLOOR[1] - 3, JOINT_X + lap, y1 - WASH_WALL + 3, WASH_TOP)
    skin_inner = box(JOINT_X - 1, y0 + WASH_WALL, WASH_FLOOR[1], JOINT_X + lap + 1, y1 - WASH_WALL, WASH_TOP + 1)
    tongue = skin_outer - skin_inner
    left = (full ^ box(x0 - 20, y0 - 20, -1, JOINT_X, y1 + 20, 100)) + tongue
    right = (full ^ box(JOINT_X, y0 - 20, -1, x1 + 20, y1 + 20, 100)) - (
        box(
            JOINT_X - 1,
            y0 + WASH_WALL - 3.2,
            WASH_FLOOR[1] - 3.2,
            JOINT_X + lap + 0.2,
            y1 - WASH_WALL + 3.2,
            WASH_TOP + 1,
        )
        - skin_inner
    )
    bolts = [cyl("z", JOINT_X + lap / 2, y, -1, 20, M4_CLEAR) for y in (-40.0, 40.0)]
    return left - union(bolts), right - union(bolts)


def wanne_aufbau() -> tuple[Manifold, Manifold]:
    """Beide Wannenhälften in Aufbaukoordinaten (auf dem Sockel)."""
    left, right = _wanne_haelften()
    lift = (0.0, 0.0, pc.WASH_BASE_LIFT)
    return left.translate(lift), right.translate(lift)


FOOT = 14.0  # Kantenlänge der Wannenfüße
FOOT_H = WASH_FLOOR[0]  # Füße ragen 4 mm unter den Boden
SOCKEL_WALL = 4.0
SOCKEL_TAB = 9.0  # Lasche je Seite für eine M4-Senkschraube in die Grundplatte


def _sockel(pocket_x: float) -> Manifold:
    """Sockel unter einem Wannenfuß: Tasche oben nimmt den Fuß auf, die Oberkante trägt den Wannenboden."""
    height = pc.WASH_BASE_LIFT + FOOT_H
    px, py = pocket_x + 0.4, FOOT + 0.4
    w, d = px + 2 * SOCKEL_WALL, py + 2 * SOCKEL_WALL + 2 * SOCKEL_TAB
    body = box(-w / 2, -py / 2 - SOCKEL_WALL, 0, w / 2, py / 2 + SOCKEL_WALL, height)
    tabs = box(-w / 2, -d / 2, 0, w / 2, d / 2, 5.0)
    pocket = box(-px / 2, -py / 2, height - FOOT_H, px / 2, py / 2, height + 1)
    screws = [
        drill_z(0, s * (d / 2 - SOCKEL_TAB / 2), M4_CLEAR)
        + counterbore_z(0, s * (d / 2 - SOCKEL_TAB / 2), 5.0, d_head=7.5, depth=2.5)
        for s in (-1, 1)
    ]
    return body + tabs - pocket - union(screws)


def wannensockel_ecke() -> Manifold:
    """4g: Sockel unter einem Eckfuß (4 Stück)."""
    return _sockel(FOOT)


def wannensockel_fuge() -> Manifold:
    """4h: Sockel unter der Fuge, nimmt die Füße beider Hälften auf und richtet sie zueinander aus (2 Stück)."""
    return _sockel(2 * FOOT)


def sockel_aufbau() -> list[Manifold]:
    """Die sechs Sockel in Aufbaukoordinaten, je unter einem Fuß."""
    x0, x1 = WASH_X
    y0, y1 = WASH_Y
    out = []
    for fy in (y0 + FOOT / 2, y1 - FOOT / 2):
        for fx in (x0 + FOOT / 2, x1 - FOOT / 2):
            out.append(wannensockel_ecke().translate((fx, fy, 0)))
        out.append(wannensockel_fuge().translate((JOINT_X, fy, 0)))
    return out


def n20_halter() -> Manifold:
    """4c: Halter für den Getriebemotor N20 hinter der Rückwand der Wanne; er treibt die Querwelle.

    Motorplatte (X 0..4) und Wandflansch (X 22..26) sind über zwei Beine verbunden; dazwischen sitzt die Kupplung 4d.
    Der Flansch liegt am Lagerbock der Rückwand und wird mit 2× M3 in dessen Inserts geschraubt.
    """
    h = N20_AXIS_Z + N20_HOLE_DZ + 6.0
    plate = box(0, -17, 0, 4, 17, h)
    flange = box(N20_HOLDER_D - 4, -17, 0, N20_HOLDER_D, 17, h)
    legs = [box(0, y, 0, N20_HOLDER_D, y + 6, h) for y in (-17, 11)]
    body = union([plate, flange, *legs])
    cuts = [cyl("x", -1, 0, N20_AXIS_Z, 6, 4.5)]  # Getriebebund / Welle
    cuts += [cyl("x", -1, y, N20_AXIS_Z, 6, 1.8) for y in (-4.5, 4.5)]  # M1,6, Abstand 9 mm
    cuts += [cyl("x", N20_HOLDER_D - 5, 0, N20_AXIS_Z, 6, 16.0)]  # Durchgang für Welle und Kupplung
    cuts += [cyl("x", N20_HOLDER_D - 5, y, N20_AXIS_Z + N20_HOLE_DZ, 6, M3_CLEAR) for y in (-N20_HOLE_DY, N20_HOLE_DY)]
    return body - union(cuts)


def n20_halter_aufbau() -> Manifold:
    """Der Halter in Aufbaukoordinaten: Flansch am Lagerbock, Motorachse auf der Querwelle."""
    m = rotate(n20_halter(), (0, 0, 90))  # Halter-X zeigt nach +Y zur Wanne
    y_flange = WASH_Y[0] - BOSS_BACK
    return m.translate((SHAFT_X, y_flange - N20_HOLDER_D, SHAFT_Z - N20_AXIS_Z + pc.WASH_BASE_LIFT))


def antriebskupplung() -> Manifold:
    """4d: Kupplung N20-Welle (3 mm, D-Fläche) auf die Querwelle Ø5, je eine M3-Madenschraube."""
    body = cyl("z", 0, 0, 0, 16, 12)
    d_bore = cyl("z", 0, 0, -1, 8, 3.1) - box(-2, 1.0, -2, 2, 2, 10)  # D-Fläche 2,5 mm
    cuts = [d_bore, cyl("z", 0, 0, 8, 9, 5.1), cyl("x", 0, 0, 3.5, 7, M3_TAP), cyl("x", 0, 0, 12, 7, M3_TAP)]
    return body - union(cuts)


def _evolvente(teeth: int, module: float, helix_deg: float, backlash: float = 0.1) -> list[tuple[float, float]]:
    """Stirnschnitt eines Schrägrads (Evolventenverzahnung, Eingriffswinkel 20° im Normalschnitt) als Polygon."""
    beta = math.radians(helix_deg)
    mt = module / math.cos(beta)
    r = teeth * mt / 2
    alpha_t = math.atan(math.tan(math.radians(20.0)) / math.cos(beta))
    rb = r * math.cos(alpha_t)
    ra = r + module
    rf = r - 1.25 * module

    def inv(a: float) -> float:
        return math.tan(a) - a

    half = (math.pi * mt / 2 - backlash / math.cos(beta)) / (2 * r)  # halbe Zahndicke am Teilkreis (Winkel)

    def theta(rho: float) -> float:
        rho = max(rho, rb)
        return half + inv(alpha_t) - inv(math.acos(rb / rho))

    flank = [rf] + [rb + (ra - rb) * i / 8 for i in range(9)]
    pts: list[tuple[float, float]] = []
    pitch = 2 * math.pi / teeth
    for k in range(teeth):
        phi = k * pitch
        right = [(rho, phi - theta(rho)) for rho in flank]
        left = [(rho, phi + theta(rho)) for rho in reversed(flank)]
        tip = [(ra, phi - theta(ra) + 2 * theta(ra) * i / 4) for i in range(1, 4)]
        end = phi + theta(rf)
        nxt = phi + pitch - theta(rf)
        root = [(rf, end + (nxt - end) * i / 4) for i in range(1, 4)]
        pts += right + tip + left + root
    return [(rho * math.cos(a), rho * math.sin(a)) for rho, a in pts]


def _schraegrad(right_hand: bool) -> Manifold:
    """Schrägrad 45°, Modul 1, 10 Zähne, Zahnbreite 6, Achse Z ab Z 0."""
    profile = CrossSection([_evolvente(tel.GEAR_TEETH, tel.GEAR_MODULE, tel.GEAR_HELIX_DEG)])
    lead = math.pi * tel.GEAR_PITCH_D / math.tan(math.radians(tel.GEAR_HELIX_DEG))
    twist = 360.0 * GEAR_FACE / lead
    return Manifold.extrude(profile, GEAR_FACE, 24, twist if right_hand else -twist)


def walzenrad(right_hand: bool) -> Manifold:
    """4i/4j: Schrägrad auf der Walzenwelle Ø8 (D-Fläche 0,5 mm), Bund Ø10 bis an den Innenring des 608ZZ."""
    neck = WASH_X[1] - BEARING_608[1] - (SHAFT_X + GEAR_FACE / 2) - 0.1
    body = _schraegrad(right_hand) + cyl("z", 0, 0, GEAR_FACE - 0.01, neck + 0.01, 10.0)
    bore = cyl("z", 0, 0, -1, GEAR_FACE + neck + 2, 8.1) - box(-4.5, 3.55, -2, 4.5, 4.5, GEAR_FACE + neck + 3)
    return body - bore


def wellenrad(right_hand: bool) -> Manifold:
    """4k/4l: Schrägrad auf der Querwelle Ø5, Nabe Ø12 mit M3-Madenschraube, 1 mm Hals zum Walzenrad hin frei."""
    hub0 = GEAR_FACE + 1.0
    body = _schraegrad(right_hand) + cyl("z", 0, 0, GEAR_FACE - 0.01, 1.02, 8.0) + cyl("z", 0, 0, hub0, 6.0, 12.0)
    cuts = [cyl("z", 0, 0, -1, hub0 + 8, 5.1), cyl("x", 0, 0, hub0 + 3, 7, M3_TAP)]
    return body - union(cuts)


def antrieb_aufbau() -> dict[str, Manifold]:
    """Räder, Halter und Kupplung in Aufbaukoordinaten (für die Prüfung gegen Wanne und Sockel)."""
    lift = pc.WASH_BASE_LIFT
    out: dict[str, Manifold] = {"n20_halter": n20_halter_aufbau()}
    for i, y in enumerate(ROLLER_Y):
        rh = i == 0  # vordere und hintere Walze gegenläufig: ein Paar rechts-, eines linkssteigend
        # Walzenrad: Achse X, Zahnkranz mittig über der Querwelle, Bund nach rechts zum Lager
        w = rotate(walzenrad(rh), (0, 90, 0)).translate((SHAFT_X - GEAR_FACE / 2, y, ROLLER_AXIS_Z + lift))
        out[f"walzenrad_{i}"] = w
        # Wellenrad: Achse Y, Zahnkranz unter dem Walzenrad, Nabe nach außen (weg von der Wannenmitte)
        g = rotate(wellenrad(rh), (-90, 0, 0)) if y > 0 else rotate(wellenrad(rh), (90, 0, 0))
        s = 1 if y > 0 else -1
        out[f"wellenrad_{i}"] = g.translate((SHAFT_X, y - s * GEAR_FACE / 2, SHAFT_Z + lift))
    return out


def luefterduese() -> Manifold:
    """4e: Düse für den Radiallüfter 5015: Auslass 19,5 × 15 auf Breitschlitz 150 × 3 über der Platte."""
    inlet_o = box(-11, -9, 0, 11, 9, 12)
    outlet_o = box(-75, -3.5, 58, 75, 3.5, 60)
    outer = Manifold.batch_hull([inlet_o, outlet_o]) + inlet_o
    inlet_i = box(-9.85, -7.7, -1, 9.85, 7.7, 12.5)
    outlet_i = box(-73, -1.5, 57, 73, 1.5, 61)
    inner = Manifold.batch_hull([box(-9.85, -7.7, 11, 9.85, 7.7, 12.5), outlet_i]) + inlet_i
    tab = box(11, -2, 0, 24, 2, 12) - cyl("y", 18, -3, 6, 6, M4_CLEAR)
    return (outer - inner) + tab


def schlauchclip() -> Manifold:
    """4f: Clip für den Silikonschlauch 2 × 4 (IPA), M3 an der Turmwand."""
    base = box(0, 0, 0, 20, 10, 3)
    ring = cyl("z", 15, 5, 0, 8, 8.0) - cyl("z", 15, 5, -1, 10, 4.2) - box(15, 3.2, -1, 20, 6.8, 10)
    return (base + ring) - drill_z(5, 5, M3_CLEAR)


# --- Baugruppe 3: Schrank-Teleskop (alle Maße aus ``plate_changer_telescope``) ----------------------------------------------
# X und Y in Aufbaukoordinaten, Z bezogen auf die Zinkenoberkante: Hubwange, Brückenwinkel und Motorhalter fahren mit dem
# Hubwerk, die Brückenteile stehen in Parkstellung. Der Lagerkopf sitzt fest auf der Deckplatte (Z ab deren Oberseite).
# Links konstruiert und für rechts um die Plattenmitte gespiegelt; nur Z-Wagen, Z-Spindel und Wagenhöhe sind rechts
# anders (der rechte Pfosten steht für den X-Motor weiter außen, der linke Z-Wagen sitzt höher).
HUB_OUTER = tel.CAB_X0 - 3.0  # Außenkante der Hubwange links
HUB_S_X = (  # tragende Innenwand, 2 mm neben der Zahnstange auf Stufe 1
    tel.Y_BARS_LEFT[1][0] - tel.BELT_T - tel.MIN_GAP - 4.0,
    tel.Y_BARS_LEFT[1][0] - tel.BELT_T - tel.MIN_GAP,
)
HUB_RIB_X = (211.0, 214.5)  # Rippe zwischen Schraube des Z-Wagens und Z-Spindel
HUB_K_Y = (tel.Y_BAR0_FRONT - 20.0, tel.Y_BAR0_FRONT)  # Klemme um das vordere Ende von Stufe 0
HUB_BRIDGE_Y = (tel.Y_BAR0_FRONT, tel.Y_BAR0_FRONT + 2.0)
HUB_P_Y = (tel.Z_CARRIAGE_Y_RANGE[0] - tel.HUB_P_T, tel.Z_CARRIAGE_Y_RANGE[0])
HUB_TOP = -15.0
_RACK_C = (tel.Y_RACK_BAND[0] + tel.Y_RACK_BAND[1]) / 2
PINION_GEAR_Z = (_RACK_C - 4.0, _RACK_C + 4.0)  # Zahnkranz 8 mm über der Zahnstange (Riemen 6 mm)
HUB_UPPER_Z = (HUB_TOP - 4.0, HUB_TOP)  # obere Platte: drückt das Ritzel nach unten
PINION_Z = (PINION_GEAR_Z[0] - 1.5, HUB_UPPER_Z[0] - 0.2)
HUB_LOWER_Z = (PINION_Z[0] - 4.0, PINION_Z[0])  # untere Gabel: trägt das Ritzel
PINION_RING_D = 22.0  # Anlaufring über und unter dem Zahnkranz
PINION_FORK_W = 17.5  # Gabelöffnung der unteren Platte, nach vorne offen
HEX_BORE = 8.3  # Schlüsselweite der Sechskantbohrung im Ritzel (Welle SW 8, Schiebesitz)
NUT_FLANGE = (22.0, 3.5)  # Tr8-Flanschmutter: Flansch Ø, Dicke
NUT_BODY = (10.2, 15.0)
NUT_PCD = 16.0
MGN12_HOLE = 10.0  # halber Lochabstand des MGN12H-Wagens (20 × 20)
M4_NUT_AF = 7.0
STRAND_Z = (
    (tel.Y_DIFF_Z[0] + tel.Y_DIFF_Z[1]) / 2 - tel.BELT_W / 2,
    (tel.Y_DIFF_Z[0] + tel.Y_DIFF_Z[1]) / 2 + tel.BELT_W / 2,
)


def teardrop_z(cx: float, cy: float, z0: float, z1: float, d: float, tip: tuple[float, float]) -> Manifold:
    """Bohrung entlang Z mit 45°-Spitze in Richtung ``tip`` (Einheitsvektor in XY): druckbar, wenn Z waagrecht liegt."""
    r, k = d / 2, math.sqrt(0.5)
    hole = cyl("z", cx, cy, z0, z1 - z0, d)
    tx, ty = tip
    nx, ny = -ty, tx
    pts = [
        (cx + (nx + tx) * r * k, cy + (ny + ty) * r * k),
        (cx + tx * r * math.sqrt(2), cy + ty * r * math.sqrt(2)),
        (cx + (-nx + tx) * r * k, cy + (-ny + ty) * r * k),
    ]
    area = sum(pts[i][0] * pts[(i + 1) % 3][1] - pts[(i + 1) % 3][0] * pts[i][1] for i in range(3))
    if area < 0:
        pts.reverse()
    prism = Manifold.extrude(CrossSection([pts]), z1 - z0).translate((0, 0, z0))
    return hole + prism


class _Seite:
    """Maße einer Seite der Hubwange; ``mx`` spiegelt einen X-Bereich der linken Seite, wenn rechts."""

    def __init__(self, right: bool) -> None:
        self.right = right
        self.zc = tel.Z_CARRIAGE_DZ if right else tel.Z_CARRIAGE_DZ_LEFT
        self.car = tel.Z_CAR_RIGHT if right else tel.Z_CAR_LEFT
        self.car_c = (self.car[0] + self.car[1]) / 2
        self.screw = (tel.Z_SCREW_X_RIGHT if right else tel.Z_SCREW_X, tel.Z_SCREW_Y)
        self.hex = (tel.mirror_x(tel.HEX_X) if right else tel.HEX_X, tel.HEX_Y)
        self.strand = tel.Y_STRAND_X - tel.BELT_T / 2, tel.Y_STRAND_X + tel.BELT_T / 2
        if right:
            self.strand = tel.mirror(self.strand)
        # Mutterplatte knapp unter den unteren Schraubenköpfen des Z-Wagens
        top = self.zc - MGN12_HOLE - M3_HEAD / 2 - 0.5
        self.n_z = (top - 5.0, top)

    def mx(self, x0: float, x1: float) -> tuple[float, float]:
        return tel.mirror((x0, x1)) if self.right else (x0, x1)

    def bx(self, x0: float, y0: float, z0: float, x1: float, y1: float, z1: float) -> Manifold:
        a, b = self.mx(x0, x1)
        return box(a, y0, z0, b, y1, z1)


def hubwange(right: bool) -> Manifold:
    """3a/3b: Hubwange. Verbindet Stufe 0 (Klemme), Z-Wagen (Wagenplatte), Tr8-Mutter und führt das Ritzel axial."""
    s = _Seite(right)
    bar0 = tel.Y_BARS_LEFT[0]
    body = [
        # Klemme außen an Stufe 0 und innen im oberen Band (unten laufen die MGN9H-Wagen bis vor das Ende)
        s.bx(HUB_OUTER, HUB_K_Y[0], tel.Y_STAGE_Z[0], bar0[0], HUB_K_Y[1], tel.Y_STAGE_Z[1]),
        s.bx(bar0[1], HUB_K_Y[0], tel.Y_BLOCK_Z[1] + 2.0, HUB_S_X[1], HUB_K_Y[1], HUB_TOP),
        # Steg vor dem Ende von Stufe 0; im Spalt bleibt unten der 1:2-Riemen frei
        s.bx(HUB_OUTER, HUB_BRIDGE_Y[0], tel.Y_STAGE_Z[0], bar0[1], HUB_BRIDGE_Y[1], HUB_TOP),
        s.bx(bar0[1], HUB_BRIDGE_Y[0], STRAND_Z[1] + tel.MIN_GAP, HUB_S_X[1], HUB_BRIDGE_Y[1], HUB_TOP),
        # Innenwand bis zur Wagenplatte
        s.bx(*HUB_S_X[:1], HUB_BRIDGE_Y[0], tel.Y_BLOCK_Z[0], HUB_S_X[1], HUB_P_Y[1], HUB_TOP),
        # Rippe außen (zwischen äußerer Wagenschraube und Ritzel)
        s.bx(HUB_RIB_X[0], HUB_BRIDGE_Y[0], tel.Y_STAGE_Z[0], HUB_RIB_X[1], tel.HUB_PLATE_Y1, HUB_TOP),
        # untere Gabel und obere Platte für das Ritzel
        s.bx(HUB_OUTER, HUB_BRIDGE_Y[0], HUB_LOWER_Z[0], HUB_S_X[1], tel.HUB_PLATE_Y1, HUB_LOWER_Z[1]),
        s.bx(HUB_OUTER, HUB_BRIDGE_Y[0], HUB_UPPER_Z[0], HUB_S_X[1], tel.HUB_PLATE_Y1, HUB_UPPER_Z[1]),
    ]
    # Wagenplatte und Mutterplatte
    p_top = (s.zc + tel.Z_CARRIAGE_HALF) if not right else -20.0
    if right:
        low_x0 = s.strand[1] + tel.MIN_GAP
        body += [
            box(tel.mirror(HUB_S_X)[0], HUB_P_Y[0], tel.Y_BLOCK_Z[0], s.car[1], HUB_P_Y[1], p_top),
            box(low_x0, HUB_P_Y[0], s.zc - tel.Z_CARRIAGE_HALF, s.car[1], HUB_P_Y[1], tel.Y_BLOCK_Z[0] + 0.5),
            box(low_x0, 144.0, s.n_z[0], tel.mirror((HUB_OUTER, HUB_OUTER))[1] + 1.5, HUB_P_Y[1], s.n_z[1]),
        ]
    else:
        body += [
            box(HUB_OUTER, HUB_P_Y[0], tel.Y_DIFF_Z[1], HUB_S_X[1], HUB_P_Y[1], p_top),
            box(HUB_OUTER, 144.0, s.n_z[0], HUB_S_X[1], HUB_P_Y[1], s.n_z[1]),
        ]
    m = union(body)
    hx, hy = s.hex
    up = (0.0, -1.0)  # Druck: Wagenplatte unten, -Y zeigt nach oben
    cuts = [
        # Fenster für das Ritzel in Innenwand und Rippe
        s.bx(HUB_S_X[0] - 1, HUB_BRIDGE_Y[1], HUB_LOWER_Z[1], HUB_S_X[1] + 1, tel.HUB_PLATE_Y1 + 2, HUB_UPPER_Z[0]),
        s.bx(HUB_RIB_X[0] - 1, HUB_BRIDGE_Y[1], HUB_LOWER_Z[1], HUB_RIB_X[1] + 1, tel.HUB_PLATE_Y1 + 2, HUB_UPPER_Z[0]),
        # untere Gabel nach vorne offen, obere Platte mit Loch für die Welle
        teardrop_z(hx, hy, HUB_LOWER_Z[0] - 1, HUB_LOWER_Z[1] + 1, PINION_FORK_W, up),
        box(
            hx - PINION_FORK_W / 2,
            hy,
            HUB_LOWER_Z[0] - 1,
            hx + PINION_FORK_W / 2,
            tel.HUB_PLATE_Y1 + 1,
            HUB_LOWER_Z[1] + 1,
        ),
        teardrop_z(hx, hy, HUB_UPPER_Z[0] - 1, HUB_UPPER_Z[1] + 1, 13.0, up),
        # Z-Spindel mit Flanschmutter unter der Mutterplatte (Schrauben von unten in die Platte)
        teardrop_z(*s.screw, s.n_z[0] - 1, s.n_z[1] + 1, NUT_BODY[0] + 0.4, up),
    ]
    for k in range(4):
        a = math.radians(45 + 90 * k)
        cuts.append(
            cyl(
                "z",
                s.screw[0] + NUT_PCD / 2 * math.cos(a),
                s.screw[1] + NUT_PCD / 2 * math.sin(a),
                s.n_z[0] - 1,
                6.0,
                M3_TAP,
            )
        )
    # Z-Wagen: 4 × M3 von hinten durch die Wagenplatte, Köpfe versenkt
    for dx in (-MGN12_HOLE, MGN12_HOLE):
        for dz in (-MGN12_HOLE, MGN12_HOLE):
            x, z = s.car_c + dx, s.zc + dz
            cuts.append(cyl("y", x, HUB_P_Y[0] - 1, z, tel.HUB_P_T + 2, M3_CLEAR))
            cuts.append(cyl("y", x, HUB_P_Y[0] - 20, z, 20 + 3.0, M3_HEAD + 0.3))
    # Stufe 0: Schlitz und 4 × M4 quer (oben mit Muttertasche in der inneren Klemme)
    cuts.append(s.bx(bar0[0], HUB_K_Y[0] - 1, tel.Y_STAGE_Z[0] - 1, bar0[1], HUB_K_Y[1], tel.Y_STAGE_Z[1] + 0.2))
    for y in (HUB_K_Y[0] + 5.0, HUB_K_Y[1] - 5.0):
        for z in (tel.Y_STAGE_Z[0] + 6.0, tel.Y_STAGE_Z[1] - 5.0):
            x0, x1 = s.mx(HUB_OUTER - 1, HUB_S_X[1] + 1)
            cuts.append(cyl("x", x0, y, z, x1 - x0, M4_CLEAR))
        nut_x0, nut_x1 = s.mx(HUB_S_X[1] - 3.5, HUB_S_X[1] + 1)
        nut = rotate(cylinder(nut_x1 - nut_x0, M4_NUT_AF / math.sqrt(3), M4_NUT_AF / math.sqrt(3), 6), (0, 90, 0))
        cuts.append(nut.translate((nut_x0, y, tel.Y_STAGE_Z[1] - 5.0)))
    m = m - union(cuts)
    if right:  # dahinter fährt der X-Motor ein: über Z -20 nichts innen vor HUB_PLATE_Y1
        m = m - box(
            tel.mirror(HUB_S_X)[0] - 1, tel.HUB_PLATE_Y1, -20.0, tel.X_MOTOR_X[1] + tel.MIN_GAP, HUB_P_Y[1] + 1, 10.0
        )
    return m


def hubwange_print(right: bool) -> Manifold:
    """Wagenplatte unten: Platten und Wände stehen senkrecht, die Löcher für den Z-Wagen ebenfalls."""
    return rot_to_bed(hubwange(right), [[1, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, HUB_P_Y[1]]])


def ritzel() -> Manifold:
    """3c: Ritzel GT2, 44 Zähne, Sechskantbohrung SW 8,3; Anlaufringe oben und unten. Zahnform angenähert."""
    od = tel.Y_PINION_OD
    lower = PINION_GEAR_Z[0] - PINION_Z[0]
    gear_h = PINION_GEAR_Z[1] - PINION_GEAR_Z[0]
    upper = PINION_Z[1] - PINION_GEAR_Z[1]
    gear = cylinder(gear_h, od / 2, od / 2, 176).translate((0, 0, lower))
    gaps = []
    for i in range(tel.Y_PINION_TEETH):
        a = 2 * math.pi * i / tel.Y_PINION_TEETH
        rc = od / 2 - 0.15
        gaps.append(cyl("z", rc * math.cos(a), rc * math.sin(a), lower - 0.5, gear_h + 1.0, 1.2, segments=16))
    gear = gear - union(gaps)
    rings = cylinder(lower, PINION_RING_D / 2, PINION_RING_D / 2, SEG) + cylinder(
        upper, PINION_RING_D / 2, PINION_RING_D / 2, SEG
    ).translate((0, 0, lower + gear_h))
    bore = cylinder(PINION_Z[1] - PINION_Z[0] + 2, HEX_BORE / math.sqrt(3), HEX_BORE / math.sqrt(3), 6).translate(
        (0, 0, -1)
    )
    return (gear + rings) - bore


def lagerkopf(right: bool) -> Manifold:
    """3d/3e: Lagerkopf auf der Deckplatte für Z-Spindel und Sechskantwelle einer Seite, je ein 608ZZ.

    Die Lager sitzen in zwei Höhen, weil die Wellen nur 20 mm auseinander stehen: Spindel unten, Sechskantwelle oben
    (ihr Ende ist auf Ø8 abgedreht). Darüber laufen die Riemen im Dachfach.
    """
    sx, sy = (tel.Z_SCREW_X_RIGHT if right else tel.Z_SCREW_X), tel.Z_SCREW_Y
    hx, hy = (tel.mirror_x(tel.HEX_X) if right else tel.HEX_X), tel.HEX_Y
    mx_, my_ = (sx + hx) / 2, (sy + hy) / 2
    ux, uy = hx - sx, hy - sy
    ln = math.hypot(ux, uy)
    nx, ny = -uy / ln, ux / ln
    holes = [(mx_ + nx * 19.0, my_ + ny * 19.0), (mx_ - nx * 19.0, my_ - ny * 19.0)]
    h = 16.0
    body = Manifold.batch_hull([cyl("z", sx, sy, 0, h, 30.0), cyl("z", hx, hy, 0, h, 30.0)])
    body = body + Manifold.batch_hull([cyl("z", x, y, 0, 5.0, 12.0) for x, y in [*holes, (mx_, my_)]])
    cuts = [
        cyl("z", sx, sy, -1, 8.0, 22.2),  # 608ZZ der Spindel von unten
        cyl("z", hx, hy, h - 7.0, 8.0, 22.2),  # 608ZZ der Sechskantwelle von oben
        drill_z(sx, sy, 10.0),
        drill_z(hx, hy, 10.5),  # Sechskant SW 8 läuft bis unter das Lager durch
    ]
    cuts += [drill_z(x, y, M4_CLEAR) for x, y in holes]
    return (body - union(cuts)).translate((-mx_, -my_, 0))


def motorhalter_nema11() -> Manifold:
    """3f: Winkel für den X-Motor NEMA11 hinten an der Brücke (2020), Welle nach unten, Riemenrad unter der Platte."""
    x0, x1 = tel.X_MOTOR_X
    y_back = tel.CAB_FRONT - tel.PROFILE  # Brückenrückseite in Parkstellung
    plate_z = (tel.X_MOTOR_Z[0] - tel.X_MOTOR_PLATE_T, tel.X_MOTOR_Z[0])
    plate = box(x0, y_back + tel.X_MOTOR_DY[0], plate_z[0], x1, y_back, plate_z[1])
    flange = box(x0, y_back - tel.X_MOTOR_BRACKET, plate_z[0], x1, y_back, tel.BRIDGE_Z[1])
    cx, cy = (x0 + x1) / 2, y_back + (tel.X_MOTOR_DY[0] + tel.X_MOTOR_DY[1]) / 2
    cuts = [drill_z(cx, cy, 22.5, -100, 100)]  # Zentrierbund und Riemenrad
    cuts += [drill_z(cx + dx, cy + dy, 2.9, -100, 100) for dx in (-11.5, 11.5) for dy in (-11.5, 11.5)]
    slot_z_mid = (tel.BRIDGE_Z[0] + tel.BRIDGE_Z[1]) / 2
    for x in (x0 + 6.0, x1 - 6.0):
        cuts.append(rotate(slot_z(0, 0, M5_CLEAR, 4.0, along="x"), (90, 0, 0)).translate((x, y_back + 1, slot_z_mid)))
    return (plate + flange) - union(cuts)


BRACKET_T = 5.0


def brueckenwinkel() -> Manifold:
    """3g: Winkel zwischen dem vorderen Ende von Stufe 2 und der Brücke (2020), innen an der Stufe (links gezeichnet)."""
    bar2 = tel.Y_BARS_LEFT[2]
    y0, y1 = tel.CAB_FRONT - tel.PROFILE, tel.CAB_FRONT
    plate = box(bar2[1], y0, tel.Y_STAGE_Z[0], bar2[1] + BRACKET_T, y1, tel.BRIDGE_Z[0])
    tab = box(bar2[0], y0, tel.BRIDGE_Z[0] - 5.0, bar2[1] + 20.0, y1, tel.BRIDGE_Z[0])
    cuts = [drill_z(bar2[1] + 12.0, (y0 + y1) / 2, M5_CLEAR, -100, 100)]
    for y in (y0 + 5.0, y1 - 5.0):
        for z in (tel.Y_STAGE_Z[0] + 6.0, tel.Y_STAGE_Z[1] - 6.0):
            cuts.append(cyl("x", bar2[1] - 1, y, z, BRACKET_T + 2, M3_CLEAR))
    return (plate + tab) - union(cuts)


# --- Alu-Teile und Riemenklemmen von Stufe 1 ---------------------------------------------------------------------------
ALU_DIR = OUT_DIR.parent / "alu"
BAR1_C = (tel.Y_BARS_LEFT[1][0] + tel.Y_BARS_LEFT[1][1]) / 2  # Mitte von Stufe 1 links; die Rollen sitzen darunter
_END_C_Y = (tel.Y_END_FRONT[1] + tel.Y_END_BACK[0]) / 2  # Drehpunkt vorne <-> hinten (180° um Z)


def _turn_end(m: Manifold) -> Manifold:
    """Vorderes Teil von Stufe 1 um 180° um Z auf das hintere Ende drehen (Achse unter der Mitte von Stufe 1)."""
    return m.transform([[-1, 0, 0, 2 * BAR1_C], [0, -1, 0, 2 * _END_C_Y], [0, 0, 1, 0]])


def _to_right(m: Manifold) -> Manifold:
    return m.mirror((1, 0, 0)).translate((2 * tel.PLATE_X, 0, 0))


def endwinkel_alu() -> Manifold:
    """Alu-Endwinkel von Stufe 1, vorne links in Parkstellung (nicht gedruckt: Winkelprofil, gesägt und gebohrt).

    Senkrechter Schenkel außen an Stufe 1, geklemmt von den vier Schrauben des MGN9H-Wagens auf der anderen Seite;
    waagrechter Schenkel unter Stufe 1 (dort 13 × 36 mm ausgeklinkt) mit M3-Gewinde für die Achsschraube der Rolle.
    """
    t, leg, foot = tel.END_ANGLE_T, tel.END_ANGLE_LEG, tel.END_ANGLE_FOOT
    face = tel.Y_BARS_LEFT[1][0]
    y0, y1 = tel.Y_END_FRONT
    z0 = tel.Y_END_PLATE_Z[0]
    body = box(face - t, y0, z0, face, y1, z0 + leg) + box(face - t, y0, z0, face - t + foot, y1, z0 + t)
    block = tel.Y_GUIDE1_BLOCK
    zc = (tel.Y_BLOCK_Z[0] + tel.Y_BLOCK_Z[1]) / 2
    cuts = [
        cyl("x", face - t - 1, block + dy, zc + dz, t + 2, M3_CLEAR)
        for dy in (-tel.MGN9H_HOLES[1] / 2, tel.MGN9H_HOLES[1] / 2)
        for dz in (-tel.MGN9H_HOLES[0] / 2, tel.MGN9H_HOLES[0] / 2)
    ]
    cuts.append(cyl("z", BAR1_C, tel.Y_PULLEY_FRONT, z0 - 1, t + 2, M3_TAP))
    return body - union(cuts)


ENDWINKEL_MASSE = {
    "profil": f"Alu-Winkel {tel.END_ANGLE_LEG:g} × {tel.END_ANGLE_FOOT:g} × {tel.END_ANGLE_T:g} (EN AW-6060), "
    "z. B. aus 25 × 15 × 3 mit gekürztem Schenkel",
    "laenge_mm": tel.END_ANGLE_L,
    "menge": 4,
    "bohrungen": "senkrechter Schenkel 4 × Ø3,4 im Lochbild des MGN9H (15 × 16, Mitte 19,95 mm vom Ende, 13 mm über "
    "der Unterkante); waagrechter Schenkel M3-Gewinde 9 mm vom Ende, 5 mm vom Außenrand",
    "dazu": "Stufe 1 an beiden Enden unten 13 × 36 mm ausklinken; Umlenkrolle GT2 20 Z mit Bord, Bohrung 3, an "
    "M3 × 12 ISO 7380 von unten",
}


def riemenklemme_teleskop() -> Manifold:
    """3h: Klemme für das Ende eines 1:2-Riemens an Stufe 0 (links gezeichnet, Y 0 bis Klemmenlänge).

    Der Riemen wird von oben in den Schlitz gedrückt; Rippen im Zahnabstand greifen in die Zähne. Zwei M3 von der
    Außenseite der Stufe in die Klemme. An Stufe 2 und auf der rechten Seite dasselbe Teil, um 180° gedreht.
    """
    face = tel.Y_BARS_LEFT[0][1]
    c = tel.Y_STRAND_X
    belt = (c - tel.BELT_T / 2, c + tel.BELT_T / 2)
    slot = (belt[0] - 0.1, belt[1] + 0.05)
    jaw = slot[1] + 1.6  # 2 mm Luft zu Stufe 1
    z0, z1 = tel.Y_STAGE_Z[0], tel.Y_BLOCK_Z[0] - tel.MIN_GAP
    length = tel.ANCHOR_L
    body = box(face, 0, z0, jaw, length, z1)
    slot_cut = box(slot[0], -1, z0 + 2.0, slot[1], length + 1, z1 + 1)
    ribs = [
        box(belt[0] + (tel.BELT_T - tel.GT2_TOOTH_H) - 0.03, y - 0.5, z0 + 1.5, slot[1] + 0.2, y + 0.5, z1 + 0.5)
        for y in [1.0 + 2.0 * i for i in range(int(length / 2))]
    ]
    holes = [cyl("x", face - 1, y, z0 + 5.5, 5.0, M3_TAP) for y in (3.0, length - 3.0)]
    return (body - (slot_cut - union(ribs))) - union(holes)


def _klemmen_aufbau() -> dict[str, Manifold]:
    (a0, a1), (b0, b1) = tel.anchor_positions()
    k = riemenklemme_teleskop()
    turned = k.transform([[-1, 0, 0, 2 * BAR1_C], [0, -1, 0, tel.ANCHOR_L], [0, 0, 1, 0]])
    out = {}
    for side, right in (("links", False), ("rechts", True)):
        f = _to_right if right else (lambda m: m)
        out[f"Klemme Stufe 0 hinten {side}"] = f(k.translate((0, a0, 0)))
        out[f"Klemme Stufe 0 vorne {side}"] = f(k.translate((0, a1, 0)))
        out[f"Klemme Stufe 2 hinten {side}"] = f(turned.translate((0, b0, 0)))
        out[f"Klemme Stufe 2 vorne {side}"] = f(turned.translate((0, b1, 0)))
    return out


def _swept_y(m: Manifold, dy: float, g: float = 1.5) -> Manifold:
    """Hüllquader eines Teils, das relativ um ``dy`` in Y wandert, mit ``g`` Luft rundum."""
    x0, y0, z0, x1, y1, z1 = m.bounding_box()
    return box(x0 - g, min(y0, y0 + dy) - g, z0 - g, x1 + g, max(y1, y1 + dy) + g, z1 + g)


def _teleskop_huellen() -> dict[str, Manifold]:
    """Bauraum, den bewegte oder feste Teile um die Hubwange beanspruchen (Z bezogen auf die Zinkenoberkante)."""
    zlo, zhi = -200.0, 200.0  # Hub: Wellen, Spindeln und Pfosten laufen relativ zur Hubwange ganz durch
    stroke1, stroke2 = tel.TEL_MAX / 2, tel.TEL_MAX
    g = 1.5  # Luft, die bewegte Teile mindestens haben sollen
    out: dict[str, Manifold] = {}
    for side, right in (("links", False), ("rechts", True)):
        mir = tel.mirror if right else (lambda r: r)
        b1, b2 = tel.Y_BARS_LEFT[1], tel.Y_BARS_LEFT[2]
        rack = (b1[0] - tel.BELT_T, b1[0])
        y_back, y_front = tel.Y_STAGE_BACK, tel.CAB_FRONT
        xb, xr = mir((b1[0] - g, b1[1] + g)), mir((rack[0] - g, rack[1]))
        out[f"Stufe 1 {side}"] = box(
            xb[0], y_back, tel.Y_STAGE_Z[0] - g, xb[1], y_front + stroke1, tel.Y_STAGE_Z[1] + g
        ) + box(xr[0], y_back, tel.Y_RACK_BAND[0], xr[1], y_front + stroke1, tel.Y_RACK_BAND[1] + g)
        x = mir((b2[0] - g, b2[1] + g))
        out[f"Stufe 2 {side}"] = box(x[0], y_back, tel.Y_STAGE_Z[0] - g, x[1], y_front + stroke2, tel.Y_STAGE_Z[1] + g)
        x = mir((tel.Y_GAPS_LEFT[0][0] + 2.0 - g, tel.Y_GAPS_LEFT[0][1] + g))  # MGN9H an Stufe 1 bis vor Stufe 0
        out[f"MGN9H-Wagen {side}"] = box(
            x[0], y_back, tel.Y_BLOCK_Z[0] - g, x[1], tel.Y_BAR0_FRONT - 2.0 + g, tel.Y_BLOCK_Z[1] + g
        )
        x = mir((tel.Y_STRAND_X - tel.BELT_T / 2 - 0.5, tel.Y_STRAND_X + tel.BELT_T / 2 + 0.5))
        out[f"1:2-Riemen {side}"] = box(x[0], y_back, STRAND_Z[0] - 0.5, x[1], y_front + stroke1, STRAND_Z[1] + 0.5)
        s = _Seite(right)
        out[f"Sechskantwelle {side}"] = cyl("z", *s.hex, zlo, zhi - zlo, 2 * tel.HEX_R + 2 * g)
        out[f"Z-Spindel {side}"] = cyl("z", *s.screw, zlo, zhi - zlo, 2 * tel.Z_SCREW_R + 2.0)  # läuft in der Mutter
        post = tel.POST_RIGHT if right else tel.POST_LEFT
        out[f"Pfosten {side}"] = box(post[0], tel.CAB_FRONT - tel.PROFILE, zlo, post[1], tel.CAB_FRONT, zhi)
        out[f"Z-Schiene {side}"] = box(
            post[0], tel.Z_CARRIAGE_Y_RANGE[1] - 8.0, zlo, post[1], tel.CAB_FRONT - tel.PROFILE, zhi
        )
        out[f"Ritzel {side}"] = cyl("z", *s.hex, PINION_GEAR_Z[0] - 0.5, 9.0, tel.Y_PINION_OD + 2 * g)
    xm = tel.X_MOTOR_X
    out["X-Motor"] = box(
        xm[0] - g,
        tel.CAB_FRONT - tel.PROFILE + tel.X_MOTOR_DY[0] - g,
        tel.X_BELT_Z[0] - 1.0 - g,
        xm[1] + g,
        tel.CAB_FRONT + stroke2,
        tel.X_MOTOR_Z[1],
    )
    out["Querauszug"] = box(
        tel.STAGE_LEFT[1],
        tel.CAB_FRONT - tel.PROFILE - tel.X_TEL_D,
        tel.X_TEL_Z[0],
        tel.STAGE_RIGHT[0],
        tel.CAB_FRONT - tel.PROFILE,
        tel.X_TEL_Z[1],
    )
    return out


def pruefe_teleskop() -> list[str]:
    """Hubwangen, Ritzel und Halter dürfen keinen Bauraum der anderen Teile schneiden."""
    fehler = []
    huellen = _teleskop_huellen()
    for side, right in (("links", False), ("rechts", True)):
        hw = hubwange(right)
        for name, h in huellen.items():
            if name.startswith("Ritzel") and name.endswith(side):
                continue
            v = (hw ^ h).volume()
            if v > 0.01:
                fehler.append(f"Hubwange {side} schneidet {name} ({v:.1f} mm³)")
        s = _Seite(right)
        pin = ritzel().translate((*s.hex, PINION_Z[0]))
        if (pin ^ hw).volume() > 0.01:
            fehler.append(f"Ritzel {side} klemmt in der Hubwange")
        for name in (f"Stufe 1 {side}", f"Stufe 2 {side}", f"Pfosten {side}", f"Z-Spindel {side}"):
            if name.startswith("Stufe 1"):
                continue  # das Ritzel greift in die Zahnstange
            if (pin ^ huellen[name]).volume() > 0.01:
                fehler.append(f"Ritzel {side} schneidet {name}")
        # Ritzel muss die Zahnstange erreichen, aber nicht in Stufe 1 selbst greifen
        b1 = tel.mirror(tel.Y_BARS_LEFT[1]) if right else tel.Y_BARS_LEFT[1]
        if (pin ^ box(b1[0], -500, -100, b1[1], 500, 100)).volume() > 0.01:
            fehler.append(f"Ritzel {side} läuft in Stufe 1")
    mh = motorhalter_nema11()
    for name in (
        "Pfosten rechts",
        "Z-Schiene rechts",
        "Querauszug",
        "Stufe 1 rechts",
        "Z-Spindel rechts",
        "Sechskantwelle rechts",
    ):
        if (mh ^ huellen[name]).volume() > 0.01:
            fehler.append(f"Motorhalter schneidet {name}")
    bw = brueckenwinkel()
    for name in ("Stufe 1 links", "Querauszug", "Pfosten links"):
        if (bw ^ huellen[name]).volume() > 0.01:
            fehler.append(f"Brückenwinkel schneidet {name}")
    # Alu-Endwinkel und Riemenklemmen an Stufe 1, 0 und 2
    s1 = tel.TEL_MAX / 2
    g = 1.5
    for side, right in (("links", False), ("rechts", True)):
        f = _to_right if right else (lambda m: m)
        front, back = f(endwinkel_alu()), f(_turn_end(endwinkel_alu()))
        zw = tel.Z_CAR_RIGHT if right else tel.Z_CAR_LEFT
        zc = tel.Z_CARRIAGE_DZ if right else tel.Z_CARRIAGE_DZ_LEFT
        zwagen = box(
            zw[0] - g,
            tel.Z_CARRIAGE_Y_RANGE[0],
            zc - tel.Z_CARRIAGE_HALF,
            zw[1] + g,
            tel.Z_CARRIAGE_Y_RANGE[1],
            zc + tel.Z_CARRIAGE_HALF,
        )
        for name in (
            f"Pfosten {side}",
            f"Z-Schiene {side}",
            f"Stufe 2 {side}",
            f"1:2-Riemen {side}",
            f"Sechskantwelle {side}",
            f"Z-Spindel {side}",
        ):
            for wname, w in (("vorne", front), ("hinten", back)):
                if (w ^ huellen[name]).volume() > 0.01:
                    fehler.append(f"Endwinkel {wname} {side} schneidet {name}")
        if (front ^ zwagen).volume() > 0.01:
            fehler.append(f"Endwinkel vorne {side} schneidet den Z-Wagen")
        bar1 = f(
            box(tel.Y_BARS_LEFT[1][0], -500, tel.Y_STAGE_Z[0] + 13.0, tel.Y_BARS_LEFT[1][1], 500, tel.Y_STAGE_Z[1])
        )
        for wname, w in (("vorne", front), ("hinten", back)):
            if (w ^ bar1).volume() > 0.01:
                fehler.append(f"Endwinkel {wname} {side} steckt in Stufe 1")
        klemmen = {k: v for k, v in _klemmen_aufbau().items() if k.endswith(side)}
        for kname, kl in klemmen.items():
            if (kl ^ huellen[f"Stufe 1 {side}"]).volume() > 0.01:
                fehler.append(f"{kname} schneidet Stufe 1")
            if "Stufe 0" in kname:  # Stufe 1 mit Wagen und Endwinkeln fährt daran nach vorne vorbei
                movers = [huellen[f"MGN9H-Wagen {side}"], _swept_y(back, s1), _swept_y(front, s1)]
            else:  # gegenüber Stufe 2 wandern Stufe 1 und ihre Teile nach hinten
                movers = [_swept_y(back, -s1), _swept_y(front, -s1)]
            if any((kl ^ m).volume() > 0.01 for m in movers):
                fehler.append(f"{kname} streift einen Endwinkel oder MGN9H-Wagen")
        names = list(klemmen)
        for i, a in enumerate(names):
            for b_ in names[i + 1 :]:
                if (klemmen[a] ^ klemmen[b_]).volume() > 0.01:
                    fehler.append(f"{a} überschneidet {b_}")
    return fehler


def trennboden_halter_schacht() -> Manifold:
    """3s: Klemmhalter für den 6-mm-Dampfsperre-Trennboden bei Z=120..126 mm (PETG, ohne Überhänge druckbar)."""
    spine = box(0, 0, 0, 35, 7, 28)
    lower_lip = box(0, 7, 0, 35, 24, 6.0)
    upper_lip = box(0, 7, 12.2, 35, 24, 18.0)
    body = spine + lower_lip + upper_lip

    cuts: list[Manifold] = []
    for x in (10.0, 25.0):
        # M5-Befestigungsbohrungen oben am Rückensteg (frei zugänglich oberhalb der Klemmlippe Z=18)
        cuts.append(cyl("y", x, -1, 23.0, 9, M5_CLEAR))
        # M3-Klemmbohrungen mit Ruthex-Einsatz durch die obere Klemmlippe auf die 6-mm-Trennplatte
        cuts.append(drill_z(x, 16.5, M3_CLEAR, 11.5, 19.0))
        cuts.append(cyl("z", x, 16.5, 12.2, 6.5, M3_INSERT))
    return body - union(cuts)


# --- Katalog --------------------------------------------------------------------------------------------------------------
def _katalog() -> list[tuple[Teil, Callable[[], Manifold]]]:
    kaemme = fachkaemme_aufbau()
    wanne_l, wanne_r = _wanne_haelften()
    flat_wanne = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0]]

    def comb(name: str, right: bool) -> Callable[[], Manifold]:
        return lambda: _comb_print(kaemme[name], right)

    T = Teil
    return [
        (
            T(
                "1a",
                "Servohalter Türöffner",
                1,
                "tuer_servohalter.stl",
                1,
                "ASA",
                4,
                35,
                "Gyroid",
                "keine",
                "Platte unten",
                "Mit 3M VHB auf der Druckeroberseite, Vorderkante bündig mit der Front; Servo steht, nur das Horn "
                "schwenkt über die Kante (nichts vor dem Display). Laschenhöhe 16 mm angenommen, am Servo messen.",
            ),
            lambda: lay_flat(tuer_servohalter()),
        ),
        (
            T(
                "1b",
                "Kniehebel-Schubstange",
                1,
                "tuer_schubstange.stl",
                1,
                "PETG",
                5,
                50,
                "Linien",
                "keine",
                "flach",
                "M3-Kugelgelenke mit Mutter; Stichmaß 90 mm.",
            ),
            lambda: lay_flat(tuer_schubstange()),
        ),
        (
            T(
                "1c",
                "Klemmclip Glastür",
                1,
                "tuer_klemmclip.stl",
                1,
                "PETG",
                4,
                40,
                "Gyroid",
                "keine",
                "Außenseite unten",
                "Winkel nur außen und auf der Glaskante, mit VHB; keine Innenwand, passt bei jedem Spalt zum Rahmen. "
                "Obere Leiste 3 mm für 4-mm-Glas (Annahme, messen).",
            ),
            lambda: lay_flat(tuer_klemmclip()),
        ),
        (
            T(
                "1d",
                "Endschalterhalter Tür offen",
                1,
                "tuer_endschalterhalter.stl",
                1,
                "PETG",
                3,
                30,
                "Gyroid",
                "keine",
                "Fuß unten",
                "KW12 mit 2× M2 selbstschneidend; „Tür zu“ meldet der Türsensor des P2S.",
            ),
            lambda: lay_flat(tuer_endschalterhalter()),
        ),
        (
            T(
                "2a",
                "Fachkamm vorne rechts",
                2,
                "fachkamm_vorne_rechts.stl",
                1,
                "PETG",
                4,
                30,
                "Gyroid",
                "keine",
                "Anlagefläche am Steher unten",
                "2× M5×10 Senkkopf mit Nutenstein; Einlaufschräge vorne.",
            ),
            comb("fachkamm_vorne_rechts", True),
        ),
        (
            T(
                "2a",
                "Fachkamm vorne links",
                2,
                "fachkamm_vorne_links.stl",
                1,
                "PETG",
                4,
                30,
                "Gyroid",
                "keine",
                "Anlagefläche am Steher unten",
                "Spiegelbild von vorne rechts.",
            ),
            comb("fachkamm_vorne_links", False),
        ),
        (
            T(
                "2b",
                "Fachkamm hinten rechts mit Lichtschranken",
                2,
                "fachkamm_hinten_rechts.stl",
                1,
                "PETG",
                4,
                30,
                "Gyroid",
                "keine",
                "Anlagefläche am Steher unten",
                "Anschlag hinter der Platte, 4 Taschen für TCST2103 (2× M3 je Sensor); Sensorlage am Aufbau prüfen.",
            ),
            comb("fachkamm_hinten_rechts", True),
        ),
        (
            T(
                "2b",
                "Fachkamm hinten links",
                2,
                "fachkamm_hinten_links.stl",
                1,
                "PETG",
                4,
                30,
                "Gyroid",
                "keine",
                "Anlagefläche am Steher unten",
                "Anschlag hinter der Platte, ohne Sensoren.",
            ),
            comb("fachkamm_hinten_links", False),
        ),
        (
            T(
                "3l",
                "Z-Reibbremse (M18)",
                3,
                "z_reibbremse.stl",
                1,
                "PETG",
                5,
                50,
                "Gyroid",
                "keine",
                "Flansch unten",
                "An der Seitenfläche der Säule; Filzklotz Ø6 mit Feder und M4-Madenschraube hält die Spindel bei Not-Halt.",
            ),
            lambda: rot_to_bed(z_reibbremse(), [[0, 1, 0, 0], [0, 0, 1, 0], [1, 0, 0, 0]]),
        ),
        (
            T(
                "3m",
                "Motorhalter Schiene",
                3,
                "motorhalter.stl",
                1,
                "ASA",
                5,
                40,
                "Gyroid",
                "keine",
                "Fuß unten",
                "NEMA17 für den Riemen der Tischschiene, am Schienenende (Home-Seite).",
            ),
            lambda: lay_flat(motorhalter()),
        ),
        (
            T(
                "3n",
                "Riemenspanner Schiene",
                3,
                "riemenspanner.stl",
                1,
                "PETG",
                4,
                40,
                "Gyroid",
                "keine",
                "flach",
                "Umlenkrolle am vorderen Schienenende.",
            ),
            lambda: lay_flat(riemenspanner()),
        ),
        (
            T(
                "3o",
                "Riemenklemme GT2",
                3,
                "riemenklemme.stl",
                2,
                "PETG",
                4,
                100,
                "Gyroid",
                "keine",
                "Zähne oben",
                "Beide Enden des Schienenriemens auf dem Riemenbock des Schienenwagens.",
            ),
            lambda: lay_flat(riemenklemme()),
        ),
        (
            T(
                "3p",
                "Endschalterhalter",
                3,
                "endschalterhalter.stl",
                2,
                "PETG",
                3,
                40,
                "Gyroid",
                "keine",
                "flach",
                "KW12 als Referenz: Schiene (Home) und Z oben.",
            ),
            lambda: lay_flat(endschalterhalter()),
        ),
        (
            T(
                "3q",
                "Schaltfahne",
                3,
                "schaltfahne.stl",
                2,
                "PETG",
                3,
                100,
                "Gyroid",
                "keine",
                "flach",
                "Löst die Referenzschalter aus (Langloch zum Einstellen).",
            ),
            lambda: lay_flat(schaltfahne()),
        ),
        (
            T(
                "3r",
                "Kettenaufnahme",
                3,
                "kettenaufnahme.stl",
                2,
                "PETG",
                3,
                40,
                "Gyroid",
                "keine",
                "flach",
                "Energiekette 10 × 15 zwischen Tisch und Schienenwagen.",
            ),
            lambda: lay_flat(kettenaufnahme()),
        ),
        (
            T(
                "4a",
                "Waschwanne links (Zunge, Ablauf)",
                4,
                "waschwanne_links.stl",
                1,
                "PETG",
                5,
                40,
                "Gyroid",
                "keine",
                "Boden unten",
                "Lagersitze 608ZZ oben offen; Ablauf Ø5 mit Schlauchtülle Ø8 an der Rückwand; Fuge mit neutralem Silikon.",
            ),
            lambda: rot_to_bed(wanne_l, flat_wanne),
        ),
        (
            T(
                "4b",
                "Waschwanne rechts (Getriebekammer)",
                4,
                "waschwanne_rechts.stl",
                1,
                "PETG",
                5,
                40,
                "Gyroid",
                "keine",
                "Boden unten",
                "Trennwand mit 2 Wellendichtringen 8 × 14 × 4 (Lippe zum Bad), trockene Getriebekammer, 608ZZ außen in "
                "der Stirnwand, Lagerbock hinten mit 625ZZ und 2 Inserts M3, 625ZZ blind vorne; 2× M4 durch die "
                "Überlappung. Kammer nie fluten: IPA nur bis unter die Oberkante der Trennwand.",
            ),
            lambda: rot_to_bed(wanne_r, flat_wanne),
        ),
        (
            T(
                "4c",
                "N20-Halter",
                4,
                "n20_halter.stl",
                1,
                "PETG",
                4,
                40,
                "Gyroid",
                "keine",
                "flach",
                "Ein N20 (150 U/min) hinter der Rückwand treibt die Querwelle; die Schrägräder drehen die Walzen gegenläufig.",
            ),
            lambda: lay_flat(n20_halter()),
        ),
        (
            T(
                "4d",
                "Antriebskupplung",
                4,
                "antriebskupplung.stl",
                1,
                "PETG",
                4,
                100,
                "Linien",
                "keine",
                "stehend",
                "3-mm-D-Welle des N20 auf die Querwelle Ø5, je M3-Madenschraube.",
            ),
            lambda: lay_flat(antriebskupplung()),
        ),
        *[
            (
                T(
                    tid,
                    name,
                    4,
                    datei,
                    1,
                    "PETG",
                    4,
                    100,
                    "Linien",
                    "keine",
                    lage,
                    hinweis,
                ),
                build,
            )
            for tid, name, datei, lage, hinweis, build in (
                (
                    "4i",
                    "Walzenrad rechtssteigend",
                    "walzenrad_rechts.stl",
                    "Zahnkranz unten",
                    "Schrägrad 45°, Modul 1, 10 Zähne, auf die hintere Walze (D-Fläche 0,5 mm an die Welle feilen); "
                    "kämmt mit 4k.",
                    lambda: lay_flat(walzenrad(True)),
                ),
                (
                    "4j",
                    "Walzenrad linkssteigend",
                    "walzenrad_links.stl",
                    "Zahnkranz unten",
                    "Wie 4i, linkssteigend, auf die vordere Walze; kämmt mit 4l.",
                    lambda: lay_flat(walzenrad(False)),
                ),
                (
                    "4k",
                    "Wellenrad rechtssteigend",
                    "wellenrad_rechts.stl",
                    "Zahnkranz unten",
                    "Schrägrad 45° auf der Querwelle Ø5, M3-Madenschraube in der Nabe; Nabe nach außen.",
                    lambda: lay_flat(wellenrad(True)),
                ),
                (
                    "4l",
                    "Wellenrad linkssteigend",
                    "wellenrad_links.stl",
                    "Zahnkranz unten",
                    "Wie 4k, linkssteigend; kämmt mit 4j.",
                    lambda: lay_flat(wellenrad(False)),
                ),
            )
        ],
        (
            T(
                "4e",
                "Lüfterdüse 5015",
                4,
                "luefterduese.stl",
                1,
                "PETG",
                3,
                15,
                "Gyroid",
                "keine",
                "Einlass unten",
                "Breitschlitz 146 × 3 über der Platte.",
            ),
            lambda: lay_flat(luefterduese()),
        ),
        (
            T(
                "4f",
                "Schlauchclip IPA",
                4,
                "schlauchclip.stl",
                2,
                "PETG",
                3,
                40,
                "Gyroid",
                "keine",
                "flach",
                "Silikonschlauch 2 × 4.",
            ),
            lambda: lay_flat(schlauchclip()),
        ),
        (
            T(
                "4g",
                "Wannensockel Ecke",
                4,
                "wannensockel_ecke.stl",
                4,
                "PETG",
                4,
                30,
                "Gyroid",
                "keine",
                "Tasche oben",
                "Hebt die Wanne auf die Waschhöhe (Sockel 51 mm); Eckfuß sitzt in der Tasche, 2× M4 in die Grundplatte.",
            ),
            lambda: lay_flat(wannensockel_ecke()),
        ),
        (
            T(
                "4h",
                "Wannensockel Fuge",
                4,
                "wannensockel_fuge.stl",
                2,
                "PETG",
                4,
                30,
                "Gyroid",
                "keine",
                "Tasche oben",
                "Nimmt die Füße beider Wannenhälften an der Fuge auf und richtet sie zueinander aus.",
            ),
            lambda: lay_flat(wannensockel_fuge()),
        ),
        *[
            (
                T(tid, name, 3, datei, menge, mat, waende, infill, "Gyroid", stuetzen, lage, hinweis),
                build,
            )
            for tid, name, datei, menge, mat, waende, infill, stuetzen, lage, hinweis, build in (
                (
                    "3a",
                    "Hubwange links",
                    "hubwange_links.stl",
                    1,
                    "PETG-CF",
                    5,
                    45,
                    "keine",
                    "Wagenplatte unten",
                    "Verbindet Stufe 0 (Klemme, 4 × M4), den linken Z-Wagen MGN12H (4 × M3 von hinten, vor dem Ritzel "
                    "einschrauben) und die Tr8-Flanschmutter (unter der Mutterplatte, 4 × M3 in die Platte). Führt das "
                    "Ritzel zwischen unterer Gabel und oberer Platte; das Ritzel wird von außen eingeschoben, dann die "
                    "Sechskantwelle von oben. Unter der Wagenplatte läuft der 1:2-Riemen durch.",
                    lambda: hubwange_print(False),
                ),
                (
                    "3b",
                    "Hubwange rechts",
                    "hubwange_rechts.stl",
                    1,
                    "PETG-CF",
                    5,
                    45,
                    "keine",
                    "Wagenplatte unten",
                    "Spiegelbild von 3a, aber für den tiefer sitzenden rechten Z-Wagen am weiter außen stehenden Pfosten; "
                    "Spindel mittig hinter dem Pfosten. Über Z −20 bleibt vorne innen Platz für den X-Motor.",
                    lambda: hubwange_print(True),
                ),
                (
                    "3c",
                    "Ritzel GT2 44 Z",
                    "ritzel_44z.stl",
                    2,
                    "PETG-CF",
                    4,
                    100,
                    "keine",
                    "flach",
                    "Greift in die Zahnstange (GT2-Riemen 6 mm, Zähne nach außen) auf Stufe 1; Sechskantbohrung SW 8,3 "
                    "gleitet auf der Welle. Zahnform angenähert, vor dem Einbau an einem Riemenstück prüfen.",
                    lambda: lay_flat(ritzel()),
                ),
                (
                    "3d",
                    "Lagerkopf Dach links",
                    "lagerkopf_links.stl",
                    1,
                    "PETG-CF",
                    5,
                    50,
                    "keine",
                    "Unterseite unten",
                    "Auf der Deckplatte (2 × M4): 608ZZ für die Z-Spindel unten, 608ZZ für die Sechskantwelle oben "
                    "(Wellenende auf Ø8 abgedreht). Unten laufen beide Wellen in Bundbuchsen Ø8 im Bodenprofil.",
                    lambda: lay_flat(lagerkopf(False)),
                ),
                (
                    "3e",
                    "Lagerkopf Dach rechts",
                    "lagerkopf_rechts.stl",
                    1,
                    "PETG-CF",
                    5,
                    50,
                    "keine",
                    "Unterseite unten",
                    "Wie 3d für rechts (Spindel mittig hinter dem rechten Pfosten).",
                    lambda: lay_flat(lagerkopf(True)),
                ),
                (
                    "3f",
                    "Motorhalter NEMA11 (X)",
                    "motorhalter_nema11.stl",
                    1,
                    "ASA",
                    5,
                    50,
                    "keine",
                    "Motorplatte unten",
                    "Hinten an der Brücke (2 × M5 mit Nutenstein), Motor 28HS51 steht auf der Platte, Welle nach unten; "
                    "Riemenrad 16 Z unter der Platte im Band des X-Riemens.",
                    lambda: lay_flat(motorhalter_nema11()),
                ),
                (
                    "3g",
                    "Brückenwinkel",
                    "brueckenwinkel.stl",
                    2,
                    "PETG-CF",
                    5,
                    50,
                    "keine",
                    "Lasche unten",
                    "Verbindet das vordere Ende von Stufe 2 (innen, 4 × M3, Muttern im Spalt) mit der Brücke (M5 in die "
                    "untere Nut). Rechts um 180° gedreht.",
                    lambda: rot_to_bed(brueckenwinkel(), [[-1, 0, 0, 0], [0, 1, 0, 0], [0, 0, -1, 0]]),
                ),
                (
                    "3h",
                    "Riemenklemme 1:2-Riemen",
                    "riemenklemme_teleskop.stl",
                    8,
                    "PETG-CF",
                    4,
                    100,
                    "keine",
                    "Boden unten",
                    "Je zwei an Stufe 0 und an Stufe 2 und Seite: Riemenende von oben in den Schlitz drücken (Rippen "
                    "greifen in die Zähne), 2 × M3 von außen durch die Stufe. An Stufe 2 um 180° gedreht.",
                    lambda: lay_flat(riemenklemme_teleskop()),
                ),
            )
        ],
        (
            T(
                "3s",
                "Trennboden-Klemmschacht (6 mm)",
                3,
                "trennboden_halter_schacht.stl",
                4,
                "PETG",
                4,
                40,
                "Gyroid",
                "keine",
                "auf Stirnseite (U-Nut stehend)",
                "Klemmt die 6-mm-Dampfsperre (Z=120..126 mm) zwischen IPA-Wäsche und Magazin mit 2x M5 zum Rahmen und 2x M3 Ruthex-Klemmschraube.",
            ),
            lambda: rot_to_bed(trennboden_halter_schacht(), [[0, 1, 0, 0], [0, 0, 1, 0], [1, 0, 0, 0]]),
        ),
    ]


# --- Prüfungen ------------------------------------------------------------------------------------------------------------
def pruefe_zusammenbau() -> list[str]:
    """Platte muss frei durch Regal (alle Fächer, bis vor den Turm) und über die Waschwanne laufen."""
    fehler = []
    kaemme = union(list(fachkaemme_aufbau().values()))
    for z in pc.SLOT_Z:
        weg = box(pc.MAG_X - pc.PLATE_HALF, -pc.PLATE_HALF, z - 0.6, pc.MAG_X + pc.PLATE_HALF, pc.TOWER_Y[1] + 300, z)
        if (kaemme ^ weg).volume() > 1e-6:
            fehler.append(f"Platte stößt im Fach Z {z:.0f} an einen Fachkamm")
        auflage = box(
            pc.MAG_X - pc.PLATE_HALF, -pc.PLATE_HALF, z - 2.0, pc.MAG_X + pc.PLATE_HALF, pc.PLATE_HALF, z - 1.4
        )
        if (kaemme ^ auflage).volume() < 1.0:
            fehler.append(f"Fach Z {z:.0f}: keine Auflage unter der Platte")
    links, rechts = wanne_aufbau()
    wanne = links + rechts
    for i, sockel in enumerate(sockel_aufbau()):
        if (sockel ^ wanne).volume() > 1e-3:
            fehler.append(f"Sockel {i + 1} durchdringt die Wanne")
        if sockel.bounding_box()[5] < pc.WASH_BASE_LIFT + FOOT_H - 1e-6:
            fehler.append(f"Sockel {i + 1} trägt den Wannenboden nicht")
    ueber = box(
        pc.MAG_X - pc.PLATE_HALF,
        -pc.PLATE_HALF - 300,
        pc.WASH_Z,
        pc.MAG_X + pc.PLATE_HALF,
        pc.PLATE_HALF + 300,
        pc.WASH_Z + 0.6,
    )
    if ((links + rechts) ^ ueber).volume() > 1e-6:
        fehler.append("Platte stößt über der Waschwanne an")
    if (links ^ rechts).volume() > 1e-3:
        fehler.append("Wannenhälften überschneiden sich")
    sockel = union(sockel_aufbau())
    antrieb = antrieb_aufbau()
    for name, teil in antrieb.items():
        if (teil ^ wanne).volume() > 1e-3:
            fehler.append(f"{name} stößt an die Wanne")
        if (teil ^ sockel).volume() > 1e-3:
            fehler.append(f"{name} stößt an einen Sockel")
        if (teil ^ ueber).volume() > 1e-6:
            fehler.append(f"{name} ragt in den Weg der Platte")
    # Räder eines Paars kämmen miteinander; jedes Rad darf aber das andere Paar nicht berühren.
    for a, b in (("walzenrad_0", "wellenrad_1"), ("walzenrad_1", "wellenrad_0"), ("walzenrad_0", "walzenrad_1")):
        if (antrieb[a] ^ antrieb[b]).volume() > 1e-3:
            fehler.append(f"{a} berührt {b}")
    return fehler


def _gewicht(m: Manifold, teil: Teil) -> float:
    """Grobe Filamentmenge: Wände plus Füllung (Schätzung, der Slicer weiß es genauer)."""
    dichte = MATERIAL[teil.material][0]
    vol = m.volume()
    schale = min(vol, m.surface_area() * teil.waende * 0.42)
    return dichte * (schale + teil.infill / 100 * (vol - schale)) / 1000


def write_stl(path: Path, m: Manifold, header: str) -> int:
    mesh = m.to_mesh()
    verts = mesh.vert_properties
    tris = mesh.tri_verts
    with path.open("wb") as f:
        f.write(header.encode("ascii", "replace")[:80].ljust(80, b"\0"))
        f.write(struct.pack("<I", len(tris)))
        for a, b, c in tris:
            p, q, r = verts[a][:3], verts[b][:3], verts[c][:3]
            u = (q[0] - p[0], q[1] - p[1], q[2] - p[2])
            v = (r[0] - p[0], r[1] - p[1], r[2] - p[2])
            n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
            ln = math.sqrt(sum(k * k for k in n)) or 1.0
            f.write(struct.pack("<12fH", n[0] / ln, n[1] / ln, n[2] / ln, *p, *q, *r, 0))
    return len(tris)


def erzeuge() -> list[Teil]:
    fehler = pruefe_zusammenbau() + pruefe_teleskop()
    if fehler:
        raise SystemExit("Zusammenbau passt nicht:\n  " + "\n  ".join(fehler))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    teile = []
    limit = BED - 2 * BED_MARGIN
    for teil, build in _katalog():
        m = build()
        if m.status().name != "NoError" or m.volume() <= 0:
            raise SystemExit(f"{teil.datei}: kein gültiger Volumenkörper ({m.status()})")
        # Splitter unter 1 mm³ (fast tangentiale Bohrungen) entfernen; danach muss genau ein Körper übrig sein.
        koerper = [p for p in m.decompose() if p.volume() > 1.0]
        if len(koerper) != 1:
            raise SystemExit(f"{teil.datei}: {len(koerper)} Körper statt einem")
        m = koerper[0]
        x0, y0, z0, x1, y1, z1 = m.bounding_box()
        size = [round(x1 - x0, 1), round(y1 - y0, 1), round(z1 - z0, 1)]
        if max(size) > limit:
            raise SystemExit(f"{teil.datei}: {size} mm passt nicht auf das Druckbett ({limit} mm)")
        teil.groesse_mm = size
        teil.volumen_cm3 = round(m.volume() / 1000, 1)
        teil.gewicht_g = round(_gewicht(m, teil), 0)
        teil.dreiecke = write_stl(OUT_DIR / teil.datei, m, f"PrintLab {teil.id} {teil.name}")
        teile.append(teil)
    ALU_DIR.mkdir(parents=True, exist_ok=True)
    write_stl(ALU_DIR / "endwinkel_stufe1.stl", lay_flat(endwinkel_alu()), "PrintLab Alu-Endwinkel Stufe 1")
    manifest = {
        "alu_teile": {"endwinkel_stufe1.stl": ENDWINKEL_MASSE},
        "drucker": "Bambu Lab P2S, Druckbett 256 x 256 x 256 mm, Düse 0,4 mm (gehärtet)",
        "schichthoehe_mm": 0.2,
        "material": {k: {"dichte_g_cm3": v[0], "warum": v[1]} for k, v in MATERIAL.items()},
        "annahmen": ANNAHMEN,
        "teile": [asdict(t) for t in teile],
    }
    (OUT_DIR / "bauteile.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return teile


def tabelle(teile: list[dict]) -> str:
    rows = [
        "| Nr. | Teil | Datei | Menge | Material | Wände · Füllung | Drucklage | Größe (mm) | ca. g je Stück | Hinweis |",
        "| :---: | :--- | :--- | :---: | :---: | :---: | :--- | :--- | ---: | :--- |",
    ]
    for t in teile:
        size = " × ".join(f"{v:g}".replace(".", ",") for v in t["groesse_mm"])
        rows.append(
            f"| **{t['id']}** | {t['name']} | `{t['datei']}` | {t['menge']} | {t['material']} | "
            f"{t['waende']} · {t['infill']} % {t['muster']} | {t['drucklage']} | {size} | {t['gewicht_g']:.0f} | {t['hinweis']} |"
        )
    total = sum(t["gewicht_g"] * t["menge"] for t in teile)
    by_mat: dict[str, float] = {}
    for t in teile:
        by_mat[t["material"]] = by_mat.get(t["material"], 0.0) + t["gewicht_g"] * t["menge"]
    mats = ", ".join(f"{k} {v:.0f} g" for k, v in sorted(by_mat.items()))
    rows.append(
        f"| | **Summe** | {len(teile)} Dateien | {sum(t['menge'] for t in teile)} Teile | | | | | **{total:.0f}** | {mats} |"
    )
    return "\n".join(rows)


def main(argv: list[str]) -> int:
    if "--tabelle" in argv:
        data = json.loads((OUT_DIR / "bauteile.json").read_text(encoding="utf-8"))
        sys.stdout.reconfigure(encoding="utf-8")
        print(tabelle(data["teile"]))
        return 0
    teile = erzeuge()
    for t in teile:
        print(f"{t.id:>3} {t.datei:<32} {t.groesse_mm} mm  {t.gewicht_g:>5.0f} g  {t.material}")
    print(f"{len(teile)} Dateien in {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
