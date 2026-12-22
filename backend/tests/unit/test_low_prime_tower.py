"""Niedriger Spülturm: Höhe, Abstand und Rückfall an nachgebautem G-Code."""

import json
import re
import struct
import zipfile
from io import BytesIO
from pathlib import Path

import pytest

from backend.app.services import low_prime_tower as lp
from backend.app.services.slicer_cli import _settle_prime_tower

LH = 0.2
TOWER = (10, 220, 40, 250)


def _gcode(model=(100, 100, 150, 120), changes=(50, 51), layers=60, *, purge_at_model_height=True) -> str:
    """Normaler Turm bis zur letzten Wechselschicht, aufgebaut wie bei OrcaSlicer 2.4.2."""
    x0, y0, x1, y1 = model
    tx0, ty0, tx1, ty1 = TOWER
    out = [
        "; total estimated time: 2h 0m 0s",
        "; filament used [mm] = 5000.00, 100.00",
        "; filament used [g] = 15.00, 0.30",
        "; extruder_clearance_radius = 72",
        "; extruder_clearance_height_to_rod = 32.5",
        "; extruder_clearance_height_to_lid = 141.5",
        "; printable_area = 0x0,256x0,256x256,0x256",
        "; wipe_tower_x = 15",
        "; wipe_tower_y = 220",
        "M73 P0 R120",
        "G90",
        "T0",
        "G1 F36000",
    ]
    for number in range(1, layers + 1):
        z = round(number * LH, 3)
        if number <= max(changes):
            out += [
                f"G1 X{tx0} Y{ty0} Z{z + 0.4:g}",
                f"G1 Z{z:g}",
                "G1 E.8 F1800",
                f"; LAYER_HEIGHT: {LH}",
                "; FEATURE: Prime tower",
                "; WIPE_TOWER_START",
                f"G1 X{tx1} E1 F5400",
                f"G1 Y{ty1} E1",
                f"G1 X{tx0} E1",
            ]
            if number in changes:
                out += [
                    "; CP TOOLCHANGE START",
                    "G1 E-2 F1800",
                    "G1 F36000",
                    f"G1 X{tx0 + 1} Y{ty1 - 1} Z{z + 0.4:g}",
                    f"G1 Z{z + 3:g} F1200",
                    f"T{number % 2}",
                    "G1 Y256 F18000",
                    f"G1 X{tx0} Y{ty0 + 5} F36000",
                    f"G1 Z{z:g}",
                    "G1 E2 F1800",
                    "; CP TOOLCHANGE WIPE",
                    f"G1 X{tx1} E1 F1500",
                    "; CP TOOLCHANGE END",
                    # Die Turmwand folgt erst nach dem Ende des Wechsels.
                    f"G1 Y{ty0} E1",
                ]
            out += [
                "; WIPE_TOWER_END",
                "G1 E-.8 F1800",
                "G1 F36000",
                f"G1 X{tx1 - 1} Y{ty0 + 1} Z{z + 0.4:g}",
            ]
        out += [
            f"G1 X{x0} Y{y0}",
            f"G1 Z{z:g}",
            "G1 E.8 F1800",
            "; FEATURE: Outer wall",
            f"G1 X{x1} E1 F4800",
            f"G1 Y{y1} E1",
            f"G1 X{x0} E1",
            "G1 E-.8 F1800",
            f"M73 P{100 * number // layers} R{120 - 120 * number // layers}",
        ]
    return "\n".join(out)


def _moves(text):
    x = y = z = 0.0
    feature = ""
    for line in text.split("\n"):
        if line.startswith("; FEATURE: "):
            feature = line[11:]
        if line[:3] == "G1 ":
            words = {k: float(v) for k, v in re.findall(r"([XYZE])(-?[\d.]+)", line)}
            new = (words.get("X", x), words.get("Y", y), words.get("Z", z))
            yield feature, (x, y, z), new, words.get("E", 0)
            x, y, z = new


def test_tower_stays_low_and_is_never_printed_in_the_air():
    text, _, placement, _ = lp.build(_gcode(), move_model=False)
    assert placement is None
    heights = []
    for feature, old, new, extrusion in _moves(text):
        if feature == "Prime tower" and extrusion > 0 and old[:2] != new[:2]:
            heights.append(round(new[2], 3))
    # Fuß auf der Platte plus zwei Wechselschichten, lückenlos übereinander.
    assert sorted(set(heights)) == [0.2, 0.4, 0.6]
    assert heights == sorted(heights)


def test_nozzle_goes_down_and_up_only_vertically_over_the_tower():
    text, *_ = lp.build(_gcode(), move_model=False)
    top = 0.0
    for feature, old, new, extrusion in _moves(text):
        if feature != "Prime tower" and extrusion > 0 and old[:2] != new[:2]:
            top = max(top, new[2])
            assert new[2] >= top - 0.01
        if new[2] < top - 0.5 or old[2] < top - 0.5:
            assert TOWER[0] <= new[0] <= TOWER[2] and TOWER[1] <= new[1] <= TOWER[3]
            if abs(new[2] - old[2]) > 0.5:
                assert new[:2] == old[:2]


def test_model_paths_are_untouched():
    def model(text):
        return [m for m in _moves(text) if m[0] == "Outer wall" and m[3] > 0 and m[1][:2] != m[2][:2]]

    source = _gcode()
    text, *_ = lp.build(source, move_model=False)
    assert [(m[2], m[3]) for m in model(text)] == [(m[2], m[3]) for m in model(source)]


def test_time_and_filament_are_corrected():
    text, *_ = lp.build(_gcode(), move_model=False)
    used = re.search(r"filament used \[mm\] = ([\d.]+), ([\d.]+)", text)
    assert float(used[1]) == pytest.approx(5000 - 48 * 3)
    assert float(used[2]) == 100
    assert "total estimated time: 1h" in text
    assert int(re.search(r"M73 P0 R(\d+)", text)[1]) < 120


def test_deep_descent_needs_room_for_the_rod():
    # 40 mm tief: seitlicher Abstand genügt nicht mehr, die Querstange reicht über die ganze Breite.
    beside = _gcode((150, 200, 200, 240), (200, 201), 210)
    text, _, placement, reason = lp.build(beside, move_model=False)
    assert text is None
    assert "73 mm" in reason
    # Der Turm darf in eine andere Ecke, sonst bleibt der flachere Abstieg mit höherem Turm.
    assert placement is not None and placement.model == (0, 0)


def test_flat_descent_may_stand_beside_the_model():
    text, *_ = lp.build(_gcode((150, 200, 200, 240)), move_model=False)
    assert text is not None


def test_very_tall_print_grows_the_tower_at_the_bottom_first():
    text, plate, _, _ = lp.build(_gcode(changes=(900, 901), layers=905), move_model=False)
    check = lp.measure(text)
    assert max(v.top - v.z for v in check.visits) < plate.head.lid
    assert check.tower is not None


def test_model_is_moved_when_too_close():
    text, plate, placement, _ = lp.build(_gcode((60, 60, 200, 170), (200, 201), 210), move_model=True)
    assert text is None
    assert placement is not None and placement.model != (0, 0)
    moved = lp._shift(plate.model, placement.model)
    assert min(moved[:2]) >= 0 and max(moved[2:]) <= 256


def test_no_room_at_all():
    text, _, placement, reason = lp.build(_gcode((5, 5, 250, 215)), move_model=True)
    assert text is None and placement is None
    assert "Abstand" in reason


def test_many_changes_are_not_worth_it():
    text, _, placement, reason = lp.build(_gcode(changes=tuple(range(2, 60))), move_model=True)
    assert text is None and placement is None
    assert "zu vielen Schichten" in reason


def test_check_catches_a_descent_through_the_model():
    """So fährt OrcaSlicer 2.4.2 mit seiner eigenen Option: ohne Umweg über den Turm senkrecht ins Modell."""
    lines = _gcode().split("\n")
    lines += ["G1 X120 Y110", "G1 Z2 F36000", "G1 Z20"]
    assert lp.problem(lp.measure("\n".join(lines)))


def test_check_catches_a_tower_printed_in_the_air():
    lines = _gcode().split("\n")
    lines += ["; FEATURE: Prime tower", "G1 X10 Y220 Z40", "G1 X40 E1"]
    with pytest.raises(lp.LowTowerError):
        lp.measure("\n".join(lines))


@pytest.mark.parametrize("missing", ["extruder_clearance_radius", "printable_area"])
def test_unknown_head_is_refused(missing):
    text = "\n".join(line for line in _gcode().split("\n") if missing not in line)
    with pytest.raises(lp.LowTowerError):
        lp.build(text, move_model=False)


def test_print_by_object_is_refused():
    with pytest.raises(lp.LowTowerError):
        lp.build("; print_sequence = by object\n" + _gcode(), move_model=False)


def _stl():
    faces = [(0, 0, 0, 10, 0, 0, 10, 20, 0), (0, 0, 0, 10, 20, 0, 0, 20, 5)]
    return b"\0" * 80 + struct.pack("<I", 2) + b"".join(struct.pack("<12fH", 0, 0, 0, *f, 0) for f in faces)


def test_move_stl_places_it_relative_to_the_middle():
    plate = lp.measure(_gcode())
    data = lp.move_stl(_stl(), plate, (10, -20))
    points = [struct.unpack_from("<9f", data, 84 + 50 * i + 12) for i in range(2)]
    xs, ys = [v for p in points for v in p[0::3]], [v for p in points for v in p[1::3]]
    assert (min(xs) + max(xs)) / 2 == pytest.approx(138)
    assert (min(ys) + max(ys)) / 2 == pytest.approx(108)
    # Sonst liest OrcaSlicer die Datei als Text und bricht ab.
    assert any(byte > 127 for byte in data[84:212])


def _threemf(files):
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def test_move_3mf_shifts_every_item():
    model = '<build><item objectid="1" transform="1 0 0 0 1 0 0 0 1 100 110 5"/><item objectid="2"/></build>'
    data = lp.move_3mf(_threemf({"3D/3dmodel.model": model, "a.txt": "x"}), (7, -3))
    with zipfile.ZipFile(BytesIO(data)) as archive:
        result = archive.read("3D/3dmodel.model").decode()
        assert archive.read("a.txt") == b"x"
    assert "0 0 1 107.0000 107.0000 5" in result
    assert "0 0 1 7.0000 -3.0000 0" in result


def test_slicer_option_never_reaches_the_slicer(tmp_path):
    assert lp.requested(json.dumps({lp.SETTING: "1"}))
    assert not lp.requested(None)
    assert not lp.requested(lp.without_setting(json.dumps({lp.SETTING: "1"})))
    path = tmp_path / "a.3mf"
    path.write_bytes(_threemf({"Metadata/project_settings.config": json.dumps({lp.SETTING: "1", "a": "b"})}))
    assert lp.take_project_setting(path)
    assert not lp.take_project_setting(path)


def test_raw_option_from_another_slicer_is_recognised():
    assert lp.raw_option_active(_threemf({"Metadata/plate_1.gcode": f"; {lp.SETTING} = 1\n"}))
    assert not lp.raw_option_active(_threemf({"Metadata/plate_1.gcode": f"; {lp.SETTING} = 0\n"}))


def _settle(tmp_path: Path, text: str, rerun, process='{"prime_volume": "45"}'):
    (tmp_path / "plate_1.gcode").write_text(text, encoding="utf-8")
    source = tmp_path / "teil.stl"
    source.write_bytes(_stl())
    return _settle_prime_tower(tmp_path, source, process, rerun, arrange=True, movable=True, plate=1)


def test_settle_uses_the_low_tower_without_slicing_again(tmp_path):
    process, outcome = _settle(tmp_path, _gcode(), lambda *_: pytest.fail("unnötig neu geslict"))
    assert outcome == {"kind": "low", "reason": ""}
    assert lp.measure((tmp_path / "plate_1.gcode").read_text(encoding="utf-8")).visits


def test_settle_falls_back_to_the_slim_tower(tmp_path):
    calls = []
    process, outcome = _settle(
        tmp_path, _gcode((5, 5, 250, 215)), lambda process, *_: calls.append(json.loads(process)) or True
    )
    assert outcome["kind"] == "slim"
    assert [c["prime_volume"] for c in calls] == ["15"]
    assert json.loads(process)[lp.SETTING] == "0"


def test_settle_keeps_the_normal_tower_when_nothing_else_works(tmp_path):
    text = _gcode((5, 5, 250, 215))

    def failing(*_):
        (tmp_path / "plate_1.gcode").unlink(missing_ok=True)
        return False

    _, outcome = _settle(tmp_path, text, failing)
    assert outcome["kind"] == "normal"
    assert (tmp_path / "plate_1.gcode").read_text(encoding="utf-8") == text


def test_settle_moves_the_model_and_checks_the_new_slice(tmp_path):
    moved = []

    def rerun(process, model, arrange):
        moved.append((model.name, arrange, json.loads(process).get("wipe_tower_x")))
        (tmp_path / "plate_1.gcode").write_text(_gcode((60, 10, 200, 120), (200, 201), 210), encoding="utf-8")
        return True

    _, outcome = _settle(tmp_path, _gcode((60, 60, 200, 170), (200, 201), 210), rerun)
    assert outcome == {"kind": "low", "reason": "moved"}
    assert [(name, arrange) for name, arrange, _ in moved] == [("verschoben.stl", False)]


def test_outcome_travels_in_the_file(tmp_path):
    path = tmp_path / "a.3mf"
    path.write_bytes(_threemf({"x": "y"}))
    lp.store_outcome(path, "slim", "Kein Platz")
    assert lp.read_outcome(path.read_bytes()) == {"kind": "slim", "reason": "Kein Platz"}
    assert lp.read_outcome(b"; gcode") is None
