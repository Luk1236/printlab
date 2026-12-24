"""Plattennamen, die OrcaSlicer nicht kennt, behandelt er ohne Meldung als „Cool Plate“."""

import json
import subprocess

import pytest

from backend.app.api.routes.library_slicing import _slicer_rejection_message
from backend.app.services import plate_type, slice_calibration, slicer_cli

PETG = {
    "filament_type": ["PETG"],
    "cool_plate_temp": ["0"],
    "supertack_plate_temp": ["70"],
    "eng_plate_temp": ["70"],
    "hot_plate_temp": ["70"],
    "textured_plate_temp": ["70"],
}


@pytest.mark.parametrize(
    ("chosen", "sent"),
    [
        ("Smooth PEI Plate", "High Temp Plate"),
        ("Cool Plate (SuperTack)", "Supertack Plate"),
        ("Supertack Plate", "Supertack Plate"),
        ("Cool Plate", "Cool Plate"),
        ("Engineering Plate", "Engineering Plate"),
        ("High Temp Plate", "High Temp Plate"),
        ("Textured PEI Plate", "Textured PEI Plate"),
    ],
)
def test_the_slicer_gets_a_name_it_knows(tmp_path, chosen, sent):
    slicer_cli.build_command(
        "orca", tmp_path / "a.stl", tmp_path, printer_json="{}", process_json=json.dumps({"curr_bed_type": chosen})
    )
    assert json.loads((tmp_path / "process.json").read_text(encoding="utf-8"))["curr_bed_type"] == sent


def test_every_offered_plate_reaches_the_slicer():
    for plate in plate_type.BED_TYPES:
        sent = slicer_cli.sanitize_process_profile_dict({"curr_bed_type": plate})["curr_bed_type"]
        assert sent in slicer_cli._PLATE_TEMPERATURES
        assert not plate_type.plates_differ(plate, sent)


def test_a_missing_plate_stays_missing():
    assert "curr_bed_type" not in slicer_cli.sanitize_process_profile_dict({})


@pytest.mark.parametrize("code", [195, 2**32 - 61, -61])
def test_wrong_plate_names_material_and_fitting_plates(tmp_path, code):
    result = subprocess.CompletedProcess([], code, "", "")
    (tmp_path / "result.json").write_text(
        json.dumps({"error_string": "Filaments are not compatible with the plate type."}), encoding="utf-8"
    )
    failure = slicer_cli._cli_failure(result, tmp_path, "Cool Plate", [PETG])
    assert isinstance(failure, slicer_cli.SlicerRejectedError)
    shown = _slicer_rejection_message(str(failure))
    assert shown.startswith("PETG ist auf der Druckplatte „Cool Plate“ nicht erlaubt.")
    assert "Textured PEI Plate, High Temp Plate / Smooth PEI Plate, Engineering Plate, Supertack Plate" in shown


def test_unknown_cause_keeps_the_slicers_own_text(tmp_path):
    result = subprocess.CompletedProcess([], 195, "", "Filaments are not compatible with the plate type.")
    failure = slicer_cli._cli_failure(result, tmp_path, "Cool Plate", [{"filament_type": ["PETG"]}])
    assert "Filaments are not compatible" in str(failure)


def test_first_layer_value_for_smooth_pei_applies_to_the_renamed_plate():
    entry = {"test": "first_layer", "nozzle": "0.4", "material": "PETG", "bed_type": "Smooth PEI Plate"}

    def best(bed):
        return slice_calibration._best(
            [entry], "first_layer", material="PETG", filament="", nozzle="0.4", printer="", bed=bed
        )

    assert best("High Temp Plate") is entry
    assert best("Textured PEI Plate") is None
    assert best("") is None
