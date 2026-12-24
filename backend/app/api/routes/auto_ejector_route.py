"""API-Router für automatischen Druckbett-Auswurf & Ejektor-Steuerung (Phase 22)."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.permissions import Permission
from backend.app.services.auto_ejector import (
    as_printer_key,
    bed_temp_from_state,
    can_safely_eject,
    execute_part_ejection,
    get_ejector_config,
    get_material_eject_temp,
    update_ejector_config,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/automation/ejector", tags=["auto-ejector"])


class EjectorConfigRequest(BaseModel):
    enabled: bool | None = None
    mode: str | None = Field(None, description="toolhead_sweep, gpio_servo, gpio_pneumatic")
    gpio_pin: int | None = Field(None, ge=1, le=40)
    gpio_pulse_seconds: float | None = Field(None, ge=0.1, le=10.0)
    max_bed_temp_c: float | None = Field(None, ge=15.0, le=80.0)
    auto_advance_queue: bool | None = None
    cooldown_check_enabled: bool | None = None


class TriggerEjectionRequest(BaseModel):
    # Die Betttemperatur kommt nicht mehr vom Aufrufer, sondern wird am Drucker gelesen;
    # ein mitgeschicktes ``current_bed_temp_c`` älterer Clients wird ignoriert.
    printer_id: str = Field(..., description="ID des Ziel-Druckers")
    filament_type: str = Field("PLA", description="Gedrucktes Material (PLA, PETG, ABS...)")
    part_height_mm: float | None = Field(
        None, ge=0.0, le=300.0, description="Bauteilhöhe; ohne Angabe fährt der Kopf sehr hoch über das Bett"
    )
    force: bool = Field(False, description="Überspringt nur die Temperaturprüfung (nie Not-Halt oder Druckzustand)")


@router.get("/config", response_model=dict[str, Any])
async def get_config(
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
) -> dict[str, Any]:
    """Liefert die Ejektor-Einstellungen und Hardware-Betriebsmodi."""
    return get_ejector_config()


@router.put("/config", response_model=dict[str, Any])
async def set_config(
    req: EjectorConfigRequest,
    _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
) -> dict[str, Any]:
    """Aktualisiert die Ejektor-Einstellungen (Schwellwert, Modus, GPIO)."""
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    return update_ejector_config(updates)


@router.post("/trigger", response_model=dict[str, Any])
async def trigger_ejection(
    req: TriggerEjectionRequest,
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
) -> dict[str, Any]:
    """Führt den Auswerfvorgang aus, wenn Drucker, Not-Halt und gemessene Betttemperatur es erlauben."""
    # Im Worker-Thread: Servo und Ventil halten bis zu zehn Sekunden.
    return await asyncio.to_thread(
        execute_part_ejection,
        printer_id=req.printer_id,
        filament_type=req.filament_type,
        force=req.force,
        part_height_mm=req.part_height_mm,
    )


@router.get("/status/{printer_id}", response_model=dict[str, Any])
async def check_ejection_readiness(
    printer_id: str,
    filament_type: str = "PLA",
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
) -> dict[str, Any]:
    """Prüft die Auswurfbereitschaft und Rest-Abkühlzeit anhand der am Drucker gemessenen Betttemperatur."""
    from backend.app.services.printer_manager import printer_manager

    target = get_material_eject_temp(filament_type)
    state = printer_manager.get_status(as_printer_key(printer_id))
    bed = bed_temp_from_state(state) if state is not None and getattr(state, "connected", False) else None
    if bed is None:
        safe, reason = False, "Betttemperatur unbekannt (Drucker nicht verbunden?)."
    else:
        safe, reason = can_safely_eject(current_bed_temp=bed, filament_type=filament_type)
    return {
        "printer_id": printer_id,
        "can_eject": safe,
        "current_bed_temp_c": bed,
        "target_bed_temp_c": target,
        "temp_delta_c": max(0.0, round(bed - target, 1)) if bed is not None else None,
        "reason": reason,
    }
