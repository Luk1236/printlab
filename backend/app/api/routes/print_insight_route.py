"""Schrittverlauf des Drucks und Fehlertexte in der Sprache der Oberfläche."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.database import get_db
from backend.app.core.permissions import Permission
from backend.app.models.printer import Printer
from backend.app.services import print_steps
from backend.app.services.hms_errors import translate_fault

router = APIRouter(prefix="/printers", tags=["printers"])


async def _printer(db: AsyncSession, printer_id: int) -> Printer:
    printer = await db.get(Printer, printer_id)
    if printer is None:
        raise HTTPException(404, "Printer not found")
    return printer


@router.get("/{printer_id}/steps")
async def get_print_steps(
    printer_id: int,
    db: AsyncSession = Depends(get_db),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
):
    """Alle Schritte seit dem Druckstart, der laufende getrennt."""
    await _printer(db, printer_id)
    return print_steps.snapshot(printer_id)


@router.get("/{printer_id}/fault-texts")
async def get_fault_texts(
    printer_id: int,
    lang: str = Query(max_length=10),
    codes: str = Query(max_length=2000, description="Kommagetrennte Fehlercodes (8 oder 16 Hex-Zeichen)"),
    db: AsyncSession = Depends(get_db),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
):
    """``{Code: Text}``; Codes ohne Übersetzung fehlen, dann gilt der englische Text aus dem Status."""
    printer = await _printer(db, printer_id)
    model = (printer.serial_number or "")[:3]
    wanted = {code.strip().upper() for code in codes.split(",") if code.strip()}
    texts = {code: translate_fault(code, model, lang) for code in sorted(wanted)[:100]}
    return {code: text for code, text in texts.items() if text}
