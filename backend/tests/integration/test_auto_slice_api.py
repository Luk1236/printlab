"""Auto-Slice: Profile vom letzten Slicen, Anpassung über die Notiz, Druck wartet in der Warteschlange auf einen Klick."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from backend.app.api.routes import auto_slice as route
from backend.app.models.library import LibraryFile
from backend.app.models.print_queue import PrintQueueItem
from backend.app.schemas.slicer import SliceResponse
from backend.app.services import assistant_config, auto_slice

pytestmark = pytest.mark.integration

URL = "/api/v1/auto-slice"
STL = b"solid t\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 10 0 0\nvertex 0 10 0\nendloop\nendfacet\nendsolid t\n"
BASE = {
    "printer_preset": {"source": "local", "id": "1"},
    "process_preset": {"source": "local", "id": "2"},
    "filament_presets": [{"source": "local", "id": "3"}],
    "process_overrides": {"curr_bed_type": "Textured PEI Plate"},
    "plate": 2,
}
PROCESS = {"wall_loops": "2", "sparse_infill_density": "15%", "top_shell_layers": "4", "bottom_shell_layers": "3"}


@pytest.fixture
def root(monkeypatch, tmp_path):
    from backend.app.core.config import settings

    monkeypatch.setattr(settings, "base_dir", tmp_path)
    monkeypatch.setattr(settings, "archive_dir", tmp_path / "archive")
    return tmp_path


@pytest.fixture
def add_file(db_session, root):
    async def add(name: str, content: bytes = b"", **metadata) -> LibraryFile:
        (root / name).write_bytes(content)
        row = LibraryFile(
            filename=name,
            file_path=name,
            file_type=name.split(".", 1)[-1],
            file_size=len(content),
            file_metadata=metadata or None,
        )
        db_session.add(row)
        await db_session.commit()
        return row

    return add


class TestFindBase:
    async def test_newest_slice_for_the_same_model_wins(self, db_session, add_file):
        await add_file("old.gcode.3mf", sliced_for_model="P2S", slice_request={**BASE, "bed_type": "old"})
        await add_file("other.gcode.3mf", sliced_for_model="X1C", slice_request={**BASE, "bed_type": "x1c"})
        await add_file("new.gcode.3mf", sliced_for_model="P2S", slice_request={**BASE, "bed_type": "new"})
        base = await auto_slice.find_base_request(db_session, "P2S")
        assert base["bed_type"] == "new"
        assert "plate" not in base and base["process_overrides"] == BASE["process_overrides"]

    async def test_unusable_requests_are_skipped(self, db_session, add_file):
        await add_file("ok.gcode.3mf", sliced_for_model="P2S", slice_request={**BASE, "bed_type": "ok"})
        await add_file(
            "file-settings.gcode.3mf", sliced_for_model="P2S", slice_request={**BASE, "use_embedded_settings": True}
        )
        await add_file("embedded.gcode.3mf", sliced_for_model="P2S", used_embedded_settings=True, slice_request=BASE)
        await add_file("no-printer.gcode.3mf", sliced_for_model="P2S", slice_request={"process_overrides": {}})
        assert (await auto_slice.find_base_request(db_session, "P2S"))["bed_type"] == "ok"

    async def test_an_earlier_auto_slice_hands_on_its_base_not_its_advice(self, db_session, add_file):
        advised = {**BASE, "process_overrides": {"wall_loops": "5"}}
        await add_file(
            "auto.gcode.3mf", sliced_for_model="P2S", slice_request=advised, auto_slice={"base_request": BASE}
        )
        assert (await auto_slice.find_base_request(db_session, "P2S"))["process_overrides"] == BASE["process_overrides"]

    async def test_nothing_sliced_yet(self, db_session, add_file):
        await add_file("model.stl", STL)
        assert await auto_slice.find_base_request(db_session, "P2S") is None
        assert await auto_slice.find_base_request(db_session, None) is None


class TestAdvice:
    def test_the_notes_raise_the_resolved_profile(self):
        traits = auto_slice.slice_advisor.detect_traits("Wandhalter, trägt 5 kg")
        request, summary = auto_slice.advised_request(BASE, traits, PROCESS)
        assert request["process_overrides"]["wall_loops"] == "5"
        assert request["process_overrides"]["curr_bed_type"] == "Textured PEI Plate"
        assert {s["key"] for s in summary["settings"]} >= {"wall_loops", "sparse_infill_density"}
        assert BASE["process_overrides"] == {"curr_bed_type": "Textured PEI Plate"}  # Vorlage bleibt unverändert

    def test_a_stronger_profile_is_not_weakened(self):
        traits = {"load": "light"}
        request, summary = auto_slice.advised_request(BASE, traits, {**PROCESS, "wall_loops": "4"})
        assert "wall_loops" not in request["process_overrides"]
        assert "wall_loops" not in {s["key"] for s in summary["settings"]}

    def test_without_profile_values_only_known_values_change(self):
        base = {**BASE, "process_overrides": {"wall_loops": "2"}}
        request, summary = auto_slice.advised_request(base, {"load": "heavy"}, None)
        assert request["process_overrides"] == {"wall_loops": "5"}
        assert [s["key"] for s in summary["settings"]] == ["wall_loops"]

    def test_no_notes_keep_the_base(self):
        assert auto_slice.advised_request(BASE, {}, PROCESS) == (BASE, {"traits": [], "settings": []})

    @pytest.mark.parametrize(
        ("values", "nozzle"),
        [({"nozzle_diameter": ["0.6"]}, 0.6), ({}, 0.4), (None, 0.4), ({"nozzle_diameter": "x"}, 0.4)],
    )
    def test_nozzle_from_the_printer_profile(self, values, nozzle):
        assert auto_slice.nozzle_of(values) == nozzle


class TestClassify:
    async def test_without_notes_nothing_is_asked(self):
        with patch.object(auto_slice.assistant_llm, "chat", AsyncMock()) as chat:
            assert await auto_slice.classify("  ", {"enabled": True}) == ({}, "none")
        chat.assert_not_awaited()

    async def test_switched_off_model_uses_the_words(self):
        traits, ai = await auto_slice.classify("trägt 5 kg", {"enabled": False})
        assert traits["load"] == "heavy" and ai == "off"

    async def test_the_model_adds_facts_but_no_preferences(self):
        reply = '{"load": "heavy", "fast": true, "heat": true}'
        with patch.object(auto_slice.assistant_llm, "chat", AsyncMock(return_value=reply)):
            traits, ai = await auto_slice.classify("Akkuschrauber-Halter fürs Auto", {"enabled": True})
        assert ai == "used" and traits.get("load") == "heavy" and traits.get("heat") is True
        assert "fast" not in traits

    async def test_a_load_named_in_the_notes_beats_the_model(self):
        with patch.object(auto_slice.assistant_llm, "chat", AsyncMock(return_value='{"load": "light"}')):
            traits, _ = await auto_slice.classify("Wandhalter, trägt 5 kg", {"enabled": True})
        assert traits["load"] == "heavy"

    async def test_preferences_from_the_words_still_count(self):
        reply = '{"visible": false}'
        with patch.object(auto_slice.assistant_llm, "chat", AsyncMock(return_value=reply)):
            traits, _ = await auto_slice.classify("schnell fertig, nur ein Prototyp", {"enabled": True})
        assert traits.get("fast") is True and "visible" not in traits

    async def test_a_busy_model_is_skipped(self):
        await auto_slice.assistant_llm.LOCK.acquire()
        try:
            traits, ai = await auto_slice.classify("trägt 5 kg", {"enabled": True})
        finally:
            auto_slice.assistant_llm.LOCK.release()
        assert ai == "busy" and traits["load"] == "heavy"

    async def test_a_failing_model_falls_back_to_the_words(self):
        error = auto_slice.assistant_llm.AssistantError("weg")
        with patch.object(auto_slice.assistant_llm, "chat", AsyncMock(side_effect=error)):
            traits, ai = await auto_slice.classify("trägt 5 kg", {"enabled": True})
        assert ai == "failed" and traits["load"] == "heavy"


class TestStart:
    async def test_starts_a_slice_job_with_the_saved_profiles(self, async_client, add_file, printer_factory):
        printer = await printer_factory(model="P2S", name="P2S Werkstatt")
        await add_file("last.gcode.3mf", sliced_for_model="P2S", slice_request=BASE)
        job = SimpleNamespace(id=7, status="pending")
        with patch.object(route, "_enqueue", AsyncMock(return_value=job)) as enqueue:
            resp = await async_client.post(
                URL,
                data={"printer_id": str(printer.id), "notes": " trägt 5 kg "},
                files={"file": ("halter.stl", STL, "model/stl")},
            )
        assert resp.status_code == 202, resp.text
        body = resp.json()
        assert body["job_id"] == 7 and body["status_url"] == "/api/v1/slice-jobs/7"
        kwargs = enqueue.await_args.kwargs
        assert kwargs["printer_id"] == printer.id and kwargs["notes"] == "trägt 5 kg"
        assert kwargs["base"]["printer_preset"] == BASE["printer_preset"] and "plate" not in kwargs["base"]
        assert kwargs["source_id"] == body["library_file_id"]

    async def test_without_a_saved_slice_it_explains_what_to_do(self, async_client, root, printer_factory):
        printer = await printer_factory(model="P2S")
        resp = await async_client.post(URL, data={"printer_id": str(printer.id)}, files={"file": ("a.stl", STL)})
        assert resp.status_code == 409 and "von Hand" in resp.json()["detail"]

    @pytest.mark.parametrize("name", ["a.gcode", "a.gcode.3mf", "a.step", "a.txt"])
    async def test_only_models(self, async_client, root, printer_factory, name):
        printer = await printer_factory(model="P2S")
        resp = await async_client.post(URL, data={"printer_id": str(printer.id)}, files={"file": (name, b"x")})
        assert resp.status_code == 400

    async def test_unknown_printer(self, async_client, root):
        resp = await async_client.post(URL, data={"printer_id": "999", "lang": "en"}, files={"file": ("a.stl", STL)})
        assert resp.status_code == 404 and resp.json()["detail"] == "Printer not found."


class TestSliceAndQueue:
    async def test_slices_with_the_advice_and_queues_for_a_manual_start(
        self, db_session, add_file, printer_factory, root
    ):
        printer = await printer_factory(model="P2S", name="P2S Werkstatt")
        source = await add_file("halter.stl", STL)
        sliced = await add_file("halter.gcode.3mf", b"PK", sliced_for_model="P2S")
        response = SliceResponse(
            library_file_id=sliced.id, name="halter", print_time_seconds=600, filament_used_g=5, filament_used_mm=1000
        )
        values = AsyncMock(
            side_effect=lambda **kw: {"resolved": True, "values": PROCESS if kw["slot"] == "process" else {}}
        )
        with (
            patch("backend.app.api.routes.library_slicing.slice_and_persist", AsyncMock(return_value=response)) as run,
            patch("backend.app.api.routes.slicer_presets.get_preset_values", values),
        ):
            result = await route._slice_and_queue(
                db_session,
                job_id=1,
                source_id=source.id,
                printer_id=printer.id,
                printer_name=printer.name,
                base=auto_slice.clean_base(BASE),
                notes="Wandhalter, trägt 5 kg",
                lang="de",
                user_id=None,
            )
        request = run.await_args.kwargs["request"]
        assert request.process_overrides["wall_loops"] == "5"
        assert request.plate is None
        meta = run.await_args.kwargs["extra_metadata"]
        assert meta["auto_slice"]["base_request"] == auto_slice.clean_base(BASE)
        assert meta["auto_slice"]["printer_id"] == printer.id and meta["sliced_from_library_file_id"] == source.id

        item = (await db_session.execute(select(PrintQueueItem))).scalar_one()
        assert item.id == result["queue_item_id"] and item.printer_id == printer.id
        assert item.library_file_id == sliced.id and item.manual_start is True
        assert result["printer_name"] == "P2S Werkstatt" and result["ai"] == "off"
        assert "wall_loops" in {s["key"] for s in result["advice"]["settings"]}

    async def test_without_notes_no_profile_lookup_and_no_model(self, db_session, add_file, printer_factory, root):
        printer = await printer_factory(model="P2S")
        source = await add_file("teil.stl", STL)
        sliced = await add_file("teil.gcode.3mf", b"PK")
        response = SliceResponse(
            library_file_id=sliced.id, name="teil", print_time_seconds=1, filament_used_g=1, filament_used_mm=1
        )
        assistant_config.write(root, {"enabled": True})
        with (
            patch("backend.app.api.routes.library_slicing.slice_and_persist", AsyncMock(return_value=response)) as run,
            patch("backend.app.api.routes.slicer_presets.get_preset_values", AsyncMock()) as values,
            patch.object(auto_slice.assistant_llm, "chat", AsyncMock()) as chat,
        ):
            result = await route._slice_and_queue(
                db_session,
                job_id=1,
                source_id=source.id,
                printer_id=printer.id,
                printer_name=printer.name,
                base=auto_slice.clean_base(BASE),
                notes="",
                lang="de",
                user_id=None,
            )
        values.assert_not_awaited()
        chat.assert_not_awaited()
        assert run.await_args.kwargs["request"].process_overrides == BASE["process_overrides"]
        assert result["ai"] == "none" and result["advice"] == {"traits": [], "settings": []}


class TestEnqueue:
    async def test_the_job_runs_slice_and_queue_with_everything_it_needs(self):
        import asyncio

        done = asyncio.Event()

        async def fake(db, **kwargs):
            done.set()
            return {"library_file_id": 1, "queue_item_id": 2, **{k: kwargs[k] for k in ("printer_id", "notes", "lang")}}

        with patch.object(route, "_slice_and_queue", side_effect=fake) as run:
            job = await route._enqueue(
                source_id=5,
                source_name="halter.stl",
                printer_id=3,
                printer_name="P2S",
                base=BASE,
                notes="trägt 5 kg",
                lang="de",
                user_id=None,
            )
            await asyncio.wait_for(done.wait(), 5)
        assert job.kind == "library_file" and job.source_id == 5 and job.source_name == "halter.stl"
        kwargs = run.call_args.kwargs
        assert kwargs["job_id"] == job.id and kwargs["base"] is BASE and kwargs["printer_name"] == "P2S"
