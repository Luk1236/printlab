"""Die Druckdatei nennt den Drucker so, wie er sich selbst kennt (sonst Fehler 0500-4037)."""

import json
import re
import zipfile

import pytest

from backend.app.services.slicer_cli import _package_gcode_3mf
from backend.app.utils.printer_models import PRINTER_MODEL_CODES, normalize_printer_model_id, printer_model_code

P2S = {"name": "Bambu Lab P2S 0.4 nozzle", "printer_model": "Bambu Lab P2S", "nozzle_diameter": ["0.4"]}


@pytest.mark.parametrize(
    ("name", "code"),
    [("Bambu Lab P2S", "N7"), ("Bambu Lab A1 mini", "N1"), ("Bambu Lab X1 Carbon", "BL-P001"), ("Prusa MK4", None)],
)
def test_code_for_profile_name(name, code):
    assert printer_model_code(name) == code


def test_codes_read_back_as_the_same_model():
    assert {normalize_printer_model_id(code): code for code in PRINTER_MODEL_CODES.values()} == PRINTER_MODEL_CODES


def _package(tmp_path, source, gcode="G1 X1\n; filament used [g] = 3.00\n", **metas):
    (tmp_path / "plate_1.gcode").write_text(gcode)
    _package_gcode_3mf(source, tmp_path, tmp_path / "out.gcode.3mf", 1, **metas)
    with zipfile.ZipFile(tmp_path / "out.gcode.3mf") as zf:
        info = zf.read("Metadata/slice_info.config").decode()
        config = json.loads(zf.read("Metadata/project_settings.config"))
    return re.search(r'key="printer_model_id" value="([^"]*)"', info).group(1), config


def _source(tmp_path, config):
    path = tmp_path / "vorlage.3mf"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("Metadata/project_settings.config", json.dumps(config))
    return path


def test_template_for_another_printer_names_the_chosen_one(tmp_path):
    source = _source(
        tmp_path,
        {
            "printer_model": "Bambu Lab A1 mini",
            "printer_settings_id": "Bambu Lab A1 mini 0.4 nozzle",
            "printable_height": "180",
            "filament_type": ["PLA", "ABS"],
            "layer_height": "0.2",
        },
    )
    model_id, config = _package(
        tmp_path,
        source,
        "G1 X1\n; filament used [g] = 3.00, 0.00\n",
        machine_meta={**P2S, "printable_height": "256"},
        filament_metas=[{"filament_type": ["PETG"]}, {"filament_type": ["PETG"]}],
    )
    assert model_id == "N7"
    assert config["printer_model"] == "Bambu Lab P2S"
    assert config["printer_settings_id"] == "Bambu Lab P2S 0.4 nozzle"
    assert config["printable_height"] == "256"
    assert config["layer_height"] == "0.2"
    # Der zweite Platz ist unbenutzt und behält sein Material.
    assert config["filament_type"] == ["PETG", "ABS"]


def test_stl_gets_the_code(tmp_path):
    source = tmp_path / "teil.stl"
    source.write_text("solid")
    model_id, config = _package(tmp_path, source, machine_meta=P2S)
    assert (model_id, config["printer_model"]) == ("N7", "Bambu Lab P2S")


def test_sliced_as_designed_takes_the_model_from_the_gcode(tmp_path):
    source = _source(tmp_path, {"printer_model": "Bambu Lab P2S"})
    model_id, _ = _package(tmp_path, source, "; printer_model = Bambu Lab P2S\nG1 X1\n")
    assert model_id == "N7"
