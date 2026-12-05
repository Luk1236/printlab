"""Build a Bambu-style ``.gcode.3mf`` container from raw G-code.

Der In-Browser-Kern (``three-slicer``, siehe ``frontend/src/lib/browserSlice.ts``)
liefert rohen G-Code-Text. Alles, was danach mit der Datei passiert — Bibliothek,
Bibliotheks-Vorschau, Dispatch, Start-Injection, Archiv-Karte — erwartet aber ein
ZIP-Container im ``.gcode.3mf``-Format. Dieses Modul baut ihn, so wie Orca/Bambu
Studio ihn schreiben: ``[Content_Types].xml``, eine minimale 3MF-Struktur, die
``Metadata/slice_info.config`` mit den Werten, die PrintLab selbst liest
(Platten-Index, Vorhersage, Bett-Typ, Filament-Zeilen), das Platten-G-Code-Element
und die ``.gcode.md5``-Seitenrate, gegen die die Firmware (P1S) den G-Code validiert.

Die Referenz sind PrintLab's eigene Leser in ``threemf_tools.py`` — der Unit-Test
liest das Gebäude mit genau denen zurück. Bewusste Grenze: der Container trägt
keine AMS-Slot-Zuordnung (``extract_slot_extruders_from_3mf`` liefert ``None``);
die Projektion bleibt beim Erben aus der Quell-Datei/Einstellungen, nicht aus
dem Container.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import zipfile
from typing import Any

logger = logging.getLogger(__name__)


# The uppercase-hex, no-newline md5 sidecar the firmware validates the plate
# G-code against (same format `inject_gcode_into_3mf` recomputes — #422 follow-up).
def _md5_sidecar(gcode_bytes: bytes) -> bytes:
    # Not a security hash — reproduces Bambu's `.gcode.md5` sidecar format
    # (ruff S324 / bandit B324, same as threemf_tools).
    return hashlib.md5(gcode_bytes, usedforsecurity=False).hexdigest().upper().encode("ascii")


def _content_types() -> bytes:
    """Override per member, defaults for the rest — the Orca/Bambu shape."""
    return (
        b'<?xml version="1.0" encoding="UTF-8"?>\n'
        b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        b'<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        b'<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
        b'<Default Extension="xml" ContentType="application/xml"/>'
        b'<Default Extension="gcode" ContentType="application/x-gcode"/>'
        b'<Default Extension="png" ContentType="image/png"/>'
        b'<Default Extension="md5" ContentType="application/x-cdfile"/>'
        b'<Override PartName="/3D/3dmodel.model" '
        b'ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
        b'<Override PartName="/Metadata/slice_info.config" ContentType="application/x-config"/>'
        b"</Types>"
    )


def _root_rels() -> bytes:
    return (
        b'<?xml version="1.0" encoding="UTF-8"?>\n'
        b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        b'<Relationship Target="/3D/3dmodel.model" Id="rel-1" '
        b'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>'
        b"</Relationships>"
    )


def _minimal_model_raw(plate_count: int) -> bytes:
    """A minimal but conforming 3D model part.

    Empty resources: the geometry lives in the plate's G-code, not in the mesh.
    The plate element keeps the container shape the preview picks
    `Metadata/plate_<n>.gcode` for.
    """
    del plate_count
    return (
        b'<?xml version="1.0" encoding="UTF-8"?>\n'
        b'<model unit="millimeter" xml:lang="en-US" '
        b'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
        b'<metadata name="Title">PrintLab Browser Slice</metadata>'
        b"<resources/>"
        b"<build>"
        b'<plate number="1">'
        b'<object id="1" name="" type="model" objectid="1" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>'
        b"</plate>"
        b"</build>"
        b"</model>"
    )


def _slice_info(
    *,
    plate_number: int,
    print_time_seconds: int | None,
    filament_used_g: list[dict[str, Any]],
    bed_type: str | None,
) -> bytes:
    """`Metadata/slice_info.config` — the shape `extract_plate_metadata_from_3mf` reads."""
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        "<config>",
        "  <plate>",
        f'    <metadata key="index" value="{plate_number}" />',
    ]
    if print_time_seconds is not None:
        lines.append(f'    <metadata key="prediction" value="{int(print_time_seconds)}" />')
    if bed_type:
        lines.append(f'    <metadata key="curr_bed_type" value="{bed_type}" />')
    for index, entry in enumerate(filament_used_g, start=1):
        used = float(entry.get("used_g") or 0.0)
        ftype = str(entry.get("type") or "")
        color = str(entry.get("color") or "#") or "#"
        tool = int(entry.get("tool", index - 1)) + 1
        lines.append(f'    <filament id="{tool}" used_g="{used:.2f}" type="{ftype}" color="{color}" />')
    lines.append("  </plate>")
    lines.append("</config>")
    return ("\n".join(lines)).encode("utf-8")


def _clean_printer_model(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = str(raw).strip()
    if cleaned.startswith("# "):
        cleaned = cleaned[2:].strip()
    cleaned = re.sub(r"\s+0\.\d+\s+nozzle$", "", cleaned, flags=re.IGNORECASE)
    return cleaned or None


def _extract_start_gcode_head(gcode: str) -> str:
    """Extrahiert den Startblock vor der ersten Schicht fuer Metadata/project_settings.config."""
    for marker in ("; LAYER 0", ";LAYER_CHANGE", "; EXECUTABLE_BLOCK_START"):
        pos = gcode.find(marker)
        if pos > 0:
            return gcode[: min(pos, 65536)]
    return gcode[:16384]


def _project_settings_config(
    *,
    gcode: str,
    filament_used_g: list[dict[str, Any]],
    bed_type: str | None,
    printer_model: str | None,
    nozzle_diameter: float | None,
) -> bytes:
    payload: dict[str, Any] = {
        "machine_start_gcode": _extract_start_gcode_head(gcode),
    }
    clean_model = _clean_printer_model(printer_model)
    if clean_model:
        payload["printer_model"] = clean_model
    if nozzle_diameter is not None:
        payload["nozzle_diameter"] = [str(nozzle_diameter)]
    if bed_type:
        payload["curr_bed_type"] = bed_type
    if filament_used_g:
        payload["filament_type"] = [str(e.get("type") or "") for e in filament_used_g]
        payload["filament_colour"] = [str(e.get("color") or "#") or "#" for e in filament_used_g]
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def build_gcode_3mf(
    gcode: str,
    *,
    plate_number: int = 1,
    print_time_seconds: int | None = None,
    filament_used_g: list[dict[str, Any]] | None = None,
    bed_type: str | None = None,
    thumbnail_png: bytes | None = None,
    printer_model: str | None = None,
    nozzle_diameter: float | None = None,
) -> bytes:
    """Pack raw G-code text into a `.gcode.3mf` container; returns the ZIP bytes.

    `filament_used_g` takes one entry per extruder whose slice contributed:
    `{slot, tool, used_g, type, color}` — `tool` is 0-based (matches the
    kernel's stats); it becomes the 1-based `id` the metadata reader and the
    printer's AMS report expect. When ``thumbnail_png`` is provided, both
    ``Metadata/plate_<n>.png`` and ``Metadata/plate_<n>_small.png`` are
    embedded so library & archive cards render a preview immediately.
    """
    clean = plate_number if plate_number >= 1 else 1
    gcode_bytes = gcode.encode("utf-8")
    fil_entries = filament_used_g or []
    members: list[tuple[str, bytes]] = [
        ("[Content_Types].xml", _content_types()),
        ("_rels/.rels", _root_rels()),
        ("3D/3dmodel.model", _minimal_model_raw(clean)),
        (
            "Metadata/slice_info.config",
            _slice_info(
                plate_number=clean,
                print_time_seconds=print_time_seconds,
                filament_used_g=fil_entries,
                bed_type=bed_type,
            ),
        ),
        (f"Metadata/plate_{clean}.gcode", gcode_bytes),
        (f"Metadata/plate_{clean}.gcode.md5", _md5_sidecar(gcode_bytes)),
    ]
    if printer_model or nozzle_diameter is not None or bed_type or fil_entries:
        members.append(
            (
                "Metadata/project_settings.config",
                _project_settings_config(
                    gcode=gcode,
                    filament_used_g=fil_entries,
                    bed_type=bed_type,
                    printer_model=printer_model,
                    nozzle_diameter=nozzle_diameter,
                ),
            )
        )
    if thumbnail_png:
        members.append((f"Metadata/plate_{clean}.png", thumbnail_png))
        try:
            from backend.app.services.library_thumbnail_service import make_small_plate_thumbnail

            members.append((f"Metadata/plate_{clean}_small.png", make_small_plate_thumbnail(thumbnail_png)))
        except Exception as exc:
            logger.debug("Skipping small plate thumbnail resize: %s", exc)

    import io

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in members:
            info = zipfile.ZipInfo(name)
            info.date_time = (2026, 1, 1, 0, 0, 0)
            zf.writestr(info, data)
    return buffer.getvalue()
