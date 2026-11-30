"""API-Endpunkte für dynamische Stromtarif- und PV-Überschuss-Steuerung."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.database import get_db
from backend.app.core.permissions import Permission
from backend.app.services import energy_tariff

router = APIRouter(prefix="/energy-tariff", tags=["energy-tariff"])


class TariffConfigUpdate(BaseModel):
    enabled: bool | None = None
    provider: Literal["manual", "awattar_de", "tibber", "ha_solar"] | None = None
    max_price_ct_kwh: float | None = Field(default=None, ge=0.0, le=500.0)
    manual_price_ct_kwh: float | None = Field(default=None, ge=0.0, le=500.0)
    min_solar_surplus_w: float | None = Field(default=None, ge=0.0, le=50000.0)
    ha_solar_entity: str | None = Field(default=None, max_length=160)
    api_token: str | None = Field(default=None, max_length=300)
    fallback_allow_print: bool | None = None


@router.get("/config", response_model=dict[str, Any])
async def get_tariff_config(
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
) -> dict[str, Any]:
    return energy_tariff.get_tariff_config()


@router.put("/config", response_model=dict[str, Any])
async def put_tariff_config(
    body: TariffConfigUpdate,
    _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
) -> dict[str, Any]:
    try:
        return energy_tariff.update_tariff_config(body.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/window", response_model=dict[str, Any])
async def get_dispatch_window(
    current_price_ct: float | None = Query(default=None, ge=-100.0, le=500.0),
    solar_surplus_w: float | None = Query(default=None, ge=0.0, le=50000.0),
    db: AsyncSession = Depends(get_db),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
) -> dict[str, Any]:
    return await energy_tariff.evaluate_dispatch_window(
        current_price_ct=current_price_ct,
        solar_surplus_w=solar_surplus_w,
        db=db,
    )


@router.get("/cost-estimate", response_model=dict[str, float])
async def get_cost_estimate(
    kwh: float = Query(..., ge=0.0, le=10000.0),
    price_ct_kwh: float | None = Query(default=None, ge=-100.0, le=500.0),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
) -> dict[str, float]:
    return energy_tariff.estimate_job_energy_cost(kwh, price_ct_kwh=price_ct_kwh)
