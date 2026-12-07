"""WLED-Endpunkte eines Druckers (Upstream #3124), eigenes Modul neben printers.py."""

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.database import get_db
from backend.app.core.permissions import Permission
from backend.app.models.printer import Printer
from backend.app.schemas.wled import WLEDConnectionInfo, WLEDPreset, WLEDPresetListRequest, WLEDPresetTestRequest
from backend.app.services.wled import WLEDResponseError, wled_manager

router = APIRouter(prefix="/printers", tags=["printers"])


async def _ensure_printer(db: AsyncSession, printer_id: int) -> None:
    if not await db.scalar(select(Printer.id).where(Printer.id == printer_id)):
        raise HTTPException(404, "Printer not found")


@router.post("/{printer_id}/wled/presets", response_model=list[WLEDPreset])
async def list_wled_presets(
    printer_id: int,
    request: WLEDPresetListRequest,
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_UPDATE),
    db: AsyncSession = Depends(get_db),
):
    """Read existing presets from WLED without changing its configuration."""
    await _ensure_printer(db, printer_id)
    try:
        return await wled_manager.list_presets(request.base_url)
    except httpx.HTTPStatusError as exc:
        raise HTTPException(502, f"WLED returned HTTP {exc.response.status_code}") from exc
    except (httpx.HTTPError, WLEDResponseError) as exc:
        raise HTTPException(502, "Could not load WLED presets") from exc


@router.post("/{printer_id}/wled/test-connection", response_model=WLEDConnectionInfo)
async def test_wled_connection(
    printer_id: int,
    request: WLEDPresetListRequest,
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_UPDATE),
    db: AsyncSession = Depends(get_db),
):
    """Check WLED connectivity and return its optional identity."""
    await _ensure_printer(db, printer_id)
    try:
        return await wled_manager.get_info(request.base_url)
    except httpx.HTTPStatusError as exc:
        raise HTTPException(502, f"WLED returned HTTP {exc.response.status_code}") from exc
    except (httpx.HTTPError, WLEDResponseError) as exc:
        raise HTTPException(502, "Could not connect to WLED") from exc


@router.post("/{printer_id}/wled/test-preset")
async def test_wled_preset(
    printer_id: int,
    request: WLEDPresetTestRequest,
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_UPDATE),
    db: AsyncSession = Depends(get_db),
):
    """Activate one validated preset without changing stored configuration."""
    await _ensure_printer(db, printer_id)
    if not await wled_manager.test_preset(printer_id, request.base_url, request.preset_id):
        raise HTTPException(502, "Could not activate WLED preset")
    return {"success": True}
