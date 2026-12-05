"""Regression tests for start G-code, BBL profile inheritance, 3MF packaging, and browser slice validation."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest

from backend.app.services.archive import ThreeMFParser
from backend.app.services.builtin_slicer import resolve_profile_values
from backend.app.services.slice_output_check import (
    analyze_gcode_preflight,
    browser_gcode_missing_start_gcode,
    start_gcode_is_missing,
)
from backend.app.services.slicer_cli import (
    _find_bbl_profiles_root,
    _package_gcode_3mf,
    get_default_machine_json,
    resolve_bbl_profile,
    slice_file,
)
from backend.app.utils.gcode_container import build_gcode_3mf

pytestmark = pytest.mark.unit


class TestBblProfileInheritance:
    def test_all_p2s_and_common_nozzles_inherit_full_start_gcode(self):
        if _find_bbl_profiles_root() is None:
            pytest.skip("data/slicer BBL profiles not installed on this runner")

        for name in (
            "Bambu Lab P2S 0.2 nozzle",
            "Bambu Lab P2S 0.4 nozzle",
            "Bambu Lab P2S 0.6 nozzle",
            "Bambu Lab P2S 0.8 nozzle",
            "Bambu Lab P1S 0.4 nozzle",
            "Bambu Lab X1 Carbon 0.4 nozzle",
            "Bambu Lab A1 0.4 nozzle",
            "Bambu Lab H2D 0.4 nozzle",
        ):
            resolved = resolve_bbl_profile("machine", name)
            sg = str(resolved.get("machine_start_gcode") or "")
            eg = str(resolved.get("machine_end_gcode") or "")
            assert sg, f"{name} missing machine_start_gcode"
            assert "M620" in sg, f"{name} missing M620 filament load"
            assert "M621" in sg, f"{name} missing M621 filament load"
            assert "G28" in sg, f"{name} missing G28 homing"
            assert "gcode_claim_action" in sg, f"{name} missing gcode_claim_action"
            assert eg, f"{name} missing machine_end_gcode"
            assert resolved.get("inherits") != resolved.get("name"), f"{name} self-inherited"

            # Verify get_default_machine_json also preserves full start G-code
            default_cfg = json.loads(get_default_machine_json(name))
            assert "M620" in str(default_cfg.get("machine_start_gcode") or "")

    def test_builtin_resolve_profile_values_returns_full_machine_start_gcode(self):
        if _find_bbl_profiles_root() is None:
            pytest.skip("data/slicer BBL profiles not installed on this runner")

        resolved = resolve_profile_values("machine", {"inherits": "Bambu Lab P2S 0.2 nozzle", "from": "system"})
        assert "M620" in str(resolved.get("machine_start_gcode") or "")
        assert resolved.get("inherits") != "Bambu Lab P2S 0.2 nozzle"

    def test_filament_nozzle_suffix_fallback_resolves_p2s_petg_and_pla(self):
        if _find_bbl_profiles_root() is None:
            pytest.skip("data/slicer BBL profiles not installed on this runner")

        petg = resolve_bbl_profile("filament", "Bambu PETG Basic @BBL P2S", nozzle_diameter="0.4")
        assert petg.get("nozzle_temperature"), "PETG P2S missing nozzle_temperature"
        assert petg.get("filament_type") == ["PETG"]
        assert petg.get("inherits") != petg.get("name")

        pla = resolve_bbl_profile("filament", "Bambu PLA Basic @BBL P2S 0.4 nozzle", nozzle_diameter="0.4")
        assert pla.get("nozzle_temperature"), "PLA P2S 0.4 nozzle missing nozzle_temperature"
        assert pla.get("filament_type") == ["PLA"]
        assert pla.get("inherits") != pla.get("name")


class TestPcSlicerPackagingAndStubs:
    def test_package_gcode_3mf_writes_uppercase_md5_project_settings_and_real_filament(self, tmp_path: Path):
        src_stl = tmp_path / "part.stl"
        src_stl.write_text("solid s\nendsolid s\n", encoding="utf-8")

        real_gcode = (
            "; generated\n"
            "; filament_type = PETG\n"
            "; filament_colour = #FF5500\n"
            "M1002 gcode_claim_action : 1\n"
            "M620 M\nM620 S0A\nM621 S0A\nG28\n"
            ";LAYER_CHANGE\n;Z:0.2\nG1 X10 Y10 E0.5\n"
        )
        (tmp_path / "plate_1.gcode").write_bytes(real_gcode.encode("utf-8"))
        (tmp_path / "result.json").write_text(
            json.dumps({"sliced_plates": [{"total_predication": 600, "filaments": [{"total_used_g": 14.5}]}]}),
            encoding="utf-8",
        )
        out_3mf = tmp_path / "out.gcode.3mf"
        sec, grams = _package_gcode_3mf(
            src_stl,
            tmp_path,
            out_3mf,
            plate=1,
            machine_meta={"printer_model": "Bambu Lab P2S", "nozzle_diameter": ["0.4"]},
            process_meta={"curr_bed_type": "Textured PEI Plate"},
            filament_metas=[{"filament_type": ["PETG"], "filament_colour": ["#FF5500"]}],
        )
        assert sec == 600
        assert grams == pytest.approx(14.5)

        raw_bytes = out_3mf.read_bytes()
        assert not start_gcode_is_missing(raw_bytes, export_3mf=True)

        with zipfile.ZipFile(out_3mf, "r") as zf:
            names = zf.namelist()
            assert "Metadata/project_settings.config" in names
            md5_text = zf.read("Metadata/plate_1.gcode.md5").decode("ascii")
            expected_md5 = hashlib.md5(real_gcode.encode("utf-8"), usedforsecurity=False).hexdigest().upper()
            assert md5_text == expected_md5
            slice_info = zf.read("Metadata/slice_info.config").decode("utf-8")
            assert 'type="PETG"' in slice_info
            assert 'color="#FF5500"' in slice_info
            assert 'curr_bed_type" value="Textured PEI Plate"' in slice_info

        parsed = ThreeMFParser(str(out_3mf)).parse()
        assert parsed.get("sliced_for_model") == "P2S"
        assert parsed.get("filament_type") == "PETG"
        assert parsed.get("filament_color") == "#FF5500"

    def test_slice_file_preserves_4key_filament_stubs_and_avoids_self_inheritance(self, tmp_path: Path, monkeypatch):
        from backend.app.services import slicer_cli

        fake_prog = tmp_path / "orca-slicer.exe"
        fake_prog.write_bytes(b"stub")
        src_stl = tmp_path / "cube.stl"
        src_stl.write_text("solid s\nendsolid s\n", encoding="utf-8")

        bbl_root = tmp_path / "bbl_profiles"
        (bbl_root / "machine").mkdir(parents=True, exist_ok=True)
        (bbl_root / "process").mkdir(parents=True, exist_ok=True)
        (bbl_root / "filament").mkdir(parents=True, exist_ok=True)
        (bbl_root / "machine" / "Bambu Lab P2S 0.2 nozzle.json").write_text(
            json.dumps(
                {
                    "name": "Bambu Lab P2S 0.2 nozzle",
                    "type": "machine",
                    "from": "system",
                    "setting_id": "GM002",
                    "nozzle_diameter": ["0.2"],
                    "machine_start_gcode": "M1002 gcode_claim_action : 1\nM620 M\nG28\n",
                }
            ),
            encoding="utf-8",
        )
        (bbl_root / "process" / "0.20mm Standard @BBL P2S.json").write_text(
            json.dumps(
                {"name": "0.20mm Standard @BBL P2S", "type": "process", "from": "system", "layer_height": "0.2"}
            ),
            encoding="utf-8",
        )
        (bbl_root / "filament" / "Bambu PLA Basic @BBL P2S.json").write_text(
            json.dumps(
                {
                    "name": "Bambu PLA Basic @BBL P2S",
                    "type": "filament",
                    "from": "system",
                    "filament_id": "GFL99",
                    "nozzle_temperature": ["220"],
                }
            ),
            encoding="utf-8",
        )

        monkeypatch.setattr(slicer_cli, "program_path", lambda: str(fake_prog))
        monkeypatch.setattr(slicer_cli, "_find_bbl_profiles_root", lambda: bbl_root)
        captured: dict = {}

        def fake_run(cmd, **kwargs):
            out_dir = Path(cmd[cmd.index("--outputdir") + 1])
            captured["cmd"] = cmd
            captured["machine"] = json.loads((out_dir / "machine.json").read_text(encoding="utf-8"))
            captured["filament"] = json.loads((out_dir / "filament_1.json").read_text(encoding="utf-8"))
            (out_dir / "plate_1.gcode").write_text(
                "M1002 gcode_claim_action : 1\nM620 M\nM621 S0A\nG28\n;LAYER_CHANGE\nG1 X1 Y1 E0.1\n",
                encoding="utf-8",
            )

            class _R:
                returncode = 0
                stderr = ""
                stdout = ""

            return _R()

        monkeypatch.setattr(slicer_cli.subprocess, "run", fake_run)

        printer_stub = json.dumps(
            {
                "name": "Bambu Lab P2S 0.2 nozzle",
                "inherits": "Bambu Lab P2S 0.2 nozzle",
                "from": "system",
                "type": "machine",
            }
        )
        process_stub = json.dumps(
            {
                "name": "0.20mm Standard @BBL P2S",
                "inherits": "0.20mm Standard @BBL P2S",
                "from": "system",
                "type": "process",
            }
        )
        filament_stub = json.dumps(
            {
                "name": "Bambu PLA Basic @BBL P2S",
                "inherits": "Bambu PLA Basic @BBL P2S",
                "from": "system",
                "type": "filament",
            }
        )

        out = slice_file(src_stl, "cube.gcode.3mf", printer_stub, process_stub, [filament_stub])
        if _find_bbl_profiles_root() is not None:
            assert "--load-filaments" in captured["cmd"]
            assert captured["filament"].get("name") == "Bambu PLA Basic @BBL P2S"
            assert captured["filament"].get("inherits") != captured["filament"].get("name")
        assert captured["machine"].get("inherits") != captured["machine"].get("name")
        assert not start_gcode_is_missing(out.content, export_3mf=True)

    def test_slice_file_omits_unresolvable_filament_stub_from_cli_but_keeps_metadata(self, tmp_path: Path, monkeypatch):
        from backend.app.services import slicer_cli

        fake_prog = tmp_path / "orca-slicer.exe"
        fake_prog.write_bytes(b"stub")
        src_stl = tmp_path / "cube.stl"
        src_stl.write_text("solid s\nendsolid s\n", encoding="utf-8")

        monkeypatch.setattr(slicer_cli, "program_path", lambda: str(fake_prog))
        monkeypatch.setattr(slicer_cli, "_find_bbl_profiles_root", lambda: None)
        captured: dict = {}

        def fake_run(cmd, **kwargs):
            out_dir = Path(cmd[cmd.index("--outputdir") + 1])
            captured["cmd"] = cmd
            (out_dir / "plate_1.gcode").write_text(
                "M1002 gcode_claim_action : 1\nM620 M\nM621 S0A\nG28\n;LAYER_CHANGE\nG1 X1 Y1 E0.1\n",
                encoding="utf-8",
            )

            class _R:
                returncode = 0
                stderr = ""
                stdout = ""

            return _R()

        monkeypatch.setattr(slicer_cli.subprocess, "run", fake_run)

        filament_stub = json.dumps(
            {
                "name": "Missing Custom Filament @BBL P2S",
                "inherits": "Missing Custom Filament @BBL P2S",
                "from": "system",
                "type": "filament",
                "filament_type": ["PETG"],
                "filament_colour": ["#1188FF"],
            }
        )
        out = slice_file(src_stl, "cube.gcode.3mf", None, None, [filament_stub])
        assert "--load-filaments" not in captured["cmd"]

        with zipfile.ZipFile(io.BytesIO(out.content), "r") as zf:
            slice_info = zf.read("Metadata/slice_info.config").decode("utf-8")
            assert 'type="PETG"' in slice_info
            assert 'color="#1188FF"' in slice_info

    def test_slice_file_picks_supported_bed_type_when_unset_and_preserves_explicit(self, tmp_path: Path, monkeypatch):
        from backend.app.services import slicer_cli

        fake_prog = tmp_path / "orca-slicer.exe"
        fake_prog.write_bytes(b"stub")
        src_stl = tmp_path / "cube.stl"
        src_stl.write_text("solid s\nendsolid s\n", encoding="utf-8")

        monkeypatch.setattr(slicer_cli, "program_path", lambda: str(fake_prog))
        seen_processes: list[dict] = []

        def fake_run(cmd, **kwargs):
            out_dir = Path(cmd[cmd.index("--outputdir") + 1])
            seen_processes.append(json.loads((out_dir / "process.json").read_text(encoding="utf-8")))
            (out_dir / "plate_1.gcode").write_text(
                "M1002 gcode_claim_action : 1\nM620 M\nM621 S0A\nG28\n;LAYER_CHANGE\nG1 X1 Y1 E0.1\n",
                encoding="utf-8",
            )

            class _R:
                returncode = 0
                stderr = ""
                stdout = ""

            return _R()

        monkeypatch.setattr(slicer_cli.subprocess, "run", fake_run)

        petg_full = json.dumps(
            {
                "name": "PETG Custom",
                "type": "filament",
                "from": "system",
                "filament_type": ["PETG"],
                "filament_colour": ["#1188FF"],
                "nozzle_temperature": ["255"],
                "cool_plate_temp": ["0"],
                "textured_plate_temp": ["70"],
            }
        )
        proc_unset = json.dumps({"name": "P2S Process", "type": "process", "from": "system"})
        printer_stub = json.dumps({"name": "Bambu Lab P2S 0.4 nozzle", "type": "machine", "from": "system"})
        out1 = slice_file(src_stl, "cube.gcode.3mf", printer_stub, proc_unset, [petg_full])
        assert seen_processes[-1].get("curr_bed_type") == "Textured PEI Plate"
        with zipfile.ZipFile(io.BytesIO(out1.content), "r") as zf:
            assert 'curr_bed_type" value="Textured PEI Plate"' in zf.read("Metadata/slice_info.config").decode("utf-8")

        proc_explicit = json.dumps(
            {
                "name": "P2S Process",
                "type": "process",
                "from": "system",
                "curr_bed_type": "High Temp Plate",
                "layer_height": "0.2",
                "wall_loops": "2",
                "sparse_infill_density": "15%",
                "initial_layer_print_height": "0.2",
                "top_shell_layers": "3",
                "bottom_shell_layers": "3",
                "enable_support": "0",
                "brim_type": "no_brim",
                "seam_position": "aligned",
            }
        )
        out2 = slice_file(src_stl, "cube.gcode.3mf", printer_stub, proc_explicit, [petg_full])
        assert seen_processes[-1].get("curr_bed_type") == "High Temp Plate"
        with zipfile.ZipFile(io.BytesIO(out2.content), "r") as zf:
            assert 'curr_bed_type" value="High Temp Plate"' in zf.read("Metadata/slice_info.config").decode("utf-8")


class TestBrowserGcodeGuardsAndContainer:
    def test_browser_gcode_guard_rejects_broken_minikernel_preamble(self):
        broken = (
            "; OrcaSlicer RE mini-kernel (Track C stage 6) — NOT full libslic3r\n"
            "M140 S45\nM104 S200\nG21\nG90\nM83\n"
            "; (no G28 homing — mini-kernel preamble)\nG92 E0\n"
        )
        err = browser_gcode_missing_start_gcode(broken, printer_model=None)
        assert err is not None
        assert "G28" in err

    def test_browser_gcode_guard_rejects_bambu_without_m620_or_claim_action(self):
        partial = "G28\nM104 S220\nM140 S55\nG1 X10 Y10 E0.5\n"
        err = browser_gcode_missing_start_gcode(partial, printer_model="Bambu Lab P2S 0.4 nozzle")
        assert err is not None
        assert "M620" in err
        assert "gcode_claim_action" in err

    def test_browser_gcode_guard_accepts_full_bambu_start_gcode(self):
        good = "M1002 gcode_claim_action : 1\nG28\nM620 M\nM620 S0A\nM621 S0A\n; LAYER 0 Z0.200\nG1 X10 Y10 E0.5\n"
        assert browser_gcode_missing_start_gcode(good, printer_model="Bambu Lab P2S 0.4 nozzle") is None

    def test_build_gcode_3mf_with_printer_model_populates_project_settings_and_catches_bad_gcode(self, tmp_path: Path):
        broken_container = build_gcode_3mf(
            "M140 S45\nM104 S200\n; (no G28 homing — mini-kernel preamble)\nG1 X1 Y1 E0.1\n",
            plate_number=1,
            print_time_seconds=90,
            filament_used_g=[{"tool": 0, "used_g": 2.0, "type": "PETG", "color": "#112233"}],
            bed_type="Textured PEI Plate",
            printer_model="Bambu Lab P2S 0.4 nozzle",
            nozzle_diameter=0.4,
        )
        assert start_gcode_is_missing(broken_container, export_3mf=True)

        good_container = build_gcode_3mf(
            "M1002 gcode_claim_action : 1\nG28\nM620 S0A\nM621 S0A\n; LAYER 0 Z0.200\nG1 X1 Y1 E0.1\n",
            plate_number=1,
            print_time_seconds=90,
            filament_used_g=[{"tool": 0, "used_g": 2.0, "type": "PETG", "color": "#112233"}],
            bed_type="Textured PEI Plate",
            printer_model="Bambu Lab P2S 0.4 nozzle",
            nozzle_diameter=0.4,
        )
        assert not start_gcode_is_missing(good_container, export_3mf=True)

        p = tmp_path / "good.gcode.3mf"
        p.write_bytes(good_container)
        parsed = ThreeMFParser(str(p)).parse()
        assert parsed.get("sliced_for_model") == "P2S"
        assert parsed.get("filament_type") == "PETG"
        assert parsed.get("filament_color") == "#112233"

    def test_analyze_gcode_preflight_reports_temps_and_safety_flags(self):
        good = (
            "; filament_type = PETG\n"
            "; curr_bed_type = Textured PEI Plate\n"
            "M1002 gcode_claim_action : 1\n"
            "M140 S70\nM109 S250\nM620 S0A\nG28\nG1 X5 Y5 E0.2\n"
            "M400\nM104 S0\nM140 S0\nM84\n"
        )
        ok = analyze_gcode_preflight(good, printer_model="Bambu Lab P2S 0.4 nozzle")
        assert ok["status"] == "ok"
        assert ok["nozzle_temp_c"] == 250
        assert ok["bed_temp_c"] == 70
        assert ok["has_g28"] is True
        assert ok["has_m620"] is True
        assert ok["has_end_gcode"] is True
        assert ok["issues"] == []

        broken = analyze_gcode_preflight("; (no G28 homing — mini-kernel preamble)\nG1 X1 Y1", printer_model="P2S")
        assert broken["status"] == "error"
        assert broken["nozzle_temp_c"] is None

    @pytest.mark.asyncio
    async def test_catalog_profile_endpoint_resolves_bambu_printers_and_petg(self):
        from backend.app.api.routes.slicer_presets import get_slicer_catalog_profile

        if _find_bbl_profiles_root() is None:
            pytest.skip("data/slicer BBL profiles not installed on this runner")

        for printer in (
            "Bambu Lab P2S 0.4 nozzle",
            "Bambu Lab P1S 0.4 nozzle",
            "Bambu Lab X1C",
            "Bambu Lab A1 0.4 nozzle",
        ):
            res = await get_slicer_catalog_profile(slot="printer", name=printer, nozzle="0.4", _=None)
            assert res["found"] is True, f"{printer} not found"
            assert "M620" in str(res["values"].get("machine_start_gcode") or "")

        fil = await get_slicer_catalog_profile(slot="filament", name="Bambu PETG Basic @BBL P2S", nozzle="0.4", _=None)
        assert fil["found"] is True
        assert fil["values"].get("filament_type") == ["PETG"]
