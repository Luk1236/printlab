"""Abfallbilanz der Mehrfarbdrucke. Vor ``archives`` einhängen, damit ``/archives/{id}`` den Pfad nicht schluckt."""

from __future__ import annotations

from datetime import date, datetime, time, timezone

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.api.routes.archive_helpers import _apply_run_user_filter, _validate_user_filter_permission
from backend.app.api.routes.settings import get_setting
from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.database import get_db
from backend.app.core.permissions import Permission
from backend.app.models.print_log import PrintLogEntry
from backend.app.models.user import User
from backend.app.services.filament_waste import balance

router = APIRouter(prefix="/archives", tags=["archives"])


class WasteMonth(BaseModel):
    month: str
    grams: float
    cost: float
    prints: int


class WastePrint(BaseModel):
    archive_id: int
    name: str
    date: datetime
    changes: int
    grams: float
    cost: float
    share_percent: float | None
    order_saving_grams: float
    worst_change: str | None
    worst_change_grams: float


class WasteBalance(BaseModel):
    total_grams: float
    total_cost: float
    share_percent: float
    prints: int
    measuring: bool
    months: list[WasteMonth]
    top: list[WastePrint]


@router.get("/stats/waste", response_model=WasteBalance)
async def waste_balance(
    date_from: date | None = Query(None),
    date_to: date | None = Query(None),
    created_by_id: int | None = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User | None = RequirePermissionIfAuthEnabled(Permission.STATS_READ),
):
    """Spülabfall der Mehrfarbdrucke: gesamt, je Monat und die Drucke mit dem meisten Abfall."""
    _validate_user_filter_permission(current_user, created_by_id)
    conditions = []
    if date_from:
        conditions.append(PrintLogEntry.created_at >= datetime.combine(date_from, time.min, tzinfo=timezone.utc))
    if date_to:
        conditions.append(PrintLogEntry.created_at <= datetime.combine(date_to, time.max, tzinfo=timezone.utc))
    _apply_run_user_filter(conditions, created_by_id)
    try:
        cost_per_kg = float(await get_setting(db, "default_filament_cost") or 25.0)
    except ValueError:
        cost_per_kg = 25.0
    return await balance(db, conditions, cost_per_kg)
