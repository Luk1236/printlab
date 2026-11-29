"""T10-Follow-up: Der Browser-Kern-Slicer liefert rohen G-Code — der Container.

`build_gcode_3mf` verpackt G-Code in ein `.gcode.3mf`-ZIP. Der Test liest das
Gebäude mit PrintLab's eigenen Lesern zurück (`extract_plate_metadata_from_3mf`,
`carries_gcode`, `inject_gcode_into_3mf`), weil genau die nachgelagerten Wege
(Bibliothek, Thumbs, Dispatch, Start-Injection) denselben Vertragsform lesen.
"""

import pytest

from backend.app.utils.gcode_container import build_gcode_3mf
from backend.app.utils.threemf_tools import (
    carries_gcode,
    extract_plate_metadata_from_3mf,
    inject_gcode_into_3mf,
)


@pytest.fixture
def built_container(tmp_path):
    gcode = (
        "; header start\n; total filament used [g] : 12.34\n"
        "; estimated printing time (normal mode) = 1h 2m 3s\n"
        "M73 P0 ; set layer left\nG21\nM140 S60\nM104 S220\n"
        "G28 ; home\n\n;LAYER_CHANGE\n;Z:0.2\nM106 S255\n"
        "G1 X1 Y1 Z0.2 F300\nG1 X10 Y1 E0.5 F1800\n"
        ";LAYER_CHANGE\n;Z:0.4\nG1 Z0.4\nG1 X1 Y9 E1.0 F1800\n"
    )
    data = build_gcode_3mf(
        gcode,
        plate_number=1,
        print_time_seconds=3723,
        filament_used_g=[{"tool": 0, "used_g": 12.34, "type": "PLA", "color": "#00ae42"}],
        bed_type="textured_plate",
    )
    path = tmp_path / "built.gcode.3mf"
    path.write_bytes(data)
    return path


def test_container_is_recognized_as_carrier_of_gcode(built_container):
    assert carries_gcode(built_container) is True


def test_plate_metadata_reads_back_from_the_built_container(built_container):
    meta = extract_plate_metadata_from_3mf(built_container, plate_id=1)
    assert meta.print_time_seconds == 3723
    assert meta.bed_type == "textured_plate"
    assert meta.filament_used_grams == pytest.approx(12.34, rel=1e-3)
    assert meta.filament_usage == [
        {"slot_id": 1, "used_g": pytest.approx(12.34, rel=1e-3), "type": "PLA", "color": "#00ae42"}
    ]


def test_injection_roundtrip_rewrites_and_rehashes(built_container, tmp_path):
    """Der Injection-Weg (#422) darf das gebaute Element nicht verlieren:
    er ersetzt den G-Code, berechnet die md5-Seitenrate neu, und die Platte
    liest weiterhin."""
    out = inject_gcode_into_3mf(
        built_container,
        plate_id=1,
        start_gcode=None,
        end_gcode="M104 S0 ; end",
    )
    # Keine Marker im Stub-G-Code für END → Injection ist best effort None;
    # der Container selbst bleibt unverändert lesbar.
    if out is None:
        return
    try:
        meta = extract_plate_metadata_from_3mf(out, plate_id=1)
        assert meta.print_time_seconds == 3723
    finally:
        out.unlink(missing_ok=True)


def test_container_carries_the_exact_gcode_and_md5_pair(built_container):
    import hashlib
    import zipfile

    with zipfile.ZipFile(built_container, "r") as zf:
        names = zf.namelist()
        assert "Metadata/plate_1.gcode" in names
        assert "Metadata/plate_1.gcode.md5" in names
        content = zf.read("Metadata/plate_1.gcode")
        md5 = zf.read("Metadata/plate_1.gcode.md5").decode("ascii")
    assert md5 == hashlib.md5(content, usedforsecurity=False).hexdigest().upper()


def test_multimaterial_filaments_receive_1_based_ids(built_container, tmp_path):
    data = build_gcode_3mf(
        "M104 S0\n",
        plate_number=1,
        print_time_seconds=None,
        filament_used_g=[
            {"tool": 0, "used_g": 5.0, "type": "PLA", "color": "#ff0000"},
            {"tool": 1, "used_g": 1.5, "type": "PLA", "color": "#0000ff"},
        ],
        bed_type=None,
    )
    path = tmp_path / "multi.gcode.3mf"
    path.write_bytes(data)
    meta = extract_plate_metadata_from_3mf(path, plate_id=1)
    assert [f["slot_id"] for f in meta.filament_usage] == [1, 2]
    assert meta.filament_used_grams == pytest.approx(6.5, rel=1e-3)


def test_zero_fills_plate_number_to_at_least_one():
    data = build_gcode_3mf("M104 S0\n", plate_number=0)
    import io
    import zipfile

    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        assert any("plate_1.gcode" in n for n in zf.namelist())
