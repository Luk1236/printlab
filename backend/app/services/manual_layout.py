"""Von Hand gedrehte und verschobene Objekte vor dem Slicen einrechnen und ihren Platz prüfen.

Gerechnet wird auf einer Kopie; die Datei in der Bibliothek bleibt unverändert. Automatisches Ausrichten geht vor
Drehungen, automatisches Anordnen vor Verschiebungen, genau wie die gesperrten Felder im Slice-Dialog.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from fastapi import HTTPException

from backend.app.schemas.slicer import ObjectRotation, SliceRequest
from backend.app.services.model_layout import ModelLayoutError, validate_model_layout
from backend.app.services.model_orientation import ObjectRotationError, apply_object_rotations
from backend.app.services.plate_copies import PlateCopiesError, repeat_plate
from backend.app.services.printer_bed import bed_bounds_from_3mf, bed_bounds_from_profile


@dataclass(frozen=True)
class ManualLayout:
    """Das veränderte Modell und die Objekte, die der Nutzer angefasst hat."""

    source_bytes: bytes
    model_bytes: bytes
    edited: frozenset[int]


def _effective(rotation: ObjectRotation, request: SliceRequest, *, is_3mf: bool) -> ObjectRotation:
    turned = not request.auto_orient
    moved = is_3mf and not request.auto_arrange and request.copies == 1
    return ObjectRotation(
        instance_index=rotation.instance_index,
        x=rotation.x if turned else 0,
        y=rotation.y if turned else 0,
        z=rotation.z if turned else 0,
        # Eine einzelne STL setzt der Slicer immer in die Mitte
        translate_x_mm=rotation.translate_x_mm if moved else 0,
        translate_y_mm=rotation.translate_y_mm if moved else 0,
    )


async def apply(request: SliceRequest, model_bytes: bytes, model_filename: str) -> ManualLayout:
    """Drehungen und Verschiebungen in die Modelldatei rechnen, danach die Platte so oft wie gewünscht wiederholen."""
    is_3mf = model_filename.lower().endswith(".3mf")
    edits = [_effective(rotation, request, is_3mf=is_3mf) for rotation in request.object_rotations]
    edits = [edit for edit in edits if any(edit.model_dump(exclude={"instance_index"}).values())]
    if request.copies > 1 and not is_3mf:
        raise HTTPException(
            status_code=400,
            detail="Kopien gehen nur mit 3MF-Dateien. Mehrere STL kommen über „Zu 3MF kombinieren“ auf eine Platte.",
        )
    changed = model_bytes
    try:
        if edits:
            changed = await asyncio.to_thread(apply_object_rotations, model_bytes, model_filename, edits)
        if request.copies > 1:
            changed = await asyncio.to_thread(repeat_plate, changed, request.plate or 1, request.copies)
    except (ObjectRotationError, PlateCopiesError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ManualLayout(model_bytes, changed, frozenset(edit.instance_index for edit in edits))


async def check(
    layout: ManualLayout,
    placed_bytes: bytes,
    model_filename: str,
    *,
    plate: int | None,
    printer_json: str | None,
    resolve_printer: Callable[[str], Awaitable[dict]],
    other_model: bool,
) -> None:
    """Ablehnen, was über den Rand ragt oder ein anderes Objekt berührt.

    ``printer_json`` ist None, wenn mit den Einstellungen der Datei gesliced wird. ``other_model``: Die Datei ist für ein
    anderes Druckermodell, der Slicer rückt dann alles auf dessen Platte zurecht. Eine STL mit einem Objekt zentriert er
    selbst und meldet, wenn sie nicht passt.
    """
    if not layout.edited or not model_filename.lower().endswith(".3mf"):
        return
    source_bed = bed_bounds_from_3mf(layout.source_bytes)
    if printer_json is None:
        bed = source_bed
    else:
        bed = bed_bounds_from_profile(printer_json) or bed_bounds_from_profile(await resolve_printer(printer_json))
    if bed is None or (other_model and source_bed is None):
        raise HTTPException(
            status_code=400,
            detail=(
                "Die Plattengröße ist nicht bekannt, deshalb lässt sich der Platz der gedrehten Objekte nicht prüfen. "
                "Bitte „Automatisch anordnen“ einschalten."
            ),
        )
    try:
        await asyncio.to_thread(
            validate_model_layout,
            placed_bytes,
            layout.source_bytes,
            model_filename,
            bed_bounds=bed,
            plate=plate,
            retarget_source_bed_bounds=source_bed if other_model else None,
            source_bed_bounds=source_bed,
            edited_instance_indices=set(layout.edited),
        )
    except (ModelLayoutError, ObjectRotationError) as exc:
        raise HTTPException(
            status_code=400,
            detail=(
                "So passt das gedrehte oder verschobene Objekt nicht auf die Platte. Bitte verschieben oder "
                f"„Automatisch anordnen“ einschalten. ({exc})"
            ),
        ) from exc
