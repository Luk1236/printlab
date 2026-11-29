"""API-Router für Fertigwaren-Lager & „Order-to-Print“-Abgleich (E1)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.permissions import Permission
from backend.app.services import finished_goods

router = APIRouter(prefix="/finished-goods", tags=["finished-goods"])


class FinishedGoodUpsert(BaseModel):
    sku: str = Field(..., min_length=1, max_length=80)
    name: str = Field("", max_length=120)
    quantity_on_hand: int = Field(0, ge=0)
    min_stock: int = Field(0, ge=0)
    bin_location: str = Field("", max_length=60)
    library_file_id: int | None = None
    archive_id: int | None = None
    filament_material: str = Field("PLA", max_length=40)
    unit_price_eur: float = Field(0.0, ge=0.0)
    notes: str = Field("", max_length=500)


class StockAdjustRequest(BaseModel):
    delta: int
    reason: str = Field("", max_length=200)


class OrderLineItem(BaseModel):
    sku: str = Field(..., min_length=1, max_length=80)
    quantity: int = Field(1, ge=1)
    title: str = ""
    filament_material: str = "PLA"


class OrderCheckRequest(BaseModel):
    items: list[OrderLineItem] = Field(..., min_length=1)
    reserve: bool = False


@router.get("")
async def list_finished_goods(
    _=RequirePermissionIfAuthEnabled(Permission.INVENTORY_READ),
) -> dict[str, Any]:
    items = finished_goods.list_items()
    return {"items": items, "count": len(items)}


@router.get("/low-stock")
async def get_low_stock_goods(
    _=RequirePermissionIfAuthEnabled(Permission.INVENTORY_READ),
) -> dict[str, Any]:
    items = finished_goods.low_stock_items()
    return {"items": items, "count": len(items)}


@router.post("")
async def upsert_finished_good(
    body: FinishedGoodUpsert,
    _=RequirePermissionIfAuthEnabled(Permission.INVENTORY_UPDATE),
) -> dict[str, Any]:
    try:
        item = finished_goods.upsert_item(body.model_dump())
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"item": item}


@router.post("/{sku}/adjust")
async def adjust_finished_good_stock(
    sku: str,
    body: StockAdjustRequest,
    _=RequirePermissionIfAuthEnabled(Permission.INVENTORY_UPDATE),
) -> dict[str, Any]:
    try:
        item = finished_goods.adjust_stock(sku, body.delta, body.reason)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"item": item}


@router.delete("/{sku}")
async def delete_finished_good(
    sku: str,
    _=RequirePermissionIfAuthEnabled(Permission.INVENTORY_DELETE),
) -> dict[str, Any]:
    if not finished_goods.delete_item(sku):
        raise HTTPException(404, f"SKU {sku.strip().upper()} nicht gefunden.")
    return {"deleted": True, "sku": sku.strip().upper()}


@router.post("/check-order")
async def check_order_against_finished_goods(
    body: OrderCheckRequest,
    _=RequirePermissionIfAuthEnabled(Permission.INVENTORY_READ),
) -> dict[str, Any]:
    return finished_goods.plan_order_fulfillment([i.model_dump() for i in body.items], reserve=body.reserve)
