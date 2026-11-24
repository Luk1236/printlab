"""Plattenwechsler, zweite Auslegung: gedruckter SCARA-Arm auf einer kurzen Schiene rechts neben dem Drucker.

Ersetzt das Portal (X/Y/Z mit 500-mm-Y-Träger, Baugruppe 3), das zu groß war. Turm mit Regal und Waschstation,
Türöffner und Tür bleiben (Maße aus ``plate_changer``). Alle Maße in mm, Ursprung Bodenmitte des Druckers, X rechts,
Y vorne (Tür), Z oben; Winkel in Grad.

Aufbau:
* Schiene in Y-Richtung bei X = ``ARM_X``: hinten die Home-Station (Parkplatz mit Referenzschalter), vorne die
  Arbeitsstellung. Von dort erreicht der Arm Bett, alle Fächer und die Wäsche, ohne zu verfahren.
* Z-Säule mit Trapezspindel trägt das Gewicht; zwei waagerechte Glieder (Schulter, Ellbogen) und ein Handgelenk drehen um
  senkrechte Achsen. So sehen die Servos (STS3215) nur Beschleunigungsmomente, keine Last gegen die Schwerkraft.
* Greifer: Gabel mit zwei Zinken knapp unter der Plattenebene, ein Hakenschlitten fährt auf der Gabel und zieht die Platte
  über die Kante auf die Gabel bzw. schiebt sie hinunter. Die Platte liegt beim Tragen ganz auf; nur an der Kante gehalten
  kippt sie (1,2 N·m gegen etwa 1,0 N·m Magnet) und die 0,5-mm-Federstahlplatte hängt rund 11 mm durch.

Wie ``plate_changer.design_checks`` rechnet ``design_checks`` nur nach, ob die Maße zueinander passen; gemessen ist nichts.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from backend.app.services import plate_changer as pc

# --- Schiene und Arm ----------------------------------------------------------------------------------------------------
ARM_X = 230.0  # Schulterachse; die Tür überstreicht höchstens X = Scharnier + Türbreite = 176,5
HOME_Y = 400.0  # Parkplatz an der Home-Station (hinten)
WORK_Y = 605.0  # Arbeitsstellung (vorne): kompakteste Stellung mit allen 22 Konstruktionsprüfungen auf ok
L1 = 180.0  # Schulter bis Ellbogen
L2 = 180.0  # Ellbogen bis Handgelenk
LINK_W = 36.0  # Breite der Glieder
LINK_H = 30.0  # Höhe der Glieder (zwei Lager 608ZZ je Gelenk, Mittenabstand 23 mm)
LINK_DZ = 70.0  # Mitte des unteren Glieds über der Gabel: Die Glieder schwenken über Platte und Teile hinweg
JOINT_GAP = 3.0  # Scheibe zwischen zwei Gliedern
WRIST_R = 25.0  # Handgelenk mit Servo
PART_MAX_H = pc.SLOT_CAPACITY[0]  # höchstes Teil, das ein Fach aufnimmt

# Bauhöhen über der Gabel-Oberkante (= Zinkenoberkante): unteres Glied | oberes Glied | Arm des Z-Wagens | Servo darüber
LINK2_Z = (LINK_DZ - LINK_H / 2, LINK_DZ + LINK_H / 2)
LINK1_Z = (LINK2_Z[1] + JOINT_GAP, LINK2_Z[1] + JOINT_GAP + LINK_H)
SHOULDER_Z = (LINK1_Z[1] + JOINT_GAP, LINK1_Z[1] + JOINT_GAP + LINK_H)
SERVO_STACK = 50.5  # über einem Gelenk: Kupplung 10 + Luft 1 + Deck 4 + Servo 35,5
FORK_POST_TOP = LINK2_Z[0] - JOINT_GAP  # Oberkante des Gabelträgers unter dem Handgelenk
# Zinkenoberkante unter der Plattenoberkante beim Greifen: Platte 0,5 + 0,1 mm Stufe. Der Magnet sitzt starr am Schlitten,
# seine Fläche liegt 0,6 mm über den Zinken: Mit 1 mm Stufe drückte er 0,9 mm in die Platte.
TINE_BELOW_PLATE = 0.6
MAGNET_ABOVE_TINE = 0.6  # Magnetfläche über der Zinkenoberkante

# Z-Wagen und Säule, bezogen auf die Schulterachse (X, Y) bzw. auf die Unterkante des Z-Wagens (Z)
Z_WAGEN_H = 85.0  # Höhe der Wagenplatte; der Schulterarm liegt oben (55 bis 85)
Z_WAGEN_BOTTOM = SHOULDER_Z[0] - (Z_WAGEN_H - LINK_H)  # Unterkante Z-Wagen über der Gabel-Oberkante
RAIL_DX = 13.0  # Mitte der Z-Schiene liegt so viel rechts (+X) von der Schulterachse
CARRIAGE_FACE_DY = 50.0  # Anlagefläche des Z-Wagens am MGN12H-Wagen, vor (+Y) der Schulterachse
COLUMN = (20.0, 40.0)  # Profil 2040: 20 in X, 40 in Y (steif in Greifrichtung)
COLUMN_DY = CARRIAGE_FACE_DY + pc.CARRIAGE_LEN["MGN12H"] * 0 + 13.0  # Säulenvorderkante: Schiene und Wagen bauen 13 mm
SPINDLE_DX = RAIL_DX + 46.0  # Tr8-Spindel neben der Säule
SPINDLE_DY = COLUMN_DY + COLUMN[1] / 2
RAIL_Z = ("MGN12H", 300.0)  # Z-Schiene an der Säule
# Schienenwagen (Platte auf zwei MGN12H-Wagen), Grenzen bezogen auf die Schulterachse
WAGON_X = (RAIL_DX - 50.0, RAIL_DX + 65.0)
COLUMN_R = -WAGON_X[0]  # Ausladung von der Schulterachse zur Druckerseite (37 mm)
WAGON_Y = (-25.0, 105.0)
WAGON_TOP_Z = 43.0  # Profil 20 + MGN12 13 + Platte 10
RAIL_Y_LEN = 350.0  # MGN12-Schiene auf dem Tisch (205 mm Hub + 130 mm Wagen + Reserve)
MOTOR_H = 48.0  # NEMA17 mit Platte oben auf der Säule

# Gabel: zwei Alu-Zinken 20 × 5, darauf der Greiferschlitten mit Magnet; Handgelenk sitzt hinter der Gabel
FORK_TINE = 300.0  # Zinkenlänge: Platte 257 mm + Schlitten 40 mm + Luft
FORK_HUB = 25.0  # Handgelenkmitte bis Zinkenanfang
FORK_HALF = (96.0, 115.0)  # halbe Breite links und rechts (rechts läuft der Riemen des Schlittens)
FORK_W = sum(FORK_HALF)
FORK_REACH = FORK_TINE + FORK_HUB  # Zinkenspitze bis Handgelenkmitte
HOOK_STROKE = pc.PLATE_EDGE + 6.0  # Schlitten zieht die Platte ganz auf die Gabel

# Massen und Antriebe (Annahmen für die Rechnung)
M_PLATE_WITH_PARTS = 0.80  # kg, Platte (≈ 0,28) plus Teile
M_FORK = 0.85  # kg: Gabelträger 0,29, zwei Alu-Zinken 0,16, Spitze 0,05, Schlitten mit Magnet 0,15, Servo mit Brücke 0,11, Riemen 0,03
M_LINKS = 0.65  # kg: zwei Glieder je 0,20 und zwei Servos mit Brücke je 0,11
SERVO_RATED_NM = 10 * 0.0981  # STS3215 12 V: 10 kg·cm Dauermoment
SERVO_STALL_NM = 30 * 0.0981  # 30 kg·cm Haltemoment
ARM_ALPHA = 2.0  # rad/s², Schwenkbeschleunigung der Schulter
HOOK_PULLEY_R = 6.4  # mm, GT2 20 Zähne
CARRIAGE_MOMENT_LIMIT = 20.0  # N·m, zulässiges Kippmoment am MGN12H-Wagen der Z-Säule (Annahme, Datenblatt prüfen)
Z_LEAD = 2.0  # mm, Tr8x2 wie beim Portal (selbsthemmend bei trockener Messingmutter)
BEARING_SPAN = 23.0  # mm, Mittenabstand der beiden 608ZZ in einem Gelenk
BEARING_C0_N = 1370.0  # statische Tragzahl 608ZZ

SAFE_GAP = 15.0  # empfohlener Abstand zwischen Arm, Platte und Gehäuse
MIN_GAP = 3.0
ELBOW_MAX_DEG = 150.0  # weiter eingeklappt stoßen Handgelenk-Servo und oberes Glied zusammen
COLUMN_SECTOR = (
    25.0,
    135.0,
)  # Schulterwinkel, in dem das obere Glied an Z-Wagen-Platte und Säule stieße (hinter der Schulter)

RAIL_LEN = WORK_Y - HOME_Y + (WAGON_Y[1] - WAGON_Y[0])  # Fahrweg plus Wagenlänge


@dataclass(frozen=True)
class Pose:
    """Eine Arbeitsstellung: Zinkenspitze (Platte liegt zwischen Spitze und Spitze + 257 in +Y) und Z der Gabel."""

    name: str
    label: str
    tip: tuple[float, float]
    z: float
    carries_plate: bool

    @property
    def wrist(self) -> tuple[float, float]:
        return (self.tip[0], self.tip[1] + FORK_REACH)


BASE = (ARM_X, WORK_Y)
_BED_TIP_Y = pc.JAW_OFFSET  # Spitze 6 mm vor der Plattenkante, vor dem Bettrahmen
_BED_OUT_TIP_Y = pc.PRINTER_HALF_D + 2.0 + 5.0  # Plattenhinterkante 5 mm vor der Tür-Ebene
_TOWER_OUT_TIP_Y = pc.TOWER_Y[1] + 5.0  # Platte ganz vor der Turmfront


def poses() -> list[Pose]:
    out = [
        Pose("bed_grip", "Am Bett greifen", (0.0, _BED_TIP_Y), pc.Z_SWAP, False),
        Pose("bed_out", "Platte vor dem Drucker", (0.0, _BED_OUT_TIP_Y), pc.Z_SWAP, True),
        Pose("tower_out", "Platte vor dem Turm", (pc.MAG_X, _TOWER_OUT_TIP_Y), pc.Z_SWAP, True),
    ]
    for i, z in enumerate(pc.SLOT_Z):
        out.append(Pose(f"slot_{i + 1}", f"Fach {i + 1} (Z {z:.0f})", (pc.MAG_X, _BED_TIP_Y), z, False))
    out.append(Pose("wash", f"Waschstation (Z {pc.WASH_Z:.0f})", (pc.MAG_X, _BED_TIP_Y), pc.WASH_Z, False))
    return out


# --- Kinematik ----------------------------------------------------------------------------------------------------------
def ik(wrist: tuple[float, float], base: tuple[float, float] = BASE) -> tuple[float, float, tuple[float, float]] | None:
    """Schulter- und Ellbogenwinkel für eine Handgelenkstellung; Ellbogen auf der Seite weg vom Drucker (größeres X).

    Gibt ``None`` zurück, wenn die Stellung außerhalb der Reichweite liegt.
    """
    dx, dy = wrist[0] - base[0], wrist[1] - base[1]
    d = math.hypot(dx, dy)
    if d > L1 + L2 or d < abs(L1 - L2):
        return None
    a = math.atan2(dy, dx)
    b = math.acos(max(-1.0, min(1.0, (L1 * L1 + d * d - L2 * L2) / (2 * L1 * d))))
    best = None
    for sign in (1, -1):
        sh = a + sign * b
        elbow = (base[0] + L1 * math.cos(sh), base[1] + L1 * math.sin(sh))
        el = math.atan2(wrist[1] - elbow[1], wrist[0] - elbow[0]) - sh
        if best is None or elbow[0] > best[2][0]:
            best = (math.degrees(sh), math.degrees(el), elbow)
    return best


def reach(pose: Pose) -> float:
    return math.dist(BASE, pose.wrist)


# --- Geometrie für die Abstandsprüfung (Draufsicht) ----------------------------------------------------------------------
Box = tuple[float, float, float, float]

PRINTER_BOX: Box = (-pc.PRINTER_HALF_W, -pc.PRINTER_HALF_D, pc.PRINTER_HALF_W, pc.PRINTER_HALF_D + 2.0)
TOWER_BOX: Box = (pc.TOWER_X[0], pc.TOWER_Y[0], pc.TOWER_X[1], pc.TOWER_Y[1])


def plate_on_fork(tip: tuple[float, float]) -> Box:
    return (tip[0] - pc.PLATE_HALF, tip[1], tip[0] + pc.PLATE_HALF, tip[1] + pc.PLATE_EDGE)


def _point_box(x: float, y: float, box: Box) -> float:
    return math.hypot(max(box[0] - x, 0.0, x - box[2]), max(box[1] - y, 0.0, y - box[3]))


def _segment_box(p: tuple[float, float], q: tuple[float, float], box: Box, half_width: float = 0.0) -> float:
    steps = 120
    best = math.inf
    for i in range(steps + 1):
        k = i / steps
        best = min(best, _point_box(p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k, box))
    return best - half_width


def _circle_box(c: tuple[float, float], r: float, box: Box) -> float:
    return _point_box(c[0], c[1], box) - r


def arm_segments(pose_wrist: tuple[float, float]) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    sol = ik(pose_wrist)
    if sol is None:
        return []
    elbow = sol[2]
    return [(BASE, elbow), (elbow, pose_wrist)]


def transfer_path(steps: int = 40) -> list[tuple[float, float]]:
    """Weg der Zinkenspitze mit Platte, Höhe bleibt Z 220: vor dem Drucker quer bis vor den Turm, dann gerade hinein.

    Ein schräger Weg streift die Druckerecke: Die Platte ragt hinter der Spitze 257 mm nach vorne, die Spitze selbst
    liegt aber nur 7 mm vor der Tür-Ebene.
    """
    a = (0.0, _BED_OUT_TIP_Y)
    b = (pc.MAG_X, _BED_OUT_TIP_Y)
    c = (pc.MAG_X, _TOWER_OUT_TIP_Y)
    path = [(a[0] + (b[0] - a[0]) * i / steps, a[1]) for i in range(steps + 1)]
    path += [(b[0], b[1] + (c[1] - b[1]) * i / steps) for i in range(1, steps + 1)]
    return path


def path_clearances() -> dict[str, float]:
    """Kleinste Abstände auf dem Plattenweg (Draufsicht): Platte zu Drucker, Turm und Säule; Glieder zu Drucker und Turm.

    Die Glieder liegen ``LINK_DZ`` über der Gabel und schwenken über Platte und Teile hinweg, sie werden deshalb nur gegen
    die Gehäuse geprüft (die bis über die Gliederhöhe reichen). Den Abstand nach oben über den Teilen gibt ``arm_over_parts``.
    """
    plate_printer = plate_tower = plate_column = arm_printer = arm_tower = math.inf
    shoulder_box = (ARM_X + WAGON_X[0], WORK_Y + WAGON_Y[0], ARM_X + WAGON_X[1], WORK_Y + WAGON_Y[1])
    for tip in transfer_path():
        plate = plate_on_fork(tip)
        plate_printer = min(plate_printer, _point_box_gap(plate, PRINTER_BOX))
        plate_tower = min(plate_tower, _point_box_gap(plate, TOWER_BOX))
        plate_column = min(plate_column, _point_box_gap(plate, shoulder_box))
        segs = arm_segments((tip[0], tip[1] + FORK_REACH))
        if not segs:
            return {"unreachable": -1.0}
        for p, q in segs:
            arm_printer = min(arm_printer, _segment_box(p, q, PRINTER_BOX, LINK_W / 2))
            arm_tower = min(arm_tower, _segment_box(p, q, TOWER_BOX, LINK_W / 2))
    return {
        "plate_printer": plate_printer,
        "plate_tower": plate_tower,
        "plate_column": plate_column,
        "arm_printer": arm_printer,
        "arm_tower": arm_tower,
    }


def arm_over_parts() -> float:
    """Luft zwischen Unterkante der Glieder und dem höchsten Teil auf der getragenen Platte."""
    return LINK_DZ - LINK_H / 2 - (pc.PLATE_THICKNESS + PART_MAX_H)


def _point_box_gap(a: Box, b: Box) -> float:
    """Abstand zweier achsparalleler Rechtecke; 0 bei Berührung, negativ bei Überdeckung (Tiefe der Überdeckung)."""
    dx = max(b[0] - a[2], a[0] - b[2])
    dy = max(b[1] - a[3], a[1] - b[3])
    if dx < 0 and dy < 0:
        return max(dx, dy)
    return math.hypot(max(dx, 0.0), max(dy, 0.0))


def wait_pose() -> Pose:
    """Stellung, in der der Arm wartet, während die Tür schwenkt: Gabel leer vor dem Turm."""
    return Pose("wait", "Warten vor dem Turm (Tür schwenkt)", (pc.MAG_X, _TOWER_OUT_TIP_Y), pc.Z_SWAP, False)


def arm_door_wait_clearance() -> float:
    """Abstand von Gliedern, Handgelenk und Gabel in der Wartestellung zur Tür über den ganzen Öffnungsweg."""
    pose = wait_pose()
    boxes = []
    for p, q in arm_segments(pose.wrist):
        boxes.append((min(p[0], q[0]) - LINK_W / 2, min(p[1], q[1]) - LINK_W / 2, max(p[0], q[0]) + LINK_W / 2,
                      max(p[1], q[1]) + LINK_W / 2))  # fmt: skip
    tip = pose.tip
    boxes.append((tip[0] - FORK_W / 2, tip[1], tip[0] + FORK_W / 2, tip[1] + FORK_REACH))
    return min(pc.door_sweep_gap(b) for b in boxes)


def rail_box() -> Box:
    """Fläche, die Wagen, Säule und Schulter über den ganzen Fahrweg belegen (Draufsicht)."""
    return (ARM_X + WAGON_X[0], HOME_Y + WAGON_Y[0], ARM_X + WAGON_X[1], WORK_Y + WAGON_Y[1])


def door_clearance() -> float:
    """Abstand von Schiene, Wagen und Säule zur Tür über ihren ganzen Öffnungsweg."""
    return pc.door_sweep_gap(rail_box())


def fork_zero(z: float) -> float:
    """Zinkenoberkante für eine Stellung mit Plattenoberkante ``z``."""
    return z - TINE_BELOW_PLATE


def z_wagen_range() -> tuple[float, float]:
    """Unter- und Oberkante, die der Z-Wagen über alle Stellungen erreicht."""
    zs = [fork_zero(p.z) for p in poses()]
    return (min(zs) + Z_WAGEN_BOTTOM, max(zs) + Z_WAGEN_BOTTOM + Z_WAGEN_H)


def column_top() -> float:
    """Oberkante der Säule: Z-Schiene muss den Wagen in der obersten Stellung noch ganz tragen."""
    return z_wagen_range()[1] + 20.0


def total_height() -> float:
    """Höchster Punkt: Motor auf der Säule oder Schulter-Servo in der obersten Stellung."""
    servo_top = max(fork_zero(p.z) for p in poses()) + SHOULDER_Z[1] + SERVO_STACK
    return max(column_top() + MOTOR_H, servo_top)


PARK_ANGLES = (0.0, -140.0)  # Schulter, Ellbogen in der Parkstellung: oberes Glied nach rechts, unteres zurückgeklappt


def park_pose() -> tuple[tuple[float, float], tuple[float, float], tuple[float, float]]:
    """Parkstellung an der Home-Station: Schulter, Ellbogen, Handgelenk. Die Gabel zeigt nach rechts (+X)."""
    base = (ARM_X, HOME_Y)
    s = math.radians(PARK_ANGLES[0])
    e = math.radians(PARK_ANGLES[0] + PARK_ANGLES[1])
    elbow = (base[0] + L1 * math.cos(s), base[1] + L1 * math.sin(s))
    wrist = (elbow[0] + L2 * math.cos(e), elbow[1] + L2 * math.sin(e))
    return base, elbow, wrist


def park_clearance() -> float:
    """Kleinster Abstand des geparkten Arms (Glieder und Gabel) zu Drucker, Turm und Tür."""
    base, elbow, wrist = park_pose()
    fork = (wrist[0] - WRIST_R, wrist[1] - FORK_HALF[1], wrist[0] + FORK_REACH, wrist[1] + FORK_HALF[0])
    gaps = [_point_box_gap(fork, PRINTER_BOX), _point_box_gap(fork, TOWER_BOX), pc.door_sweep_gap(fork)]
    for p, q in ((base, elbow), (elbow, wrist)):
        for box in (PRINTER_BOX, TOWER_BOX):
            gaps.append(_segment_box(p, q, box, LINK_W / 2))
        seg_box = (min(p[0], q[0]) - LINK_W / 2, min(p[1], q[1]) - LINK_W / 2, max(p[0], q[0]) + LINK_W / 2,
                   max(p[1], q[1]) + LINK_W / 2)  # fmt: skip
        gaps.append(pc.door_sweep_gap(seg_box))
    return min(gaps)


def joint_angles() -> dict[str, tuple[float, float]]:
    """Schulter- und Ellbogenwinkel je Stellung (Grad, Schulter gegen +X, Ellbogen gegen das obere Glied)."""
    out = {}
    for pose in [*poses(), wait_pose()]:
        sol = ik(pose.wrist)
        if sol is not None:
            out[pose.name] = ((sol[0] + 180) % 360 - 180, (sol[1] + 180) % 360 - 180)
    out["park"] = PARK_ANGLES
    return out


def _sector_distance(shoulder_deg: float) -> float:
    """Winkelabstand der Schulter zum gesperrten Sektor ``COLUMN_SECTOR`` (negativ: im Sektor)."""
    s = shoulder_deg % 360
    lo, hi = COLUMN_SECTOR
    if lo <= s <= hi:
        return -min(s - lo, hi - s)
    return min((lo - s) % 360, (s - hi) % 360)


def bearing_load_n() -> float:
    """Radiallast je Lager im Schultergelenk aus dem Kippmoment (zwei 608ZZ im Abstand ``BEARING_SPAN``)."""
    return carriage_moment_nm() / (BEARING_SPAN / 1000)


def arm_in_front(pose: Pose, front: float) -> float:
    """Wie weit Glieder und Handgelenk vor einer Front (Y) bleiben; nur Gabel und Haken dürfen hinein."""
    segs = arm_segments(pose.wrist)
    worst = math.inf
    for p, q in segs:
        for k in range(21):
            y = p[1] + (q[1] - p[1]) * k / 20
            worst = min(worst, y - front - LINK_W / 2)
    worst = min(worst, pose.wrist[1] - front - WRIST_R)
    return worst


# --- Momente ------------------------------------------------------------------------------------------------------------
def shoulder_torque_nm() -> float:
    """Beschleunigungsmoment der Schulter bei voller Ausladung mit Platte (Glieder als Stab)."""
    r = (L1 + L2) / 1000
    inertia = (M_PLATE_WITH_PARTS + M_FORK) * r * r + M_LINKS * r * r / 3
    return inertia * ARM_ALPHA


def gravity_arm_nm() -> float:
    """Moment, das ein Knickarm an der Schulter gegen die Schwerkraft bräuchte (zum Vergleich, deshalb SCARA)."""
    r = 0.35
    return (M_PLATE_WITH_PARTS + M_FORK) * 9.81 * r + M_LINKS * 9.81 * r / 2


def carriage_moment_nm() -> float:
    """Kippmoment am Z-Wagen bei größter Reichweite der Aufgaben."""
    r = max(reach(p) for p in poses()) / 1000
    return (M_PLATE_WITH_PARTS + M_FORK) * 9.81 * (r + FORK_REACH / 2000) + M_LINKS * 9.81 * r / 2


def hook_force_n() -> float:
    """Zugkraft des Hakens mit dem Dauermoment des Servos."""
    return SERVO_RATED_NM / (HOOK_PULLEY_R / 1000)


def z_travel() -> float:
    zs = [p.z for p in poses()]
    return max(zs) - min(zs)


# --- Prüfung ------------------------------------------------------------------------------------------------------------
def design_checks() -> list[dict[str, Any]]:
    worst = max(poses(), key=reach)
    tightest = min(poses(), key=reach)
    clear = path_clearances()
    front_printer = pc.PRINTER_HALF_D + 2.0
    in_printer = min(arm_in_front(p, front_printer) for p in poses() if p.name.startswith("bed"))
    in_tower = min(arm_in_front(p, pc.TOWER_Y[1]) for p in poses() if p.name.startswith(("slot", "wash", "tower")))
    check = pc._check  # noqa: SLF001 - gleiche Bewertung wie beim Portal
    return [
        check(
            "arm_reach",
            "Reichweite Arm ↔ fernste Stellung",
            L1 + L2 - reach(worst),
            20.0,
            "mm",
            f"Fernste Stellung: {worst.label} ({reach(worst):.0f} mm von der Säule), Arm {L1 + L2:.0f} mm.",
            hard=0.0,
        ),
        check(
            "arm_fold",
            "Kleinste Reichweite (Arm nicht ganz eingeklappt)",
            reach(tightest) - abs(L1 - L2) - 2 * WRIST_R,
            10.0,
            "mm",
            f"Nächste Stellung: {tightest.label} ({reach(tightest):.0f} mm); Handgelenk darf nicht an die Säule.",
            hard=0.0,
        ),
        check(
            "arm_door",
            "Schiene, Wagen und Säule ↔ Tür (ganzer Öffnungsweg)",
            door_clearance(),
            SAFE_GAP,
            "mm",
            f"Wagen ab X {ARM_X + WAGON_X[0]:.0f}, die Tür überstreicht höchstens "
            f"X {pc.DOOR_HINGE[0] + pc.DOOR_WIDTH:.1f}.",
            hard=MIN_GAP,
        ),
        check(
            "park_clear",
            "Geparkter Arm ↔ Drucker, Turm und Tür",
            park_clearance(),
            SAFE_GAP,
            "mm",
            "Home-Station: Arm eingeklappt, Gabel zeigt nach rechts und liegt vor der Turmfront.",
            hard=MIN_GAP,
        ),
        check(
            "elbow_angle",
            "Ellbogen ↔ größter Knickwinkel",
            ELBOW_MAX_DEG - max(abs(e) for _s, e in joint_angles().values()),
            10.0,
            "°",
            f"Über {ELBOW_MAX_DEG:.0f}° stoßen Handgelenk-Servo und oberes Glied zusammen.",
            hard=0.0,
        ),
        check(
            "shoulder_sector",
            "Oberes Glied ↔ Säule (Winkel)",
            min(_sector_distance(s) for s, _e in joint_angles().values()),
            10.0,
            "°",
            f"Zwischen {COLUMN_SECTOR[0]:.0f}° und {COLUMN_SECTOR[1]:.0f}° stößt das obere Glied an die Platte des "
            "Z-Wagens; es arbeitet nur zur Drucker- und Turmseite.",
            hard=0.0,
        ),
        check(
            "z_rail",
            "Reserve Z-Schiene (Schiene − Wagen − Hub)",
            RAIL_Z[1] - pc.CARRIAGE_LEN[RAIL_Z[0]] - z_travel(),
            pc.MIN_MARGIN,
            "mm",
            f"Hub {z_travel():.0f} mm auf {RAIL_Z[0]} {RAIL_Z[1]:.0f} mm; Säule bis Z {column_top():.0f}, "
            f"mit Motor {total_height():.0f} mm hoch.",
            hard=0.0,
        ),
        check(
            "z_wagen_low",
            "Z-Wagen in der Wäsche ↔ Schienenwagen",
            z_wagen_range()[0] - WAGON_TOP_Z,
            SAFE_GAP,
            "mm",
            f"Unterkante Z-Wagen bei Z {z_wagen_range()[0]:.0f}, Schienenwagen bis Z {WAGON_TOP_Z:.0f}.",
            hard=MIN_GAP,
        ),
        check(
            "bearing_load",
            "Tragzahl 608ZZ ÷ Lagerlast im Schultergelenk",
            BEARING_C0_N / bearing_load_n(),
            2.0,
            "×",
            f"{bearing_load_n():.0f} N je Lager aus {carriage_moment_nm():.1f} N·m; der Servo trägt keine Last, "
            "nur das Drehmoment.",
            hard=1.0,
        ),
        check(
            "arm_door_wait",
            "Arm in Wartestellung ↔ Tür (ganzer Öffnungsweg)",
            arm_door_wait_clearance(),
            SAFE_GAP,
            "mm",
            "Während die Tür auf- und zuschwenkt, wartet der Arm mit leerer Gabel vor dem Turm.",
            hard=MIN_GAP,
        ),
        check(
            "arm_outside_printer",
            "Glieder und Handgelenk ↔ Tür-Ebene (nur Gabel im Drucker)",
            in_printer,
            SAFE_GAP,
            "mm",
            "In den Drucker ragen nur Zinken und Haken; Glieder und Handgelenk bleiben davor.",
            hard=0.0,
        ),
        check(
            "path_printer",
            "Platte auf dem Weg zum Turm ↔ Druckerfront",
            clear["plate_printer"],
            5.0,
            "mm",
            "Platte wird erst ganz aus dem Drucker gezogen, dann quer zum Turm gefahren.",
            hard=0.0,
        ),
        check(
            "path_tower",
            "Platte auf dem Weg ↔ Turmfront",
            clear["plate_tower"],
            5.0,
            "mm",
            "Zur Turmfront geht es erst gerade hinein, wenn die Platte vor dem Fach steht.",
            hard=0.0,
        ),
        check(
            "path_column",
            "Platte auf dem Weg ↔ Säule",
            clear["plate_column"],
            SAFE_GAP,
            "mm",
            f"Wagen ab Y {WORK_Y + WAGON_Y[0]:.0f}: Die Platte reicht auf der Gabel bis Y "
            f"{_BED_OUT_TIP_Y + pc.PLATE_EDGE:.0f}.",
            hard=MIN_GAP,
        ),
        check(
            "arm_outside_tower",
            "Glieder und Handgelenk ↔ Turmfront (nur Gabel im Fach)",
            in_tower,
            SAFE_GAP,
            "mm",
            "Beim Greifen im Fach und in der Wäsche bleiben Glieder und Handgelenk vor der Turmfront.",
            hard=0.0,
        ),
        check(
            "arm_over_parts",
            "Glieder ↔ höchstes Teil auf der getragenen Platte",
            arm_over_parts(),
            SAFE_GAP,
            "mm",
            f"Glieder {LINK_DZ:.0f} mm über der Gabel, Teile bis {PART_MAX_H:.1f} mm hoch (Fachhöhe).",
            hard=MIN_GAP,
        ),
        check(
            "path_arm_housing",
            "Glieder auf dem Weg ↔ Drucker und Turm",
            min(clear["arm_printer"], clear["arm_tower"]),
            SAFE_GAP,
            "mm",
            "Draufsicht; Drucker und Turm reichen höher als die Glieder.",
            hard=0.0,
        ),
        check(
            "fork_tower",
            "Gabel ↔ Turmsteher (je Seite)",
            pc.TOWER_CLEAR_X / 2 - max(FORK_HALF),
            SAFE_GAP,
            "mm",
            f"Gabel {FORK_HALF[0]:.0f} mm nach links und {FORK_HALF[1]:.0f} mm nach rechts (Riemen), lichte Weite "
            f"zwischen den Stehern {pc.TOWER_CLEAR_X:.0f} mm.",
            hard=MIN_GAP,
        ),
        check(
            "hook_stroke",
            "Zinkenlänge ↔ Hakenweg",
            FORK_TINE - HOOK_STROKE,
            3.0,
            "mm",
            f"Haken zieht die Platte {HOOK_STROKE:.0f} mm weit auf die Gabel.",
            hard=0.0,
        ),
        check(
            "servo_shoulder",
            "Dauermoment STS3215 ÷ Schulter beim Beschleunigen",
            SERVO_RATED_NM / shoulder_torque_nm(),
            2.0,
            "×",
            f"{shoulder_torque_nm():.2f} N·m bei {ARM_ALPHA:.0f} rad/s² mit Platte. Ein Knickarm bräuchte gegen die "
            f"Schwerkraft {gravity_arm_nm():.1f} N·m, das 4-Fache des Dauermoments: deshalb SCARA mit Spindel.",
            hard=1.0,
        ),
        check(
            "carriage_moment",
            "Zulässiges Kippmoment ÷ Moment am Z-Wagen",
            CARRIAGE_MOMENT_LIMIT / carriage_moment_nm(),
            2.0,
            "×",
            f"{carriage_moment_nm():.1f} N·m bei größter Reichweite; zulässig {CARRIAGE_MOMENT_LIMIT:.0f} N·m angenommen.",
            hard=1.0,
        ),
        check(
            "hook_force",
            "Zugkraft des Hakens",
            hook_force_n(),
            50.0,
            "N",
            "Dauermoment über ein GT2-Rad mit 20 Zähnen. Die Abzugskraft der Platte vom Magnetbett ist nicht gemessen.",
            hard=20.0,
        ),
    ]


def wrist_angle_deg(shoulder_deg: float, elbow_deg: float, *, fork_global_deg: float = -90.0) -> float:
    """Handgelenkwinkel relativ zum unteren Glied, sodass die Gabel auf ``fork_global_deg`` zeigt (-90° = -Y)."""
    return ((fork_global_deg - shoulder_deg - elbow_deg + 180.0) % 360.0) - 180.0


def _ik_pose(tip_x: float, tip_y: float, z: float, *, fork_global_deg: float = -90.0) -> dict[str, float]:
    sol = ik((tip_x, tip_y + FORK_REACH))
    if sol is None:
        raise ValueError(f"Stellung ({tip_x:.1f}, {tip_y:.1f}) liegt außerhalb der SCARA-Reichweite.")
    sh = (sol[0] + 180.0) % 360.0 - 180.0
    el = (sol[1] + 180.0) % 360.0 - 180.0
    wr = wrist_angle_deg(sh, el, fork_global_deg=fork_global_deg)
    return {
        "wagon_y": WORK_Y,
        "z": float(z),
        "shoulder_deg": round(sh, 3),
        "elbow_deg": round(el, 3),
        "wrist_deg": round(wr, 3),
    }


def _park_kinematics() -> dict[str, float]:
    sh, el = PARK_ANGLES
    return {
        "wagon_y": HOME_Y,
        "z": pc.Z_SWAP,
        "shoulder_deg": float(sh),
        "elbow_deg": float(el),
        "wrist_deg": round(wrist_angle_deg(sh, el, fork_global_deg=0.0), 3),
    }


def pose_for_phase(phase_id: str, empty_slot: int = 0, fresh_slot: int = 1) -> dict[str, Any]:
    """Berechnet die SCARA-Sollstellungen und Wegpunkte für eine Phase aus ``plate_changer.PHASES``."""
    z_empty = pc.SLOT_Z[empty_slot]
    z_fresh = pc.SLOT_Z[fresh_slot]

    def wp(tip_x: float, tip_y: float, z: float, hook_mm: float, magnet: bool) -> dict[str, Any]:
        return {**_ik_pose(tip_x, tip_y, z), "hook_mm": float(hook_mm), "magnet": magnet}

    park_wp = {**_park_kinematics(), "hook_mm": 0.0, "magnet": False}

    if phase_id == "door_open":
        waypoints = [park_wp]
    elif phase_id == "bed_down":
        waypoints = [wp(pc.MAG_X, _TOWER_OUT_TIP_Y, pc.Z_SWAP, 0.0, False)]
    elif phase_id == "to_printer":
        waypoints = [
            wp(0.0, _BED_OUT_TIP_Y, pc.Z_SWAP, HOOK_STROKE, False),
            wp(0.0, _BED_TIP_Y, pc.Z_SWAP, HOOK_STROKE, False),
        ]
    elif phase_id == "pull_old":
        waypoints = [
            wp(0.0, _BED_TIP_Y, pc.Z_SWAP, HOOK_STROKE, True),
            wp(0.0, _BED_TIP_Y, pc.Z_SWAP, 0.0, True),
            wp(0.0, _BED_OUT_TIP_Y, pc.Z_SWAP, 0.0, True),
        ]
    elif phase_id == "to_rack":
        path = transfer_path(steps=4)
        # Erst quer vor dem Drucker auf Z_SWAP bis vor den Turm, dann auf z_empty an die Turmfront heran.
        waypoints = [wp(x, y, pc.Z_SWAP, 0.0, True) for x, y in path[1:5]]
        tower_in = path[5:]
        for idx, (x, y) in enumerate(tower_in, start=1):
            z_step = pc.Z_SWAP + (z_empty - pc.Z_SWAP) * (idx / len(tower_in))
            waypoints.append(wp(x, y, round(z_step, 2), 0.0, True))
    elif phase_id == "store_old":
        waypoints = [
            wp(pc.MAG_X, _BED_TIP_Y, z_empty, 0.0, True),
            wp(pc.MAG_X, _BED_TIP_Y, z_empty, HOOK_STROKE, True),
            wp(pc.MAG_X, _BED_TIP_Y, z_empty, HOOK_STROKE, False),
            wp(pc.MAG_X, _TOWER_OUT_TIP_Y, z_empty, HOOK_STROKE, False),
        ]
    elif phase_id == "lift_fresh":
        waypoints = [wp(pc.MAG_X, _TOWER_OUT_TIP_Y, z_fresh, HOOK_STROKE, False)]
    elif phase_id == "pull_fresh":
        waypoints = [
            wp(pc.MAG_X, _BED_TIP_Y, z_fresh, HOOK_STROKE, True),
            wp(pc.MAG_X, _BED_TIP_Y, z_fresh, 0.0, True),
            wp(pc.MAG_X, _TOWER_OUT_TIP_Y, z_fresh, 0.0, True),
        ]
    elif phase_id == "to_printer_fresh":
        path = list(reversed(transfer_path(steps=4)))
        # Erst bei z_fresh aus dem Turm-Bereich bis Y=210, dann auf Z_SWAP vor den Drucker zurück.
        waypoints = [wp(x, y, z_fresh, 0.0, True) for x, y in path[1:5]]
        waypoints.append(wp(pc.MAG_X, _BED_OUT_TIP_Y, pc.Z_SWAP, 0.0, True))
        waypoints.extend(wp(x, y, pc.Z_SWAP, 0.0, True) for x, y in path[5:])
    elif phase_id == "place_fresh":
        waypoints = [
            wp(0.0, _BED_TIP_Y, pc.Z_SWAP, 0.0, True),
            wp(0.0, _BED_TIP_Y, pc.Z_SWAP, HOOK_STROKE, True),
            wp(0.0, _BED_TIP_Y, pc.Z_SWAP, HOOK_STROKE, False),
            wp(0.0, _BED_OUT_TIP_Y, pc.Z_SWAP, 0.0, False),
        ]
    elif phase_id == "park_close":
        fold_wp = {**_park_kinematics(), "wagon_y": WORK_Y, "hook_mm": 0.0, "magnet": False}
        waypoints = [
            wp(pc.MAG_X, _TOWER_OUT_TIP_Y, pc.Z_SWAP, 0.0, False),
            fold_wp,
            park_wp,
        ]
    else:
        raise ValueError(f"Unbekannte Plattenwechsel-Phase: {phase_id!r}")

    return {
        "phase_id": phase_id,
        "waypoints": waypoints,
        **waypoints[-1],
    }


def wash_waypoints(slot_index: int) -> list[dict[str, Any]]:
    """SCARA-Wegpunkte für einen Waschvorgang: Platte aus Fach holen → auf Z=95 waschen → zurücklegen."""
    z_slot = pc.SLOT_Z[slot_index]

    def wp(label: str, tip_x: float, tip_y: float, z: float, hook_mm: float, magnet: bool) -> dict[str, Any]:
        return {"step": label, **_ik_pose(tip_x, tip_y, z), "hook_mm": float(hook_mm), "magnet": magnet}

    return [
        wp("approach_slot", pc.MAG_X, _TOWER_OUT_TIP_Y, z_slot, HOOK_STROKE, False),
        wp("grip_dirty", pc.MAG_X, _BED_TIP_Y, z_slot, HOOK_STROKE, True),
        wp("pull_dirty", pc.MAG_X, _BED_TIP_Y, z_slot, 0.0, True),
        wp("clear_slot", pc.MAG_X, _TOWER_OUT_TIP_Y, z_slot, 0.0, True),
        wp("lower_wash", pc.MAG_X, _TOWER_OUT_TIP_Y, pc.WASH_Z, 0.0, True),
        wp("enter_wash", pc.MAG_X, _BED_TIP_Y, pc.WASH_Z, 0.0, True),
        wp("wash_osc_fwd", pc.MAG_X, _BED_TIP_Y + 26.0, pc.WASH_Z, 0.0, True),
        wp("wash_osc_back", pc.MAG_X, _BED_TIP_Y - 12.0, pc.WASH_Z, 0.0, True),
        wp("wash_center", pc.MAG_X, _BED_TIP_Y, pc.WASH_Z, 0.0, True),
        wp("exit_wash", pc.MAG_X, _TOWER_OUT_TIP_Y, pc.WASH_Z, 0.0, True),
        wp("lift_slot", pc.MAG_X, _TOWER_OUT_TIP_Y, z_slot, 0.0, True),
        wp("place_clean", pc.MAG_X, _BED_TIP_Y, z_slot, HOOK_STROKE, False),
        wp("retreat_slot", pc.MAG_X, _TOWER_OUT_TIP_Y, z_slot, 0.0, False),
        {"step": "fold_park", **_park_kinematics(), "wagon_y": WORK_Y, "hook_mm": 0.0, "magnet": False},
        {"step": "park", **_park_kinematics(), "hook_mm": 0.0, "magnet": False},
    ]


def viewer_arm_payload() -> dict[str, Any]:
    """SCARA-Parameter und Prüfungen für die 3D-Ansicht."""
    return {
        "arm_x": ARM_X,
        "home_y": HOME_Y,
        "work_y": WORK_Y,
        "l1": L1,
        "l2": L2,
        "link_w": LINK_W,
        "link_h": LINK_H,
        "link_dz": LINK_DZ,
        "joint_gap": JOINT_GAP,
        "wrist_r": WRIST_R,
        "fork_tine": FORK_TINE,
        "fork_hub": FORK_HUB,
        "fork_reach": FORK_REACH,
        "fork_half": list(FORK_HALF),
        "hook_stroke": HOOK_STROKE,
        "rail_dx": RAIL_DX,
        "carriage_face_dy": CARRIAGE_FACE_DY,
        "column": list(COLUMN),
        "column_dy": COLUMN_DY,
        "spindle_dx": SPINDLE_DX,
        "spindle_dy": SPINDLE_DY,
        "wagon_x": list(WAGON_X),
        "wagon_y": list(WAGON_Y),
        "wagon_top_z": WAGON_TOP_Z,
        "rail_y_len": RAIL_Y_LEN,
        "column_top": round(column_top(), 1),
        "total_height": round(total_height(), 1),
        "park_angles": list(PARK_ANGLES),
        "bed_tip_y": _BED_TIP_Y,
        "bed_out_tip_y": _BED_OUT_TIP_Y,
        "tower_out_tip_y": _TOWER_OUT_TIP_Y,
        "z_wagen_h": Z_WAGEN_H,
        "z_wagen_bottom": Z_WAGEN_BOTTOM,
        "checks": design_checks(),
    }


def design_summary() -> dict[str, Any]:
    checks = design_checks()
    return {
        "checks": checks,
        "fail": [c["id"] for c in checks if c["status"] == "fail"],
        "warn": [c["id"] for c in checks if c["status"] == "warn"],
        "z_travel": z_travel(),
        "rail_len": RAIL_LEN,
        "height": total_height(),
        "depth": WORK_Y + WAGON_Y[1],
    }
