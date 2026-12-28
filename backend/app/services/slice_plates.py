"""„Eine Datei pro Platte“: einen Auftrag über alle Platten in einzelne Läufe aufteilen."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import HTTPException

from backend.app.schemas.slicer import SliceRequest
from backend.app.services.slicer_3mf_convert import count_plates_in_3mf, plates_with_objects_in_3mf

# (Platte, Anzahl der Platten in der Datei); None für einen Auftrag, der ein einziger Lauf bleibt
PlateOf = tuple[int, int] | None


def split(model_bytes: bytes, model_filename: str, request: SliceRequest) -> list[tuple[str, SliceRequest, PlateOf]]:
    """Die Läufe, für die ein Auftrag steht: ``(Dateiname, Auftrag, plate_of)``.

    Leere Platten fallen weg, der Slicer lehnt sie ab. Eine Datei mit nur einer Platte bleibt ein Lauf.
    """
    if request.plate != 0 or not request.one_file_per_plate or not model_filename.lower().endswith(".3mf"):
        return [(model_filename, request, None)]
    count = count_plates_in_3mf(model_bytes)
    plates = plates_with_objects_in_3mf(model_bytes)
    if count <= 1 or not plates:
        return [(model_filename, request, None)]
    stem, extension = model_filename.rsplit(".", 1)
    return [
        (
            f"{stem} - Platte {plate}.{extension}",
            request.model_copy(update={"plate": plate, "one_file_per_plate": False}),
            (plate, count),
        )
        for plate in plates
    ]


async def run_each(
    slice_one: Callable[[str, SliceRequest, PlateOf], Awaitable[Any]],
    model_bytes: bytes,
    model_filename: str,
    request: SliceRequest,
) -> list[Any]:
    """Alle Läufe nacheinander ausführen. Scheitert eine Platte, bleiben die fertigen Dateien davor erhalten."""
    done: list[Any] = []
    for name, part, plate_of in split(model_bytes, model_filename, request):
        try:
            done.append(await slice_one(name, part, plate_of))
        except HTTPException as exc:
            if plate_of is None:
                raise
            saved = f" Schon gespeichert: {len(done)}." if done else ""
            raise HTTPException(
                status_code=exc.status_code,
                detail=f"Platte {plate_of[0]} von {plate_of[1]} ist fehlgeschlagen: {exc.detail}{saved}",
            ) from exc
    return done
