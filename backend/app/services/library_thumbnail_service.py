"""Server-side library thumbnail generation & fallback service.

Covers all printable / previewable library objects (`.stl`, `.3mf`,
`.gcode.3mf`, `.gcode`) so neither uploads nor Browser-Slicer outputs end up
with missing placeholder icons:

1. STL meshes try the existing matplotlib renderer and fall back to a fast
   Pillow isometric shader when matplotlib fails or cannot render a mesh.
2. 3MF / `.gcode.3mf` files try embedded covers (`ThreeMFParser`), plate-mesh
   injection (`inject_plate_thumbnails_if_missing`), standalone 3MF meshes via
   `trimesh`, and finally 3D extrusion-toolpath rendering from embedded G-code.
3. Standalone `.gcode` files try embedded `; thumbnail` blocks and fall back to
   3D extrusion-toolpath rendering.
4. Sibling matching links `.gcode.3mf` files without meshes (e.g. from older
   Browser-Slicer versions) to identically named `.stl`/`.3mf` sources in the
   same folder.
"""

from __future__ import annotations

import io
import logging
import math
import re
import uuid
import zipfile
from collections.abc import Iterable
from pathlib import Path

from backend.app.utils.zip_limits import read_member

logger = logging.getLogger(__name__)

# Matches FileManagerPage.tsx `SERVER_THUMBNAIL_TYPES`.
SERVER_THUMBNAIL_FILE_TYPES: tuple[str, ...] = ("stl", "3mf", "gcode.3mf", "gcode", "pdf")

# Keep G-code / 3MF member reads bounded so huge sliced plates stay snappy on a Pi 5.
_MAX_GCODE_PREVIEW_BYTES = 25 * 1024 * 1024
_MAX_PILLOW_RENDER_FACES = 18_000
_MAX_GCODE_SEGMENTS = 35_000

_BACKGROUND_RGB = (26, 26, 26)
_COORD_RE = re.compile(r"([XYZE])\s*([-+]?\d*\.?\d+)")
_PLATE_THUMB_RE = re.compile(r"^Metadata/plate_(\d+)\.png$")
_PLATE_GCODE_RE = re.compile(r"^Metadata/plate_(\d+)\.gcode$")


def file_stem_for_sibling_match(filename: str) -> str:
    """Return normalized lowercase stem stripping printable compound suffixes."""
    lower = (filename or "").strip().lower()
    for suffix in (".gcode.3mf", ".gcode", ".3mf", ".stl", ".step", ".stp"):
        if lower.endswith(suffix):
            return lower[: -len(suffix)]
    return Path(lower).stem


def make_small_plate_thumbnail(png_bytes: bytes, size: int = 128) -> bytes:
    """Resize a PNG thumbnail down to ``size`` x ``size`` (for ``plate_N_small.png``)."""
    from PIL import Image

    with Image.open(io.BytesIO(png_bytes)) as img:
        rgba = img.convert("RGBA")
        resampling = Image.Resampling.LANCZOS if hasattr(Image, "Resampling") else Image.LANCZOS
        resized = rgba.resize((size, size), resampling)
        out = io.BytesIO()
        resized.save(out, format="PNG")
        return out.getvalue()


def render_mesh_pillow_png(mesh, size: int = 256) -> bytes | None:
    """Render a ``trimesh.Trimesh`` with Pillow Painter's algorithm as fallback."""
    import numpy as np
    from PIL import Image, ImageDraw

    if mesh is None or not hasattr(mesh, "vertices") or not hasattr(mesh, "faces"):
        return None
    vertices = np.asarray(mesh.vertices, dtype=np.float64)
    faces = np.asarray(mesh.faces, dtype=np.int64)
    if len(vertices) == 0 or len(faces) == 0:
        return None

    if len(faces) > _MAX_PILLOW_RENDER_FACES:
        step = max(1, len(faces) // _MAX_PILLOW_RENDER_FACES)
        faces = faces[::step][:_MAX_PILLOW_RENDER_FACES]

    bounds_min = vertices.min(axis=0)
    bounds_max = vertices.max(axis=0)
    extent = float((bounds_max - bounds_min).max())
    if extent <= 0:
        return None

    centered = (vertices - (bounds_min + bounds_max) * 0.5) / extent

    # Isometric camera view matching VIEW_AZIM_DEG=45, VIEW_ELEV_DEG=25.
    az = math.radians(45.0)
    el = math.radians(25.0)
    rot_z = np.array(
        [
            [math.cos(-az), -math.sin(-az), 0.0],
            [math.sin(-az), math.cos(-az), 0.0],
            [0.0, 0.0, 1.0],
        ]
    )
    rot_x = np.array(
        [
            [1.0, 0.0, 0.0],
            [0.0, math.cos(el), -math.sin(el)],
            [0.0, math.sin(el), math.cos(el)],
        ]
    )
    transformed = centered @ rot_z.T @ rot_x.T

    # Compute screen coordinates (x right, z up -> inverted y).
    tris = transformed[faces]
    p_x = tris[:, :, 0]
    p_y = -tris[:, :, 2]
    depth = tris[:, :, 1].mean(axis=1)

    max_proj = max(float(np.abs(p_x).max()), float(np.abs(p_y).max()), 1e-6)
    margin = 0.84
    scale = (size * 0.5 * margin) / max_proj
    half = size * 0.5

    v0 = tris[:, 1] - tris[:, 0]
    v1 = tris[:, 2] - tris[:, 0]
    normals = np.cross(v0, v1)
    norms = np.linalg.norm(normals, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    unit_normals = normals / norms

    light = np.array([0.42, 0.55, 0.72])
    light /= np.linalg.norm(light)
    intensity = np.abs(unit_normals @ light)
    brightness = 0.35 + 0.65 * intensity

    order = np.argsort(depth)
    img = Image.new("RGB", (size, size), _BACKGROUND_RGB)
    draw = ImageDraw.Draw(img)

    for idx in order:
        xs = p_x[idx] * scale + half
        ys = p_y[idx] * scale + half
        b = float(brightness[idx])
        color = (int(0 * b), int(min(255, 195 * b)), int(min(255, 76 * b)))
        pts = [(float(xs[0]), float(ys[0])), (float(xs[1]), float(ys[1])), (float(xs[2]), float(ys[2]))]
        draw.polygon(pts, fill=color)

    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def render_stl_pillow_png(stl_path: Path, size: int = 256) -> bytes | None:
    """Load an STL file with ``trimesh`` and render via Pillow."""
    try:
        import trimesh

        loaded = trimesh.load(str(stl_path), force="mesh")
        if isinstance(loaded, trimesh.Scene):
            if not loaded.geometry:
                return None
            loaded = trimesh.util.concatenate(tuple(loaded.geometry.values()))
        return render_mesh_pillow_png(loaded, size=size)
    except Exception as exc:
        logger.debug("Pillow STL fallback failed for %s: %s", stl_path, exc)
        return None


def generate_stl_thumbnail_with_fallback(stl_path: Path, thumbnails_dir: Path, size: int = 256) -> str | None:
    """Try the primary STL renderer, then fall back to Pillow rendering."""
    from backend.app.services.stl_thumbnail import generate_stl_thumbnail

    primary = generate_stl_thumbnail(stl_path, thumbnails_dir, size=size)
    if primary:
        return primary

    png = render_stl_pillow_png(stl_path, size=size)
    if not png:
        return None

    thumbnails_dir = Path(thumbnails_dir)
    thumbnails_dir.mkdir(parents=True, exist_ok=True)
    thumb_filename = f"{uuid.uuid4().hex}.png"
    thumb_path = thumbnails_dir / thumb_filename  # SEC-PATH-OK: thumb_filename = uuid.uuid4().hex + ".png"
    thumb_path.write_bytes(png)
    logger.info("Generated STL fallback thumbnail via Pillow: %s", thumb_path)
    return str(thumb_path)


def render_gcode_preview_png(gcode_text: str, size: int = 256) -> bytes | None:
    """Render an isometric height-shaded 3D preview from extrusion moves in G-code."""
    from PIL import Image, ImageDraw

    if not gcode_text:
        return None

    x = 0.0
    y = 0.0
    z = 0.0
    e = 0.0
    xyz_abs = True
    # Bambu/Orca default is relative E (`M83`), while older/generic snippets may use M82.
    # Start in M82 mode until M83 appears, but treat any positive E move as extrusion either way.
    e_abs = True

    segments: list[tuple[float, float, float, float, float, float]] = []

    for raw_line in gcode_text.splitlines():
        line = raw_line.split(";", 1)[0].strip()
        if not line:
            continue
        upper = line.upper()
        if upper.startswith("G90"):
            xyz_abs = True
            continue
        if upper.startswith("G91"):
            xyz_abs = False
            continue
        if upper.startswith("M82"):
            e_abs = True
            continue
        if upper.startswith("M83"):
            e_abs = False
            continue
        if upper.startswith("G92"):
            for axis, val_s in _COORD_RE.findall(upper):
                val = float(val_s)
                if axis == "X":
                    x = val
                elif axis == "Y":
                    y = val
                elif axis == "Z":
                    z = val
                elif axis == "E":
                    e = val
            continue

        if not (
            upper.startswith("G0 ") or upper.startswith("G1 ") or upper.startswith("G0\t") or upper.startswith("G1\t")
        ):
            continue

        nx, ny, nz = x, y, z
        ne = e
        has_e = False
        for axis, val_s in _COORD_RE.findall(upper[2:]):
            val = float(val_s)
            if axis == "X":
                nx = val if xyz_abs else x + val
            elif axis == "Y":
                ny = val if xyz_abs else y + val
            elif axis == "Z":
                nz = val if xyz_abs else z + val
            elif axis == "E":
                has_e = True
                ne = val if e_abs else e + val

        is_extrusion = has_e and (ne - e > 1e-6)
        if is_extrusion and (nx != x or ny != y or nz != z):
            segments.append((x, y, z, nx, ny, nz))

        x, y, z, e = nx, ny, nz, ne

    if len(segments) < 2:
        return None

    if len(segments) > _MAX_GCODE_SEGMENTS:
        step = max(1, len(segments) // _MAX_GCODE_SEGMENTS)
        segments = segments[::step][:_MAX_GCODE_SEGMENTS]

    # Center bounding box across all extruded vertices.
    xs_all = [s[0] for s in segments] + [s[3] for s in segments]
    ys_all = [s[1] for s in segments] + [s[4] for s in segments]
    zs_all = [s[2] for s in segments] + [s[5] for s in segments]
    cx = (min(xs_all) + max(xs_all)) * 0.5
    cy = (min(ys_all) + max(ys_all)) * 0.5
    cz = (min(zs_all) + max(zs_all)) * 0.5
    z_min = min(zs_all)
    z_span = max(max(zs_all) - z_min, 1e-6)
    span = max(max(xs_all) - min(xs_all), max(ys_all) - min(ys_all), z_span, 1e-3)

    az = math.radians(45.0)
    el = math.radians(28.0)
    cos_a, sin_a = math.cos(az), math.sin(az)
    cos_e, sin_e = math.cos(el), math.sin(el)

    def _project(px: float, py: float, pz: float) -> tuple[float, float]:
        rx = (px - cx) / span
        ry = (py - cy) / span
        rz = (pz - cz) / span
        vx = rx * cos_a - ry * sin_a
        vy = rx * sin_a + ry * cos_a
        sx = vx
        sy = -(vy * sin_e + rz * cos_e)
        return sx, sy

    projected = []
    max_abs = 1e-6
    for x0, y0, z0, x1, y1, z1 in segments:
        sx0, sy0 = _project(x0, y0, z0)
        sx1, sy1 = _project(x1, y1, z1)
        max_abs = max(max_abs, abs(sx0), abs(sy0), abs(sx1), abs(sy1))
        projected.append((sx0, sy0, sx1, sy1, (z0 + z1) * 0.5))

    # Draw lower layers first so upper layers layer cleanly on top.
    projected.sort(key=lambda item: item[4])

    scale = (size * 0.42) / max_abs
    half = size * 0.5
    img = Image.new("RGB", (size, size), _BACKGROUND_RGB)
    draw = ImageDraw.Draw(img)

    for sx0, sy0, sx1, sy1, z_mid in projected:
        t_height = max(0.0, min(1.0, (z_mid - z_min) / z_span))
        green = int(130 + 95 * t_height)
        blue = int(45 + 45 * t_height)
        draw.line(
            [(sx0 * scale + half, sy0 * scale + half), (sx1 * scale + half, sy1 * scale + half)],
            fill=(0, green, blue),
            width=1,
        )

    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def _first_sorted_member(names: Iterable[str], pattern: re.Pattern[str]) -> str | None:
    matches: list[tuple[int, str]] = []
    for name in names:
        m = pattern.match(name)
        if m:
            matches.append((int(m.group(1)), name))
    if not matches:
        return None
    matches.sort(key=lambda item: item[0])
    return matches[0][1]


def extract_or_render_3mf_thumbnail_png(file_path: Path, size: int = 256) -> bytes | None:
    """Return PNG thumbnail bytes for a `.3mf` or `.gcode.3mf` via embedded cover, mesh, or G-code."""
    file_path = Path(file_path)
    if not file_path.exists():
        return None

    # 1. Try existing Bambu / Orca embedded metadata cover.
    try:
        from backend.app.services.archive import ThreeMFParser

        parsed = ThreeMFParser(str(file_path)).parse()
        thumb_data = parsed.get("_thumbnail_data")
        if isinstance(thumb_data, (bytes, bytearray)) and len(thumb_data) > 0:
            return bytes(thumb_data)
    except Exception as exc:
        logger.debug("3MF embedded thumbnail lookup failed for %s: %s", file_path, exc)

    # 2. Try plate_thumbnail mesh injector on sliced / raw 3MF containers.
    try:
        from backend.app.services.plate_thumbnail import inject_plate_thumbnails_if_missing

        raw_bytes = file_path.read_bytes()
        with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
            plate_thumb = _first_sorted_member(zf.namelist(), _PLATE_THUMB_RE)
            if plate_thumb:
                return read_member(zf, plate_thumb)

        injected = inject_plate_thumbnails_if_missing(raw_bytes)
        if injected is not raw_bytes:
            with zipfile.ZipFile(io.BytesIO(injected), "r") as zf:
                plate_thumb = _first_sorted_member(zf.namelist(), _PLATE_THUMB_RE)
                if plate_thumb:
                    return read_member(zf, plate_thumb)
    except Exception as exc:
        logger.debug("3MF plate thumbnail injection failed for %s: %s", file_path, exc)

    # 3. Try loading standalone 3MF geometry via trimesh.
    try:
        import trimesh

        from backend.app.services.stl_thumbnail import MAX_VERTICES, render_mesh_png

        loaded = trimesh.load(str(file_path), force="mesh")
        if isinstance(loaded, trimesh.Scene) and loaded.geometry:
            loaded = trimesh.util.concatenate(tuple(loaded.geometry.values()))
        if loaded is not None and hasattr(loaded, "vertices") and len(loaded.vertices) > 0:
            if len(loaded.vertices) > MAX_VERTICES:
                keep_ratio = MAX_VERTICES / len(loaded.vertices)
                reduction = max(0.01, min(0.99, 1.0 - keep_ratio))
                loaded = loaded.simplify_quadric_decimation(reduction)
            try:
                return render_mesh_png(loaded, size=size, label=str(file_path))
            except Exception as exc:
                logger.debug("Primary mesh render failed for 3MF %s, trying Pillow: %s", file_path, exc)
                pillow_png = render_mesh_pillow_png(loaded, size=size)
                if pillow_png:
                    return pillow_png
    except Exception as exc:
        logger.debug("3MF trimesh fallback failed for %s: %s", file_path, exc)

    # 4. Last resort for minimal Browser-Slicer .gcode.3mf containers: render 3D toolpath from G-code.
    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            plate_gcode = _first_sorted_member(zf.namelist(), _PLATE_GCODE_RE)
            if plate_gcode:
                gcode_bytes = read_member(zf, plate_gcode, max_bytes=_MAX_GCODE_PREVIEW_BYTES)
                return render_gcode_preview_png(gcode_bytes.decode("utf-8", errors="ignore"), size=size)
    except Exception as exc:
        logger.debug("3MF G-code preview fallback failed for %s: %s", file_path, exc)

    return None


def save_png_thumbnail(png_bytes: bytes, thumbnails_dir: Path) -> str:
    thumbnails_dir = Path(thumbnails_dir)
    thumbnails_dir.mkdir(parents=True, exist_ok=True)
    thumb_filename = f"{uuid.uuid4().hex}.png"
    thumb_path = thumbnails_dir / thumb_filename  # SEC-PATH-OK: thumb_filename = uuid.uuid4().hex + ".png"
    thumb_path.write_bytes(png_bytes)
    return str(thumb_path)


def generate_3mf_thumbnail_file(file_path: Path, thumbnails_dir: Path, size: int = 256) -> str | None:
    """Render/extract a thumbnail PNG for a `.3mf` / `.gcode.3mf` file and store it."""
    png = extract_or_render_3mf_thumbnail_png(file_path, size=size)
    if not png:
        return None
    return save_png_thumbnail(png, thumbnails_dir)


def generate_gcode_thumbnail_file(file_path: Path, thumbnails_dir: Path, size: int = 256) -> str | None:
    """Extract embedded thumbnail from `.gcode` or render 3D extrusion preview."""
    from backend.app.api.routes.library_helpers import extract_gcode_thumbnail

    file_path = Path(file_path)
    if not file_path.exists():
        return None

    try:
        embedded = extract_gcode_thumbnail(file_path)
        if embedded:
            return save_png_thumbnail(embedded, thumbnails_dir)
    except Exception as exc:
        logger.debug("Embedded gcode thumbnail extraction failed for %s: %s", file_path, exc)

    try:
        raw = file_path.read_bytes()[:_MAX_GCODE_PREVIEW_BYTES]
        rendered = render_gcode_preview_png(raw.decode("utf-8", errors="ignore"), size=size)
        if rendered:
            return save_png_thumbnail(rendered, thumbnails_dir)
    except Exception as exc:
        logger.debug("G-code preview fallback failed for %s: %s", file_path, exc)

    return None


def copy_thumbnail_to_library(existing_thumb_path: Path, thumbnails_dir: Path) -> str | None:
    """Copy an existing PNG/JPG thumbnail into a fresh UUID filename in ``thumbnails_dir``."""
    existing_thumb_path = Path(existing_thumb_path)
    if not existing_thumb_path.exists():
        return None
    suffix = existing_thumb_path.suffix.lower()
    if suffix not in (".png", ".jpg", ".jpeg", ".webp"):
        suffix = ".png"
    thumbnails_dir = Path(thumbnails_dir)
    thumbnails_dir.mkdir(parents=True, exist_ok=True)
    thumb_filename = f"{uuid.uuid4().hex}{suffix}"
    dest_path = thumbnails_dir / thumb_filename  # SEC-PATH-OK: thumb_filename = uuid.uuid4().hex + validated suffix
    dest_path.write_bytes(existing_thumb_path.read_bytes())
    return str(dest_path)


def resolve_source_thumbnail_png(
    file_path: Path | None,
    existing_thumbnail_path: Path | None,
    gcode_fallback: str | None = None,
    size: int = 256,
) -> tuple[bytes | None, bool]:
    """Resolve PNG bytes for a sliced output from its source file or G-code fallback.

    Returns ``(png_bytes, generated_from_source)`` where ``generated_from_source``
    is True when ``existing_thumbnail_path`` did not exist and ``file_path`` was
    rendered cleanly so callers can also backfill the source library item.
    """
    if existing_thumbnail_path and existing_thumbnail_path.exists():
        try:
            data = existing_thumbnail_path.read_bytes()
            if data:
                return data, False
        except OSError as exc:
            logger.debug("Could not read existing thumbnail %s: %s", existing_thumbnail_path, exc)

    if file_path and file_path.exists():
        lower = file_path.name.lower()
        if lower.endswith(".stl"):
            try:
                import trimesh

                from backend.app.services.stl_thumbnail import MAX_VERTICES, MIN_USABLE_STL_BYTES, render_mesh_png

                if file_path.stat().st_size >= MIN_USABLE_STL_BYTES:
                    mesh = trimesh.load(str(file_path), force="mesh")
                    if mesh is not None and hasattr(mesh, "vertices") and len(mesh.vertices) > 0:
                        if len(mesh.vertices) > MAX_VERTICES:
                            keep_ratio = MAX_VERTICES / len(mesh.vertices)
                            reduction = max(0.01, min(0.99, 1.0 - keep_ratio))
                            mesh = mesh.simplify_quadric_decimation(reduction)
                        try:
                            return render_mesh_png(mesh, size=size, label=str(file_path)), True
                        except Exception as exc:
                            logger.debug("Primary STL render failed during slice intake (%s): %s", file_path, exc)
                            png = render_mesh_pillow_png(mesh, size=size)
                            if png:
                                return png, True
            except Exception as exc:
                logger.debug("Source STL thumbnail resolution failed for %s: %s", file_path, exc)
        elif lower.endswith(".3mf"):
            png = extract_or_render_3mf_thumbnail_png(file_path, size=size)
            if png:
                return png, True

    if gcode_fallback:
        rendered = render_gcode_preview_png(gcode_fallback, size=size)
        if rendered:
            return rendered, False

    return None, False


def extract_mesh_dimensions_mm(file_path: Path) -> dict[str, float] | None:
    """Return bounding-box dimensions ``{"x", "y", "z"}`` in mm for `.stl` / `.3mf`."""
    file_path = Path(file_path)
    if not file_path.exists():
        return None
    lower = file_path.name.lower()
    if lower.endswith(".stl"):
        from backend.app.services.stl_thumbnail import MIN_USABLE_STL_BYTES

        try:
            if file_path.stat().st_size < MIN_USABLE_STL_BYTES:
                return None
        except OSError as exc:
            logger.debug("Could not stat STL %s for dimensions: %s", file_path, exc)
            return None

    try:
        import trimesh

        loaded = trimesh.load(str(file_path), force="mesh")
        if isinstance(loaded, trimesh.Scene):
            if not loaded.geometry:
                return None
            loaded = trimesh.util.concatenate(tuple(loaded.geometry.values()))
        if loaded is None or not hasattr(loaded, "bounds") or loaded.bounds is None:
            return None
        extents = loaded.bounds[1] - loaded.bounds[0]
        if len(extents) != 3 or any(float(v) <= 0 for v in extents):
            return None
        return {
            "x": round(float(extents[0]), 1),
            "y": round(float(extents[1]), 1),
            "z": round(float(extents[2]), 1),
        }
    except Exception as exc:
        logger.debug("Mesh dimension extraction failed for %s: %s", file_path, exc)
        return None


async def generate_thumbnail_for_library_item(
    db,
    target_file,
    file_path: Path,
    thumbnails_dir: Path,
    *,
    can_modify_all: bool = True,
    owner_id: int | None = None,
) -> str | None:
    """Generate or inherit a thumbnail for a stored ``LibraryFile`` record.

    Supports ``pdf``, ``stl``, ``gcode``, ``3mf``, and ``gcode.3mf`` — including
    sibling/source lookup so sliced ``.gcode.3mf`` files inherit or render 3D
    covers from matching ``.stl``/``.3mf`` sources in the same folder.
    """
    import asyncio

    from backend.app.api.routes.library_helpers import to_absolute_path, to_relative_path
    from backend.app.models.library import LibraryFile
    from backend.app.services.pdf_thumbnail import generate_pdf_thumbnail

    ftype = (target_file.file_type or "").lower()
    meta = target_file.file_metadata if isinstance(target_file.file_metadata, dict) else {}
    if ftype in ("stl", "3mf") and not meta.get("dimensions_mm"):
        dims = await asyncio.to_thread(extract_mesh_dimensions_mm, file_path)
        if dims:
            target_file.file_metadata = {**meta, "dimensions_mm": dims}
            meta = target_file.file_metadata

    if ftype == "pdf":
        return await asyncio.to_thread(generate_pdf_thumbnail, file_path, thumbnails_dir)
    if ftype == "stl":
        return await asyncio.to_thread(generate_stl_thumbnail_with_fallback, file_path, thumbnails_dir)
    if ftype == "gcode":
        return await asyncio.to_thread(generate_gcode_thumbnail_file, file_path, thumbnails_dir)

    if ftype in ("3mf", "gcode.3mf"):
        # 1. Explicit source link saved by slicer intake.
        src_id = meta.get("sliced_from_library_file_id")
        if isinstance(src_id, int):
            src_row = (await db.execute(LibraryFile.active().where(LibraryFile.id == src_id))).scalar_one_or_none()
            if src_row is not None and (can_modify_all or src_row.created_by_id == owner_id):
                if src_row.thumbnail_path:
                    copied = copy_thumbnail_to_library(to_absolute_path(src_row.thumbnail_path), thumbnails_dir)
                    if copied:
                        return copied
                src_abs = to_absolute_path(src_row.file_path) if src_row.file_path else None
                if src_abs and src_abs.exists():
                    src_rendered = await generate_thumbnail_for_library_item(
                        db, src_row, src_abs, thumbnails_dir, can_modify_all=can_modify_all, owner_id=owner_id
                    )
                    if src_rendered:
                        src_row.thumbnail_path = to_relative_path(src_rendered)
                        return copy_thumbnail_to_library(Path(src_rendered), thumbnails_dir)

        # 2. For sliced `.gcode.3mf` missing a cover, inherit/render from matching sibling STL/3MF if no PNG cover exists.
        if ftype == "gcode.3mf":
            try:
                from backend.app.services.archive import ThreeMFParser

                parsed = await asyncio.to_thread(lambda: ThreeMFParser(str(file_path)).parse())
                embedded = parsed.get("_thumbnail_data")
                if isinstance(embedded, (bytes, bytearray)) and len(embedded) > 0:
                    return await asyncio.to_thread(save_png_thumbnail, bytes(embedded), thumbnails_dir)
            except Exception as exc:
                logger.debug("3MF embedded thumbnail check failed for %s: %s", file_path, exc)

            stem = file_stem_for_sibling_match(target_file.filename)
            if stem:
                sib_query = LibraryFile.active().where(
                    LibraryFile.folder_id == target_file.folder_id,
                    LibraryFile.id != target_file.id,
                    LibraryFile.file_type.in_(("stl", "3mf")),
                )
                if not can_modify_all:
                    sib_query = sib_query.where(LibraryFile.created_by_id == owner_id)
                siblings = (await db.execute(sib_query)).scalars().all()
                for sibling in siblings:
                    if file_stem_for_sibling_match(sibling.filename) != stem:
                        continue
                    if sibling.thumbnail_path:
                        sib_thumb_abs = to_absolute_path(sibling.thumbnail_path)
                        if sib_thumb_abs and sib_thumb_abs.exists():
                            copied = copy_thumbnail_to_library(sib_thumb_abs, thumbnails_dir)
                            if copied:
                                return copied
                    sib_abs = to_absolute_path(sibling.file_path) if sibling.file_path else None
                    if sib_abs and sib_abs.exists():
                        sib_rendered = await generate_thumbnail_for_library_item(
                            db,
                            sibling,
                            sib_abs,
                            thumbnails_dir,
                            can_modify_all=can_modify_all,
                            owner_id=owner_id,
                        )
                        if sib_rendered:
                            sibling.thumbnail_path = to_relative_path(sib_rendered)
                            return copy_thumbnail_to_library(Path(sib_rendered), thumbnails_dir)

        # 3. Embedded cover -> plate mesh injection -> trimesh -> G-code 3D toolpath fallback.
        return await asyncio.to_thread(generate_3mf_thumbnail_file, file_path, thumbnails_dir)

    return None
