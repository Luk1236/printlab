"""Kalibrierwerte: Testdruck erkennen, Ergebnis eintragen, beim nächsten Slice automatisch benutzen."""

import io
import json
import re
import zipfile
from datetime import datetime, timedelta, timezone
from xml.etree import ElementTree

import numpy as np
import pytest

from backend.app.models.library import LibraryFile
from backend.app.services import calibration_models, model_maker, slice_calibration as cal

pytestmark = pytest.mark.integration

URL = "/api/v1/slice-calibration"
PRINTER = json.dumps({"name": "Bambu Lab P2S 0.4 nozzle", "nozzle_diameter": ["0.4"], "printer_model": "Bambu Lab P2S"})
PROCESS = json.dumps({"name": "Eigenes", "ironing_flow": "10%"})


@pytest.fixture(autouse=True)
def root(monkeypatch, tmp_path):
    from backend.app.core.config import settings

    monkeypatch.setattr(settings, "base_dir", tmp_path)
    cal.SOURCE_URL.set(None)
    return tmp_path


def filament(kind="PLA", name="Bambu PLA Basic @BBL P2S", temperature="220", first="225"):
    return json.dumps(
        {
            "name": name,
            "filament_type": [kind],
            "nozzle_temperature": [temperature, temperature],
            "nozzle_temperature_initial_layer": [first, first],
        }
    )


def threemf(number: int) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("3D/3dmodel.model", f"<metadata>https://x/makerworld/model/DSM000000{number}/a.png</metadata>")
    return buffer.getvalue()


def apply(filaments, **kwargs):
    printer, process, result = cal.apply(PRINTER, PROCESS, filaments, **kwargs)
    return json.loads(printer), json.loads(process), [json.loads(f) for f in result]


class TestApply:
    def test_nothing_saved_changes_nothing(self):
        assert cal.apply(PRINTER, PROCESS, [filament()]) == (PRINTER, PROCESS, [filament()])

    def test_temperature_keeps_the_first_layer_offset_for_every_nozzle_variant(self):
        cal.save_entry(test="temperature", values={"nozzle_temperature": 205}, material="PLA")
        _, _, [profile] = apply([filament()])
        assert profile["nozzle_temperature"] == ["205", "205"]
        assert profile["nozzle_temperature_initial_layer"] == ["210", "210"]

    def test_only_the_same_material_and_nozzle(self):
        cal.save_entry(test="temperature", values={"nozzle_temperature": 205}, material="PLA", nozzle=0.6)
        cal.save_entry(test="temperature", values={"nozzle_temperature": 240}, material="PETG")
        assert cal.apply(PRINTER, PROCESS, [filament()])[2] == [filament()]

    def test_the_most_specific_entry_wins(self):
        cal.save_entry(test="temperature", values={"nozzle_temperature": 205}, material="PLA")
        cal.save_entry(test="temperature", values={"nozzle_temperature": 210}, material="PLA", printer_model="P2S")
        cal.save_entry(
            test="temperature", values={"nozzle_temperature": 215}, material="PLA", filament="Bambu PLA Basic @BBL X1C"
        )
        _, _, [basic, matte] = apply([filament(), filament(name="Bambu PLA Matte @BBL P2S")])
        assert basic["nozzle_temperature"][0] == "215"
        assert matte["nozzle_temperature"][0] == "210"

    def test_process_values_and_plate(self):
        cal.save_entry(test="ironing", values={"ironing_flow": 15, "ironing_speed": 45}, material="PLA")
        cal.save_entry(
            test="first_layer",
            values={"initial_layer_flow_ratio": 0.92},
            material="PLA",
            bed_type="Textured PEI Plate",
        )
        _, process, _ = apply([filament()], bed_type="Textured PEI Plate")
        assert (process["ironing_flow"], process["ironing_speed"]) == ("15%", "45")
        assert process["initial_layer_flow_ratio"] == "0.92"
        assert "initial_layer_flow_ratio" not in apply([filament()], bed_type="Cool Plate")[1]

    def test_process_values_need_every_filament_to_agree(self):
        cal.save_entry(test="ironing", values={"ironing_flow": 15}, material="PLA")
        mixed = [filament(), filament("PETG", "Bambu PETG Basic @BBL P2S")]
        assert apply(mixed)[1]["ironing_flow"] == "10%"
        cal.save_entry(test="ironing", values={"ironing_flow": 15}, material="PETG")
        assert apply(mixed)[1]["ironing_flow"] == "15%"

    def test_a_test_print_does_not_get_its_own_value(self):
        cal.save_entry(test="ironing", values={"ironing_flow": 15}, material="PLA")
        cal.save_entry(test="temperature", values={"nozzle_temperature": 205}, material="PLA")
        _, process, [profile] = apply([filament()], test="ironing")
        assert process["ironing_flow"] == "10%"
        assert profile["nozzle_temperature"][0] == "205"

    def test_switched_off(self):
        entry = cal.save_entry(test="temperature", values={"nozzle_temperature": 205}, material="PLA")
        cal.set_active(entry["id"], False)
        assert cal.apply(PRINTER, PROCESS, [filament()])[2] == [filament()]
        cal.set_active(entry["id"], True)
        cal.set_enabled(False)
        assert cal.apply(PRINTER, PROCESS, [filament()])[2] == [filament()]

    def test_a_bare_profile_name_the_sidecar_resolves_still_gets_the_value(self, monkeypatch):
        monkeypatch.setattr("backend.app.services.slicer_cli.resolve_bbl_profile", lambda *a, **k: {})
        cal.save_entry(test="temperature", values={"nozzle_temperature": 205}, material="PLA")
        stub = {"name": "Bambu PLA Basic @BBL P2S", "inherits": "Bambu PLA Basic @BBL P2S"}
        _, _, [profile] = apply([json.dumps(stub)])
        assert profile == {**stub, "nozzle_temperature": ["205"], "nozzle_temperature_initial_layer": ["205"]}


class TestTower:
    def test_steps_match_the_model(self):
        cal.set_enabled(False)  # der Turm braucht seine Stufen auch ohne eigene Werte
        printer, _, [profile] = apply([filament()], test="temperature")
        gcode = printer["before_layer_change_gcode"]
        assert "{if layer_z > 8.7 && layer_z <= 16.7}M104 S225{endif}" in gcode
        assert gcode.rstrip().endswith("{if layer_z > 64.7}M104 S190{endif}")
        assert profile["nozzle_temperature"] == profile["nozzle_temperature_initial_layer"] == ["230", "230"]

    def test_unknown_material_stays_untouched(self):
        assert cal.apply(PRINTER, PROCESS, [filament("TPU", "TPU")], test="temperature")[0] == PRINTER

    def test_our_tower_refuses_a_filament_it_is_not_labelled_for(self):
        with pytest.raises(ValueError, match="PETG"):
            apply([filament("PETG", "Bambu PETG HF")], test="temperature", tower_material="PLA")
        _, _, [profile] = apply([filament("PLA-CF", "Bambu PLA-CF")], test="temperature", tower_material="PLA")
        assert profile["nozzle_temperature"][0] == "230"


class TestBuiltInModels:
    @pytest.mark.parametrize("test", list(cal.TESTS))
    def test_every_test_print_is_known_and_solid(self, test):
        name, content = calibration_models.make_file(test, "PETG")
        assert cal.built_in_test(content) == (test, "PETG" if test == "temperature" else "")
        # Auch umbenannt und ohne Herkunft.
        assert cal.detect_test("x.3mf", content) == test
        assert calibration_models.make_file(test, "PETG") == (name, content)
        parts = calibration_models.build(test, "PETG")
        boxes = [part.body.bounding_box() for part in parts]
        assert all(len(part.body.decompose()) == 1 and part.body.volume() > 0 for part in parts)
        assert min(box[2] for box in boxes) == pytest.approx(0)
        assert max(b[3] for b in boxes) - min(b[0] for b in boxes) <= 120

    def test_holes_and_cones_of_the_block_are_round(self):
        """Eckpunkte statt Volumen: ``Manifold.cylinder`` setzte je Ring eine Ecke auf (r, r)."""
        points, _ = model_maker.mesh_arrays(calibration_models.build("block")[0].body)
        holes = [(15 + i * 18.5, 43, 0, d) for i, d in enumerate(calibration_models.HOLES_MM)]
        tips = [(12 + i * 16, 58, 21.4, 1.6) for i in range(6)]
        for x, y, z, d in holes + tips:
            level = points[np.isclose(points[:, 2], z)]
            found = np.hypot(level[:, 0] - x, level[:, 1] - y)
            found = found[found < d * 0.75]
            assert len(found) >= 32
            assert abs(found - d / 2).max() < 1e-3

    def test_each_field_is_its_own_object_with_its_own_value(self):
        for test, key, values in (
            ("first_layer", "initial_layer_flow_ratio", ["0.88", "1.12"]),
            ("ironing", "ironing_flow", ["10%", "25%"]),
        ):
            with zipfile.ZipFile(io.BytesIO(calibration_models.make_file(test)[1])) as archive:
                config = ElementTree.fromstring(archive.read("Metadata/model_settings.config"))
                project = json.loads(archive.read("Metadata/project_settings.config"))
            found = [item.find(f"metadata[@key='{key}']").get("value") for item in config.findall("object")]
            assert [found[0], found[-1]] == values
            # Ohne diese Angaben stürzt OrcaSlicer ab.
            assert {"printer_model", "nozzle_diameter", "printable_area", "printable_height"} <= project.keys()

    def test_tower_steps_match_the_gcode(self):
        for material in cal.TOWER_RANGES:
            steps = calibration_models.tower_steps(material)
            assert [int(value) for value in re.findall(r"M104 S(\d+)", cal.tower_gcode(material))] == steps


class TestDetect:
    def test_url_number_and_name(self):
        assert cal.detect_test("a.3mf", b"", "https://makerworld.com/en/models/175615-ironing") == "ironing"
        assert cal.detect_test("a.3mf", threemf(1451728)) == "block"
        assert cal.detect_test("Initial Layer Flow Ratio.stl") == "first_layer"

    def test_a_foreign_tower_is_not_ours(self):
        assert cal.detect_test("temperature tower.stl") is None
        assert cal.detect_test("temp tower.3mf", threemf(999)) is None

    async def test_a_resliced_file_is_still_known(self, db_session):
        row = LibraryFile(
            filename="x", file_path="x", file_type="3mf", file_size=1, file_metadata={"calibration_test": "temperature"}
        )
        db_session.add(row)
        await db_session.commit()
        await cal.remember_source(db_session, row.id)
        assert cal.detect_test("x.3mf", b"", cal.SOURCE_URL.get()) == "temperature"


class TestApi:
    async def save(self, client, **body):
        return await client.post(URL, json={"test": "temperature", "material": "PLA", **body})

    async def test_save_replace_and_delete(self, async_client):
        await self.save(async_client, values={"nozzle_temperature": 210})
        state = (await self.save(async_client, values={"nozzle_temperature": 205})).json()
        [entry] = state["entries"]
        assert entry["values"] == {"nozzle_temperature": 205}
        assert entry["history"][0]["values"] == {"nozzle_temperature": 210}
        assert {"next"} == {h["kind"] for h in state["hints"]}
        state = (await async_client.delete(f"{URL}/entries/{entry['id']}")).json()
        assert state["entries"] == []
        assert (await async_client.delete(f"{URL}/entries/{entry['id']}")).status_code == 404

    async def test_editing_the_material_moves_the_entry(self, async_client):
        state = (await self.save(async_client, values={"nozzle_temperature": 210})).json()
        old = state["entries"][0]["id"]
        body = {"test": "temperature", "material": "PETG", "values": {"nozzle_temperature": 240}, "replace_id": old}
        [entry] = (await async_client.post(URL, json=body)).json()["entries"]
        assert entry["material"] == "PETG"

    @pytest.mark.parametrize("values", [{}, {"nozzle_temperature": 500}, {"ironing_flow": 10}])
    async def test_bad_values_are_refused(self, async_client, values):
        assert (await self.save(async_client, values=values)).status_code == 400
        assert cal.load()["entries"] == []

    async def test_a_broken_file_is_set_aside(self, async_client, root):
        (root / cal.FILE_NAME).write_text("{kaputt", encoding="utf-8")
        assert (await async_client.get(URL)).json()["entries"] == []
        await self.save(async_client, values={"nozzle_temperature": 205})
        assert (root / (cal.FILE_NAME + ".defekt")).read_text(encoding="utf-8") == "{kaputt"

    async def test_test_print_lands_in_the_files_only_once(self, async_client):
        first = await async_client.post(f"{URL}/models/temperature", json={"material": "PETG"})
        assert first.status_code == 200, first.text
        assert first.json()["filename"] == "Kalibrierung Temperaturturm PETG.3mf"
        assert (await async_client.post(f"{URL}/models/temperature", json={"material": "PETG"})).json() == first.json()
        other = await async_client.post(f"{URL}/models/temperature", json={"material": "PLA"})
        assert other.json()["id"] != first.json()["id"]
        assert (await async_client.post(f"{URL}/models/temperature", json={"material": "TPU"})).status_code == 422
        assert (await async_client.post(f"{URL}/models/unbekannt", json={})).status_code == 422

    async def test_hints(self, async_client):
        for test, values in (("ironing", {"ironing_flow": 15}), ("temperature", {"nozzle_temperature": 190})):
            cal.save_entry(test=test, values=values, material="PLA")
        data = cal.load()
        data["entries"][0]["saved_at"] = "2026-01-01T00:00:00+00:00"
        kinds = {(h["kind"], h["test"]) for h in cal.hints(data["entries"])}
        assert kinds == {("edge", "temperature"), ("repeat", "ironing"), ("next", "first_layer")}

    async def test_finished_test_print_asks_once(self, async_client, archive_factory, printer_factory):
        printer = await printer_factory()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        url = "https://makerworld.com/en/models/54325"
        done = await archive_factory(
            printer.id, makerworld_url=url, completed_at=now, filament_type="PLA Basic", sliced_for_model="P2S"
        )
        await archive_factory(printer.id, makerworld_url=url, completed_at=now, status="failed")
        await archive_factory(printer.id, makerworld_url=url, completed_at=now - timedelta(days=30))
        await archive_factory(printer.id, print_name="Vase", completed_at=now)
        [item] = (await async_client.get(f"{URL}/pending")).json()
        assert (item["archive_id"], item["test"], item["material"]) == (done.id, "temperature", "PLA")
        assert item["printer_model"] == "P2S"
        await self.save(async_client, values={"nozzle_temperature": 205}, archive_id=done.id)
        assert (await async_client.get(f"{URL}/pending")).json() == []

    async def test_dismiss(self, async_client, archive_factory, printer_factory):
        printer = await printer_factory()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        done = await archive_factory(printer.id, print_name="Ultimate Ironing Test", completed_at=now)
        assert (await async_client.post(f"{URL}/pending/{done.id}/dismiss")).status_code == 204
        assert (await async_client.get(f"{URL}/pending")).json() == []
