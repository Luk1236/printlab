"""Der Slicer muss die gewählten Einstellungen benutzen oder klar sagen, warum das nicht geht."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest

from backend.app import pc_slicer
from backend.app.api.routes.library_slicing import _slicer_rejection_message
from backend.app.services import builtin_slicer, slicer_cli
from backend.app.services.builtin_slicer import list_bundled_profiles, slice_model_builtin
from backend.app.services.slicer_api import _format_sidecar_error
from backend.app.services.slicer_cli import (
    PROCESS_ALIASES,
    SliceOutput,
    SlicerCliError,
    SlicerRejectedError,
    slice_file,
)

pytestmark = pytest.mark.unit

P2S = "Bambu Lab P2S 0.4 nozzle"
MODEL = b"<model><triangles><triangle v1='0' v2='1' v3='2'/></triangles></model>"


def _stub(name: str, kind: str, **values) -> str:
    return json.dumps({"name": name, "inherits": name, "from": "system", "type": kind, **values})


def _write_3mf(path: Path, *, model: bytes = MODEL, plates: tuple[int, ...] = ()) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("3D/3dmodel.model", model)
        for n in plates:
            zf.writestr(f"Metadata/plate_{n}.gcode", f"; ALT {n}\n")
            zf.writestr(f"Metadata/plate_{n}.gcode.md5", "X")
    return path


@pytest.fixture
def fake_cli(tmp_path, monkeypatch):
    """Nachgestelltes OrcaSlicer mit kleinem Profilordner; ``state.results`` steuert die Läufe der Reihe nach."""
    root = tmp_path / "BBL"
    for cat in ("machine", "process", "filament"):
        (root / cat).mkdir(parents=True)

    def add(cat: str, name: str, **values) -> None:
        (root / cat / f"{name}.json").write_text(json.dumps({"name": name, "type": cat, **values}), encoding="utf-8")

    add("machine", "Bambu Lab P1S 0.4 nozzle", printer_model="Bambu Lab P1S", machine_start_gcode="G28")
    add("machine", P2S, printer_model="Bambu Lab P2S", machine_start_gcode="G28")
    add("process", "0.20mm Standard @BBL X1C", layer_height="0.2", wall_loops="2", sparse_infill_density="15%")
    for base in {base for base, _values in PROCESS_ALIASES.values()}:
        add("process", base, layer_height="9", wall_loops="9", sparse_infill_density="9%", marker=base)

    program = tmp_path / "orca-slicer.exe"
    program.write_bytes(b"stub")
    monkeypatch.setattr(slicer_cli, "program_path", lambda: str(program))
    monkeypatch.setattr(slicer_cli, "_find_bbl_profiles_root", lambda: root)

    state = SimpleNamespace(calls=[], results=[])

    def fake_run(cmd, **_kwargs):
        out = Path(cmd[cmd.index("--outputdir") + 1])
        call = {"cmd": cmd}
        for part in ("machine", "process"):
            if (out / f"{part}.json").is_file():
                call[part] = json.loads((out / f"{part}.json").read_text(encoding="utf-8"))
        state.calls.append(call)
        code, stderr, error_string, plates = state.results.pop(0) if state.results else (0, "", "", (1,))
        if error_string:
            (out / "result.json").write_text(json.dumps({"error_string": error_string}), encoding="utf-8")
        for n in plates:
            (out / f"plate_{n}.gcode").write_text("G28\n", encoding="utf-8")
        return SimpleNamespace(returncode=code, stderr=stderr, stdout="")

    monkeypatch.setattr(slicer_cli.subprocess, "run", fake_run)
    return state


class TestProfiles:
    @pytest.mark.parametrize("name", sorted(PROCESS_ALIASES))
    def test_offered_process_profile_reaches_the_slicer_with_its_values(self, fake_cli, tmp_path, name):
        offered = next(p for p in list_bundled_profiles()["process"] if p["name"] == name)
        source = _write_3mf(tmp_path / "m.3mf")

        slice_file(source, "out.gcode.3mf", _stub(P2S, "machine"), _stub(name, "process"))

        sent = fake_cli.calls[0]["process"]
        assert sent["marker"] == PROCESS_ALIASES[name][0]
        for key in ("layer_height", "wall_loops", "sparse_infill_density"):
            assert sent[key] == offered[key]

    def test_users_own_value_beats_the_alias(self, fake_cli, tmp_path):
        source = _write_3mf(tmp_path / "m.3mf")
        slice_file(source, "o.3mf", _stub(P2S, "machine"), _stub("0.12mm Fine @BBL P2S", "process", wall_loops="7"))
        assert fake_cli.calls[0]["process"]["wall_loops"] == "7"

    def test_own_preset_is_built_on_its_parent(self, fake_cli, tmp_path):
        """Eigenes Preset mit eigenem Namen: Basis ist das Elternprofil, nicht P1S bzw. 0,20 mm Standard."""
        machine = json.dumps({"name": "Mein P2S", "inherits": P2S, "from": "User"})
        delta = {f"key_{i}": "1" for i in range(12)}
        process = json.dumps({"name": "Meins", "inherits": "0.12mm Fine @BBL P2S", "from": "User", **delta})

        slice_file(_write_3mf(tmp_path / "m.3mf"), "o.3mf", machine, process)

        call = fake_cli.calls[0]
        assert call["machine"]["printer_model"] == "Bambu Lab P2S"
        assert call["process"]["layer_height"] == "0.12"
        assert call["process"]["key_3"] == "1"

    @pytest.mark.parametrize(("printer", "process"), [("Gibt es nicht", None), (P2S, "Gibt es nicht")])
    def test_unknown_profile_is_refused(self, fake_cli, tmp_path, printer, process):
        with pytest.raises(SlicerRejectedError, match="Gibt es nicht"):
            slice_file(
                _write_3mf(tmp_path / "m.3mf"),
                "o.3mf",
                _stub(printer, "machine"),
                _stub(process or "0.12mm Fine @BBL P2S", "process"),
            )
        assert fake_cli.calls == []


@pytest.mark.parametrize(("name", "allowed"), [("m.3mf", True), ("m.stl", False)])
def test_3mf_from_a_newer_bambu_studio_is_allowed(tmp_path, name, allowed):
    cmd = slicer_cli.build_command("orca", tmp_path / name, tmp_path)
    assert ("--allow-newer-file" in cmd) is allowed
    assert cmd[-1] == str(tmp_path / name)


class TestReslice:
    def _run(self, source: Path, **kwargs):
        seen: dict = {}

        def fake_slice(source, **_kw):
            with zipfile.ZipFile(source) as zf:
                seen["names"] = zf.namelist()
            return SliceOutput(b"NEU", 1, 1.0)

        with (
            patch.object(builtin_slicer, "find_existing_slicer", return_value="/usr/bin/orca"),
            patch.object(builtin_slicer, "slice_file", fake_slice),
            # Der Sidecar reicht seine eigene Referenz durch, sobald er importiert ist.
            patch.object(pc_slicer, "slice_file", fake_slice),
        ):
            return slice_model_builtin(source, "o.gcode.3mf", **kwargs), seen

    def test_settings_trigger_a_real_reslice_without_old_gcode(self, tmp_path):
        source = _write_3mf(tmp_path / "alt.gcode.3mf", plates=(1, 2))
        result, seen = self._run(source, process_json='{"wall_loops": "5"}', plate=1)
        assert result.content == b"NEU"
        assert seen["names"] == ["3D/3dmodel.model"]

    def test_without_settings_the_finished_gcode_is_kept(self, tmp_path):
        source = _write_3mf(tmp_path / "alt.gcode.3mf", plates=(1,))
        result, seen = self._run(source, plate=1)
        assert result.content == source.read_bytes()
        assert seen == {}

    def test_missing_plate_is_not_replaced_by_plate_one(self, tmp_path):
        result, _seen = self._run(_write_3mf(tmp_path / "alt.gcode.3mf", plates=(1,)), plate=2)
        assert result.content == b"NEU"

    def test_gcode_only_file_is_refused_with_a_clear_reason(self, tmp_path):
        source = _write_3mf(tmp_path / "alt.gcode.3mf", model=b"<model><build/></model>", plates=(1,))
        with pytest.raises(SlicerRejectedError, match="kein 3D-Modell"):
            self._run(source, process_json='{"wall_loops": "5"}')


class TestErrors:
    ARGS = (_stub(P2S, "machine"), _stub("0.12mm Fine @BBL P2S", "process"))

    # Linux: 256-51, Windows: 2**32-51, beides ist -51.
    @pytest.mark.parametrize("code", [205, 2**32 - 51])
    def test_rejection_keeps_the_first_reason_and_never_drops_the_profiles(self, fake_cli, tmp_path, code):
        fake_cli.results = [(code, "Too small line width", "", ()), (1, "anderer Fehler", "", ())]
        with pytest.raises(SlicerRejectedError, match="Too small line width"):
            slice_file(_write_3mf(tmp_path / "m.3mf"), "o.3mf", *self.ARGS, plate=1)
        assert all("--load-settings" in call["cmd"] for call in fake_cli.calls)

    def test_result_json_reason_beats_the_generic_console_line(self, fake_cli, tmp_path):
        fake_cli.results = [(206, "run found error, return -50, exit...", "Objekt zu groß", ())]
        with pytest.raises(SlicerRejectedError, match="Objekt zu groß"):
            slice_file(_write_3mf(tmp_path / "m.3mf"), "o.3mf", *self.ARGS)

    def test_crash_is_not_a_rejection(self, fake_cli, tmp_path):
        fake_cli.results = [(139, "", "", ())]
        with pytest.raises(SlicerCliError) as err:
            slice_file(_write_3mf(tmp_path / "m.3mf"), "o.3mf", *self.ARGS)
        assert not isinstance(err.value, SlicerRejectedError)

    def test_wrong_plate_is_not_delivered(self, fake_cli, tmp_path):
        fake_cli.results = [(0, "", "", ()), (0, "", "", (1,))]
        with pytest.raises(SlicerRejectedError, match="Platte 2 gibt es"):
            slice_file(_write_3mf(tmp_path / "m.3mf"), "o.3mf", *self.ARGS, plate=2)

    def test_too_big_model_gets_a_readable_reason(self, fake_cli, tmp_path):
        fake_cli.results = [(206, "run found error, return -50, exit...", "", ())]
        with pytest.raises(SlicerRejectedError, match="passt nicht auf die Druckplatte"):
            slice_file(_write_3mf(tmp_path / "m.3mf"), "o.3mf", *self.ARGS)

    def test_reason_survives_the_way_to_the_user(self):
        """pc_slicer antwortet mit ``detail``; die Route muss daraus genau den Grund ablesen."""
        response = httpx.Response(500, json={"detail": str(SlicerRejectedError("Platte zu klein"))})
        text = f"Slicer CLI failed (500): {_format_sidecar_error(response)}"
        assert _slicer_rejection_message(text) == "Platte zu klein"


def test_bundled_process_profiles_exist_in_the_installed_slicer():
    root = slicer_cli._find_bbl_profiles_root()
    if root is None:
        pytest.skip("BBL-Profile sind hier nicht installiert")
    for name, (base, _values) in PROCESS_ALIASES.items():
        assert (root / "process" / f"{base}.json").is_file(), name


def test_sliced_file_is_a_valid_zip(fake_cli, tmp_path):
    out = slice_file(_write_3mf(tmp_path / "m.3mf"), "o.3mf", *TestErrors.ARGS)
    assert zipfile.is_zipfile(io.BytesIO(out.content))
