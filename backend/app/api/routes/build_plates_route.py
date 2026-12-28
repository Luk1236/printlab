"""API für eigene Druckplatten."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.database import get_db
from backend.app.core.permissions import Permission
from backend.app.models.printer import Printer
from backend.app.services import plate_type
from backend.app.services.build_plates import build_plates

router = APIRouter(prefix="/build-plates", tags=["build-plates"])

Material = Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, min_length=1, max_length=20)]


class BuildPlateValues(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    # Die Platte von Bambu, für die der Slicer rechnet
    base: str
    # Betttemperatur für jedes Filament auf dieser Platte; None übernimmt die des Filaments
    bed_temp: int | None = Field(default=None, ge=0, le=120)
    # Leer heißt: alle
    materials: list[Material] = Field(default_factory=list, max_length=30)
    ignore: list[Literal["plate_type", "plate_marker", "plate_missing"]] = Field(default_factory=list)

    @field_validator("base")
    @classmethod
    def _known_base(cls, value: str) -> str:
        normalized = plate_type.normalize_bed_type(value)
        if normalized is None:
            raise ValueError("unknown build plate type")
        return normalized


class LoadedPlate(BaseModel):
    plate_id: str | None = None


@router.get("")
async def list_build_plates(_=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ)):
    return build_plates.overview()


@router.post("", status_code=201)
async def add_build_plate(values: BuildPlateValues, _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL)):
    try:
        return build_plates.save(values.model_dump())
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.put("/{plate_id}")
async def change_build_plate(
    plate_id: str, values: BuildPlateValues, _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL)
):
    try:
        return build_plates.save(values.model_dump(), plate_id)
    except KeyError as exc:
        raise HTTPException(404, "Build plate not found") from exc


@router.delete("/{plate_id}", status_code=204)
async def delete_build_plate(plate_id: str, _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL)):
    try:
        build_plates.delete(plate_id)
    except KeyError as exc:
        raise HTTPException(404, "Build plate not found") from exc


@router.put("/loaded/{printer_id}")
async def set_loaded_build_plate(
    printer_id: int,
    data: LoadedPlate,
    db: AsyncSession = Depends(get_db),
    # Schaltet auch das Übergehen der Fehler dieser Platte scharf, deshalb das Recht zum Steuern
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
):
    if await db.get(Printer, printer_id) is None:
        raise HTTPException(404, "Printer not found")
    if data.plate_id is not None:
        plate = build_plates.get(data.plate_id)
        if plate is None:
            raise HTTPException(404, "Build plate not found")
        await plate_type.set_loaded_bed_type(db, printer_id, plate["base"])
    build_plates.set_loaded(printer_id, data.plate_id)
    return build_plates.overview()
