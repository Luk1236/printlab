"""FastAPI-Routen für das automatisierte PrintLab Platten-, Tür- und Waschstationssystem.

Stellt Endpunkte bereit für:
- Statusabfrage (Tür, Magazin-Slots, Wechsler, Waschstation)
- Servogesteuertes Türöffnen & Türschließen
- Autonomen Plattenwechsel
- Autonomen Plattenwaschgang mit IPA
- Slot-Konfiguration & Barcode-Zuweisung

Bewegungen verlangen ``printers:control`` und sind gesperrt, solange der Not-Halt aktiv ist. Tür öffnen und Plattenwechsel
sind zusätzlich während eines Drucks und bei heißem Bett gesperrt (``plate_changer.interlock_problems``). Alle Antworten
sagen ehrlich, ob nur simuliert wurde (``driver.simulated``).
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from backend.app.core.auth import RequirePermissionIfAuthEnabled, get_current_user_optional
from backend.app.core.permissions import Permission
from backend.app.services import audit_log, auto_plate_change, plate_changer
from backend.app.services.gpio_hardware import gpio_service
from backend.app.services.plate_station_service import (
    PlateSlotStatus,
    PlateType,
    get_plate_station,
    plate_station_service,
)
from backend.app.services.printer_manager import printer_manager

router = APIRouter(prefix="/fleet/plate-station", tags=["Plate Station & Hardware"])


class SwapRequest(BaseModel):
    desired_plate_type: PlateType | None = Field(
        default=None, description="Optionaler Ziel-Plattentyp (z.B. textured_pei, smooth_pei)"
    )
    with_parts: bool = Field(
        default=True,
        description="Liegen fertige Teile auf der Platte? Sie wandern mit der Platte ins Regal (Status full).",
    )
    part_height_mm: float | None = Field(
        default=None,
        ge=0,
        le=500,
        description="Höhe der Teile auf der Platte; sie müssen unter die nächste Platte im Regal passen.",
    )


class WashRequest(BaseModel):
    slot_id: int | None = Field(
        default=None, description="Optionaler Slot, der gewaschen werden soll (Standard: erste DIRTY Platte)"
    )


class SlotUpdateRequest(BaseModel):
    status: PlateSlotStatus = Field(..., description="Neuer Status: ready, dirty, empty, printing, washing")
    plate_type: PlateType | None = Field(default=None, description="Plattentyp")
    label: str | None = Field(default=None, description="Anzeigename")


class DriverConfigRequest(BaseModel):
    mode: Literal["simulated", "hardware"] | None = Field(default=None, description="simulated oder hardware")
    kinematics: Literal["scara", "telescopic"] | None = Field(default=None, description="scara oder telescopic")
    stepper_port: str | None = Field(default=None, max_length=120, description="USB-Port des Stepper-Boards")
    stepper_baud: int | None = Field(default=None, ge=9600, le=2_000_000)
    servo_port: str | None = Field(default=None, max_length=120, description="USB-Port des STS3215-Adapters")
    servo_baud: int | None = Field(default=None, ge=9600, le=2_000_000)
    use_gpio_mechanik: bool | None = None
    calibrated: bool | None = Field(default=None, description="Mechanische Einmessung abgeschlossen")
    hook_steps_per_mm: float | None = Field(default=None, gt=0.0, le=2000.0)
    x_feedrate_mm_min: int | None = Field(default=None, ge=60, le=30_000)
    y_feedrate_mm_min: int | None = Field(default=None, ge=60, le=30_000)
    z_feedrate_mm_min: int | None = Field(default=None, ge=60, le=10_000)
    magnet_hold_pwm: int | None = Field(default=None, ge=1, le=255)
    verify_hook_position: bool | None = None
    servo_ids: dict[str, int] | None = None
    zero_offsets: dict[str, int] | None = None
    servo_directions: dict[str, int] | None = None


def _bed_temp(state: Any) -> float | None:
    # Gleiche Feldnamen wie die Wechsel-Automatik: Das Feld heißt je nach Quelle bed_temp, bedTemp oder bed.
    return auto_plate_change._bed_temp(state)


def _resolve_printer(printer_id: int | None) -> tuple[int | None, str | None]:
    """Welcher Drucker gehört zur Station? Ohne Angabe der einzige bekannte; mehrere sind uneindeutig."""
    if printer_id is not None:
        return printer_id, None
    known = list(printer_manager.get_all_statuses())
    if len(known) == 1:
        return known[0], None
    if len(known) > 1:
        return None, "Mehrere Drucker bekannt: printer_id angeben."
    return None, None


def blockers(printer_id: int | None, *, check_printer: bool) -> tuple[int | None, list[str]]:
    """Gründe, die eine Bewegung jetzt verbieten. Ohne bekannten Drucker gilt nur der Not-Halt."""
    estop = gpio_service.is_estop_active()
    if not check_printer:
        return printer_id, plate_changer.interlock_problems(
            printer_state=None, bed_temp=None, estop_active=estop, check_printer=False
        )
    resolved, ambiguous = _resolve_printer(printer_id)
    if ambiguous:
        return None, [
            *plate_changer.interlock_problems(
                printer_state=None, bed_temp=None, estop_active=estop, check_printer=False
            ),
            ambiguous,
        ]
    if resolved is None:  # kein Drucker bekannt (z. B. Testbetrieb ohne Drucker)
        return None, plate_changer.interlock_problems(
            printer_state=None, bed_temp=None, estop_active=estop, check_printer=False
        )
    state = printer_manager.get_status(resolved)
    return resolved, plate_changer.interlock_problems(
        printer_state=getattr(state, "state", None),
        bed_temp=_bed_temp(state),
        estop_active=estop,
    )


def _finish(action: str, res: dict[str, Any], printer_id: int | None, user: Any) -> dict[str, Any]:
    ok = res.get("status") != "error"
    audit_log.record(
        action,
        ok,
        str(res.get("message", "")),
        printer_id,
        getattr(user, "username", None),
        {"simulated": get_plate_station(printer_id).driver.simulated},
    )
    if not ok:
        raise HTTPException(status_code=400, detail=res.get("message"))
    return res


@router.get("/status")
def get_station_status(
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
) -> dict[str, Any]:
    """Liefert den Live-Status von Tür, Magazin, Wechsler und Waschstation."""
    return plate_station_service.get_status()


@router.post("/door/open")
async def open_door(
    printer_id: int | None = Query(None, description="Drucker der Station (Standard: der einzige bekannte)"),
    user=Depends(get_current_user_optional),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
) -> dict[str, Any]:
    """Öffnet die Kammertür mit Sanftanlauf (nicht während eines Drucks)."""
    resolved, problems = blockers(printer_id, check_printer=True)
    station = get_plate_station(resolved)
    return _finish("plate_station_door_open", await station.open_door(blocked_by=problems), resolved, user)


@router.post("/door/close")
async def close_door(
    user=Depends(get_current_user_optional),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
) -> dict[str, Any]:
    """Schließt die Kammertür und verifiziert den Endschalter (nur der Not-Halt sperrt)."""
    _resolved, problems = blockers(None, check_printer=False)
    return _finish("plate_station_door_close", await plate_station_service.close_door(blocked_by=problems), None, user)


@router.post("/swap")
async def execute_plate_swap(
    req: SwapRequest | None = None,
    printer_id: int | None = Query(None, description="Drucker der Station (Standard: der einzige bekannte)"),
    user=Depends(get_current_user_optional),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
) -> dict[str, Any]:
    """Führt den autonomen Plattenwechsel durch (Tür auf -> Alte Platte ablegen -> Frische Platte einlegen -> Tür zu)."""
    p_type = req.desired_plate_type if req else None
    with_parts = req.with_parts if req else True
    part_height = req.part_height_mm if req else None
    resolved, problems = blockers(printer_id, check_printer=True)
    res = await get_plate_station(resolved).swap_plate(
        target_plate_type=p_type, blocked_by=problems, with_parts=with_parts, part_height_mm=part_height
    )
    if res.get("status") == "ok":
        from backend.app.services import plugin_hooks

        plugin_hooks.emit(
            "on_plate_swapped",
            {
                "printer_id": resolved,
                "source": "manual",
                "active_slot": res.get("active_slot"),
                "message": res.get("message"),
            },
        )
    return _finish("plate_station_swap", res, resolved, user)


@router.post("/wash")
async def execute_plate_wash(
    req: WashRequest | None = None,
    user=Depends(get_current_user_optional),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
) -> dict[str, Any]:
    """Startet den automatisierten Reinigungszyklus (IPA-Auftrag + Bürstenwalzen + Trocknungsgebläse)."""
    s_id = req.slot_id if req else None
    _resolved, problems = blockers(None, check_printer=False)
    return _finish(
        "plate_station_wash", await plate_station_service.wash_plate(slot_id=s_id, blocked_by=problems), None, user
    )


@router.post("/slots/{slot_id}/unload-parts")
async def unload_parts(
    slot_id: int,
    auto_wash: bool = Query(False, description="Optional sofort im Anschluss IPA-Waschgang starten (V6)"),
    user=Depends(get_current_user_optional),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
) -> dict[str, Any]:
    """Meldet, dass die fertigen Teile von der Platte in diesem Fach entnommen wurden (full -> dirty)."""
    if auto_wash:
        _resolved, problems = blockers(None, check_printer=False)
        res = await plate_station_service.unload_parts_and_wash(slot_id, blocked_by=problems)
    else:
        res = plate_station_service.unload_parts(slot_id)
    ok = res.get("status") != "error"
    audit_log.record(
        "plate_station_unload_parts",
        ok,
        str(res.get("message", "")),
        None,
        getattr(user, "username", None),
        {"slot": slot_id, "auto_wash": auto_wash},
    )
    if not ok:
        raise HTTPException(status_code=404 if "nicht gefunden" in res["message"] else 400, detail=res["message"])
    return res


@router.post("/slots/{slot_id}")
def update_magazine_slot(
    slot_id: int,
    req: SlotUpdateRequest,
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
) -> dict[str, Any]:
    """Aktualisiert Status und Parameter eines Magazinfachs manuell oder per Sensor."""
    res = plate_station_service.update_slot(
        slot_id=slot_id, status=req.status, plate_type=req.plate_type, label=req.label
    )
    if res.get("status") == "error":
        raise HTTPException(status_code=404, detail=res.get("message"))
    return res


@router.get("/driver")
def get_driver_config(
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
) -> dict[str, Any]:
    """Liefert Treiber-Modus, serielle Ports, Kalibrierung und Homing-Status."""
    return plate_station_service.get_driver_config()


@router.post("/driver")
def update_driver_config(
    req: DriverConfigRequest,
    user=Depends(get_current_user_optional),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
) -> dict[str, Any]:
    """Konfiguriert den Hardware-Treiber (Simulations- oder echter SCARA-Hardwaremodus)."""
    try:
        cfg = plate_station_service.update_driver_config(req.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    audit_log.record(
        "plate_station_driver_config",
        True,
        f"Treiber-Modus: {cfg['mode']} (calibrated={cfg['calibrated']})",
        None,
        getattr(user, "username", None),
        {"mode": cfg["mode"], "calibrated": cfg["calibrated"]},
    )
    return cfg


class IpaRefillRequest(BaseModel):
    level_pct: float = Field(100.0, ge=0.0, le=100.0, description="Füllstand nach dem Nachfüllen in Prozent")


@router.post("/abort")
async def abort_plate_station(
    printer_id: int | None = Query(None, description="Drucker der Station (Standard: der einzige bekannte)"),
    user=Depends(get_current_user_optional),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
) -> dict[str, Any]:
    """Bricht Wechsel oder Waschgang ab und schaltet die Motoren stromlos (ohne Sperren: Abbrechen geht immer)."""
    return _finish("plate_station_abort", await get_plate_station(printer_id).abort(), printer_id, user)


@router.post("/ipa/refill")
async def refill_plate_station_ipa(
    req: IpaRefillRequest | None = None,
    printer_id: int | None = Query(None, description="Drucker der Station (Standard: der einzige bekannte)"),
    user=Depends(get_current_user_optional),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
) -> dict[str, Any]:
    """Setzt den IPA-Füllstand nach dem Nachfüllen zurück."""
    level = req.level_pct if req else 100.0
    return _finish("plate_station_ipa_refill", get_plate_station(printer_id).refill_ipa(level), printer_id, user)


@router.post("/home")
async def home_plate_station(
    printer_id: int | None = Query(None, description="Drucker der Station (Standard: der einzige bekannte)"),
    user=Depends(get_current_user_optional),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
) -> dict[str, Any]:
    """Fährt die Referenzpunkte des SCARA-Plattenwechslers an (Z → Y → Parkstellung)."""
    resolved, problems = blockers(printer_id, check_printer=True)
    res = await get_plate_station(resolved).home_station(blocked_by=problems)
    return _finish("plate_station_home", res, resolved, user)
