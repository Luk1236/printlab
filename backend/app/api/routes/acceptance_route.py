"""API für die Abnahme am eigenen Drucker."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.permissions import Permission
from backend.app.services import acceptance

router = APIRouter(prefix="/acceptance", tags=["acceptance"])


class AcceptanceResult(BaseModel):
    result: Literal["ok", "failed"] | None
    note: str = Field(default="", max_length=500)


@router.get("")
async def get_acceptance(_=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ)):
    return acceptance.overview()


@router.put("/{feature}")
async def set_acceptance(
    feature: str, data: AcceptanceResult, _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL)
):
    try:
        return acceptance.record(feature, data.result, data.note.strip())
    except KeyError as exc:
        raise HTTPException(404, "Unknown feature") from exc
