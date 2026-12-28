"""Eigene Druckplatten über die API anlegen, einlegen und beim Slicen benutzen."""

import json

import pytest

from backend.app.models.local_preset import LocalPreset
from backend.app.services import build_plates as module, fault_auto_ignore
from backend.app.services.build_plates import BuildPlates
from backend.tests.integration.test_slice_layout_api import (  # noqa: F401
    _project,
    setup,
    slice_test_setup,
)

pytestmark = [pytest.mark.asyncio, pytest.mark.integration]

VALUES = {"name": " Nachbau ", "base": "pei plate", "bed_temp": 62, "materials": ["pla"], "ignore": ["plate_type"]}


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    plates = BuildPlates(tmp_path / "build_plates.json")
    monkeypatch.setattr(module, "build_plates", plates)
    monkeypatch.setattr(fault_auto_ignore, "build_plates", plates)
    monkeypatch.setattr("backend.app.api.routes.build_plates_route.build_plates", plates)
    return plates


async def test_add_load_change_and_delete(async_client, printer_factory):
    printer = await printer_factory()
    plate = (await async_client.post("/api/v1/build-plates", json=VALUES)).json()
    assert (plate["name"], plate["base"], plate["materials"]) == ("Nachbau", "Textured PEI Plate", ["PLA"])
    url = f"/api/v1/build-plates/loaded/{printer.id}"
    loaded = await async_client.put(url, json={"plate_id": plate["id"]})
    assert loaded.json()["loaded"] == {str(printer.id): plate["id"]}
    changed = await async_client.put(f"/api/v1/build-plates/{plate['id']}", json={**VALUES, "name": "Neu"})
    assert changed.json()["name"] == "Neu"
    assert (await async_client.delete(f"/api/v1/build-plates/{plate['id']}")).status_code == 204
    assert (await async_client.get("/api/v1/build-plates")).json() == {"plates": [], "loaded": {}}


@pytest.mark.parametrize("wrong", [{"name": " "}, {"base": "Holzplatte"}, {"bed_temp": 200}, {"ignore": ["spaghetti"]}])
async def test_wrong_values_are_refused(async_client, wrong):
    assert (await async_client.post("/api/v1/build-plates", json={**VALUES, **wrong})).status_code == 422


async def test_unknown_plates_and_printers(async_client, printer_factory):
    printer = await printer_factory()
    assert (await async_client.put("/api/v1/build-plates/nix", json=VALUES)).status_code == 404
    assert (await async_client.delete("/api/v1/build-plates/nix")).status_code == 404
    for url, body in ((f"loaded/{printer.id}", {"plate_id": "nix"}), ("loaded/9999", {"plate_id": None})):
        assert (await async_client.put(f"/api/v1/build-plates/{url}", json=body)).status_code == 404


async def test_slicing_uses_plate_and_temperature(setup, store, db_session):  # noqa: F811
    plate = store.save({**VALUES, "base": "Textured PEI Plate"})
    filament = LocalPreset(
        name="PLA",
        preset_type="filament",
        source="orcaslicer",
        setting=json.dumps({"name": "PLA", "type": "filament", "textured_plate_temp": ["55"]}),
    )
    db_session.add(filament)
    await db_session.commit()
    done = await setup.slice(_project(), build_plate_id=plate["id"], filament_preset_id=filament.id)
    assert done["status"] == "completed", done
    assert b'"textured_plate_temp": ["62"]' in setup.uploads[0]
    assert b'"curr_bed_type": "Textured PEI Plate"' in setup.uploads[0]


async def test_slicing_for_a_deleted_plate_says_so(setup):  # noqa: F811
    done = await setup.slice(_project(), build_plate_id="weg")
    assert done["status"] == "failed"
    assert "nicht mehr" in done["error_detail"]
