"""Wrong build plate: what PrintLab remembers, warns about and can slice again."""

import io
import zipfile
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from backend.app.api.routes.library import slice_and_persist, slice_and_persist_as_archive
from backend.app.models.library import LibraryFile
from backend.app.schemas.slicer import SliceRequest
from backend.app.services import plate_type
from backend.app.services.bambu_mqtt import HMSError, PrinterState
from backend.app.services.fault_notification import fault_texts
from backend.app.services.slicer_api import SliceResult

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

TEXTURED = "Textured PEI Plate"
COOL = "Cool Plate (SuperTack)"


def threemf(*, mesh: bool, plates: dict[int, str] | None = None) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        body = '<mesh><triangles><triangle v1="0" v2="1" v3="2"/></triangles></mesh>' if mesh else ""
        zf.writestr("3D/3dmodel.model", f"<model><resources><object>{body}</object></resources></model>")
        if plates:
            rows = "".join(
                f'<plate><metadata key="index" value="{i}"/><metadata key="curr_bed_type" value="{bed}"/></plate>'
                for i, bed in plates.items()
            )
            zf.writestr("Metadata/slice_info.config", f'<?xml version="1.0"?><config>{rows}</config>')
    return buffer.getvalue()


@pytest.fixture
def root(monkeypatch, tmp_path):
    from backend.app.core.config import settings

    monkeypatch.setattr(settings, "base_dir", tmp_path)
    monkeypatch.setattr(settings, "archive_dir", tmp_path / "archive")
    return tmp_path


@pytest.fixture
def add_file(db_session, root):
    async def add(name: str, content: bytes | None, **metadata) -> LibraryFile:
        if content is not None:
            (root / name).write_bytes(content)
        row = LibraryFile(
            filename=name,
            file_path=name,
            file_type=name.rsplit(".", 1)[-1],
            file_size=len(content or b""),
            file_metadata=metadata,
        )
        db_session.add(row)
        await db_session.commit()
        return row

    return add


REQUEST = {
    "printer_preset": {"source": "local", "id": "1"},
    "process_preset": {"source": "local", "id": "2"},
    "filament_presets": [{"source": "local", "id": "3"}],
    "process_overrides": {"layer_height": "0.2", "curr_bed_type": TEXTURED},
    "bed_type": TEXTURED,
}


class TestPlateNames:
    async def test_both_slicers_spell_the_same_plate(self):
        assert plate_type.normalize_bed_type(" supertack plate ") == COOL
        assert plate_type.normalize_bed_type("Bambu Cool Plate SuperTack") == COOL
        assert plate_type.normalize_bed_type("Default Plate") is None
        assert plate_type.normalize_bed_type(7) is None

    async def test_an_unknown_plate_is_no_contradiction(self):
        assert plate_type.plates_differ(TEXTURED, COOL)
        assert not plate_type.plates_differ("Supertack Plate", COOL)
        assert not plate_type.plates_differ(None, COOL)
        assert not plate_type.plates_differ("Default Plate", COOL)


class TestTheRequestTravelsWithTheResult:
    def _slicer(self, bed: str):
        content = threemf(mesh=False, plates={1: bed})
        return patch(
            "backend.app.api.routes.library._run_slicer_with_fallback",
            AsyncMock(return_value=(SliceResult(content, 3600, 12.5, 4200.0), False)),
        )

    async def test_library(self, db_session, root, monkeypatch):
        monkeypatch.setattr("backend.app.api.routes.library_helpers.app_settings.base_dir", root, raising=False)
        request = SliceRequest(**REQUEST)
        with self._slicer(TEXTURED):
            response = await slice_and_persist(
                db_session,
                model_bytes=b"solid",
                model_filename="box.stl",
                folder_id=None,
                extra_metadata={"sliced_from_library_file_id": 5},
                request=request,
                current_user_id=None,
            )
        assert response.bed_type == TEXTURED
        saved = (await db_session.get(LibraryFile, response.library_file_id)).file_metadata["slice_request"]
        # The stored form has to pass the same validation a second time.
        assert SliceRequest(**saved) == request

    async def test_a_legacy_request_survives_the_round_trip(self):
        request = SliceRequest(printer_preset_id=1, process_preset_id=2, filament_preset_id=3)
        again = SliceRequest(**plate_type.slice_request_metadata(request)["slice_request"])
        assert again.printer_preset == request.printer_preset
        assert again.filament_presets == request.filament_presets

    async def test_a_reslice_replaces_the_request_it_inherits(self, db_session, root, archive_factory, printer_factory):
        printer = await printer_factory()
        source = await archive_factory(printer.id, extra_data={"slice_request": {"bed_type": COOL}})
        with self._slicer(TEXTURED):
            response = await slice_and_persist_as_archive(
                db_session,
                model_bytes=b"x",
                model_filename="box.3mf",
                request=SliceRequest(**REQUEST),
                source_archive=source,
                current_user_id=None,
            )
        from backend.app.models.archive import PrintArchive

        row = await db_session.get(PrintArchive, response.archive_id)
        assert row.extra_data["slice_request"]["bed_type"] == TEXTURED
        assert response.bed_type == TEXTURED


class TestResliceSource:
    async def get(self, client, printer, **params):
        response = await client.get(f"/api/v1/printers/{printer.id}/plate-reslice", params=params)
        assert response.status_code == 200, response.text
        return response.json()

    async def test_a_remembered_request_can_be_repeated(self, async_client, printer_factory, add_file):
        printer = await printer_factory()
        source = await add_file("box.stl", b"solid box")
        sliced = await add_file(
            "box.gcode.3mf",
            threemf(mesh=False, plates={1: TEXTURED}),
            sliced_from_library_file_id=source.id,
            slice_request=REQUEST,
            bed_type=TEXTURED,
        )
        body = await self.get(async_client, printer, library_file_id=sliced.id)
        assert body["mode"] == "direct"
        assert body["source"] == {"kind": "libraryFile", "id": source.id, "filename": "box.stl"}
        assert body["sliced_for"] == TEXTURED
        # A plate set as a single profile change would otherwise win over the new choice.
        assert body["request"]["process_overrides"] == {"layer_height": "0.2"}

    @pytest.mark.parametrize(
        "metadata",
        [
            {},
            {"sliced_in_browser": True},
            {"slice_request": {**REQUEST, "use_embedded_settings": True}},
            {"slice_request": REQUEST, "used_embedded_settings": True},
        ],
    )
    async def test_otherwise_the_slice_window_opens(self, async_client, printer_factory, add_file, metadata):
        printer = await printer_factory()
        source = await add_file("box.stl", b"solid box")
        sliced = await add_file("box.gcode.3mf", threemf(mesh=False), sliced_from_library_file_id=source.id, **metadata)
        body = await self.get(async_client, printer, library_file_id=sliced.id)
        assert (body["mode"], body["request"]) == ("dialog", None)
        assert body["source"]["id"] == source.id

    async def test_the_model_inside_the_sliced_file_is_the_last_resort(self, async_client, printer_factory, add_file):
        printer = await printer_factory()
        gone = await add_file("gone.stl", None)
        sliced = await add_file(
            "a.gcode.3mf", threemf(mesh=True), sliced_from_library_file_id=gone.id, slice_request=REQUEST
        )
        body = await self.get(async_client, printer, library_file_id=sliced.id)
        assert (body["mode"], body["source"]["id"]) == ("dialog", sliced.id)

        bare = await add_file("b.gcode.3mf", threemf(mesh=False), sliced_from_library_file_id=gone.id)
        body = await self.get(async_client, printer, library_file_id=bare.id)
        assert (body["mode"], body["source"]) == ("none", None)

    async def test_the_running_print_is_found_with_its_own_plate(
        self, async_client, printer_factory, archive_factory, add_file, root
    ):
        printer = await printer_factory(loaded_bed_type=COOL)
        source = await add_file("two.stl", b"solid")
        sliced = await add_file("two.gcode.3mf", b"", sliced_from_library_file_id=source.id, slice_request=REQUEST)
        (root / "run.3mf").write_bytes(threemf(mesh=False, plates={1: TEXTURED, 2: "Engineering Plate"}))
        await archive_factory(
            printer.id,
            file_path="run.3mf",
            status="printing",
            subtask_id="77",
            library_file_id=sliced.id,
            bed_type=TEXTURED,
            print_name="Two",
        )
        state = PrinterState(state="PAUSE", subtask_id="77", gcode_file="/data/Metadata/plate_2.gcode")
        with patch("backend.app.api.routes.plate_type_route.printer_manager.get_status", return_value=state):
            body = await self.get(async_client, printer)
        assert body["is_active_print"] is True
        assert body["name"] == "Two"
        assert body["sliced_for"] == "Engineering Plate"
        assert body["loaded_bed_type"] == COOL
        assert (body["mode"], body["source"]["id"]) == ("direct", source.id)

    async def test_no_print_and_unknown_rows(self, async_client, printer_factory):
        printer = await printer_factory()
        body = await self.get(async_client, printer)
        assert (body["mode"], body["sliced_for"]) == ("none", None)
        base = f"/api/v1/printers/{printer.id}/plate-reslice"
        assert (await async_client.get(base, params={"archive_id": 4711})).status_code == 404
        assert (await async_client.get(base, params={"library_file_id": 4711})).status_code == 404
        assert (await async_client.get("/api/v1/printers/4711/plate-reslice")).status_code == 404


class TestThePlateListNamesThePlate:
    """The print dialog compares this value with the loaded plate, so it has to be there for library files too."""

    async def plates(self, client, url):
        return [plate["bed_type"] for plate in (await client.get(url)).json()["plates"]]

    @staticmethod
    def with_gcode(content: bytes, *plates: int) -> bytes:
        buffer = io.BytesIO(content)
        with zipfile.ZipFile(buffer, "a") as zf:
            for plate in plates:
                zf.writestr(f"Metadata/plate_{plate}.gcode", "; gcode")
        return buffer.getvalue()

    async def test_library_file(self, async_client, add_file):
        content = self.with_gcode(threemf(mesh=False, plates={1: TEXTURED, 2: COOL}), 1, 2)
        row = await add_file("two.gcode.3mf", content, bed_type=TEXTURED)
        assert await self.plates(async_client, f"/api/v1/library/files/{row.id}/plates") == [TEXTURED, COOL]

    async def test_the_project_value_fills_in(self, async_client, add_file, archive_factory, printer_factory, root):
        content = self.with_gcode(threemf(mesh=False), 1)
        row = await add_file("orca.gcode.3mf", content, bed_type=TEXTURED)
        assert await self.plates(async_client, f"/api/v1/library/files/{row.id}/plates") == [TEXTURED]
        printer = await printer_factory()
        archive = await archive_factory(printer.id, file_path="orca.gcode.3mf", bed_type=COOL)
        assert await self.plates(async_client, f"/api/v1/archives/{archive.id}/plates") == [COOL]


class TestTheLoadedPlate:
    async def test_it_can_be_set_and_shows_on_the_printer(self, async_client, printer_factory):
        printer = await printer_factory()
        url = f"/api/v1/printers/{printer.id}/loaded-plate"
        response = await async_client.put(url, json={"bed_type": "Supertack Plate"})
        assert response.json() == {"loaded_bed_type": COOL}
        assert (await async_client.get(f"/api/v1/printers/{printer.id}")).json()["loaded_bed_type"] == COOL
        assert (await async_client.put(url, json={"bed_type": "Glass"})).status_code == 422
        assert (await async_client.put(url, json={"bed_type": None})).json() == {"loaded_bed_type": None}
        assert (await async_client.put("/api/v1/printers/4711/loaded-plate", json={})).status_code == 404

    @pytest.mark.parametrize(("status", "expected"), [("completed", TEXTURED), ("failed", COOL), ("cancelled", COOL)])
    async def test_only_a_finished_print_proves_its_plate(
        self, db_session, printer_factory, archive_factory, root, status, expected
    ):
        from contextlib import asynccontextmanager

        printer = await printer_factory(loaded_bed_type=COOL)
        archive = await archive_factory(printer.id, bed_type=TEXTURED)

        @asynccontextmanager
        async def session():
            yield db_session

        await plate_type.note_print_finished(session, printer.id, archive.id, status)
        await db_session.refresh(printer)
        assert printer.loaded_bed_type == expected


class TestTheNotification:
    async def test_it_names_the_plate_and_forgets_the_wrong_memory(
        self, db_session, async_client, printer_factory, archive_factory, root
    ):
        from backend.app.api.routes.settings import set_setting

        await set_setting(db_session, "notification_language", "de")
        printer = await printer_factory(loaded_bed_type=TEXTURED, serial_number="22E00A000000001")
        await archive_factory(printer.id, status="printing", bed_type=TEXTURED)
        error = HMSError(code="0x8051", attr=0x05008051, module=5, severity=2, full_code="05008051", description="x")
        title, detail = await fault_texts(
            db_session, printer.id, printer.serial_number, PrinterState(state="PAUSE"), error, "System Error"
        )
        assert title == "System"
        assert "Druckplatte stimmt nicht" in detail
        assert TEXTURED in detail
        assert "slice neu" in detail
        await db_session.refresh(printer)
        assert printer.loaded_bed_type is None

    async def test_any_other_fault_stays_as_it_was(self, db_session, async_client):
        error = SimpleNamespace(full_code="05008061", description="No print plate detected.", module=5)
        texts = await fault_texts(db_session, 1, None, PrinterState(), error, "System Error")
        assert texts == ("System Error", "No print plate detected.")


class TestInsightRoutes:
    async def test_fault_texts(self, async_client, printer_factory):
        printer = await printer_factory()
        url = f"/api/v1/printers/{printer.id}/fault-texts"
        body = (await async_client.get(url, params={"lang": "de", "codes": "05008051, ,ffffffff"})).json()
        assert list(body) == ["05008051"]
        assert (await async_client.get(url, params={"lang": "uk", "codes": "05008051"})).json() == {}
        assert (
            await async_client.get("/api/v1/printers/4711/fault-texts", params={"lang": "de", "codes": "x"})
        ).status_code == 404

    async def test_steps(self, async_client, printer_factory):
        printer = await printer_factory()
        body = (await async_client.get(f"/api/v1/printers/{printer.id}/steps")).json()
        assert body["steps"] == []
        assert (await async_client.get("/api/v1/printers/4711/steps")).status_code == 404
