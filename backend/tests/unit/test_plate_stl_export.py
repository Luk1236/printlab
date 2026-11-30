"""Unit tests for single-plate STL extraction from multi-plate 3MF archives."""

from __future__ import annotations

import io
import zipfile

import numpy as np
import pytest
import trimesh

from backend.app.services.plate_stl_export import extract_plate_stl_bytes


def _box_model_xml(obj_id: int, size_xyz: tuple[float, float, float]) -> str:
    dx, dy, dz = size_xyz
    mesh = trimesh.creation.box(extents=(dx, dy, dz))
    v_lines = "\n".join(f'<vertex x="{v[0]:.4f}" y="{v[1]:.4f}" z="{v[2]:.4f}" />' for v in mesh.vertices)
    t_lines = "\n".join(f'<triangle v1="{f[0]}" v2="{f[1]}" v3="{f[2]}" />' for f in mesh.faces)
    return (
        f'<object id="{obj_id}" type="model">'
        f"<mesh><vertices>{v_lines}</vertices><triangles>{t_lines}</triangles></mesh>"
        f"</object>"
    )


def _two_plate_3mf() -> bytes:
    model_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<model unit="millimeter" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
        "<resources>"
        f"{_box_model_xml(1, (10.0, 20.0, 5.0))}"
        f"{_box_model_xml(2, (40.0, 12.0, 18.0))}"
        "</resources>"
        "<build>"
        '<item objectid="1" transform="1 0 0 0 1 0 0 0 1 0 0 0" />'
        '<item objectid="2" transform="1 0 0 0 1 0 0 0 1 0 0 0" />'
        "</build>"
        "</model>"
    )
    model_settings = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<config>"
        "<plate>"
        '<metadata key="plater_id" value="1" />'
        '<model_instance><metadata key="object_id" value="1" /></model_instance>'
        "</plate>"
        "<plate>"
        '<metadata key="plater_id" value="2" />'
        '<model_instance><metadata key="object_id" value="2" /></model_instance>'
        "</plate>"
        "</config>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("3D/3dmodel.model", model_xml.encode("utf-8"))
        zf.writestr("Metadata/model_settings.config", model_settings.encode("utf-8"))
    return buf.getvalue()


def test_extract_plate_stl_bytes_isolates_requested_plate():
    threemf = _two_plate_3mf()

    p1 = trimesh.load(io.BytesIO(extract_plate_stl_bytes(threemf, 1)), file_type="stl", force="mesh")
    ext1 = p1.bounds[1] - p1.bounds[0]
    assert np.allclose(ext1, [10.0, 20.0, 5.0], atol=1e-2)
    assert p1.bounds[0][2] == pytest.approx(0.0, abs=1e-2)

    p2 = trimesh.load(io.BytesIO(extract_plate_stl_bytes(threemf, 2)), file_type="stl", force="mesh")
    ext2 = p2.bounds[1] - p2.bounds[0]
    assert np.allclose(ext2, [40.0, 12.0, 18.0], atol=1e-2)
    assert p2.bounds[0][2] == pytest.approx(0.0, abs=1e-2)


def test_extract_plate_stl_bytes_rejects_missing_plate():
    threemf = _two_plate_3mf()
    with pytest.raises(ValueError, match="Plate 3"):
        extract_plate_stl_bytes(threemf, 3)
