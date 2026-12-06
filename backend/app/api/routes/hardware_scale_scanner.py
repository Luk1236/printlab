"""API-Router für HX711-Wägezelle und Handscanner 'Scan-to-Action' (Phase 21).

T7d-01/T7d-02: Beide Geräte-Familien sind hier reine Simulationen ohne
Hardware-Anbindung. Messende/schreibende Endpunkte stehen deshalb hinter
Einstellungs-Schaltern (``scale_stub_enabled`` bzw. ``scanner_stub_enabled``,
jeweils Standard: aus). Ausgeschaltet antworten sie mit HTTP 503 und einem
klaren Handlungsvorschlag — kein Erfolg, keine erfundenen Messwerte.
Eingeschaltet bleibt die Route, antwortet aber mit ``"simulated": true``
(Antwort und Protokoll).
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.api.routes.settings import get_setting
from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.database import get_db
from backend.app.core.permissions import Permission
from backend.app.services.handheld_scanner import (
    assign_spool_live,
    assign_spool_to_printer_slot,
    process_barcode_input,
    resolve_barcode_live,
)
from backend.app.services.spool_scale_hx711 import (
    calibrate_scale,
    get_scale_status,
    read_spool_net_weight,
    tare_scale,
    verify_job_filament_preflight,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/hardware", tags=["hardware-scale-scanner"])

_SCANNER_STUB_KEY = "scanner_stub_enabled"
_SCALE_STUB_KEY = "scale_stub_enabled"


async def _stub_enabled(db: AsyncSession, key: str) -> bool:
    """Read the simulation switch; both stubs default to OFF."""
    value = await get_setting(db, key)
    return bool(value) and str(value).strip().lower() == "true"


async def _require_scanner_stub(db: AsyncSession = Depends(get_db)) -> bool:
    if not await _stub_enabled(db, _SCANNER_STUB_KEY):
        raise HTTPException(
            status_code=503,
            detail=(
                "Der Handscanner ist eine Simulation ohne echte Hardware und ist deshalb deaktiviert. "
                "Handlungsbedarf: Scanner-Hardware anschließen oder die Simulation in den Einstellungen "
                f"einschalten („{_SCANNER_STUB_KEY}“)."
            ),
        )
    return True


async def _require_scale_stub(db: AsyncSession = Depends(get_db)) -> bool:
    if not await _stub_enabled(db, _SCALE_STUB_KEY):
        raise HTTPException(
            status_code=503,
            detail=(
                "Die HX711-Wägezelle ist eine Simulation ohne echte Hardware und ist deshalb deaktiviert. "
                "Handlungsbedarf: Waagen-Hardware (HX711 an GPIO) anschließen oder die Simulation in den "
                f"Einstellungen einschalten („{_SCALE_STUB_KEY}“)."
            ),
        )
    logger.warning("[HX711][SIMULATED] Messwert/Schreibvorgang auf simulierten Waagendaten ausgeführt.")
    return True


async def _scanner_stub_state(db: AsyncSession = Depends(get_db)) -> bool:
    return await _stub_enabled(db, _SCANNER_STUB_KEY)


async def _scale_stub_state(db: AsyncSession = Depends(get_db)) -> bool:
    return await _stub_enabled(db, _SCALE_STUB_KEY)


class CalibrateScaleRequest(BaseModel):
    known_weight_grams: float = Field(..., gt=0.0, description="Referenzgewicht auf der Waage in Gramm")


class ReadSpoolRequest(BaseModel):
    spool_type: str = Field(
        "bambu_reusable", description="Spulentyp (bambu_reusable, polymaker, prusament, cardboard...)"
    )
    custom_tare_grams: float | None = Field(None, ge=0.0, description="Individuelles Leergewicht des Spulenkörpers")


class VerifyScalePreflightRequest(BaseModel):
    required_grams: float = Field(..., gt=0.0, description="Für den Druckauftrag benötigtes Filament in Gramm")
    spool_type: str = Field("bambu_reusable")
    safety_margin_grams: float = Field(10.0, ge=0.0)


class ScannerInputRequest(BaseModel):
    raw_barcode: str = Field(
        ..., min_length=1, max_length=256, description="Gescannter Barcode, QR-Code oder RFID-Text"
    )


class AssignSpoolRequest(BaseModel):
    spool_id: str = Field(..., min_length=1)
    printer_id: str = Field(..., min_length=1)
    tray_slot: int = Field(0, ge=0, le=15, description="AMS Slot 0..15 oder 254 für extern")


class LiveAssignSpoolRequest(BaseModel):
    spool_id: int = Field(..., gt=0)
    printer_id: int = Field(..., gt=0)
    ams_id: int = Field(0, ge=0, le=255)
    tray_id: int = Field(0, ge=0, le=3)


# --- HX711 Spool Scale Endpoints ---


@router.get("/scale/status", response_model=dict[str, Any])
async def get_hx711_scale_status(
    stub_enabled: bool = Depends(_scale_stub_state),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
) -> dict[str, Any]:
    """Liefert Status, GPIO-Pins und Kalibrierung der HX711 Spulen-Wägezelle."""
    status = get_scale_status()
    status["stub_enabled"] = stub_enabled
    return status


@router.post("/scale/tare", response_model=dict[str, Any])
async def tare_hx711_scale(
    stub_enabled: bool = Depends(_require_scale_stub),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
) -> dict[str, Any]:
    """Nullt die Wägezelle mit aufgelegtem Wiegeteller (Simulation)."""
    result = tare_scale()
    result["simulated"] = True
    return result


@router.post("/scale/calibrate", response_model=dict[str, Any])
async def calibrate_hx711_scale(
    req: CalibrateScaleRequest,
    stub_enabled: bool = Depends(_require_scale_stub),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
) -> dict[str, Any]:
    """Kalibriert den Messfaktor anhand eines bekannten Gewichts (Simulation)."""
    try:
        result = calibrate_scale(known_weight_grams=req.known_weight_grams)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    result["simulated"] = True
    return result


@router.post("/scale/read-spool", response_model=dict[str, Any])
async def read_spool_weight_measurement(
    req: ReadSpoolRequest,
    stub_enabled: bool = Depends(_require_scale_stub),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
) -> dict[str, Any]:
    """Liest das Bruttogewicht und berechnet das Netto-Filamentgewicht (Simulation)."""
    result = read_spool_net_weight(
        spool_type=req.spool_type,
        custom_tare_grams=req.custom_tare_grams,
    )
    result["simulated"] = True
    return result


@router.post("/scale/verify-preflight", response_model=dict[str, Any])
async def verify_scale_filament_preflight(
    req: VerifyScalePreflightRequest,
    stub_enabled: bool = Depends(_require_scale_stub),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
) -> dict[str, Any]:
    """Prüft, ob die gewogene Spule genügend Material hat (Simulation; nie echte Freigabe)."""
    result = verify_job_filament_preflight(
        required_grams=req.required_grams,
        spool_type=req.spool_type,
        safety_margin_grams=req.safety_margin_grams,
    )
    result["simulated"] = True
    return result


# --- Handheld Scanner Endpoints ---


@router.get("/scanner/status", response_model=dict[str, Any])
async def get_scanner_stub_status(
    stub_enabled: bool = Depends(_scanner_stub_state),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
) -> dict[str, Any]:
    """Zeigt, ob der Handscanner-Stub aktiviert ist (T7d-01)."""
    return {"stub_enabled": stub_enabled, "setting": _SCANNER_STUB_KEY}


@router.post("/scanner/scan", response_model=dict[str, Any])
async def receive_scanner_input(
    req: ScannerInputRequest,
    stub_enabled: bool = Depends(_require_scanner_stub),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
) -> dict[str, Any]:
    """Verarbeitet Scans von Barcode-/QR-Handscannern ('Scan-to-Action')."""
    logger.info("[HandScanner][SIMULATED] Scan-Verarbeitung (Barcode '%s') im Simulationsmodus.", req.raw_barcode)
    try:
        return process_barcode_input(req.raw_barcode, simulated=True)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.post("/scanner/assign-spool-to-slot", response_model=dict[str, Any])
async def assign_scanned_spool(
    req: AssignSpoolRequest,
    stub_enabled: bool = Depends(_require_scanner_stub),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
) -> dict[str, Any]:
    """Verknüpft eine gescannte Spule mit dem Ziel-Drucker (nur Simulation)."""
    try:
        return assign_spool_to_printer_slot(
            spool_id=req.spool_id,
            printer_id=req.printer_id,
            tray_slot=req.tray_slot,
            simulated=True,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.post("/scanner/resolve", response_model=dict[str, Any])
async def resolve_scanner_barcode_live(
    req: ScannerInputRequest,
    db: AsyncSession = Depends(get_db),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
) -> dict[str, Any]:
    """Loest gescannte 1D/2D-Codes eines USB-/Bluetooth-HID-Scanners live gegen die DB auf."""
    try:
        return await resolve_barcode_live(req.raw_barcode, db)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.post("/scanner/assign-live", response_model=dict[str, Any])
async def assign_scanned_spool_live(
    req: LiveAssignSpoolRequest,
    db: AsyncSession = Depends(get_db),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
) -> dict[str, Any]:
    """Speichert eine per Scanner gewaehlte Spulen->Drucker/AMS-Slot-Zuweisung live in der DB."""
    try:
        return await assign_spool_live(
            spool_id=req.spool_id,
            printer_id=req.printer_id,
            ams_id=req.ams_id,
            tray_id=req.tray_id,
            db=db,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
