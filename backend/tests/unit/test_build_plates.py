"""Eigene Druckplatten: speichern, Temperatur einrechnen und Fehler nur für die eingelegte Platte übergehen."""

import json
from types import SimpleNamespace

import pytest

from backend.app.models.archive import PrintArchive
from backend.app.models.printer import Printer
from backend.app.services import build_plates as module, fault_auto_ignore
from backend.app.services.bambu_mqtt_types import HMSError
from backend.app.services.build_plates import BuildPlates

VALUES = {
    "name": "Nachbau PEI",
    "base": "Textured PEI Plate",
    "bed_temp": 60,
    "materials": ["PLA"],
    "ignore": ["plate_marker"],
}


@pytest.fixture
def plates(tmp_path, monkeypatch):
    store = BuildPlates(tmp_path / "build_plates.json")
    monkeypatch.setattr(module, "build_plates", store)
    monkeypatch.setattr(fault_auto_ignore, "build_plates", store)
    return store


def test_plates_survive_a_restart(plates):
    plate = plates.save(VALUES)
    plates.set_loaded(1, plate["id"])
    again = BuildPlates(plates.path)
    assert again.get(plate["id"])["name"] == "Nachbau PEI"
    assert again.loaded(1)["id"] == plate["id"]


def test_deleting_a_plate_takes_it_out_of_the_printer(plates):
    plate = plates.save(VALUES)
    plates.set_loaded(1, plate["id"])
    plates.delete(plate["id"])
    assert plates.overview() == {"plates": [], "loaded": {}}
    with pytest.raises(KeyError):
        plates.save(VALUES, plate["id"])


def test_a_broken_file_means_no_plates(tmp_path):
    path = tmp_path / "build_plates.json"
    path.write_text("[1", encoding="utf-8")
    assert BuildPlates(path).overview() == {"plates": [], "loaded": {}}


def test_the_bed_temperature_replaces_the_one_of_the_base_plate_only():
    profile = json.dumps({"textured_plate_temp": ["55", "55"], "hot_plate_temp": ["50"]})
    patched = json.loads(module.apply_temperature([profile], VALUES)[0])
    assert patched["textured_plate_temp"] == ["60", "60"]
    assert patched["textured_plate_temp_initial_layer"] == ["60"]
    assert patched["hot_plate_temp"] == ["50"]
    assert module.apply_temperature([profile], {**VALUES, "bed_temp": None}) == [profile]


def test_reslicing_for_another_plate_drops_the_own_one(plates, monkeypatch):
    from backend.app.services import auto_slice, plate_type

    monkeypatch.setattr(auto_slice, "build_plates", plates)
    plate = plates.save(VALUES)
    request = {"bed_type": "Textured PEI Plate", "build_plate_id": plate["id"]}
    assert plate_type._saved_request({"slice_request": request}) == {"bed_type": "Textured PEI Plate"}
    # Ohne Nachfrage geslicet wird weiter für dieselbe Platte, solange es sie gibt
    assert auto_slice.clean_base(request) == request
    plates.delete(plate["id"])
    assert auto_slice.clean_base(request) == {"bed_type": "Textured PEI Plate"}


def test_faults_are_only_released_while_the_plate_is_loaded(plates, tmp_path):
    plate = plates.save(VALUES)
    ignore = fault_auto_ignore.FaultAutoIgnore(tmp_path / "ignore.json")
    fault = HMSError(code="0x1", attr=0, module=5, severity=2, full_code="05008062")
    state = SimpleNamespace(state="PAUSE", hms_errors=[fault])
    assert ignore.suppressed(1, state) == set()
    plates.set_loaded(1, plate["id"])
    assert ignore.suppressed(1, state) == {"05008062"}
    # Der Schalter des Druckers bleibt aus, und andere Drucker sind nicht betroffen
    assert ignore.enabled(1) == []
    assert ignore.suppressed(2, state) == set()


@pytest.mark.asyncio
async def test_a_print_sliced_for_the_plate_makes_it_the_loaded_one(plates, db_session, test_engine):
    from sqlalchemy.ext.asyncio import async_sessionmaker

    plate = plates.save(VALUES)
    printer = Printer(name="P2S", serial_number="22E00A000000001", ip_address="192.0.2.1", access_code="0", model="P2S")
    db_session.add(printer)
    await db_session.commit()
    db_session.add(
        PrintArchive(
            printer_id=printer.id,
            filename="a.gcode.3mf",
            file_path="a.gcode.3mf",
            file_size=1,
            status="printing",
            extra_data={"slice_request": {"build_plate_id": plate["id"]}},
        )
    )
    await db_session.commit()
    session = async_sessionmaker(test_engine, expire_on_commit=False)
    await module.note_print_started(session, printer.id, lambda _id: SimpleNamespace(subtask_id=None))
    assert plates.loaded(printer.id)["id"] == plate["id"]
    await db_session.refresh(printer)
    assert printer.loaded_bed_type == "Textured PEI Plate"

    module.forget_if_different(printer.id, "Textured PEI Plate")
    assert plates.loaded(printer.id) is not None
    module.forget_if_different(printer.id, "Cool Plate")
    assert plates.loaded(printer.id) is None
