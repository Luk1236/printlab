"""Slicen mit gedrehten Objekten, Kopien der Platte und einer Datei je Platte."""

import io
import json
import re
import zipfile

import httpx
import pytest

from backend.app.core.config import settings as app_settings
from backend.app.models.archive import PrintArchive
from backend.app.models.library import LibraryFile
from backend.app.models.local_preset import LocalPreset
from backend.tests._fixtures.project_3mf import make_project_3mf
from backend.tests.integration.test_library_slice_api import (  # noqa: F401
    _install_mock_sidecar,
    _make_3mf_with_settings,
    _wait_for_job,
    slice_test_setup,
)

pytestmark = [pytest.mark.asyncio, pytest.mark.integration]

BED = ["0x0", "256x0", "256x256", "0x256"]


def _project(plates: int = 1) -> bytes:
    """Je Platte zwei 10-mm-Würfel, 60 mm auseinander."""
    step = 256 * 1.2
    parts = [
        {"id": 2 * n + 2, "name": f"Teil {n + 1}", "items": [(50 + n * step, 50), (110 + n * step, 50)]}
        for n in range(plates)
    ]
    source = make_project_3mf(parts, [[(part["id"], 0), (part["id"], 1)] for part in parts])
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(source)) as old, zipfile.ZipFile(out, "w") as new:
        for info in old.infolist():
            if info.filename != "Metadata/project_settings.config":
                new.writestr(info, old.read(info))
        new.writestr(
            "Metadata/project_settings.config",
            json.dumps({"printer_model": "Bambu Lab P2S", "printable_area": BED}),
        )
    return out.getvalue()


@pytest.fixture
async def setup(slice_test_setup, db_session, async_client):  # noqa: F811
    """Quelldatei anlegen, slicen und mitschreiben, was beim Slicer ankommt."""

    class Setup:
        uploads: list[bytes] = []
        fail_plate: str | None = None

        async def slice(self, model: bytes, name: str = "Teile.3mf", **options):
            self.uploads = []
            path = slice_test_setup["tmp_path"] / "library" / "files" / name
            path.write_bytes(model)
            source = LibraryFile(
                filename=name,
                file_path=str(path.relative_to(slice_test_setup["tmp_path"])),
                file_type=name.rsplit(".", 1)[1],
                file_size=len(model),
            )
            printer = LocalPreset(
                name="P2S",
                preset_type="printer",
                source="orcaslicer",
                setting=json.dumps({"name": "P2S", "printer_model": "Bambu Lab P2S", "printable_area": BED}),
            )
            db_session.add_all([source, printer])
            await db_session.commit()
            return await self.post(f"/api/v1/library/files/{source.id}/slice", printer.id, **options)

        async def post(self, url: str, printer_id: int, **options):
            response = await async_client.post(
                url,
                json={
                    "printer_preset_id": printer_id,
                    "process_preset_id": slice_test_setup["process_id"],
                    "filament_preset_id": slice_test_setup["filament_id"],
                    **options,
                },
            )
            if response.status_code != 202:
                return response
            return await _wait_for_job(async_client, response.json()["job_id"])

        def model(self, index: int = 0) -> str:
            body = self.uploads[index]
            with zipfile.ZipFile(io.BytesIO(body[body.find(b"PK\x03\x04") :])) as archive:
                return archive.read("3D/3dmodel.model").decode()

        def field(self, name: str, index: int = 0) -> str | None:
            found = re.search(rb'name="%s"\r\n(?:[^\r]+\r\n)*\r\n([^\r]*)' % name.encode(), self.uploads[index])
            return found.group(1).decode() if found else None

    state = Setup()

    def handler(request: httpx.Request) -> httpx.Response:
        if not request.url.path.endswith("/slice"):
            return httpx.Response(404)
        state.uploads.append(bytes(request.content))
        if state.fail_plate and state.field("plate", -1) == state.fail_plate:
            return httpx.Response(500, json={"message": "Slicer process failed: Some objects are too close"})
        return httpx.Response(
            200,
            content=_make_3mf_with_settings(),
            headers={"x-print-time-seconds": "60", "x-filament-used-g": "2", "x-filament-used-mm": "600"},
        )

    _install_mock_sidecar(handler)
    return state


async def test_rotation_reaches_the_slicer(setup):
    original = _project()
    done = await setup.slice(original, object_rotations=[{"instance_index": 1, "z": 45, "translate_x_mm": 5}])
    assert done["status"] == "completed", done
    items = re.findall(r"<item\b[^>]*>", setup.model())
    with zipfile.ZipFile(io.BytesIO(original)) as archive:
        before = re.findall(r"<item\b[^>]*>", archive.read("3D/3dmodel.model").decode())
    assert items[0] == before[0]
    assert items[1] != before[1]
    assert "0.707" in items[1]


@pytest.mark.parametrize("move", [{"translate_x_mm": -200}, {"translate_x_mm": -58}])
async def test_an_object_off_the_bed_or_on_another_is_refused_before_slicing(setup, move):
    done = await setup.slice(_project(), object_rotations=[{"instance_index": 1, **move}])
    assert done["status"] == "failed", done
    assert "passt das gedrehte" in done["error_detail"]
    assert setup.uploads == []


async def test_auto_arrange_takes_the_place_over_but_keeps_the_rotation(setup):
    done = await setup.slice(
        _project(), auto_arrange=True, object_rotations=[{"instance_index": 1, "z": 45, "translate_x_mm": -200}]
    )
    assert done["status"] == "completed", done
    assert "0.707" in setup.model()
    assert setup.field("arrange") == "true"


async def test_a_single_stl_is_rotated(setup):
    stl = b"solid a\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 10 0 0\nvertex 0 20 5\nendloop\nendfacet\nendsolid a\n"
    done = await setup.slice(stl, "Teil.stl", object_rotations=[{"instance_index": 0, "z": 90}])
    assert done["status"] == "completed", done
    assert stl not in setup.uploads[0]


async def test_the_same_object_twice_is_refused(setup):
    response = await setup.slice(_project(), object_rotations=[{"instance_index": 0, "z": 1}, {"instance_index": 0}])
    assert response.status_code == 422


async def test_copies_are_repeated_and_arranged(setup):
    done = await setup.slice(_project(), copies=3, object_rotations=[{"instance_index": 0, "z": 45}])
    assert done["status"] == "completed", done
    items = re.findall(r"<item\b[^>]*>", setup.model())
    assert len(items) == 6
    assert sum("0.707" in item for item in items) == 3
    assert setup.field("arrange") == "true"


async def test_copies_need_a_3mf_and_one_plate(setup):
    done = await setup.slice(b"solid a\nendsolid a\n", "Teil.stl", copies=2)
    assert done["status"] == "failed"
    assert "3MF" in done["error_detail"]
    assert setup.uploads == []
    response = await setup.slice(_project(2), copies=2, plate=0)
    assert response.status_code == 422


async def test_one_file_per_plate(setup, db_session):
    done = await setup.slice(_project(2), plate=0, one_file_per_plate=True)
    assert done["status"] == "completed", done
    ids = done["result"]["library_file_ids"]
    assert done["result"]["library_file_id"] == ids[0]
    names = [(await db_session.get(LibraryFile, file_id)).filename for file_id in ids]
    assert names == ["Teile - Platte 1.gcode.3mf", "Teile - Platte 2.gcode.3mf"]
    assert [setup.field("plate", n) for n in range(2)] == ["1", "2"]


async def test_all_plates_stay_one_file_without_the_flag(setup):
    done = await setup.slice(_project(2), plate=0)
    assert done["status"] == "completed", done
    assert done["result"]["library_file_ids"] is None
    assert len(setup.uploads) == 1


async def test_a_failing_plate_is_named(setup):
    setup.fail_plate = "2"
    done = await setup.slice(_project(2), plate=0, one_file_per_plate=True)
    assert done["status"] == "failed"
    assert "Platte 2 von 2" in done["error_detail"]
    assert "Schon gespeichert: 1" in done["error_detail"]


async def test_one_archive_per_plate(
    setup,
    slice_test_setup,  # noqa: F811
    db_session,
    printer_factory,
    archive_factory,
    monkeypatch,
):
    tmp_path = slice_test_setup["tmp_path"]
    monkeypatch.setattr(app_settings, "archive_dir", tmp_path / "archive")
    source = tmp_path / "archives" / "teile.3mf"
    source.parent.mkdir(parents=True)
    source.write_bytes(_project(2))
    printer = await printer_factory()
    archive = await archive_factory(
        printer.id,
        filename="teile.3mf",
        print_name="Teile",
        file_path=str(source.relative_to(tmp_path)),
        with_run=False,
    )
    done = await setup.post(
        f"/api/v1/archives/{archive.id}/slice", slice_test_setup["printer_id"], plate=0, one_file_per_plate=True
    )
    assert done["status"] == "completed", done
    names = [(await db_session.get(PrintArchive, new_id)).print_name for new_id in done["result"]["archive_ids"]]
    assert names == ["Teile - Platte 1 (re-sliced)", "Teile - Platte 2 (re-sliced)"]
