"""Extract a single build plate's geometry from a multi-plate 3MF as binary STL.

Allows the in-browser slicer (`three-slicer`, which accepts one plate layout per
run) to slice individual plates from multi-plate 3MF projects without needing a
PC sidecar.
"""

from __future__ import annotations

import io
import logging
import zipfile
from collections import defaultdict

from backend.app.services.plate_thumbnail import (
    _MAX_COMPONENT_DEPTH,
    _MAX_PLACEMENTS,
    _MODEL_ROOT,
    _Object3MF,
    _parse_model_file,
)
from backend.app.utils.zip_limits import read_member

logger = logging.getLogger(__name__)

_MODEL_SETTINGS_PATH = "Metadata/model_settings.config"


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _plate_object_ids(zf: zipfile.ZipFile, plate_id: int) -> tuple[set[str] | None, bool]:
    """Return ``(object_ids, has_plate_definitions)`` from ``Metadata/model_settings.config``.

    Returns ``(None, False)`` when no `<plate>` blocks exist (single-plate 3MF),
    meaning every build item belongs to plate 1. When `<plate>` blocks exist and
    none matches ``plate_id``, raises ``ValueError``.
    """
    if _MODEL_SETTINGS_PATH not in zf.namelist():
        return None, False

    from lxml import etree

    xml_bytes = read_member(zf, _MODEL_SETTINGS_PATH)
    root = etree.fromstring(
        xml_bytes,
        etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False),
    )
    plates = [elem for elem in root.iter() if isinstance(elem.tag, str) and _local_tag(elem.tag) == "plate"]
    if not plates:
        return None, False

    for plate in plates:
        plater_id: int | None = None
        ids: set[str] = set()
        for child in plate:
            tag = _local_tag(child.tag) if isinstance(child.tag, str) else ""
            if tag == "metadata" and child.get("key") == "plater_id":
                try:
                    plater_id = int(child.get("value") or "")
                except ValueError:
                    plater_id = None
            elif tag == "model_instance":
                for meta in child:
                    if (
                        isinstance(meta.tag, str)
                        and _local_tag(meta.tag) == "metadata"
                        and meta.get("key") == "object_id"
                    ):
                        val = (meta.get("value") or "").strip()
                        if val:
                            ids.add(val)
        if plater_id == plate_id:
            return ids, True

    raise ValueError(f"Plate {plate_id} was not found in 3MF model_settings.config")


def _helper_part_ids(zf: zipfile.ZipFile) -> set[tuple[str, str]]:
    """``(object id, part id)`` of modifiers, negative volumes and support blockers: they are never printed."""
    if _MODEL_SETTINGS_PATH not in zf.namelist():
        return set()

    from lxml import etree

    root = etree.fromstring(
        read_member(zf, _MODEL_SETTINGS_PATH),
        etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False),
    )
    return {
        (obj.get("id") or "", part.get("id") or "")
        for obj in root.iter("object")
        for part in obj.iter("part")
        if part.get("subtype", "normal_part") != "normal_part"
    }


def extract_plate_stl_bytes(threemf_bytes: bytes, plate_id: int, *, printed_only: bool = False) -> bytes:
    """Extract all meshes placed on ``plate_id`` of a 3MF and export binary STL.

    ``printed_only`` leaves out modifiers, negative volumes and support blockers.
    """
    if plate_id < 1:
        raise ValueError(f"Invalid plate_id: {plate_id}")

    import numpy as np
    import trimesh

    with zipfile.ZipFile(io.BytesIO(threemf_bytes), "r") as zf:
        names = set(zf.namelist())
        if _MODEL_ROOT not in names:
            raise ValueError("3MF archive contains no 3D/3dmodel.model")

        allowed_ids, has_plates = _plate_object_ids(zf, plate_id)
        if not has_plates and plate_id != 1:
            raise ValueError(f"Single-layout 3MF does not have plate {plate_id}")

        helpers = _helper_part_ids(zf) if printed_only else set()
        files: dict[str, dict[str, _Object3MF]] = {}

        def objects_in(path: str) -> dict[str, _Object3MF]:
            if path not in files:
                files[path] = _parse_model_file(zf, path)[0] if path in names else {}
            return files[path]

        root_objects, build = _parse_model_file(zf, _MODEL_ROOT)
        files[_MODEL_ROOT] = root_objects

        placements: dict[tuple[str, str], list] = defaultdict(list)
        count = 0

        def place(path: str, object_id: str, matrix, depth: int, trail: frozenset) -> None:
            nonlocal count
            key = (path, object_id)
            if depth > _MAX_COMPONENT_DEPTH or key in trail or count > _MAX_PLACEMENTS:
                return
            obj = objects_in(path).get(object_id)
            if obj is None:
                return
            if obj.faces is not None and len(obj.faces) > 0:
                placements[key].append(matrix)
                count += 1
            for ref, child_id, child_matrix in obj.components:
                if depth == 0 and (object_id, child_id) in helpers:
                    continue
                place(ref or path, child_id, matrix @ child_matrix, depth + 1, trail | {key})

        for ref, object_id, matrix in build:
            if allowed_ids is not None and object_id not in allowed_ids:
                continue
            place(ref or _MODEL_ROOT, object_id, matrix, 0, frozenset())

    if not placements:
        raise ValueError(f"Plate {plate_id} contains no mesh geometry")

    meshes: list[trimesh.Trimesh] = []
    for (model_path, obj_id), matrices in placements.items():
        obj = files[model_path][obj_id]
        base_verts = np.asarray(obj.vertices, dtype=np.float64)
        base_faces = np.asarray(obj.faces, dtype=np.int64)
        if len(base_verts) == 0 or len(base_faces) == 0:
            continue
        for mat in matrices:
            transformed = (base_verts @ mat[:3, :3].T) + mat[:3, 3]
            meshes.append(trimesh.Trimesh(vertices=transformed, faces=base_faces, process=False))

    if not meshes:
        raise ValueError(f"Plate {plate_id} produced empty mesh")

    combined = trimesh.util.concatenate(meshes) if len(meshes) > 1 else meshes[0]
    bounds = combined.bounds
    if bounds is not None and len(bounds) == 2:
        center_xy = (bounds[0][:2] + bounds[1][:2]) * 0.5
        shift = np.array([-center_xy[0], -center_xy[1], -bounds[0][2]], dtype=np.float64)
        combined.apply_translation(shift)

    stl_data = combined.export(file_type="stl")
    if isinstance(stl_data, str):
        return stl_data.encode("utf-8")
    return bytes(stl_data)
