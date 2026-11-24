"""Plattenwechsler, dritte Auslegung: Schrank-Teleskop rechts neben dem Drucker.

Der Turm wird zum Schrank. Darin fährt ein Hubwerk (Z) an den beiden Frontpfosten, darauf ein zweistufiges Y-Teleskop in
je einem Seitenkanal, vorne verbunden durch eine Brücke mit einem zweistufigen X-Querauszug. Am Querauszug hängt ein
flacher Gabelwagen mit der Gabel und dem Hakenschlitten vom Arm (``plate_changer_arm``: Zinken, Schlitten, Magnet). Im
Ruhezustand steckt alles im Parkfach unter Fach 1, vorne steht nichts heraus.

Ablauf: Y ganz ausfahren, Z auf Fach-, Wasch- oder Betthöhe, X zur Plattenmitte (Schrank oder Bett X 0), Y bis zur
Greifstellung zurück, Haken zieht oder schiebt die Platte. Z und X fahren nur, wenn Gabel und Platte vor Schrank und
Drucker stehen.

Alle Maße in mm wie in ``plate_changer``: Ursprung Bodenmitte des Druckers, X rechts, Y vorne (Tür), Z oben. ``z`` einer
Stellung ist wie bei ``plate_changer.SLOT_Z`` die Plattenoberkante; die Zinkenoberkante liegt ``TINE_BELOW_PLATE`` tiefer.
Höhen der Baugruppen sind auf die Zinkenoberkante bezogen, Tiefen auf die Zinkenspitze.

Wie ``plate_changer.design_checks`` rechnet ``design_checks`` nur nach, ob die Maße zueinander passen; gemessen ist nichts.
Massen, Steifigkeiten und das zulässige Moment am Z-Wagen sind Annahmen.
"""

from __future__ import annotations

import math
from functools import lru_cache
from typing import Any

from backend.app.services import plate_changer as pc, plate_changer_arm as arm

G = 9.81
SAFE_GAP = 5.0  # empfohlene Luft zwischen bewegten Teilen im Schrank
MIN_GAP = 2.0
DOOR_GAP = pc.MIN_CLEARANCE  # 15 mm zur Tür wie beim Portal und beim Arm

# --- Schrank in der Draufsicht (von links nach rechts) ------------------------------------------------------------------
# Je Seite: Pfosten 2020 mit dem Z-Wagen dahinter | Y-Teleskop | Fachkamm | Plattenführung. Die fahrenden Stufen laufen
# innen neben dem Pfosten vorbei, die feste Stufe 0 endet hinter dem Z-Wagen; die Fachkämme trennen sie von den Platten.
PROFILE = pc.PROFILE
CAB_X0 = pc.TOWER_X[0]  # 207: 11 mm neben dem Drucker wie heute
PRINTER_GAP = CAB_X0 - pc.PRINTER_HALF_W
RAIL_BLOCK_W = {"MGN12H": 27.0, "MGN9H": 20.0}  # Wagenbreite
RAIL_BLOCK_H = {"MGN12H": 13.0, "MGN9H": 10.0}  # Bauhöhe H: Schienenfuß bis Wagenoberseite
SIDE_GAP = 2.0
COMB_T = 4.0  # Wand des Fachkamms mit den Leisten
Y_CORRIDOR = 27.0  # Platz neben dem Pfosten für die fahrenden Stufen (Schrankbreite, Entscheidung 22.11.2026)
BELT_GAP = 3.0  # Luft eines gespannten Riemens zu Teilen, die sich gegen ihn bewegen

POST_LEFT = (CAB_X0, CAB_X0 + PROFILE)
POST_CENTER_LEFT = (POST_LEFT[0] + POST_LEFT[1]) / 2

# Y-Teleskop (Entscheidung 23.11.2026): drei Alu-Flachstäbe stehend nebeneinander, dazwischen je ein MGN9H seitlich.
# Stufe 0 sitzt am Hubwerk hinter dem Pfosten; ihre Schiene trägt zwei Wagen an Stufe 1. Die Schiene der zweiten Führung
# liegt auf Stufe 2, ihr Wagen vorne an Stufe 1. Von außen nach innen: Stufe 0 | Spalt | Stufe 1 | Spalt | Stufe 2.
Y_GUIDE = "MGN9H"
Y_GUIDE_GAP = RAIL_BLOCK_H[Y_GUIDE]
Y_BAR_T = (6.0, 4.0, 4.0)  # Dicke der Stufen 0, 1, 2
Y_INNER_LEFT = POST_LEFT[1] + SIDE_GAP + Y_CORRIDOR


def _bars_from_inner(inner: float) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    x = inner
    for t in reversed(Y_BAR_T):
        out.insert(0, (x - t, x))
        x -= t + Y_GUIDE_GAP
    return out


Y_BARS_LEFT = _bars_from_inner(Y_INNER_LEFT)  # [Stufe 0, Stufe 1, Stufe 2]
Y_GAPS_LEFT = [(Y_BARS_LEFT[i][1], Y_BARS_LEFT[i + 1][0]) for i in range(2)]
STAGE_LEFT = (Y_BARS_LEFT[0][0], Y_BARS_LEFT[2][1])  # ganzes Teleskop
MOVING_LEFT = (Y_BARS_LEFT[1][0], Y_BARS_LEFT[2][1])  # Stufen 1 und 2: laufen am Pfosten vorbei
COMB_LEFT = (STAGE_LEFT[1] + SIDE_GAP, STAGE_LEFT[1] + SIDE_GAP + COMB_T)
GUIDE_X = (COMB_LEFT[1], COMB_LEFT[1] + pc.PLATE_GUIDE)
PLATE_X = (GUIDE_X[0] + GUIDE_X[1]) / 2  # Plattenmitte in den Fächern und in der Wäsche
COMB_RIGHT = (GUIDE_X[1], GUIDE_X[1] + COMB_T)


def mirror(r: tuple[float, float]) -> tuple[float, float]:
    """Spiegelt einen X-Bereich der linken Seite um die Plattenmitte auf die rechte Seite."""
    return (2 * PLATE_X - r[1], 2 * PLATE_X - r[0])


def mirror_x(x: float) -> float:
    return 2 * PLATE_X - x


Y_BARS_RIGHT = [mirror(b) for b in Y_BARS_LEFT]
Y_GAPS_RIGHT = [mirror(g) for g in Y_GAPS_LEFT]
STAGE_RIGHT = mirror(STAGE_LEFT)
MOVING_RIGHT = mirror(MOVING_LEFT)

# X-Motor: NEMA11 hinten auf dem rechten Ende der Brücke, über dem rechten Teleskop. Er fährt mit der Brücke am rechten
# Pfosten vorbei; deshalb steht der rechte Pfosten so weit außen, dass der Motor neben dem Querauszug Platz hat.
X_MOTOR = "NEMA11"
X_MOTOR_W = 28.2
X_MOTOR_L = 51.0  # 28HS51: 0,12 N·m Haltemoment
X_MOTOR_X = (STAGE_RIGHT[0] + MIN_GAP, STAGE_RIGHT[0] + MIN_GAP + X_MOTOR_W)
X_MOTOR_BRACKET = 3.0  # Winkel des Motorhalters an der Brückenrückseite
X_MOTOR_DY = (-X_MOTOR_BRACKET - X_MOTOR_W, -X_MOTOR_BRACKET)  # Y ab Brückenrückseite: dahinter, neben dem Querauszug
_POST_RIGHT_MIRROR = mirror(POST_LEFT)
POST_RIGHT = (
    max(_POST_RIGHT_MIRROR[0], X_MOTOR_X[1] + MIN_GAP),
    max(_POST_RIGHT_MIRROR[0], X_MOTOR_X[1] + MIN_GAP) + PROFILE,
)
POST_CENTER_RIGHT = (POST_RIGHT[0] + POST_RIGHT[1]) / 2
CAB_X1 = POST_RIGHT[1]
CAB_W = CAB_X1 - CAB_X0
TOWER_W_TODAY = pc.TOWER_X[1] - pc.TOWER_X[0]

# Z-Wagen MGN12H an der Rückseite der Frontpfosten, mittig auf dem Pfosten (27 breit, steht 3,5 mm über)
Z_RAIL_TYPE = "MGN12H"
Z_CAR_LEFT = (POST_CENTER_LEFT - RAIL_BLOCK_W[Z_RAIL_TYPE] / 2, POST_CENTER_LEFT + RAIL_BLOCK_W[Z_RAIL_TYPE] / 2)
Z_CAR_RIGHT = (POST_CENTER_RIGHT - RAIL_BLOCK_W[Z_RAIL_TYPE] / 2, POST_CENTER_RIGHT + RAIL_BLOCK_W[Z_RAIL_TYPE] / 2)

# Vorderkante bündig mit der Druckerfront (der Turm steht heute bei Y 145). So bleibt die Rückseite innerhalb der
# Druckertiefe, obwohl die geparkte Gabel 364 mm lang ist.
CAB_FRONT = pc.PRINTER_HALF_D
FRONT_TO_PLATE = pc.TOWER_Y[1] - pc.PLATE_HALF  # 16,5 mm Plattenkante hinter der Front wie heute
PLATE_Y = CAB_FRONT - FRONT_TO_PLATE - pc.PLATE_HALF

# --- Gabelwagen, Querauszug und Brücke ------------------------------------------------------------------------------------
# Tiefe (Y) ab der Zinkenspitze nach vorne: Zinken | Wagenplatte | Querauszug | Brücke
FORK_TINE = arm.FORK_TINE
CARRIER_D = 10.0
X_TEL_D = 34.0  # zwei Stufen, MGN12H stehend an der Brückenvorderseite: Wagen 13 + Steg 8 + Wagen 13
BRIDGE_D = PROFILE  # Brücke 2020
FRONT_STACK = FORK_TINE + CARRIER_D + X_TEL_D + BRIDGE_D
# Höhen (Z) ab der Zinkenoberkante
FORK_ASM_Z = (-17.0, 22.0)  # unten Riemenzunge des Schlittens (3k), oben der flach liegende STS3215 (24,7 hoch)
SLIDER_TOP = arm.MAGNET_ABOVE_TINE + 20.0  # Oberkante des Magneten Ø25 × 20 auf dem Schlitten
X_TEL_Z = (-10.0, 17.0)  # MGN12H stehend: 27 hoch
BRIDGE_Z = (-5.0, 15.0)
Y_STAGE_Z = (-68.0, -22.0)  # Alu-Flachstäbe 46 hoch stehend; Oberkante unter dem Gabelwagen (Querfahrt)
Y_STAGE_BODY = (Y_BAR_T[1], Y_STAGE_Z[1] - Y_STAGE_Z[0])  # schwächste fahrende Stufe für den Durchhang
X_TEL_STAGES = 2
Y_TEL_STAGES = 2
# Höhenbänder in den Spalten zwischen den Stufen: Mitte die MGN9H-Wagen, oben die Zahnstange (Riemen, auf Stufe 1
# geklebt) für den Antrieb, unten die beiden 1:2-Riemen, die Stufe 2 doppelt so weit mitnehmen wie Stufe 1.
Y_BLOCK_Z = (
    (Y_STAGE_Z[0] + Y_STAGE_Z[1]) / 2 - RAIL_BLOCK_W[Y_GUIDE] / 2,
    (Y_STAGE_Z[0] + Y_STAGE_Z[1]) / 2 + RAIL_BLOCK_W[Y_GUIDE] / 2,
)
Y_RACK_BAND = (Y_BLOCK_Z[1], Y_STAGE_Z[1])
Y_DIFF_BAND = (Y_STAGE_Z[0], Y_BLOCK_Z[0])
BELT_W = 6.0  # GT2 6 mm
BELT_T = 1.38
FLANGE = 1.0  # Bordscheibe eines Riemenrads über die Riemenbreite hinaus
# Enden von Stufe 1 (Entscheidung 23.11.2026: Alu statt Druck): je ein Winkel aus Alu-Profil 20 × 20 × 3, festgeklemmt
# von den Schrauben des MGN9H-Wagens an diesem Ende. Der waagrechte Schenkel liegt unter Stufe 1 (dort ausgeklinkt) direkt
# unter dem Wagenband; darunter hängt die Umlenkrolle an einer M3-Flachkopfschraube von unten.
END_ANGLE_T = 3.0
END_ANGLE_LEG = 25.0  # senkrechter Schenkel bis über die oberen Wagenschrauben
END_ANGLE_FOOT = 8.0  # waagrechter Schenkel, gekürzt; Rolle 5 mm vom Außenrand
END_ANGLE_L = 36.0  # Länge entlang der Stufe
Y_END_PLATE_Z = (Y_BLOCK_Z[0] - END_ANGLE_T, Y_BLOCK_Z[0])
Y_DIFF_PULLEY_H = 8.5  # GT2-Umlenkrolle 20 Z mit Bord, Bohrung 3 (Kaufteil)
Y_DIFF_Z = (Y_END_PLATE_Z[0] - 0.3 - Y_DIFF_PULLEY_H, Y_END_PLATE_Z[0] - 0.3)
Y_DIFF_SCREW_HEAD = 1.65  # M3 ISO 7380 unter der Rolle
X_BELT_Z = (-17.0, -10.0)  # Riemen des Querauszugs unter dem Querauszug
X_MOTOR_PLATE_T = 4.0  # Platte des Motorhalters zwischen Riemenrad und Motor
X_MOTOR_Z = (X_BELT_Z[1] + 1.0 + X_MOTOR_PLATE_T, X_BELT_Z[1] + 1.0 + X_MOTOR_PLATE_T + X_MOTOR_L)  # Motorgehäuse

# --- Schrank in der Höhe ---------------------------------------------------------------------------------------------------
FLOOR_TOP = PROFILE  # Bodenrahmen 2020
DIVIDER_Z = (120.0, 126.0)  # Trennboden über der Wäsche (Dampfsperre)
LEDGE_T = 4.0  # Fachleiste unter der Platte
BAY_Z = (DIVIDER_Z[1], pc.SLOT_Z[0] - pc.PLATE_THICKNESS - LEDGE_T)  # Parkfach: Trennboden bis Leiste von Fach 1
LID_Z = pc.RACK_LID_Z
LEDGE_LEAD_IN = 2.0  # Einlaufschräge vorne an den Fachleisten (Annahme)


def tine_top(z: float) -> float:
    """Zinkenoberkante für eine Plattenhöhe ``z``."""
    return z - arm.TINE_BELOW_PLATE


def _park_z() -> float:
    """Plattenhöhe der Parkstellung: Gabelwagen mittig im Parkfach, auf 0,5 mm gerundet."""
    mid = (BAY_Z[0] + BAY_Z[1]) / 2 - (FORK_ASM_Z[0] + FORK_ASM_Z[1]) / 2
    return round((mid + arm.TINE_BELOW_PLATE) * 2) / 2


PARK_Z = _park_z()

# --- Tiefe -----------------------------------------------------------------------------------------------------------------
BACK_GAP = SAFE_GAP
TIP_PARK = CAB_FRONT - FRONT_STACK  # geparkt schließt die Brücke bündig mit der Front ab
CAB_BACK = TIP_PARK - BACK_GAP - PROFILE  # hinterer Querholm in Höhe des Parkfachs
CAB_D = CAB_FRONT - CAB_BACK

# --- Z-Hub: MGN12H an der Rückseite der Frontpfosten, je Seite eine Tr8x2 ----------------------------------------------------
Z_RAIL = (FLOOR_TOP, FLOOR_TOP + pc.RAIL_Z[1])
Z_CARRIAGE_HALF = pc.Z_CARRIAGE_HALF
Z_CARRIAGE_Y_RANGE = (CAB_FRONT - PROFILE - RAIL_BLOCK_H[Z_RAIL_TYPE], CAB_FRONT - PROFILE)
Z_CARRIAGE_Y = (Z_CARRIAGE_Y_RANGE[0] + Z_CARRIAGE_Y_RANGE[1]) / 2  # Wagenmitte hinter dem Pfosten
Z_CARRIAGE_DZ = (Y_STAGE_Z[0] + Y_STAGE_Z[1]) / 2  # Wagenmitte rechts, bezogen auf die Zinkenoberkante
# Links sitzt der Wagen höher: Unter ihm laufen der 1:2-Riemen und die vordere Umlenkrolle von Stufe 1 vorbei, denn
# der Wagen steht dort 3,5 mm über den Pfosten. Rechts ist dafür Platz, weil der Pfosten für den X-Motor außen steht.
Z_CARRIAGE_DZ_LEFT = Y_DIFF_Z[1] + MIN_GAP + Z_CARRIAGE_HALF
POST_CENTER_X = (POST_CENTER_LEFT, POST_CENTER_RIGHT)


# --- Fahrwege: ``tel`` ist der Weg der Brücke ab der Parkstellung ---------------------------------------------------------
def tel_for_tip(tip_y: float) -> float:
    return tip_y - TIP_PARK


BED_TIP_Y = pc.JAW_OFFSET  # Zinkenspitze 6 mm vor der Plattenkante am Bett (wie beim Arm)
SLOT_TIP_Y = PLATE_Y + pc.JAW_OFFSET  # dasselbe am Fach und an der Wäsche
TRAVERSE_TIP_Y = max(pc.DOOR_HINGE[1] + SAFE_GAP, CAB_FRONT + SAFE_GAP)  # Platte ganz vor Tür-Ebene und Schrank
TEL_BED_GRIP = tel_for_tip(BED_TIP_Y)
TEL_SLOT_GRIP = tel_for_tip(SLOT_TIP_Y)
TEL_Z_SAFE = tel_for_tip(CAB_FRONT + SAFE_GAP)  # ab hier darf Z fahren: Gabel und Platte vor dem Schrank
TEL_X_SAFE = tel_for_tip(TRAVERSE_TIP_Y)  # ab hier darf X fahren
TEL_TRAVERSE = max(TEL_Z_SAFE, TEL_X_SAFE)
TEL_MAX = TEL_TRAVERSE + 5.0  # Endlage mit Reserve
WASH_OSC = (-14.0, 22.0)  # Hin und Her in der Wäsche um die Greifstellung
TEL_DEEP_MIN = TEL_SLOT_GRIP + WASH_OSC[0] - 1.0  # tiefer nur im Parkfach oder am Bett
X_STROKE = PLATE_X  # vom Schrank bis Bettmitte X 0
Y_STAGE_LEN = CAB_FRONT - (CAB_BACK + PROFILE + SIDE_GAP)
X_TEL_LEN = STAGE_RIGHT[0] - STAGE_LEFT[1]  # Querauszug eingefahren zwischen den Y-Teleskopen

# --- Y-Teleskop längs, Y-Antrieb und Z-Spindeln (links; rechts gespiegelt um die Plattenmitte) ----------------------------
# Spalte hinter dem Pfosten von hinten nach vorne: Ende von Stufe 0 | Sechskantwelle mit Ritzel | Z-Spindel | Z-Wagen.
# Sechskantwelle und Spindel stehen fest vom Boden bis ins Dach; Ritzel und Spindelmutter sitzen an der Hubwange und
# fahren mit. Ein NEMA17 im Dach treibt beide Sechskantwellen über einen Riemen, so laufen beide Seiten gleich. Das Ritzel
# greift in eine Zahnstange (GT2-Riemen, Zähne nach außen) auf Stufe 1. Zwei 1:2-Riemen über Umlenkrollen an beiden
# Enden von Stufe 1 sind an Stufe 0 und Stufe 2 festgeklemmt: Stufe 2 fährt doppelt so weit wie Stufe 1.
Y_STAGE_BACK = CAB_BACK + PROFILE + SIDE_GAP
GUIDE_BLOCK_L = pc.CARRIAGE_LEN[Y_GUIDE]
Y_STROKE_1 = TEL_MAX / Y_TEL_STAGES  # Weg von Stufe 1; Stufe 2 fährt den ganzen Weg
Y_GUIDE0_SPACING = 55.0  # Mittenabstand der beiden Wagen hinten an Stufe 1
Y_GUIDE0_BLOCKS = (Y_STAGE_BACK + GUIDE_BLOCK_L / 2, Y_STAGE_BACK + GUIDE_BLOCK_L / 2 + Y_GUIDE0_SPACING)
Y_BAR0_FRONT = float(math.ceil(Y_GUIDE0_BLOCKS[1] + GUIDE_BLOCK_L / 2 + Y_STROKE_1 + MIN_GAP))
Y_GUIDE1_BLOCK = CAB_FRONT - GUIDE_BLOCK_L / 2  # Wagen vorne an Stufe 1 auf der Schiene von Stufe 2 (geparkt)
# Die Schiene auf Stufe 2 reicht nur so weit nach hinten, wie der Wagen wandert; so kommt sie nie neben den hinteren
# Endwinkel von Stufe 1 (dessen Schraubenköpfe stehen in diesem Spalt).
Y_GUIDE1_RAIL = (Y_GUIDE1_BLOCK - GUIDE_BLOCK_L / 2 - Y_STROKE_1 - MIN_GAP, CAB_FRONT)
Y_END_BACK = (Y_STAGE_BACK, Y_STAGE_BACK + END_ANGLE_L)
Y_END_FRONT = (CAB_FRONT - END_ANGLE_L, CAB_FRONT)
MGN9H_HOLES = (15.0, 16.0)  # Lochbild des Wagens quer (Z) × längs (Y), am gekauften Wagen prüfen

GT2_PITCH = 2.0
GT2_PLD = 0.254  # Teilungslinie über dem Zahngrund
GT2_TOOTH_H = 0.75


def gt2_pd(teeth: int) -> float:
    return teeth * GT2_PITCH / math.pi


Y_PINION_TEETH = 44
Y_PINION_PD = gt2_pd(Y_PINION_TEETH)
Y_PINION_OD = Y_PINION_PD - 2 * GT2_PLD
RACK_PITCH_X = Y_BARS_LEFT[1][0] - (BELT_T - GT2_TOOTH_H) + GT2_PLD  # Teilungslinie der Zahnstange auf Stufe 1
HEX_AF = 8.0  # Sechskantwelle SW 8
HEX_R = HEX_AF / math.sqrt(3)  # halbes Eckmaß
HEX_X = RACK_PITCH_X - Y_PINION_PD / 2
HEX_Y = math.ceil((Y_BAR0_FRONT + MIN_GAP + Y_PINION_OD / 2) * 2) / 2
Z_SCREW_R = 4.0  # Tr8x2
Z_SCREW_X = POST_CENTER_LEFT
Z_SCREW_X_RIGHT = POST_CENTER_RIGHT  # mittig hinter dem Pfosten, zwischen den Schrauben des Z-Wagens
Z_SCREW_Y = float(math.ceil(HEX_Y + math.sqrt((Y_PINION_OD / 2 + Z_SCREW_R + MIN_GAP) ** 2 - (HEX_X - Z_SCREW_X) ** 2)))

# 1:2-Riemen: Trum an Stufe 0 läuft mittig im äußeren Spalt, Rückstrum zu Stufe 2 im inneren Spalt
Y_DIFF_TEETH = 20
Y_DIFF_PD = gt2_pd(Y_DIFF_TEETH)
Y_DIFF_FLANGE_D = 18.0  # Bord der gekauften Umlenkrolle
# Rolle mittig unter Stufe 1: So sind alle vier Endwinkel gleich, und die Klemmen an Stufe 0 und 2 auch.
Y_STRAND_X = (Y_BARS_LEFT[1][0] + Y_BARS_LEFT[1][1]) / 2 - Y_DIFF_PD / 2  # Mitte des Trums an Stufe 0
Y_RETURN_X = Y_STRAND_X + Y_DIFF_PD  # Mitte des Rückstrums an Stufe 2
Y_PULLEY_X = (Y_STRAND_X + Y_DIFF_PD / 2 - Y_DIFF_FLANGE_D / 2, Y_STRAND_X + Y_DIFF_PD / 2 + Y_DIFF_FLANGE_D / 2)
Y_PULLEY_FRONT = CAB_FRONT - Y_DIFF_FLANGE_D / 2  # Mitte der vorderen Umlenkrolle an Stufe 1 (geparkt)
Y_PULLEY_BACK = Y_STAGE_BACK + Y_DIFF_FLANGE_D / 2
ANCHOR_L = 12.0  # Riemenklemme
# Hubwange: Die Platten, die das Ritzel axial führen, enden vorne hier (rechts fährt dahinter der X-Motor ein).
HUB_PLATE_Y1 = 149.0
HUB_P_T = 6.0  # Wagenplatte der Hubwange hinter dem Z-Wagen; dahinter läuft die Z-Spindel


def anchor_positions() -> tuple[tuple[float, float], tuple[float, float]]:
    """Anfang (kleinstes Y, geparkt) der beiden Riemenklemmen an Stufe 0 und an Stufe 2.

    Die Trume des vorderen und des hinteren Riemens liegen im selben Spalt hintereinander und dürfen sich nicht
    überlappen. An Stufe 0 sitzen beide Klemmen vor dem hinteren Endwinkel von Stufe 1 bei voller Ausfahrt (die Klemmen
    stehen nur 1 mm neben seinem Schenkel). An Stufe 2 liegt die hintere Klemme vor dem hinteren Endwinkel, die vordere bei
    voller Ausfahrt noch hinter dem vorderen Endwinkel und hinter der vorderen Rolle.
    """
    r = Y_DIFF_FLANGE_D / 2
    s1 = Y_STROKE_1
    lo0 = max(Y_PULLEY_BACK + s1 + r, Y_END_BACK[1] + s1) + MIN_GAP
    lo2 = max(Y_PULLEY_BACK + r, Y_END_BACK[1]) + MIN_GAP
    hi2 = min(Y_PULLEY_FRONT - r, Y_END_FRONT[0]) - s1 - MIN_GAP
    return (lo0, lo0 + ANCHOR_L + MIN_GAP), (lo2, hi2 - ANCHOR_L)


def diff_anchor_room() -> tuple[float, float]:
    """Reserve hinter den Klemmen der 1:2-Riemen an Stufe 0 (bis zu ihrem Ende) und an Stufe 2 (zwischen den Klemmen)."""
    (a0, a1), (b0, b1) = anchor_positions()
    return Y_BAR0_FRONT - (a1 + ANCHOR_L), b1 - (b0 + ANCHOR_L) - MIN_GAP


# --- Wäsche (Baugruppe 4 aus ``bauteile.py``, auf dem 51-mm-Sockel) ---------------------------------------------------------
WASH_W = (
    260.0  # 6 mm schmaler als im alten Turm (266), sonst nur 2,2 mm Luft zu den Y-Teleskopen; bauteile.py liest das
)
WASH_D = 162.0  # Y ±81
WASH_X = (PLATE_X - WASH_W / 2, PLATE_X + WASH_W / 2)
WASH_Y = (PLATE_Y - WASH_D / 2, PLATE_Y + WASH_D / 2)
WASH_TOP_Z = pc.WASH_BASE_LIFT + 42.0
# Neben der Wanne darf nichts sitzen: Die Y-Teleskope fahren mit dem Hub von Z 26 bis über das oberste Fach und
# überstreichen dabei die ganze Schranktiefe. Antrieb und Ablauf sitzen deshalb hinter der Wanne. Ein N20 treibt eine
# Welle in Y-Richtung; zwei gekreuzte Schrägradpaare 1:1 (45°, Modul 1, 10 Zähne) drehen die Walzen gegenläufig. Die
# Räder laufen in einer trockenen Kammer am rechten Ende, Wellendichtringe 8 × 14 × 4 in der Trennwand halten das IPA im
# Bad. Längs von links nach rechts: Stirnwand | Bad mit Walzen | Trennwand | Getriebekammer | Stirnwand.
WASH_END_LEFT = 10.0  # Lagersitz 608ZZ oben offen
WASH_END_RIGHT = 9.0  # Lagersitz 608ZZ von außen, 1,8 mm Schulter
WASH_CHAMBER = 19.0  # Rad der Querwelle Ø16,1 und je 1,4 mm Luft
WASH_PARTITION = 5.0  # Tasche 4 mm für den Dichtring, 1 mm Schulter
ROLLER_END_GAP = 1.0  # Walzenhülse ↔ Stirnwand und Trennwand
ROLLER_AXIS_BELOW = 12.0  # Walzenachse unter der Plattenoberkante
WASH_CHAMBER_FLOOR = 6.5  # Oberkante des Kammerbodens über dem Wannenboden (im Bad 9)
GEAR_MODULE = 1.0
GEAR_TEETH = 10
GEAR_HELIX_DEG = 45.0
GEAR_PITCH_D = GEAR_TEETH * GEAR_MODULE / math.cos(math.radians(GEAR_HELIX_DEG))
GEAR_TIP_D = GEAR_PITCH_D + 2 * GEAR_MODULE
GEAR_CENTER = GEAR_PITCH_D  # Achsabstand bei 1:1
WASH_SHAFT_X = WASH_X[1] - WASH_END_RIGHT - WASH_CHAMBER / 2  # Querwelle in der Kammermitte
WASH_HOLDER_W = 34.0  # N20-Halter quer
WASH_DRIVE_DEPTH = 4.0 + 26.0 + 27.0  # Lagerbock an der Rückwand, Halter, N20 mit Getriebe
WASH_DRAIN_LEN = 12.0  # Schlauchtülle des Ablaufs an der Rückwand
ROLLER_X = (
    WASH_X[0] + WASH_END_LEFT + ROLLER_END_GAP,
    WASH_SHAFT_X - WASH_CHAMBER / 2 - WASH_PARTITION - ROLLER_END_GAP,
)
ROLLER_LEN = ROLLER_X[1] - ROLLER_X[0]

# --- Massen und Antriebe (Annahmen) ------------------------------------------------------------------------------------------
M_PLATE = arm.M_PLATE_WITH_PARTS
M_FORK_ASM = (
    0.63  # kg: Wagenplatte 0,18, Zinken 0,16, Spitze 0,05, Schlitten mit Magnet 0,15, STS3215 0,06, Riemen 0,03
)
M_X_TEL = 0.45  # kg: zwei Stufen mit Schienen, Wagen und Riemen
M_X_TEL_STAGE1 = 0.20  # kg: davon die vom X-Motor getriebene Mittelstufe
M_BRIDGE = 0.39  # kg: 2020 0,14, NEMA11 (28HS51) für X 0,20, Winkel 0,05
RHO_AL = 2.7e-6  # kg/mm³
MGN9_RAIL_KG_PER_MM = 0.38e-3
MGN9H_KG = 0.026
_BAR_H = Y_STAGE_Z[1] - Y_STAGE_Z[0]
M_Y_STAGE0 = Y_BAR_T[0] * _BAR_H * (Y_BAR0_FRONT - Y_STAGE_BACK) * RHO_AL + MGN9_RAIL_KG_PER_MM * (
    Y_BAR0_FRONT - Y_STAGE_BACK
)
M_Y_STAGE1 = Y_BAR_T[1] * _BAR_H * Y_STAGE_LEN * RHO_AL + 3 * MGN9H_KG + 0.04  # 3 Wagen, 2 Rollen, Zahnstange
M_Y_STAGE2 = Y_BAR_T[2] * _BAR_H * Y_STAGE_LEN * RHO_AL + MGN9_RAIL_KG_PER_MM * Y_STAGE_LEN + 0.02  # Schiene, Riemen
M_Y_MOVING = M_Y_STAGE1 + M_Y_STAGE2  # kg je Seite
M_Y_FIXED = M_Y_STAGE0 + 0.15  # kg je Seite: Stufe 0 mit Schiene, Hubwange, Ritzel und Mutter
E_AL = 69000.0  # N/mm², Alu 6060
TINE_SECTION = (20.0, 5.0)  # Alu-Zinke flach: Breite, Höhe
Z_CARRIAGE_MOMENT_LIMIT = arm.CARRIAGE_MOMENT_LIMIT  # 20 N·m, Datenblatt prüfen
# MGN9H: ein Händler (HIWIN-kompatibel) nennt C0 3,93 kN und MY 21,5 N·m; gerechnet wird vorsichtiger.
MGN9H_C0_N = 3000.0
MGN9H_MOMENT_LIMIT = 15.0
NEMA17_RUN_NM = 0.20  # nutzbar bei Fahrt (0,42 N·m Haltemoment)
NEMA11_RUN_NM = 0.06  # 28HS51, nutzbar bei Fahrt (0,12 N·m Haltemoment)
Z_LEAD = arm.Z_LEAD
SCREW_EFFICIENCY = 0.3  # Tr8x2, Messingmutter trocken
Z_BRAKE_NM = 0.009  # Reibbremse 3l
ACCEL = 0.5  # m/s² beim Anfahren von X und Y (Annahme)
BLOCK_DRAG_N = 0.5  # Reibung eines Miniaturwagens mit Dichtungen (Annahme)
DRIVE_EFFICIENCY = 0.8  # Riemen und Zahnstange
Y_ROOF_RATIO = 3.0  # Dach: 20 Zähne am Motor, 60 auf jeder Sechskantwelle
X_PULLEY_TEETH = 16

# --- Dach: Antriebe für Z und Y ------------------------------------------------------------------------------------------
# Über der Deckplatte liegt ein Antriebsfach mit zwei Riemenebenen (Z-Spindeln, Sechskantwellen), darüber die Dachplatte
# mit den beiden NEMA17 (Welle nach unten). Der Schrank wird dadurch höher.
LID_T = 6.0
ROOF_BELT_BAY = 42.0  # Lagerköpfe 16, Riemenebene Z (Spindeln) 10, Riemenebene Y (60-Z-Räder) 12, Luft
ROOF_PLATE_T = 6.0
NEMA17_L = 48.0
CAB_H_LID = LID_Z + LID_T
CAB_H = CAB_H_LID + ROOF_BELT_BAY + ROOF_PLATE_T + NEMA17_L


Box = tuple[float, float, float, float]


@lru_cache(maxsize=1)
def door_safe_plate_x() -> float:
    """Kleinste Plattenmitte X, bei der Platte und Gabel vor dem Drucker die schwenkende Tür nicht berühren.

    Darunter darf X nur bei offener Tür fahren. Rechteck: Plattenbreite in X, von der Zinkenspitze bis zur Brücke in Y.
    """

    def box(cx: float) -> Box:
        return (cx - pc.PLATE_HALF, TRAVERSE_TIP_Y, cx + pc.PLATE_HALF, TRAVERSE_TIP_Y + FRONT_STACK)

    lo, hi = 0.0, PLATE_X
    if pc.door_sweep_gap(box(hi)) < DOOR_GAP:
        return math.inf
    while hi - lo > 0.25:
        mid = (lo + hi) / 2
        if pc.door_sweep_gap(box(mid)) >= DOOR_GAP:
            hi = mid
        else:
            lo = mid
    return float(math.ceil(hi))


DOOR_SAFE_X = door_safe_plate_x()


def poses() -> list[dict[str, Any]]:
    """Benannte Stellungen: ``x`` Plattenmitte (Gabelmitte), ``tel`` Weg des Y-Teleskops, ``z`` Plattenhöhe."""
    out = [
        {"name": "park", "label": "Im Parkfach", "x": PLATE_X, "tel": 0.0, "z": PARK_Z},
        {"name": "cabinet_out", "label": "Vor dem Schrank", "x": PLATE_X, "tel": TEL_TRAVERSE, "z": pc.Z_SWAP},
        {"name": "bed_out", "label": "Vor dem Drucker", "x": 0.0, "tel": TEL_TRAVERSE, "z": pc.Z_SWAP},
        {"name": "bed_grip", "label": "Am Bett greifen", "x": 0.0, "tel": TEL_BED_GRIP, "z": pc.Z_SWAP},
    ]
    for i, z in enumerate(pc.SLOT_Z):
        out.append(
            {"name": f"slot_{i + 1}", "label": f"Fach {i + 1} (Z {z:.0f})", "x": PLATE_X, "tel": TEL_SLOT_GRIP, "z": z}
        )
    out.append(
        {"name": "wash", "label": f"Wäsche (Z {pc.WASH_Z:.0f})", "x": PLATE_X, "tel": TEL_SLOT_GRIP, "z": pc.WASH_Z}
    )
    return out


# --- Rechnungen ------------------------------------------------------------------------------------------------------------
def park_bay_gaps() -> tuple[float, float]:
    """Luft unter und über Gabelwagen, Querauszug und Brücke im Parkfach."""
    t = tine_top(PARK_Z)
    low = min(FORK_ASM_Z[0], X_TEL_Z[0], BRIDGE_Z[0])
    high = max(FORK_ASM_Z[1], X_TEL_Z[1], BRIDGE_Z[1])
    return t + low - BAY_Z[0], BAY_Z[1] - (t + high)


def traverse_over_stage() -> float:
    """Gabelwagen und Querauszug über dem linken Y-Teleskop, wenn sie bei der Querfahrt darüber hinwegfahren."""
    return min(FORK_ASM_Z[0], X_TEL_Z[0]) - Y_STAGE_Z[1]


def z_rail_reserve() -> float:
    """Kleinste Reserve des Z-Wagens zu den Schienenenden zwischen Wäsche und oberstem Fach."""
    lo = tine_top(pc.WASH_Z) + min(Z_CARRIAGE_DZ, Z_CARRIAGE_DZ_LEFT) - Z_CARRIAGE_HALF
    hi = tine_top(max(pc.SLOT_Z)) + max(Z_CARRIAGE_DZ, Z_CARRIAGE_DZ_LEFT) + Z_CARRIAGE_HALF
    return min(lo - Z_RAIL[0], Z_RAIL[1] - hi)


def stage_floor_gap() -> float:
    """Y-Teleskop unten ↔ Bodenrahmen, wenn die Gabel an der Wäsche steht (tiefste Stellung)."""
    return tine_top(pc.WASH_Z) + Y_STAGE_Z[0] - FLOOR_TOP


def stage_lid_gap() -> float:
    return LID_Z - (tine_top(max(pc.SLOT_Z)) + Y_STAGE_Z[1])


def telescope_overlap(length: float, stroke: float, stages: int) -> float:
    """Überdeckung zweier Stufen bei voller Ausfahrt; jede Stufe fährt ``stroke / stages`` gegen die vorige."""
    return length - stroke / stages


def _left_share(x: float) -> float:
    """Anteil einer Last bei ``x``, den der linke Z-Wagen trägt (Hebelgesetz; > 1, wenn die Last links außen hängt)."""
    xl, xr = POST_CENTER_X
    return (xr - x) / (xr - xl)


def _front_loads(tel: float) -> list[tuple[float, float, float]]:
    """Masse, Y und X der Schwerpunkte vorne (Platte vor dem Bett bei X 0) bei Y-Weg ``tel``."""
    tip = TIP_PARK + tel
    return [
        (M_PLATE, tip + pc.PLATE_HALF, 0.0),
        (M_FORK_ASM, tip + 0.6 * FORK_TINE, 0.0),
        (M_X_TEL, tip + FORK_TINE + CARRIER_D + X_TEL_D / 2, PLATE_X / 2),
        (M_BRIDGE, tip + FRONT_STACK - BRIDGE_D / 2, PLATE_X),
    ]


def _stage_loads(tel: float, stages: tuple[int, ...]) -> list[tuple[float, float, float]]:
    """Fahrende Y-Stufen der linken Seite (Schwerpunkt in Stabmitte) als Lasten mit Anteil 1 am linken Wagen."""
    mid = (Y_STAGE_BACK + CAB_FRONT) / 2
    mass = {1: M_Y_STAGE1, 2: M_Y_STAGE2}
    return [(mass[s], mid + tel * s / Y_TEL_STAGES, POST_CENTER_LEFT) for s in stages]


def _left_moment(loads: list[tuple[float, float, float]], y0: float) -> tuple[float, float]:
    """Moment (N·m) um die Querachse bei ``y0`` und Querkraft (N) an der linken Seite."""
    moment = sum(m * G * (y - y0) * _left_share(x) for m, y, x in loads) / 1000
    force = sum(m * G * _left_share(x) for m, _, x in loads)
    return moment, force


def z_carriage_moment_nm() -> float:
    """Kippmoment am linken Z-Wagen, Gabel mit Platte vor dem Bett (X 0) in der Querfahrt: der ungünstigste Fall."""
    return _left_moment(_front_loads(TEL_TRAVERSE) + _stage_loads(TEL_TRAVERSE, (1, 2)), Z_CARRIAGE_Y)[0]


def guide0_block_load_n() -> float:
    """Last am stärker belasteten der beiden MGN9H zwischen Stufe 0 und 1 (links, Querfahrt vor dem Bett).

    Das Moment stützt sich als Kräftepaar über den Wagenabstand ab, dazu kommt die halbe Querkraft.
    """
    tel = TEL_TRAVERSE
    center = (Y_GUIDE0_BLOCKS[0] + Y_GUIDE0_BLOCKS[1]) / 2 + tel / Y_TEL_STAGES
    moment, force = _left_moment(_front_loads(tel) + _stage_loads(tel, (1, 2)), center)
    return abs(moment) * 1000 / Y_GUIDE0_SPACING + abs(force) / 2


def guide1_moment_nm() -> float:
    """Moment am MGN9H vorne an Stufe 1, der Stufe 2 mit allem davor trägt (links, Querfahrt vor dem Bett)."""
    tel = TEL_TRAVERSE
    return abs(_left_moment(_front_loads(tel) + _stage_loads(tel, (2,)), Y_GUIDE1_BLOCK + tel / Y_TEL_STAGES)[0])


def y_motor_ratio() -> float:
    """Nutzbares Moment ÷ nötiges Moment am Y-Motor beim Anfahren (Stufe 2 hängt über 1:2 an Stufe 1)."""
    m2 = M_PLATE + M_FORK_ASM + M_X_TEL + M_BRIDGE + 2 * M_Y_STAGE2
    m1 = 2 * M_Y_STAGE1
    force = 2 * (m2 * ACCEL + 2 * BLOCK_DRAG_N) + (m1 * ACCEL + 4 * BLOCK_DRAG_N)
    torque = force * Y_PINION_PD / 2 / 1000 / DRIVE_EFFICIENCY / Y_ROOF_RATIO
    return NEMA17_RUN_NM / torque


def x_motor_ratio() -> float:
    """Nutzbares Moment ÷ nötiges Moment am X-Motor (Gabelwagen hängt über 1:2 an der Mittelstufe)."""
    m_fork = M_PLATE + M_FORK_ASM
    force = 2 * (m_fork * ACCEL + 2 * BLOCK_DRAG_N) + (M_X_TEL_STAGE1 * ACCEL + 2 * BLOCK_DRAG_N)
    torque = force * gt2_pd(X_PULLEY_TEETH) / 2 / 1000 / DRIVE_EFFICIENCY
    return NEMA11_RUN_NM / torque


def tine_droop() -> float:
    """Durchhang der Zinkenspitze unter Platte und Teilen (je Zinke die halbe Last im Plattenschwerpunkt)."""
    b, h = TINE_SECTION
    ei = E_AL * b * h**3 / 12
    f = M_PLATE * G / 2
    a = FORK_TINE - pc.PLATE_HALF
    return f * a**2 * (3 * FORK_TINE - a) / (6 * ei)


def fork_tip_droop() -> float:
    """Durchhang der Zinkenspitze beim Einschieben in ein Fach: Zinke plus Y-Teleskop (Biegung und Neigung)."""
    b, h = Y_STAGE_BODY
    ei = E_AL * b * h**3 / 12
    f = (M_PLATE + M_FORK_ASM + M_X_TEL + M_BRIDGE) * G / 2 + M_Y_MOVING * G / 2
    length = CAB_FRONT + TEL_SLOT_GRIP - Z_CARRIAGE_Y
    bend = f * length**3 / (3 * ei)
    tilt = f * length**2 / (2 * ei)
    return tine_droop() + bend + tilt * FRONT_STACK


def z_motor_ratio() -> float:
    """Nutzbares Moment des Z-Motors ÷ nötiges Moment zum Heben (beide Spindeln über einen Riemen gekoppelt)."""
    mass = M_PLATE + M_FORK_ASM + M_X_TEL + M_BRIDGE + 2 * (M_Y_MOVING + M_Y_FIXED)
    torque = mass * G * Z_LEAD / (2 * math.pi * SCREW_EFFICIENCY) / 1000 + Z_BRAKE_NM
    return NEMA17_RUN_NM / torque


def _box_gap_x(a: tuple[float, float], b: tuple[float, float]) -> float:
    return max(b[0] - a[1], a[0] - b[1])


def design_checks() -> list[dict[str, Any]]:
    check = pc._check  # noqa: SLF001 - gleiche Bewertung wie beim Portal und beim Arm
    bay_low, bay_high = park_bay_gaps()
    stage_box = (MOVING_LEFT[0], CAB_FRONT - PROFILE, CAB_X1, CAB_FRONT + TEL_MAX)
    cab_box = (CAB_X0, CAB_BACK, CAB_X1, CAB_FRONT)
    holder_x = (WASH_SHAFT_X - WASH_HOLDER_W / 2, WASH_SHAFT_X + WASH_HOLDER_W / 2)
    drive_back = WASH_Y[0] - max(WASH_DRIVE_DEPTH, WASH_DRAIN_LEN) - (CAB_BACK + PROFILE)
    plate_x = (PLATE_X - pc.PLATE_HALF, PLATE_X + pc.PLATE_HALF)
    unwashed = (ROLLER_X[0] - plate_x[0], plate_x[1] - ROLLER_X[1])
    washed = ROLLER_LEN / pc.PLATE_EDGE * 100
    shaft_z = pc.WASH_Z - ROLLER_AXIS_BELOW - GEAR_CENTER
    gear_floor = shaft_z - GEAR_TIP_D / 2 - (pc.WASH_BASE_LIFT + WASH_CHAMBER_FLOOR)
    moment = z_carriage_moment_nm()
    droop = fork_tip_droop()
    x_overlap = telescope_overlap(X_TEL_LEN, X_STROKE, X_TEL_STAGES)
    y_overlap = telescope_overlap(Y_STAGE_LEN, TEL_MAX, Y_TEL_STAGES)
    carriage_len = pc.CARRIAGE_LEN["MGN12H"]
    b0, b1, b2 = Y_BARS_LEFT
    strand = (Y_STRAND_X - BELT_T / 2, Y_STRAND_X + BELT_T / 2)
    ret = (Y_RETURN_X - BELT_T / 2, Y_RETURN_X + BELT_T / 2)
    rack = (b1[0] - BELT_T, b1[0])
    hex_x = (HEX_X - HEX_R, HEX_X + HEX_R)
    pinion_r = Y_PINION_OD / 2
    zcar_top_right = Z_CARRIAGE_DZ + Z_CARRIAGE_HALF
    x_pulley_bottom = X_BELT_Z[0] - FLANGE
    # Rechts: alles gespiegelt, nur Pfosten und Z-Wagen stehen weiter außen
    strand_r, pulley_r, hex_r = mirror(strand), mirror(Y_PULLEY_X), mirror(hex_x)
    anchor0, anchor2 = diff_anchor_room()
    guide0_travel = Y_BAR0_FRONT - (Y_GUIDE0_BLOCKS[1] + GUIDE_BLOCK_L / 2 + Y_STROKE_1)
    guide1_travel = (Y_GUIDE1_BLOCK - GUIDE_BLOCK_L / 2 - Y_STROKE_1) - Y_STAGE_BACK
    block_load = guide0_block_load_n()
    g1_moment = guide1_moment_nm()
    return [
        check(
            "stage_post",
            "Fahrende Y-Stufen ↔ Frontpfosten und Z-Wagen (seitlich)",
            min(
                _box_gap_x(MOVING_LEFT, POST_LEFT),
                _box_gap_x((rack[0], MOVING_LEFT[1]), Z_CAR_LEFT),
                _box_gap_x(MOVING_RIGHT, POST_RIGHT),
                _box_gap_x(mirror((rack[0], MOVING_LEFT[1])), Z_CAR_RIGHT),
            ),
            MIN_GAP,
            "mm",
            f"Stufen 1 und 2 mit Zahnstange bei X {rack[0]:.1f}–{MOVING_LEFT[1]:.0f} und "
            f"{mirror((rack[0], MOVING_LEFT[1]))[0]:.1f}–{mirror((rack[0], MOVING_LEFT[1]))[1]:.1f}; Z-Wagen "
            f"{RAIL_BLOCK_W[Z_RAIL_TYPE]:.0f} mm breit bei X {Z_CAR_LEFT[0]:.1f}–{Z_CAR_LEFT[1]:.1f} und "
            f"{Z_CAR_RIGHT[0]:.1f}–{Z_CAR_RIGHT[1]:.1f}. Stufe 0 endet bei Y {Y_BAR0_FRONT:.0f}, hinter dem Z-Wagen.",
            hard=1.0,
        ),
        check(
            "stage_comb",
            "Y-Teleskop ↔ Fachkamm (seitlich)",
            min(_box_gap_x(STAGE_LEFT, COMB_LEFT), _box_gap_x(STAGE_RIGHT, COMB_RIGHT)),
            MIN_GAP,
            "mm",
            f"Drei Stufen {Y_BAR_T[0]:.0f}/{Y_BAR_T[1]:.0f}/{Y_BAR_T[2]:.0f} mm nebeneinander, dazwischen je ein "
            f"{Y_GUIDE} seitlich ({Y_GUIDE_GAP:.0f} mm Spalt): links X {STAGE_LEFT[0]:.0f}–{STAGE_LEFT[1]:.0f}.",
            hard=1.0,
        ),
        check(
            "z_carriage_printer",
            "Z-Wagen ↔ Druckerseite",
            Z_CAR_LEFT[0] - pc.PRINTER_HALF_W,
            SAFE_GAP,
            "mm",
            "Der MGN12H-Wagen steht 3,5 mm über den Pfosten zum Drucker hin über und fährt nur auf und ab.",
            hard=MIN_GAP,
        ),
        check(
            "y_belt_strand",
            "1:2-Riemen ↔ fahrende Stufe 1 und Sechskantwelle",
            min(b1[0] - strand[1], strand[0] - hex_x[1], ret[0] - b1[1], hex_r[0] - strand_r[1]),
            BELT_GAP,
            "mm",
            f"Trum an Stufe 0 bei X {strand[0]:.1f}–{strand[1]:.1f}, Rückstrum zu Stufe 2 bei {ret[0]:.1f}–{ret[1]:.1f}; "
            f"Umlenkrollen {Y_DIFF_TEETH} Zähne. Unter dem linken Z-Wagen laufen Riemen und Rolle durch, der Wagen "
            f"sitzt dort {Z_CARRIAGE_DZ_LEFT - Z_CARRIAGE_DZ:.1f} mm höher.",
            hard=1.5,
        ),
        check(
            "y_pulley",
            "Umlenkrolle an Stufe 1 ↔ Stufe 2, Pfosten und rechter Z-Wagen",
            min(
                b2[0] - Y_PULLEY_X[1],
                Y_PULLEY_X[0] - POST_LEFT[1],
                Z_CAR_RIGHT[0] - pulley_r[1],
            ),
            MIN_GAP,
            "mm",
            f"Rolle Ø{Y_DIFF_FLANGE_D:.1f} mit Bordscheiben bei X {Y_PULLEY_X[0]:.1f}–{Y_PULLEY_X[1]:.1f} "
            f"(rechts {pulley_r[0]:.1f}–{pulley_r[1]:.1f}), Höhe Z {Y_DIFF_Z[0]:.1f}…{Y_DIFF_Z[1]:.1f}.",
            hard=1.0,
        ),
        check(
            "y_end_angle",
            "Endwinkel von Stufe 1: Rolle und Schraube ↔ Boden, Köpfe ↔ Z-Wagen und Schiene von Stufe 2",
            min(
                tine_top(pc.WASH_Z) + Y_DIFF_Z[0] - Y_DIFF_SCREW_HEAD - FLOOR_TOP,
                b1[0] - END_ANGLE_T - 1.65 - Z_CAR_LEFT[1],
                Y_GUIDE1_RAIL[0] - Y_END_BACK[1],
            ),
            MIN_GAP,
            "mm",
            f"Alu-Winkel {END_ANGLE_LEG:.0f} × {END_ANGLE_FOOT:.0f} × {END_ANGLE_T:.0f}, {END_ANGLE_L:.0f} mm lang, mit den "
            f"Schrauben des MGN9H-Wagens geklemmt; Rolle {Y_DIFF_TEETH} Z Z {Y_DIFF_Z[0]:.1f}…{Y_DIFF_Z[1]:.1f}. Die "
            f"Schiene auf Stufe 2 beginnt erst bei Y {Y_GUIDE1_RAIL[0]:.0f}.",
            hard=1.0,
        ),
        check(
            "y_diff_anchors",
            "Platz für die Klemmen der 1:2-Riemen (an Stufe 0 / an Stufe 2)",
            min(anchor0, anchor2),
            0.0,
            "mm",
            f"Je zwei Klemmen {ANCHOR_L:.0f} mm; Reserve an Stufe 0 {anchor0:.0f} mm, an Stufe 2 {anchor2:.0f} mm.",
            hard=0.0,
        ),
        check(
            "y_drive_column",
            "Hubwange ↔ Sechskantwelle und Z-Spindel (Ritzel, Ende von Stufe 0)",
            min(
                HEX_Y - HEX_R - Y_BAR0_FRONT,
                HEX_Y - pinion_r - Y_BAR0_FRONT,
                math.dist((HEX_X, HEX_Y), (Z_SCREW_X, Z_SCREW_Y)) - pinion_r - Z_SCREW_R,
                math.dist((mirror_x(HEX_X), HEX_Y), (Z_SCREW_X_RIGHT, Z_SCREW_Y)) - pinion_r - Z_SCREW_R,
                Z_CARRIAGE_Y_RANGE[0] - HUB_P_T - (Z_SCREW_Y + Z_SCREW_R),
            ),
            MIN_GAP,
            "mm",
            f"Sechskantwelle SW {HEX_AF:.0f} bei X {HEX_X:.1f}, Y {HEX_Y:.1f}; Ritzel {Y_PINION_TEETH} Zähne "
            f"(Ø{Y_PINION_PD:.1f}); Z-Spindel bei X {Z_SCREW_X:.0f}, Y {Z_SCREW_Y:.0f}; Z-Wagen ab Y "
            f"{Z_CARRIAGE_Y_RANGE[0]:.0f}.",
            hard=1.0,
        ),
        check(
            "y_guide_travel",
            "MGN9H-Wagen bleiben auf ihren Schienen (Reserve am Schienenende)",
            min(guide0_travel, guide1_travel),
            MIN_GAP,
            "mm",
            f"Stufe 0 von Y {Y_STAGE_BACK:.0f} bis {Y_BAR0_FRONT:.0f}, zwei Wagen an Stufe 1 im Abstand "
            f"{Y_GUIDE0_SPACING:.0f} mm; Stufe 1 fährt {Y_STROKE_1:.0f} mm.",
            hard=0.0,
        ),
        check(
            "y_guide0_load",
            "Tragzahl C0 ÷ Last am MGN9H zwischen Stufe 0 und 1",
            MGN9H_C0_N / block_load,
            4.0,
            "×",
            f"{block_load:.0f} N am vorderen Wagen links, Platte vor dem Bett; C0 {MGN9H_C0_N / 1000:.1f} kN "
            "angenommen (Händler nennt 3,9 kN).",
            hard=2.0,
        ),
        check(
            "y_guide1_moment",
            "Zulässiges Moment ÷ Moment am MGN9H zwischen Stufe 1 und 2",
            MGN9H_MOMENT_LIMIT / g1_moment,
            2.0,
            "×",
            f"{g1_moment:.1f} N·m, zulässig {MGN9H_MOMENT_LIMIT:.0f} N·m angenommen (Händler nennt 21,5 N·m).",
            hard=1.0,
        ),
        check(
            "x_motor_fit",
            "X-Motor auf der Brücke ↔ rechter Pfosten, Querauszug und rechter Z-Wagen",
            min(
                POST_RIGHT[0] - X_MOTOR_X[1],
                X_MOTOR_X[0] - STAGE_RIGHT[0],
                x_pulley_bottom - zcar_top_right,
                x_pulley_bottom - Y_STAGE_Z[1],
                CAB_FRONT - PROFILE + X_MOTOR_DY[0] - HUB_PLATE_Y1,  # geparkt vor den Platten der Hubwange
            ),
            MIN_GAP,
            "mm",
            f"{X_MOTOR} bei X {X_MOTOR_X[0]:.1f}–{X_MOTOR_X[1]:.1f} fährt mit der Brücke am Pfosten vorbei; dafür "
            f"steht der rechte Pfosten {POST_RIGHT[0] - _POST_RIGHT_MIRROR[0]:.1f} mm weiter außen. Riemenrad ab "
            f"Z {x_pulley_bottom:.0f}, über Z-Wagen und Teleskop.",
            hard=1.0,
        ),
        check(
            "park_bay_low",
            "Geparkt: Gabelwagen ↔ Trennboden",
            bay_low,
            SAFE_GAP,
            "mm",
            f"Parkfach Z {BAY_Z[0]:.0f}–{BAY_Z[1]:.1f}, Gabelwagen {FORK_ASM_Z[1] - FORK_ASM_Z[0]:.0f} mm hoch, "
            f"Parkhöhe Z {PARK_Z:.1f}.",
            hard=MIN_GAP,
        ),
        check(
            "park_bay_high",
            "Geparkt: Gabelwagen ↔ Leiste von Fach 1",
            bay_high,
            SAFE_GAP,
            "mm",
            "Der Haken-Servo liegt flach auf der Wagenplatte neben der Gabel.",
            hard=MIN_GAP,
        ),
        check(
            "park_overhang",
            "Geparkt: Überstand vor dem Schrank (negativ = steht heraus)",
            CAB_FRONT - (TIP_PARK + FRONT_STACK),
            0.0,
            "mm",
            "Die Brücke schließt bündig mit der Schrankfront ab.",
            hard=0.0,
        ),
        check(
            "park_tip_back",
            "Geparkt: Gabelspitze ↔ hinterer Querholm",
            TIP_PARK - (CAB_BACK + PROFILE),
            SAFE_GAP,
            "mm",
            f"Gabel samt Wagen, Querauszug und Brücke {FRONT_STACK:.0f} mm lang, Schrank {CAB_D:.0f} mm tief.",
            hard=MIN_GAP,
        ),
        check(
            "cabinet_back",
            "Schrankrückseite vor der Druckerrückseite",
            CAB_BACK + pc.PRINTER_HALF_D,
            0.0,
            "mm",
            f"Schrank Y {CAB_BACK:.0f}–{CAB_FRONT:.0f}, Drucker Y ±{pc.PRINTER_HALF_D:.0f}: Der Drucker kann an der Wand "
            "stehen bleiben.",
            hard=0.0,
        ),
        check(
            "printer_gap",
            "Schrank ↔ Drucker (seitlich)",
            PRINTER_GAP,
            10.0,
            "mm",
            "Wie heute der Turm.",
            hard=5.0,
        ),
        check(
            "cabinet_door",
            "Schrank ↔ Tür (ganzer Öffnungsweg)",
            pc.door_sweep_gap(cab_box),
            DOOR_GAP,
            "mm",
            f"Die Tür überstreicht höchstens X {pc.DOOR_HINGE[0] + pc.DOOR_WIDTH:.1f}.",
            hard=3.0,
        ),
        check(
            "stage_door",
            "Ausgefahrenes Teleskop am Schrank ↔ Tür (ganzer Öffnungsweg)",
            pc.door_sweep_gap(stage_box),
            DOOR_GAP,
            "mm",
            f"Y-Teleskop bis Y {CAB_FRONT + TEL_MAX:.0f} ausgefahren, Querauszug eingefahren. Die Tür darf dann "
            f"auf- und zugehen; fährt die Platte links von X {DOOR_SAFE_X:.0f}, muss sie offen sein.",
            hard=3.0,
        ),
        check(
            "traverse_printer",
            "Querfahrt: Zinkenspitze ↔ Tür-Ebene",
            TRAVERSE_TIP_Y - pc.DOOR_HINGE[1],
            SAFE_GAP,
            "mm",
            f"Querfahrt bei Y-Weg {TEL_TRAVERSE:.1f} mm: Platte und Gabel ganz vor Drucker und Schrank.",
            hard=MIN_GAP,
        ),
        check(
            "traverse_stage",
            "Querfahrt: Gabelwagen ↔ linkes Y-Teleskop (Höhe)",
            traverse_over_stage(),
            SAFE_GAP,
            "mm",
            "Auf dem Weg zum Bett fahren Gabelwagen und Querauszug über das linke Y-Teleskop hinweg.",
            hard=MIN_GAP,
        ),
        check(
            "z_rail",
            "Z-Wagen ↔ Schienenende (Wäsche bis Fach 4)",
            z_rail_reserve(),
            SAFE_GAP,
            "mm",
            f"MGN12H {pc.RAIL_Z[1]:.0f} mm an der Rückseite der Frontpfosten, Z {Z_RAIL[0]:.0f}–{Z_RAIL[1]:.0f}.",
            hard=0.0,
        ),
        check(
            "stage_floor",
            "Y-Teleskop ↔ Bodenrahmen (Gabel an der Wäsche)",
            stage_floor_gap(),
            SAFE_GAP,
            "mm",
            f"Teleskop Z {Y_STAGE_Z[0]:.0f}…{Y_STAGE_Z[1]:.0f} unter der Zinkenoberkante.",
            hard=MIN_GAP,
        ),
        check(
            "stage_lid",
            "Y-Teleskop ↔ Deckel (Gabel an Fach 4)",
            stage_lid_gap(),
            SAFE_GAP,
            "mm",
            f"Deckel Z {LID_Z:.0f}.",
            hard=MIN_GAP,
        ),
        check(
            "wash_divider",
            "Wäsche: Magnet am Schlitten ↔ Trennboden",
            DIVIDER_Z[0] - (tine_top(pc.WASH_Z) + SLIDER_TOP),
            3.0,
            "mm",
            "Beim Einschieben in die Wäsche fährt die Schlittennase unter den Trennboden.",
            hard=1.0,
        ),
        check(
            "wash_stage",
            "Wanne ↔ Y-Teleskop (seitlich, Gabel an der Wäsche)",
            min(_box_gap_x(WASH_X, STAGE_LEFT), _box_gap_x(WASH_X, STAGE_RIGHT)),
            SAFE_GAP,
            "mm",
            f"Wanne {WASH_W:.0f} mm breit; in der tiefsten Stellung reicht das Teleskop bis Z "
            f"{tine_top(pc.WASH_Z) + Y_STAGE_Z[1]:.0f}, die Wanne bis Z {WASH_TOP_Z:.0f}.",
            hard=1.0,
        ),
        check(
            "wash_drive",
            "N20-Halter hinter der Wanne ↔ rechtes Y-Teleskop (seitlich)",
            _box_gap_x(holder_x, STAGE_RIGHT),
            SAFE_GAP,
            "mm",
            f"Halter bei X {holder_x[0]:.1f}–{holder_x[1]:.1f} hinter der Rückwand. Das Teleskop überstreicht X "
            f"{STAGE_RIGHT[0]:.1f}–{STAGE_RIGHT[1]:.1f} über die ganze Tiefe von Z "
            f"{tine_top(pc.WASH_Z) + Y_STAGE_Z[0]:.0f} bis {tine_top(max(pc.SLOT_Z)) + Y_STAGE_Z[1]:.0f}; die Gabel "
            "kommt nicht hinter die Wanne.",
            hard=MIN_GAP,
        ),
        check(
            "wash_drive_back",
            "Antrieb und Ablauf hinter der Wanne ↔ hinterer Querholm",
            drive_back,
            SAFE_GAP,
            "mm",
            f"Lagerbock, Halter und N20 {WASH_DRIVE_DEPTH:.0f} mm tief, Ablauftülle {WASH_DRAIN_LEN:.0f} mm.",
            hard=MIN_GAP,
        ),
        check(
            "wash_gear_floor",
            "Rad der Querwelle ↔ Kammerboden",
            gear_floor,
            2.0,
            "mm",
            f"Schrägräder Ø{GEAR_TIP_D:.1f} (Kopfkreis), Achsabstand {GEAR_CENTER:.1f} mm, Kammerboden auf Z {pc.WASH_BASE_LIFT + WASH_CHAMBER_FLOOR:.1f}.",
            hard=1.0,
        ),
        check(
            "wash_cover",
            "Gewaschene Breite der Platte",
            washed,
            90.0,
            "%",
            f"Walzen {ROLLER_LEN:.0f} mm lang; ungewaschen bleiben links {unwashed[0]:.1f} mm und rechts "
            f"{unwashed[1]:.1f} mm (Getriebekammer). Bewusst in Kauf genommen (Entscheidung 23.11.2026).",
            hard=75.0,
        ),
        check(
            "x_overlap",
            "Querauszug: Überdeckung der Stufen voll ausgefahren",
            x_overlap,
            carriage_len + 20.0,
            "mm",
            f"{X_TEL_STAGES} Stufen, eingefahren {X_TEL_LEN:.1f} mm, Hub {X_STROKE:.1f} mm bis Bettmitte.",
            hard=carriage_len,
        ),
        check(
            "y_overlap",
            "Y-Teleskop: Überdeckung der Stufen voll ausgefahren",
            y_overlap,
            carriage_len + 20.0,
            "mm",
            f"{Y_TEL_STAGES} Stufen, eingefahren {Y_STAGE_LEN:.0f} mm, Hub {TEL_MAX:.1f} mm.",
            hard=carriage_len,
        ),
        check(
            "z_moment",
            "Zulässiges Kippmoment ÷ Moment am Z-Wagen",
            Z_CARRIAGE_MOMENT_LIMIT / moment,
            2.0,
            "×",
            f"{moment:.1f} N·m am linken Wagen, Platte vor dem Bett; zulässig {Z_CARRIAGE_MOMENT_LIMIT:.0f} N·m "
            "angenommen.",
            hard=1.0,
        ),
        check(
            "tip_droop",
            "Einlaufschräge der Fachleiste − Durchhang der Gabelspitze",
            LEDGE_LEAD_IN - droop,
            0.5,
            "mm",
            f"Durchhang {droop:.2f} mm (Zinke {tine_droop():.2f} mm, Rest Teleskop); Spiel in den Wagen nicht "
            "gerechnet.",
            hard=0.0,
        ),
        check(
            "z_motor",
            "Nutzbares Moment ÷ Moment am Z-Motor",
            z_motor_ratio(),
            3.0,
            "×",
            "NEMA17 mit etwa 0,2 N·m bei Fahrt, zwei Tr8x2 über einen Riemen, Wirkungsgrad 0,3, mit Reibbremse.",
            hard=1.5,
        ),
        check(
            "y_motor",
            "Nutzbares Moment ÷ Moment am Y-Motor",
            y_motor_ratio(),
            2.0,
            "×",
            f"NEMA17 im Dach, {Y_ROOF_RATIO:.0f}:1 auf beide Sechskantwellen, Ritzel Ø{Y_PINION_PD:.1f}; "
            f"{ACCEL:.1f} m/s², {BLOCK_DRAG_N:.1f} N je Wagen angenommen.",
            hard=1.3,
        ),
        check(
            "x_motor",
            "Nutzbares Moment ÷ Moment am X-Motor",
            x_motor_ratio(),
            2.0,
            "×",
            f"{X_MOTOR} (28HS51, etwa {NEMA11_RUN_NM:.2f} N·m bei Fahrt), Riemenrad {X_PULLEY_TEETH} Zähne, "
            "Gabelwagen über 1:2 an der Mittelstufe.",
            hard=1.3,
        ),
    ]


def design_summary() -> dict[str, Any]:
    checks = design_checks()
    return {
        "checks": checks,
        "fail": [c["id"] for c in checks if c["status"] == "fail"],
        "warn": [c["id"] for c in checks if c["status"] == "warn"],
        "cabinet": {
            "x": (CAB_X0, CAB_X1),
            "y": (CAB_BACK, CAB_FRONT),
            "width": CAB_W,
            "depth": CAB_D,
            "height": CAB_H,
        },
        "width_today": TOWER_W_TODAY,
        "plate_x": PLATE_X,
        "park_z": PARK_Z,
        "tel_max": TEL_MAX,
        "x_stroke": X_STROKE,
        "door_safe_x": DOOR_SAFE_X,
        "front_reach_y": CAB_FRONT + TEL_MAX,
    }


def viewer_payload() -> dict[str, Any]:
    """Maße und Abläufe für die 3D-Ansicht (``plate_changer.viewer_payload`` legt sie unter ``telescope`` ab).

    Die Wegpunkte kommen aus dem Treiber. Höhen, die vom gewählten Fach abhängen, stehen als ``"empty"``, ``"fresh"``
    oder ``"slot"`` darin; die Ansicht setzt die Fachhöhe ein.
    """
    from backend.app.services import plate_changer_driver as drv

    def mark(a: list[dict[str, Any]], b: list[dict[str, Any]], tokens: dict[tuple[float, float], str]) -> list:
        out = []
        for wa, wb in zip(a, b, strict=True):
            w = {k: (round(v, 2) if isinstance(v, float) else v) for k, v in wa.items()}
            if wa["z"] != wb["z"]:
                w["z"] = tokens[(wa["z"], wb["z"])]
            out.append(w)
        return out

    s = pc.SLOT_Z
    swap = {}
    for phase in pc.PHASES:
        a = drv.telescopic_waypoints_for_phase(phase.id, empty_slot=0, fresh_slot=1)
        b = drv.telescopic_waypoints_for_phase(phase.id, empty_slot=3, fresh_slot=2)
        swap[phase.id] = mark(a, b, {(s[0], s[3]): "empty", (s[1], s[2]): "fresh"})
    wash = mark(drv.telescopic_wash_waypoints(0), drv.telescopic_wash_waypoints(3), {(s[0], s[3]): "slot"})
    return {
        "checks": design_checks(),
        "cabinet": {
            "x": [CAB_X0, CAB_X1],
            "y": [CAB_BACK, CAB_FRONT],
            "floor_top": FLOOR_TOP,
            "lid_z": LID_Z,
            "height": CAB_H,
            "roof_z": [CAB_H_LID, CAB_H_LID + ROOF_BELT_BAY + ROOF_PLATE_T],
        },
        "profile": PROFILE,
        "posts": {"left": list(POST_LEFT), "right": list(POST_RIGHT)},
        "stages": {
            "left": list(STAGE_LEFT),
            "right": list(STAGE_RIGHT),
            "moving_left": list(MOVING_LEFT),
            "moving_right": list(MOVING_RIGHT),
            "z": list(Y_STAGE_Z),
            "bars_left": [list(b) for b in Y_BARS_LEFT],
            "bars_right": [list(b) for b in Y_BARS_RIGHT],
            "bar0_front": Y_BAR0_FRONT,
        },
        "y_stage_back": Y_STAGE_BACK,
        "drive": {
            "hex": [[HEX_X, HEX_Y], [mirror_x(HEX_X), HEX_Y]],
            "hex_r": HEX_R,
            "screw": [[Z_SCREW_X, Z_SCREW_Y], [Z_SCREW_X_RIGHT, Z_SCREW_Y]],
            "screw_r": Z_SCREW_R,
            "pinion_r": Y_PINION_OD / 2,
            "rack_z": list(Y_RACK_BAND),
            "x_motor_x": list(X_MOTOR_X),
            "x_motor_dy": list(X_MOTOR_DY),
            "bridge_x": [Y_BARS_LEFT[2][0], X_MOTOR_X[1]],
            "pulley": {
                "x": [
                    (Y_BARS_LEFT[1][0] + Y_BARS_LEFT[1][1]) / 2,
                    mirror_x((Y_BARS_LEFT[1][0] + Y_BARS_LEFT[1][1]) / 2),
                ],
                "y": [Y_PULLEY_BACK, Y_PULLEY_FRONT],
                "z": list(Y_DIFF_Z),
                "r": Y_DIFF_FLANGE_D / 2,
            },
            "x_motor_z": list(X_MOTOR_Z),
        },
        "combs": {"left": list(COMB_LEFT), "right": list(COMB_RIGHT)},
        "plate": {"x": PLATE_X, "y": PLATE_Y},
        "divider_z": list(DIVIDER_Z),
        "park_z": PARK_Z,
        "z_carriage": {
            "y": Z_CARRIAGE_Y,
            "dz": Z_CARRIAGE_DZ,
            "dz_left": Z_CARRIAGE_DZ_LEFT,
            "half": Z_CARRIAGE_HALF,
            "x": {"left": list(Z_CAR_LEFT), "right": list(Z_CAR_RIGHT)},
        },
        "stack": {
            "tine": FORK_TINE,
            "carrier": CARRIER_D,
            "x_tel": X_TEL_D,
            "bridge": BRIDGE_D,
            "fork_z": list(FORK_ASM_Z),
            "x_tel_z": list(X_TEL_Z),
            "bridge_z": list(BRIDGE_Z),
            "fork_half": list(arm.FORK_HALF),
        },
        "tip_park": TIP_PARK,
        "tel_traverse": TEL_TRAVERSE,
        "tel_max": TEL_MAX,
        "tine_below_plate": arm.TINE_BELOW_PLATE,
        "hook_stroke": arm.HOOK_STROKE,
        "jaw_offset": pc.JAW_OFFSET,
        "door_safe_x": DOOR_SAFE_X,
        "wash": {
            "x": list(WASH_X),
            "y": list(WASH_Y),
            "roller_x": list(ROLLER_X),
            "shaft_x": WASH_SHAFT_X,
            "chamber": WASH_CHAMBER,
            "partition": WASH_PARTITION,
            "end_right": WASH_END_RIGHT,
            "drive_depth": WASH_DRIVE_DEPTH,
        },
        "swap": swap,
        "wash_waypoints": wash,
    }
