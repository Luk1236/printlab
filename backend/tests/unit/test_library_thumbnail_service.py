"""Unit tests for library_thumbnail_service (STL Pillow fallback, G-code 3D preview, 3MF & sibling matching)."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
import trimesh
from PIL import Image

from backend.app.services.archive import ThreeMFParser
from backend.app.services.library_thumbnail_service import (
    extract_mesh_dimensions_mm,
    extract_or_render_3mf_thumbnail_png,
    file_stem_for_sibling_match,
    render_gcode_preview_png,
    render_stl_pillow_png,
)
from backend.app.utils.gcode_container import build_gcode_3mf


def test_file_stem_for_sibling_match_normalizes_compound_extensions():
    assert file_stem_for_sibling_match("PLaque letter.gcode.3mf") == "plaque letter"
    assert file_stem_for_sibling_match("PLaque letter.stl") == "plaque letter"
    assert file_stem_for_sibling_match("Wasted.GCODE.3MF") == "wasted"
    assert file_stem_for_sibling_match("Wasted.STL") == "wasted"
    assert file_stem_for_sibling_match("model.3mf") == "model"


def test_render_stl_pillow_png_renders_box(tmp_path: Path):
    stl_path = tmp_path / "box.stl"
    trimesh.creation.box().export(stl_path)

    png = render_stl_pillow_png(stl_path, size=192)
    assert png is not None
    with Image.open(io.BytesIO(png)) as img:
        assert img.format == "PNG"
        assert img.size == (192, 192)


@pytest.mark.parametrize(
    "mode_cmd,gcode_body",
    [
        (
            "M83",
            "G1 X0 Y0 Z0.2 F3000\nG1 X20 Y0 E1.2 F1200\nG1 X20 Y20 E1.2\nG1 X0 Y20 E1.2\nG1 X0 Y0 E1.2\n",
        ),
        (
            "M82",
            "G92 E0\nG1 X0 Y0 Z0.2 F3000\nG1 X25 Y0 E1.5 F1200\nG1 X25 Y25 E3.0\nG1 Z0.6 F600\nG1 X0 Y25 E4.5\n",
        ),
    ],
)
def test_render_gcode_preview_png_supports_relative_and_absolute_extrusion(mode_cmd: str, gcode_body: str):
    png = render_gcode_preview_png(f"G21\nG90\n{mode_cmd}\n{gcode_body}", size=160)
    assert png is not None
    with Image.open(io.BytesIO(png)) as img:
        assert img.format == "PNG"
        assert img.size == (160, 160)


def test_render_gcode_preview_png_returns_none_without_extrusion():
    assert render_gcode_preview_png("G28\nG1 X10 Y10 F3000\n", size=128) is None


def test_build_gcode_3mf_embeds_plate_and_small_thumbnails(tmp_path: Path):
    stl_path = tmp_path / "box.stl"
    trimesh.creation.box().export(stl_path)
    png = render_stl_pillow_png(stl_path, size=256)
    assert png is not None

    container = build_gcode_3mf(
        "M83\nG1 X0 Y0 Z0.2\nG1 X10 Y0 E0.5\nG1 X10 Y10 E0.5\n",
        plate_number=1,
        print_time_seconds=600,
        filament_used_g=[{"tool": 0, "used_g": 4.2, "type": "PLA", "color": "#00ae42"}],
        thumbnail_png=png,
    )
    out_3mf = tmp_path / "sliced.gcode.3mf"
    out_3mf.write_bytes(container)

    with zipfile.ZipFile(out_3mf, "r") as zf:
        names = set(zf.namelist())
        assert "Metadata/plate_1.png" in names
        assert "Metadata/plate_1_small.png" in names
        with Image.open(io.BytesIO(zf.read("Metadata/plate_1_small.png"))) as small:
            assert small.size == (128, 128)

    parsed = ThreeMFParser(str(out_3mf)).parse()
    assert parsed.get("_thumbnail_data") == png


def test_extract_or_render_3mf_falls_back_to_gcode_preview_when_no_png(tmp_path: Path):
    container = build_gcode_3mf(
        "M83\nG1 X0 Y0 Z0.2\nG1 X15 Y0 E0.8\nG1 X15 Y15 E0.8\nG1 X0 Y15 Z0.4 E0.8\n",
        plate_number=1,
        thumbnail_png=None,
    )
    path = tmp_path / "browser_only.gcode.3mf"
    path.write_bytes(container)

    rendered = extract_or_render_3mf_thumbnail_png(path, size=192)
    assert rendered is not None
    with Image.open(io.BytesIO(rendered)) as img:
        assert img.format == "PNG"
        assert img.size == (192, 192)


def test_extract_mesh_dimensions_mm_returns_bounding_box(tmp_path: Path):
    stl_path = tmp_path / "block.stl"
    trimesh.creation.box(extents=(30.0, 20.0, 10.0)).export(stl_path)

    dims = extract_mesh_dimensions_mm(stl_path)
    assert dims == {"x": 30.0, "y": 20.0, "z": 10.0}
