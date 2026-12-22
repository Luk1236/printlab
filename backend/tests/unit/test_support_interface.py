"""Stützen mit Trennschicht aus einem zweiten Material und der Verbrauch je Filament."""

import io
import json
import zipfile

import pytest

from backend.app.services import slicer_cli, support_interface

MACHINE = json.dumps({"name": "Bambu Lab P2S 0.4 nozzle"})


def _filament(material, temperature, low, high, **extra):
    return json.dumps(
        {
            "name": f"Test {material}",
            "filament_type": [material],
            "nozzle_temperature": [str(temperature)] * 2,
            "nozzle_temperature_initial_layer": [str(temperature)] * 2,
            "nozzle_temperature_range_low": [str(low)],
            "nozzle_temperature_range_high": [str(high)],
            **extra,
        }
    )


PLA = _filament("PLA", 220, 190, 240)
PETG = _filament("PETG", 250, 230, 270)


def test_petg_separates_supports_from_pla():
    process, filaments = support_interface.apply(MACHINE, "{}", [PLA], PETG)
    process, (pla, petg) = json.loads(process), map(json.loads, filaments)
    assert process["enable_support"] == "1"
    assert process["support_interface_filament"] == "2"
    assert (process["support_top_z_distance"], process["support_bottom_z_distance"]) == ("0", "0")
    assert process["flush_multiplier"] == ["1"]
    # Beide Temperaturen liegen jetzt in beiden Bereichen.
    assert (pla["nozzle_temperature"], petg["nozzle_temperature"]) == (["230", "230"], ["240", "240"])
    assert petg["filament_is_support"] == ["1"]
    assert "filament_is_support" not in pla


def test_own_support_settings_win_but_not_the_switch():
    chosen = {"support_top_z_distance": "0.1", "enable_support": "0"}
    process, _ = support_interface.apply(MACHINE, json.dumps(chosen), [PLA], PETG, chosen=chosen)
    process = json.loads(process)
    assert (process["support_top_z_distance"], process["enable_support"]) == ("0.1", "1")


def test_multicolour_model_keeps_its_purge_factor():
    other = _filament("PLA", 220, 190, 240, filament_colour=["#FF0000"])
    process, filaments = support_interface.apply(MACHINE, "{}", [PLA, other], PETG)
    assert json.loads(process)["support_interface_filament"] == "3"
    assert "flush_multiplier" not in json.loads(process)
    assert len(filaments) == 3


@pytest.mark.parametrize(("body", "interface"), [("PLA", "PLA"), ("PLA-CF", "PLA"), ("ABS", "ASA")])
def test_materials_that_fuse_are_rejected(body, interface):
    with pytest.raises(ValueError, match="verschweißt"):
        support_interface.apply(MACHINE, "{}", [_filament(body, 220, 190, 280)], _filament(interface, 220, 190, 280))


def test_real_support_material_is_allowed():
    material = _filament("PLA", 220, 190, 240, filament_is_support=["1"])
    _, filaments = support_interface.apply(MACHINE, "{}", [PLA], material)
    assert json.loads(filaments[0])["nozzle_temperature"] == ["220", "220"]


def test_no_common_temperature_is_rejected():
    with pytest.raises(ValueError, match="keine Düsentemperatur"):
        support_interface.apply(MACHINE, "{}", [PLA], _filament("PC", 270, 260, 290))


def test_plate_that_the_material_does_not_allow_is_named():
    petg = _filament("PETG", 250, 230, 270, cool_plate_temp=["0"])
    with pytest.raises(ValueError, match="Cool Plate"):
        support_interface.apply(MACHINE, json.dumps({"curr_bed_type": "Cool Plate"}), [PLA], petg)


def _project(config):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as zf:
        zf.writestr("3D/3dmodel.model", "<model/>")
        zf.writestr("Metadata/project_settings.config", json.dumps(config))
    return data.getvalue()


def _config(data):
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        assert zf.read("3D/3dmodel.model") == b"<model/>"
        return json.loads(zf.read("Metadata/project_settings.config"))


def test_project_gets_a_slot_with_all_nozzle_variants():
    variants = {"filament_extruder_variant": ["Standard", "High Flow"]}
    process, filaments = support_interface.apply(
        MACHINE,
        "{}",
        [_filament("PLA", 220, 190, 240, **variants)],
        _filament("PETG", 250, 230, 270, filament_colour=["#101010"], **variants),
    )
    source = _project(
        {
            "nozzle_temperature": ["220", "220"],
            "filament_colour": ["#ABCDEF"],
            "filament_self_index": ["1", "1"],
            "filament_map": ["1"],
            "retraction_length": ["0.8", "0.8"],
            "flush_volumes_matrix": ["280"] * 16,
        }
    )
    config = _config(support_interface.add_project_slot(source, MACHINE, process, filaments))
    assert config["nozzle_temperature"] == ["230", "230", "240", "240"]
    assert config["filament_self_index"] == ["1", "1", "2", "2"]
    assert config["filament_colour"] == ["#ABCDEF", "#101010"]
    assert config["filament_map"] == ["1", "1"]
    assert config["retraction_length"] == ["0.8", "0.8"]
    assert config["flush_volumes_matrix"] == ["0", "230", "700", "0"]


def test_multicolour_project_keeps_its_purge_volumes():
    other = _filament("PLA", 220, 190, 240, filament_colour=["#FF0000"])
    process, filaments = support_interface.apply(MACHINE, "{}", [PLA, other], PETG)
    source = _project({"flush_volumes_matrix": ["0", "111", "222", "0"], "flush_multiplier": ["0.5"]})
    config = _config(support_interface.add_project_slot(source, MACHINE, process, filaments))
    # Mit dem Faktor 0,5 der Datei verrechnet kommen wieder 230 und 700 mm³ heraus.
    assert config["flush_volumes_matrix"] == ["0", "111", "460", "222", "0", "460", "1400", "1400", "0"]


def test_two_nozzles_get_one_purge_matrix_each():
    process, filaments = support_interface.apply(MACHINE, "{}", [PLA], PETG)
    machine = json.dumps({"nozzle_diameter": ["0.4", "0.4"]})
    config = _config(support_interface.add_project_slot(_project({}), machine, process, filaments))
    assert config["flush_volumes_matrix"] == ["0", "230", "700", "0"] * 2


def test_usage_is_counted_per_filament_over_all_plates(tmp_path):
    files = [tmp_path / "plate_1.gcode", tmp_path / "plate_2.gcode", tmp_path / "plate_3.gcode"]
    files[0].write_text("G1 X1\n; filament used [mm] = 1000.00, 200.00\n; filament used [g] = 3.00, 0.50\n")
    files[1].write_text("G1 X1\n; filament used [g] = 1.00\n")
    files[2].write_text("G1 X1\n")
    assert slicer_cli._used_per_filament(files, "g") == [4.0, 0.5]
    assert slicer_cli._used_per_filament(files, "mm") == [1000.0, 200.0]
