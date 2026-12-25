"""Touchscreen Kiosk-Modus & Schnellaktions-Routen (Phase 17).

Optimiert für 7"-Raspberry Pi Touch-Displays und Werkstatt-Terminals
mit großen Touch-Targets, Druck-Stopp und SD-Card Wear Guard.
Die Schnellaktionen rufen die echten Druckerrouten auf und melden nur, was wirklich gesendet wurde.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.api.routes.printer_control_routes import (
    clear_plate,
    set_bed_temperature,
    set_chamber_light,
    set_nozzle_temperature,
    stop_print,
)
from backend.app.api.routes.printers import refresh_printer_status
from backend.app.core.auth import (
    RequireAnyPermissionIfAuthEnabled,
    RequirePermissionIfAuthEnabled,
    probe_permissions_if_auth_enabled,
)
from backend.app.core.database import get_db
from backend.app.core.permissions import Permission
from backend.app.models.printer import Printer
from backend.app.services.pi_sd_wear_guard import sd_wear_guard
from backend.app.services.printer_manager import printer_manager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/kiosk", tags=["kiosk"])

# Vorheiz-Presets
PREHEAT_PRESETS: dict[str, dict[str, int]] = {
    "PLA": {"bed_temp": 55, "nozzle_temp": 220},
    "PETG": {"bed_temp": 70, "nozzle_temp": 250},
    "ABS": {"bed_temp": 100, "nozzle_temp": 260},
    "ASA": {"bed_temp": 100, "nozzle_temp": 260},
    "TPU": {"bed_temp": 45, "nozzle_temp": 225},
    "COOLDOWN": {"bed_temp": 0, "nozzle_temp": 0},
}


class KioskQuickActionRequest(BaseModel):
    action: str = Field(..., description="Aktion: e_stop, plate_clear, toggle_light, preheat, ams_sync")
    preset: str | None = Field(default=None, description="Materialpreset für preheat (z.B. PLA, PETG, COOLDOWN)")
    confirmed: bool = Field(default=False, description="Bestätigung für den Druck-Stopp (e_stop)")


async def _run(call: Awaitable[Any], error: str) -> None:
    """Führt eine Druckerroute aus und ersetzt deren englische Fehlermeldung durch eine verständliche."""
    try:
        await call
    except HTTPException as exc:
        logger.warning("Kiosk-Schnellaktion fehlgeschlagen: %s", exc.detail)
        raise HTTPException(status_code=exc.status_code, detail=error) from exc


@router.get("/status", response_model=dict[str, Any])
async def get_kiosk_system_status(
    db: AsyncSession = Depends(get_db),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
) -> dict[str, Any]:
    """Liefert den aggregierten Touchscreen-Status aller Farm-Drucker."""
    result = await db.execute(select(Printer))
    printers = result.scalars().all()

    printer_items = []
    active_printing = 0
    attention_needed = 0

    for p in printers:
        client = printer_manager.get_client(p.id)
        client_state = getattr(client, "state", None) if client else None
        state = getattr(client_state, "print_status", None) or getattr(p, "state", "IDLE") or "IDLE"
        if state in ("RUNNING", "PRINTING"):
            active_printing += 1
        elif state in ("ERROR", "OFFLINE", "FAILED"):
            attention_needed += 1

        printer_items.append(
            {
                "id": p.id,
                "name": p.name,
                "model": p.model,
                "state": state,
                "progress_percent": int(getattr(client_state, "mc_percent", 0) or getattr(p, "progress", 0) or 0),
                "nozzle_temp": float(
                    getattr(client_state, "nozzle_temper", 0.0) or getattr(p, "nozzle_temp", 0.0) or 0.0
                ),
                "bed_temp": float(getattr(client_state, "bed_temper", 0.0) or getattr(p, "bed_temp", 0.0) or 0.0),
                "current_layer": int(getattr(client_state, "layer_num", 0) or getattr(p, "current_layer", 0) or 0),
                "total_layers": int(getattr(client_state, "total_layer_num", 0) or getattr(p, "total_layers", 0) or 0),
                "current_job": getattr(client_state, "subtask_name", "") or getattr(p, "current_print_file", "") or "",
            }
        )

    sd_stats = sd_wear_guard.get_stats()

    return {
        "printers": printer_items,
        "total_printers": len(printers),
        "active_printing_count": active_printing,
        "attention_needed_count": attention_needed,
        "sd_wear_guard": sd_stats,
    }


@router.post("/printers/{printer_id}/quick-action", response_model=dict[str, Any])
async def execute_kiosk_quick_action(
    printer_id: int,
    req: KioskQuickActionRequest,
    db: AsyncSession = Depends(get_db),
    _=RequireAnyPermissionIfAuthEnabled(Permission.PRINTERS_CONTROL, Permission.PRINTERS_CLEAR_PLATE),
    can_control: bool = Depends(probe_permissions_if_auth_enabled(Permission.PRINTERS_CONTROL)),
    can_clear_plate: bool = Depends(probe_permissions_if_auth_enabled(Permission.PRINTERS_CLEAR_PLATE)),
) -> dict[str, Any]:
    """Führt eine Touchscreen-Schnellaktion auf dem ausgewählten Drucker aus.

    ``e_stop`` bricht den laufenden Druck ab. Es ist kein elektrischer Not-Halt; der Name bleibt nur
    für bestehende API-Aufrufer. Erfolg heißt: Der Befehl ging an den Drucker, nicht dass er ihn befolgt hat.
    """
    action = req.action.lower()
    # Dieselben Rechte wie auf den echten Druckerrouten: Die Plattenfreigabe hat dort ihr eigenes.
    if not (can_clear_plate if action == "plate_clear" else can_control):
        raise HTTPException(status_code=403, detail="Keine Berechtigung für diese Aktion")

    result = await db.execute(select(Printer).where(Printer.id == printer_id))
    printer = result.scalar_one_or_none()
    if not printer:
        raise HTTPException(status_code=404, detail="Drucker nicht gefunden")

    name = printer.name
    response: dict[str, Any] = {"success": True, "printer_id": printer_id, "action": action}

    if action == "e_stop":
        if not req.confirmed:
            raise HTTPException(status_code=400, detail="Druck-Stopp erfordert Bestätigung (confirmed=true)")
        # Ohne Verbindungsprüfung vorab: Ein Stopp wird auch bei wackeliger Verbindung noch versucht.
        await _run(
            stop_print(printer_id, None, db),
            f"Druck auf {name} wurde NICHT gestoppt: Drucker nicht erreichbar. Bitte direkt am Gerät stoppen.",
        )
        return response | {"message": f"Stopp-Befehl an {name} gesendet."}

    if action == "plate_clear":
        # Geht auch ohne Verbindung: Die Freigabe liegt in PrintLab, der Drucker bekommt keinen Befehl.
        await _run(clear_plate(printer_id, None, db), f"{name} wartet gerade nicht auf eine Plattenfreigabe.")
        return response | {"message": f"Druckbett auf {name} als frei bestätigt."}

    if action not in ("toggle_light", "preheat", "ams_sync"):
        raise HTTPException(status_code=400, detail=f"Nicht unterstützte Schnellaktion '{action}'")

    preset_key = (req.preset or "PLA").upper()
    if action == "preheat" and preset_key not in PREHEAT_PRESETS:
        raise HTTPException(status_code=400, detail=f"Unbekanntes Vorheiz-Preset '{preset_key}'")

    state = printer_manager.get_status(printer_id)
    if state is None or not state.connected:
        raise HTTPException(status_code=400, detail=f"{name} ist nicht verbunden. Es wurde nichts gesendet.")

    if action == "toggle_light":
        turn_on = not state.chamber_light
        await _run(set_chamber_light(printer_id, turn_on, None, db), f"Licht auf {name} ließ sich nicht schalten.")
        return response | {
            "light_on": turn_on,
            "message": f"Licht auf {name} wird {'ein' if turn_on else 'aus'}geschaltet.",
        }

    if action == "ams_sync":
        await _run(refresh_printer_status(printer_id, None, db), f"AMS-Daten von {name} ließen sich nicht abrufen.")
        return response | {"message": f"AMS-Daten von {name} werden neu abgerufen."}

    # preheat: Während eines Drucks würden neue Zieltemperaturen das Teil verderben.
    if printer_manager.is_print_active(printer_id):
        raise HTTPException(status_code=409, detail=f"{name} druckt gerade. Die Temperaturen bleiben unverändert.")
    bed, nozzle = PREHEAT_PRESETS[preset_key]["bed_temp"], PREHEAT_PRESETS[preset_key]["nozzle_temp"]
    await _run(set_bed_temperature(printer_id, bed, None, db), f"{name} hat keine neuen Temperaturen bekommen.")
    await _run(
        set_nozzle_temperature(printer_id, nozzle, 0, None, db),
        f"{name}: Das Bett ist auf {bed}°C eingestellt, die Düse nicht. Bitte am Gerät prüfen.",
    )
    message = (
        f"{name}: Heizung ausgeschaltet."
        if preset_key == "COOLDOWN"
        else f"{name} heizt vor auf {preset_key} (Bett {bed}°C, Düse {nozzle}°C)."
    )
    return response | {"preset": preset_key, "bed_temp": bed, "nozzle_temp": nozzle, "message": message}


@router.get("/sd-guard/stats", response_model=dict[str, Any])
async def get_sd_guard_stats(
    _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_READ),
) -> dict[str, Any]:
    """Liefert die aktuelle RAM-Disk-Auslastung und die Zahl der eingesparten SD-Schreibzugriffe."""
    return sd_wear_guard.get_stats()


@router.post("/sd-guard/cleanup", response_model=dict[str, Any])
async def cleanup_sd_guard_buffers(
    _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
) -> dict[str, Any]:
    """Bereinigt temporäre Pufferdateien in der RAM-Disk."""
    count = sd_wear_guard.cleanup_old_buffers()
    return {"success": True, "deleted_buffer_files": count}
