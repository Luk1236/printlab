"""API-Endpunkte für intelligente Warteschlangen-Materialprüfung & Nachbestell-CSV (Paket 3B)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.database import get_db
from backend.app.core.permissions import Permission
from backend.app.services.queue_material_precheck import build_reorder_csv, evaluate_queue_materials

router = APIRouter(prefix="/queue-precheck", tags=["queue"])


@router.get("", response_model=dict[str, Any])
async def get_queue_material_precheck(
    db: AsyncSession = Depends(get_db),
    _=RequirePermissionIfAuthEnabled(Permission.QUEUE_READ),
) -> dict[str, Any]:
    """Prüft für alle offenen Queue-Aufträge, ob das Spuleninventar ausreicht."""
    return await evaluate_queue_materials(db)


@router.get("/reorder.csv")
async def download_queue_material_reorder_csv(
    db: AsyncSession = Depends(get_db),
    _=RequirePermissionIfAuthEnabled(Permission.QUEUE_READ),
) -> Response:
    """Exportiert Engpass-Materialien der Warteschlange als Excel-kompatible CSV."""
    report = await evaluate_queue_materials(db)
    csv_text = build_reorder_csv(report)
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="queue_material_nachbestellung.csv"'},
    )
