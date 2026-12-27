"""API für Störungen, die ein Drucker von selbst übergehen darf."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.database import get_db
from backend.app.core.permissions import Permission
from backend.app.models.printer import Printer
from backend.app.services.fault_auto_ignore import fault_auto_ignore

router = APIRouter(prefix="/printers", tags=["fault-auto-ignore"])

GroupKey = Literal["plate_type", "plate_marker", "plate_missing", "camera", "first_layer", "spaghetti"]


class FaultAutoIgnoreUpdate(BaseModel):
    groups: list[GroupKey]


async def _require_printer(db: AsyncSession, printer_id: int) -> None:
    if await db.get(Printer, printer_id) is None:
        raise HTTPException(404, "Printer not found")


@router.get("/{printer_id}/fault-auto-ignore")
async def get_fault_auto_ignore(
    printer_id: int,
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
    db: AsyncSession = Depends(get_db),
):
    await _require_printer(db, printer_id)
    return fault_auto_ignore.status(printer_id)


@router.put("/{printer_id}/fault-auto-ignore")
async def set_fault_auto_ignore(
    printer_id: int,
    data: FaultAutoIgnoreUpdate,
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
    db: AsyncSession = Depends(get_db),
):
    await _require_printer(db, printer_id)
    return fault_auto_ignore.configure(printer_id, data.groups)
