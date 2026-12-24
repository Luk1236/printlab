"""API-Router für HX711-Wägezelle und Handscanner 'Scan-to-Action' (Phase 21).

Waage: mit ``PUT /scale/hardware`` eingeschaltet misst sie echt. Sonst antwortet sie nur bei eingeschalteter
Simulation (``scale_stub_enabled``) und markiert das mit ``simulated: true``; ohne beides HTTP 503. Ein Messfehler
der echten Waage ist ebenfalls 503, nie ein Ersatzwert.

Handscanner: löst Codes gegen die Datenbank auf und speichert Zuweisungen. Nur mit ``scanner_stub_enabled`` kommen
stattdessen markierte Demo-Daten.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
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
    ScaleError,
    calibrate_scale,
    configure_hardware,
    get_scale_status,
    is_hardware_enabled,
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


async def _scale_simulated(db: AsyncSession = Depends(get_db)) -> bool:
    """``False`` bei echter Waage, ``True`` bei eingeschalteter Simulation, sonst 503."""
    if is_hardware_enabled():
        return False
    if not await _stub_enabled(db, _SCALE_STUB_KEY):
        raise HTTPException(
            status_code=503,
            detail=(
                "Es ist keine HX711-Wägezelle eingeschaltet. "
                "Handlungsbedarf: Waagen-Hardware (HX711 an GPIO) anschließen und einschalten oder die Simulation in den "
                f"Einstellungen einschalten („{_SCALE_STUB_KEY}“)."
            ),
        )
    logger.warning("[HX711][SIMULATED] Messwert/Schreibvorgang auf simulierten Waagendaten ausgeführt.")
    return True


async def _measure(simulated: bool, func: Callable[..., dict[str, Any]], **kwargs: Any) -> dict[str, Any]:
    """Misst im Worker-Thread (die echte Waage braucht bis zu einigen Sekunden) und markiert die Herkunft."""
    try:
        result = await asyncio.to_thread(func, **kwargs)
    except ScaleError as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    result["simulated"] = simulated
    return result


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
    tray_slot: int = Field(0, ge=0, le=15, description="AMS-Slot, durchgezählt 0..15")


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


class ScaleHardwareRequest(BaseModel):
    enabled: bool
    dt_pin: int | None = Field(None, ge=2, le=27, description="Datenpin (BCM)")
    sck_pin: int | None = Field(None, ge=2, le=27, description="Taktpin (BCM)")


@router.put("/scale/hardware", response_model=dict[str, Any])
async def set_scale_hardware(
    req: ScaleHardwareRequest,
    _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
) -> dict[str, Any]:
    """Schaltet die echte Wägezelle ein oder aus. Danach einmal tarieren und kalibrieren."""
    try:
        return configure_hardware(req.enabled, req.dt_pin, req.sck_pin)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/scale/tare", response_model=dict[str, Any])
async def tare_hx711_scale(
    simulated: bool = Depends(_scale_simulated),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
) -> dict[str, Any]:
    """Nullt die Wägezelle mit aufgelegtem Wiegeteller."""
    return await _measure(simulated, tare_scale)


@router.post("/scale/calibrate", response_model=dict[str, Any])
async def calibrate_hx711_scale(
    req: CalibrateScaleRequest,
    simulated: bool = Depends(_scale_simulated),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
) -> dict[str, Any]:
    """Kalibriert den Messfaktor anhand eines bekannten Gewichts."""
    return await _measure(simulated, calibrate_scale, known_weight_grams=req.known_weight_grams)


@router.post("/scale/read-spool", response_model=dict[str, Any])
async def read_spool_weight_measurement(
    req: ReadSpoolRequest,
    simulated: bool = Depends(_scale_simulated),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
) -> dict[str, Any]:
    """Liest das Bruttogewicht und berechnet das Netto-Filamentgewicht."""
    return await _measure(
        simulated, read_spool_net_weight, spool_type=req.spool_type, custom_tare_grams=req.custom_tare_grams
    )


@router.post("/scale/verify-preflight", response_model=dict[str, Any])
async def verify_scale_filament_preflight(
    req: VerifyScalePreflightRequest,
    simulated: bool = Depends(_scale_simulated),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
) -> dict[str, Any]:
    """Prüft, ob die gewogene Spule genügend Material hat (simuliert nie eine Freigabe)."""
    return await _measure(
        simulated,
        verify_job_filament_preflight,
        required_grams=req.required_grams,
        spool_type=req.spool_type,
        safety_margin_grams=req.safety_margin_grams,
    )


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
    stub_enabled: bool = Depends(_scanner_stub_state),
    db: AsyncSession = Depends(get_db),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
) -> dict[str, Any]:
    """Verarbeitet Scans von Barcode-/QR-Handscannern gegen die Datenbank (mit Simulation: Demo-Daten)."""
    try:
        if stub_enabled:
            return process_barcode_input(req.raw_barcode, simulated=True)
        return {**await resolve_barcode_live(req.raw_barcode, db), "simulated": False}
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/scanner/assign-spool-to-slot", response_model=dict[str, Any])
async def assign_scanned_spool(
    req: AssignSpoolRequest,
    stub_enabled: bool = Depends(_scanner_stub_state),
    db: AsyncSession = Depends(get_db),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
) -> dict[str, Any]:
    """Weist eine gescannte Spule einem AMS-Slot zu (durchgezählt: Slot 0-3 = AMS 1, 4-7 = AMS 2 ...)."""
    try:
        if stub_enabled:
            return assign_spool_to_printer_slot(
                spool_id=req.spool_id, printer_id=req.printer_id, tray_slot=req.tray_slot, simulated=True
            )
        if not req.spool_id.isdigit() or not req.printer_id.isdigit():
            raise ValueError("Spule und Drucker müssen als Nummer angegeben werden.")
        return await assign_spool_live(
            spool_id=int(req.spool_id),
            printer_id=int(req.printer_id),
            ams_id=req.tray_slot // 4,
            tray_id=req.tray_slot % 4,
            db=db,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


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
