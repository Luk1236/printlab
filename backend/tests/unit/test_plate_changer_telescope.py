"""Maßmodell des Schrank-Teleskops: Prüfungen, Fahrwege und Abgleich mit dem Treiber."""

from __future__ import annotations

from backend.app.services import (
    plate_changer as pc,
    plate_changer_arm as arm,
    plate_changer_driver as drv,
    plate_changer_telescope as tel,
)


def test_no_check_fails():
    summary = tel.design_summary()
    assert summary["fail"] == [], [c for c in summary["checks"] if c["status"] == "fail"]


def test_check_ids_are_unique():
    ids = [c["id"] for c in tel.design_checks()]
    assert len(ids) == len(set(ids))


def test_telescopes_run_beside_the_posts_not_through_them():
    # Stufen 1 und 2 fahren innen am Pfosten vorbei; Stufe 0 liegt hinter dem Pfosten und endet vor dem Z-Wagen
    assert tel.MOVING_LEFT[0] >= tel.POST_LEFT[1]
    assert tel.MOVING_RIGHT[1] <= tel.POST_RIGHT[0]
    assert tel.Z_CARRIAGE_Y_RANGE[0] > tel.Y_BAR0_FRONT
    assert tel.COMB_LEFT[0] >= tel.STAGE_LEFT[1]
    assert tel.COMB_RIGHT[1] <= tel.STAGE_RIGHT[0]


def test_three_bars_and_two_guides_fill_the_corridor_exactly():
    bars = tel.Y_BARS_LEFT
    assert [round(b[1] - b[0], 3) for b in bars] == list(tel.Y_BAR_T)
    assert all(g[1] - g[0] == tel.Y_GUIDE_GAP for g in tel.Y_GAPS_LEFT)
    assert bars[2][1] == tel.Y_INNER_LEFT
    # rechts gespiegelt um die Plattenmitte
    assert tel.Y_BARS_RIGHT[0] == tel.mirror(bars[0])


def test_both_sides_drive_stage_one_with_the_same_pinion():
    # Beide Sechskantwellen hängen am selben Dachriemen: gleicher Abstand Welle ↔ Zahnstange auf beiden Seiten
    left = tel.RACK_PITCH_X - tel.HEX_X
    right = tel.mirror_x(tel.HEX_X) - tel.mirror_x(tel.RACK_PITCH_X)
    assert abs(left - right) < 1e-9
    assert abs(left - tel.Y_PINION_PD / 2) < 1e-9


def test_x_motor_passes_the_right_post():
    assert tel.POST_RIGHT[0] - tel.X_MOTOR_X[1] >= tel.MIN_GAP
    assert tel.X_MOTOR_X[0] - tel.STAGE_RIGHT[0] >= tel.MIN_GAP


def test_cabinet_is_wider_than_the_tower_on_both_sides():
    # Beide Seitenkanäle brauchen Platz neben ihrem Pfosten: 20 mm mehr reichten nur für eine Seite.
    assert tel.CAB_W - tel.TOWER_W_TODAY > 2 * 20.0


def test_parked_fork_fits_the_bay_and_does_not_stick_out():
    low, high = tel.park_bay_gaps()
    assert low >= tel.SAFE_GAP and high >= tel.SAFE_GAP
    assert tel.TIP_PARK + tel.FRONT_STACK <= tel.CAB_FRONT
    assert tel.CAB_BACK >= -pc.PRINTER_HALF_D


def test_travel_order_is_consistent():
    assert (
        0 < tel.TEL_BED_GRIP < tel.TEL_DEEP_MIN < tel.TEL_SLOT_GRIP < tel.TEL_Z_SAFE <= tel.TEL_TRAVERSE <= tel.TEL_MAX
    )
    assert tel.TEL_SLOT_GRIP + tel.WASH_OSC[1] <= tel.TEL_MAX + 5.0
    assert tel.TEL_SLOT_GRIP + tel.WASH_OSC[0] > tel.TEL_DEEP_MIN


def test_door_interlock_keeps_the_plate_out_of_the_door_sweep():
    door_max_x = pc.DOOR_HINGE[0] + pc.DOOR_WIDTH
    assert door_max_x + tel.DOOR_GAP - 1.0 <= tel.DOOR_SAFE_X - pc.PLATE_HALF
    assert tel.DOOR_SAFE_X < tel.PLATE_X  # Am Schrank darf die Tür jederzeit schwenken


def test_poses_cover_bed_all_slots_and_wash():
    names = {p["name"] for p in tel.poses()}
    assert {"park", "bed_grip", "wash"} <= names
    assert {f"slot_{i + 1}" for i in range(pc.SLOT_COUNT)} <= names


def test_driver_uses_the_model():
    assert drv.TELESCOPIC_PLATE_X == tel.PLATE_X
    assert drv.TELESCOPIC_PARK_Z == tel.PARK_Z
    assert drv.TELESCOPIC_MAX_Y == tel.TEL_MAX
    assert drv.TELESCOPIC_DOOR_SAFE_X == tel.DOOR_SAFE_X
    assert drv.TELESCOPIC_BED_DIP_Y == tel.TEL_BED_GRIP
    assert drv.TELESCOPIC_SLOT_DIP_Y == tel.TEL_SLOT_GRIP


def test_waypoints_stay_inside_the_travel_and_dip_only_where_allowed():
    phases = [p.id for p in pc.PHASES]
    waypoints = [wp for ph in phases for wp in drv.telescopic_waypoints_for_phase(ph)]
    waypoints += drv.telescopic_wash_waypoints(0)
    for wp in waypoints:
        assert -0.01 <= wp["y"] <= tel.TEL_MAX + 5.0, wp
        assert wp["x"] in (0.0, tel.PLATE_X), wp
        if wp["y"] < tel.TEL_DEEP_MIN:
            in_park = wp["z"] == tel.PARK_Z and wp["x"] == tel.PLATE_X
            at_bed = wp["z"] == pc.Z_SWAP and wp["x"] == 0.0
            assert in_park or at_bed, wp


def test_telescope_is_the_default_kinematics(tmp_path):
    assert drv.DEFAULT_DRIVER_CONFIG["kinematics"] == "telescopic"
    assert drv.load_driver_config(tmp_path / "fehlt.json")["kinematics"] == "telescopic"
    path = tmp_path / "kaputt.json"
    path.write_text('{"kinematics": "portal"}', encoding="utf-8")
    assert drv.load_driver_config(path)["kinematics"] == "telescopic"


def test_the_hook_holds_the_plate_over_the_rollers_while_washing():
    """Auf der eingefahrenen Gabel läge die Platte vor dem Schrank; beim Pendeln muss der Haken sie über die Walzen
    schieben. Plattenmitte = Zinkenspitze − Backenversatz + (Hakenhub − Haken)."""
    for wp in drv.telescopic_wash_waypoints(0):
        if not wp["step"].startswith("wash_"):
            continue
        tip = tel.TIP_PARK + wp["y"]
        center = tip - pc.JAW_OFFSET + (arm.HOOK_STROKE - wp["hook_mm"])
        assert wp["magnet"], wp
        # beide Walzen (Plattenmitte ± 45 mm) liegen mit mindestens 30 mm Rand unter der Platte
        assert center - pc.PLATE_HALF + 30 < tel.PLATE_Y - 45, wp
        assert center + pc.PLATE_HALF - 30 > tel.PLATE_Y + 45, wp
        assert abs(center - tel.PLATE_Y) <= max(-tel.WASH_OSC[0], tel.WASH_OSC[1]), wp


def test_the_viewer_gets_the_telescope_and_its_waypoints():
    data = pc.viewer_payload()["telescope"]
    assert [p.id for p in pc.PHASES] == list(data["swap"])
    assert any(wp["z"] == "empty" for wp in data["swap"]["store_old"])
    assert all(wp["z"] == "fresh" for wp in data["swap"]["pull_fresh"])
    assert data["cabinet"]["y"][1] == pc.PRINTER_HALF_D  # bündig mit der Druckerfront
