"""API für Tür-Servo und Plattenwechsler (aus dem Bambu-Monitor) +
Magazin-Verwaltung, Hardware-Konfiguration und Audit-Log (Roadmap P2)."""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.auth import RequirePermissionIfAuthEnabled, get_current_user_optional, is_auth_enabled
from backend.app.core.database import get_db
from backend.app.core.permissions import Permission
from backend.app.models.printer import Printer
from backend.app.services import audit_log, auto_plate_change, farm_loop_guard
from backend.app.services.hardware_extension import get_hardware
from backend.app.services.printer_manager import printer_manager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/printers", tags=["hardware"])

ACTIVE_STATES = frozenset({"PREPARE", "SLICING", "RUNNING", "PAUSE"})


async def _printer_or_404(printer_id: int, db: AsyncSession) -> Printer:
    """Existenz des Druckers prüfen (keine Bewegungs-Sperre: Konfig/Magazin
    sind reine Datei-/Zustandsänderungen und auch bei offline erlaubt)."""
    result = await db.execute(select(Printer).where(Printer.id == printer_id))
    printer = result.scalar_one_or_none()
    if printer is None:
        raise HTTPException(404, "Drucker nicht gefunden.")
    return printer


def _audit(action: str, ok: bool, message: str, printer_id: int, user=None, details: dict | None = None) -> None:
    audit_log.record(action, ok, message, printer_id, getattr(user, "username", None), details)


async def _printer_and_guard(printer_id: int, db: AsyncSession) -> Printer:
    result = await db.execute(select(Printer).where(Printer.id == printer_id))
    printer = result.scalar_one_or_none()
    if printer is None:
        raise HTTPException(404, "Drucker nicht gefunden.")
    # Im Simulationsmodus wird keine echte Hardware bewegt; dann darf man auch
    # ohne verbundenen Drucker testen. Im Befehlsmodus gelten die harten Sperren.
    if get_hardware(printer_id).status()["mode"] == "simulated":
        return printer
    client = printer_manager.get_client(printer_id)
    if client is None or not client.state.connected:
        raise HTTPException(400, "Drucker ist nicht verbunden.")
    if client.state.state == "unknown":
        raise HTTPException(400, "Druckerzustand unbekannt.")
    if client.state.state in ACTIVE_STATES:
        raise HTTPException(400, "Während eines Drucks gesperrt.")
    return printer


@router.get("/{printer_id}/hardware")
async def get_hardware_status(
    printer_id: int,
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
):
    """Zustand von Tür und Magazin (auch bei nicht verbundenem Drucker)."""
    return {
        **get_hardware(printer_id).status(),
        "auto_plate_change": {
            **auto_plate_change.read_config(printer_id),
            "last_run": auto_plate_change.last_run(printer_id),
            "loop_stats": farm_loop_guard.get_printer_stats(printer_id),
        },
    }


@router.get("/{printer_id}/hardware/audit-log")
async def get_hardware_audit_log(
    printer_id: int,
    limit: int = Query(50, ge=1, le=500),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
):
    """Neueste protokollierte Hardware-/Wartungsaktionen."""
    return audit_log.entries(limit=limit, printer_id=printer_id)


@router.put("/{printer_id}/hardware/magazine")
async def set_magazine_slots(
    printer_id: int,
    data: dict,
    user=Depends(get_current_user_optional),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
    db: AsyncSession = Depends(get_db),
):
    """Magazin-Fächer setzen: Status und Etikett je Fach.

    Erwartet ``slots: [{id, status?, label?}, ...]``; unbekannte Werte werden
    abgelehnt, unbeteiligte Fächer bleiben unverändert.
    """
    await _printer_or_404(printer_id, db)
    hw = get_hardware(printer_id)
    slots_in = data.get("slots") if isinstance(data, dict) else None
    if not isinstance(slots_in, list) or not slots_in:
        raise HTTPException(400, "slots-Liste erwartet.")
    ok, message = await asyncio.to_thread(hw.edit_slots, slots_in)
    if not ok:
        raise HTTPException(400, message)
    entry = audit_log.record(
        "magazine_edit", True, message, printer_id, getattr(user, "username", None), {"slots": slots_in}
    )
    logger.info("[Hardware] Magazin-Edit Drucker %s (%s)", printer_id, entry["ts"])
    return {"success": True, "message": message, **hw.status(), "audit": entry}


@router.get("/{printer_id}/hardware/config")
async def get_hardware_config(
    printer_id: int,
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
):
    """Hardware-Konfiguration (Befehle, Modus, Automatik) zum Anzeigen."""
    hw = get_hardware(printer_id)
    return {**hw.config(), "auto_plate_change": auto_plate_change.read_config(printer_id)}


@router.put("/{printer_id}/hardware/config")
async def set_hardware_config(
    printer_id: int,
    data: dict,
    user=Depends(get_current_user_optional),
    _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
    db: AsyncSession = Depends(get_db),
):
    """Hardware-Konfiguration schreiben (Befehle, Modus, Timeout, Automatik)."""
    await _printer_or_404(printer_id, db)
    if not isinstance(data, dict) or not data:
        raise HTTPException(400, "Konfigurationstext erwartet.")
    # Die Befehle werden auf dem Server als Shell-Befehle ausgeführt. Ohne Anmeldung könnte jeder im
    # Netz beliebige Befehle eintragen und starten – deshalb nur mit eingeschalteter Anmeldung.
    command_keys = [k for k in data if k.endswith("_command")]
    if command_keys and not await is_auth_enabled(db):
        raise HTTPException(
            403,
            "Befehle können nur mit eingeschalteter Anmeldung geändert werden "
            "(Einstellungen → Benutzer, oder werkzeuge\\admin_passwort_setzen.py).",
        )
    merged = dict(data)
    if "auto_plate_change" in data:
        if isinstance(data["auto_plate_change"], dict):
            auto_plate_change.write_config(data["auto_plate_change"], printer_id)
        merged.pop("auto_plate_change")
    hw = get_hardware(printer_id)
    ok, message = await asyncio.to_thread(hw.update_config, merged)
    if not ok:
        raise HTTPException(400, message)
    audit_log.record(
        "hardware_config",
        True,
        message,
        printer_id,
        getattr(user, "username", None),
        {"keys": sorted(merged.keys())},
    )
    return {
        "success": True,
        "message": message,
        **hw.config(),
        "auto_plate_change": auto_plate_change.read_config(printer_id),
    }


@router.put("/{printer_id}/hardware/auto-plate-change")
async def update_auto_plate_change(
    printer_id: int,
    payload: dict,
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
):
    """Automatik-Konfiguration (Plattenwechsel nach Druckende) setzen."""
    cfg = auto_plate_change.write_config(payload or {}, printer_id)
    return {
        "auto_plate_change": {
            **cfg,
            "last_run": auto_plate_change.last_run(printer_id),
            "loop_stats": farm_loop_guard.get_printer_stats(printer_id),
        }
    }


@router.post("/{printer_id}/hardware/auto-plate-change/cancel")
async def cancel_auto_plate_change(
    printer_id: int,
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
):
    """Wartenden automatischen Plattenwechsel dieses Druckers abbrechen."""
    cancelled = auto_plate_change.cancel(printer_id, reason="manuell")
    return {
        "success": True,
        "cancelled": cancelled,
        "auto_plate_change": {
            **auto_plate_change.read_config(printer_id),
            "last_run": auto_plate_change.last_run(printer_id),
            "loop_stats": farm_loop_guard.get_printer_stats(printer_id),
        },
    }


@router.post("/{printer_id}/hardware/auto-plate-change/reset-lockout")
async def reset_auto_plate_change_lockout(
    printer_id: int,
    user=Depends(get_current_user_optional),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
):
    """Hebt eine 24/7 Circuit-Breaker-Sperre nach Kontrolle durch den Betreiber auf."""
    stats = farm_loop_guard.reset_lockout(printer_id)
    _audit("farm_loop_reset_lockout", True, "24/7-Schutzsperre manuell aufgehoben.", printer_id, user)
    return {
        "success": True,
        "auto_plate_change": {
            **auto_plate_change.read_config(printer_id),
            "last_run": auto_plate_change.last_run(printer_id),
            "loop_stats": stats,
        },
    }


@router.post("/{printer_id}/hardware/auto-plate-change/preset/farm-24-7")
async def apply_farm_24_7_preset(
    printer_id: int,
    user=Depends(get_current_user_optional),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
):
    """Aktiviert bewährte 24/7-Farm-Schutzwerte (Haltezeit, Closed-Loop-Retry, Circuit Breaker)."""
    cfg = auto_plate_change.write_config(
        {
            "cooldown_dwell_seconds": 20,
            "max_eject_retries": 2,
            "retry_delay_seconds": 15,
            "max_consecutive_failures": 3,
            "auto_confirm_plate_clear": True,
            "notify": True,
        },
        printer_id,
    )
    _audit("farm_24_7_preset", True, "24/7-Farm-Preset aktiviert.", printer_id, user)
    return {
        "success": True,
        "auto_plate_change": {
            **cfg,
            "last_run": auto_plate_change.last_run(printer_id),
            "loop_stats": farm_loop_guard.get_printer_stats(printer_id),
        },
    }


@router.post("/{printer_id}/hardware/door/open")
async def open_door(
    printer_id: int,
    user=Depends(get_current_user_optional),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
    db: AsyncSession = Depends(get_db),
):
    await _printer_and_guard(printer_id, db)
    ok, message = await asyncio.to_thread(get_hardware(printer_id).open_door)
    _audit("door_open", ok, message, printer_id, user)
    if not ok:
        raise HTTPException(400, message)
    return {"success": True, "message": message, **get_hardware(printer_id).status()}


@router.post("/{printer_id}/hardware/door/close")
async def close_door(
    printer_id: int,
    user=Depends(get_current_user_optional),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
    db: AsyncSession = Depends(get_db),
):
    await _printer_and_guard(printer_id, db)
    ok, message = await asyncio.to_thread(get_hardware(printer_id).close_door)
    _audit("door_close", ok, message, printer_id, user)
    if not ok:
        raise HTTPException(400, message)
    return {"success": True, "message": message, **get_hardware(printer_id).status()}


@router.post("/{printer_id}/hardware/door/status")
async def check_door_status(
    printer_id: int,
    user=Depends(get_current_user_optional),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
    db: AsyncSession = Depends(get_db),
):
    """Tür-Endschalter abfragen (``door_status_command`` ausführen und Ergebnis übernehmen)."""
    await _printer_and_guard(printer_id, db)
    ok, message = await asyncio.to_thread(get_hardware(printer_id).check_door_status)
    _audit("door_status", ok, message, printer_id, user)
    if not ok:
        raise HTTPException(400, message)
    return {"success": True, "message": message, **get_hardware(printer_id).status()}


@router.post("/{printer_id}/hardware/plate/change")
async def change_plate(
    printer_id: int,
    job: str = Query("", max_length=200, description="Name des fertigen Auftrags (optional)"),
    force: bool = Query(False, description="Abkühlsperre übergehen"),
    user=Depends(get_current_user_optional),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
    db: AsyncSession = Depends(get_db),
):
    await _printer_and_guard(printer_id, db)
    # Eine halb eingemessene Mechanik darf sich nicht bewegen: solange der
    # Einmess-Assistent begonnen und nicht abgeschlossen ist, kein Wechsel.
    from backend.app.services import plate_wizard

    blocked = plate_wizard.blocks_plate_change(printer_id)
    if blocked:
        raise HTTPException(409, blocked)

    # Cooldown Guard: Betttemperatur am Live-Zustand lesen. PrinterState speichert
    # Messwerte im temperatures-Dict (Schlüssel "bed"); die frühere Annahme
    # state.bed_temp existiert als Attribut nicht. Ein nicht lesbarer Wert bleibt
    # None — dann darf der manuell ausgelöste Wechsel laufen (kein falsches
    # Blockieren auf fehlender Information), die automatische Wechsel-Prüfung
    # mit bekannter Temperatur greift trotzdem voll.
    from backend.app.services.cooldown_guard import DEFAULT_MAX_SWAP_TEMP

    client = printer_manager.get_client(printer_id)
    state = client.state if client else None
    temperatures = getattr(state, "temperatures", None)
    raw_bed_temp = temperatures.get("bed") if isinstance(temperatures, dict) else None
    try:
        bed_temp = float(raw_bed_temp) if raw_bed_temp is not None else None
    except (TypeError, ValueError):
        bed_temp = None

    ok, message = await asyncio.to_thread(
        get_hardware(printer_id).change_plate,
        job,
        bed_temp,
        DEFAULT_MAX_SWAP_TEMP,
        force,
    )
    _audit("plate_change", ok, message, printer_id, user, {"job": job})
    if not ok:
        raise HTTPException(400, message)
    from backend.app.services import plugin_hooks

    plugin_hooks.emit(
        "on_plate_swapped", {"printer_id": printer_id, "source": "manual", "job": job, "message": message}
    )
    return {"success": True, "message": message, **get_hardware(printer_id).status()}


@router.post("/{printer_id}/hardware/magazine/refill")
async def refill_magazine(
    printer_id: int,
    user=Depends(get_current_user_optional),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
    db: AsyncSession = Depends(get_db),
):
    printer = await _printer_and_guard(printer_id, db)
    ok, message = await asyncio.to_thread(get_hardware(printer_id).refill_magazine)
    _audit("magazine_refill", ok, message, printer_id, user)
    if not ok:
        raise HTTPException(400, message)
    logger.info("[Hardware] Magazin für Drucker %s aufgefüllt (%s)", printer.id, message)
    return {"success": True, "message": message, **get_hardware(printer_id).status()}


@router.post("/{printer_id}/hardware/emergency-stop/reset")
async def reset_emergency_stop(
    printer_id: int,
    user=Depends(get_current_user_optional),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
    db: AsyncSession = Depends(get_db),
):
    """Sperre nach einem Not-Halt aufheben (lädt die Hardware-Konfiguration neu)."""
    await _printer_or_404(printer_id, db)
    hw = get_hardware(printer_id)
    await asyncio.to_thread(hw.reload_config)
    _audit("emergency_stop_reset", True, "Not-Halt-Sperre aufgehoben.", printer_id, user)
    return {"success": True, "message": "Not-Halt-Sperre aufgehoben.", **hw.status()}


@router.post("/{printer_id}/hardware/incomplete/resolve")
async def resolve_incomplete_change(
    printer_id: int,
    user=Depends(get_current_user_optional),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
    db: AsyncSession = Depends(get_db),
):
    """Bestätigen, dass die Mechanik nach einem unvollständigen Wechsel geprüft wurde."""
    await _printer_or_404(printer_id, db)
    ok, message = await asyncio.to_thread(get_hardware(printer_id).resolve_incomplete)
    _audit("incomplete_resolved", ok, message, printer_id, user)
    if not ok:
        raise HTTPException(400, message)
    return {"success": True, "message": message, **get_hardware(printer_id).status()}


@router.post("/{printer_id}/hardware/emergency-stop")
async def emergency_stop(
    printer_id: int,
    user=Depends(get_current_user_optional),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
    db: AsyncSession = Depends(get_db),
):
    """Not-Halt: funktioniert bewusst auch bei Druck/offline, ohne den normalen Guard."""
    result = await db.execute(select(Printer).where(Printer.id == printer_id))
    if result.scalar_one_or_none() is None:
        raise HTTPException(404, "Drucker nicht gefunden.")
    auto_plate_change.cancel(printer_id, reason="Not-Halt")
    ok, message = await asyncio.to_thread(get_hardware(printer_id).emergency_stop)
    _audit("emergency_stop", ok, message, printer_id, user)
    if not ok:
        raise HTTPException(400, message)
    return {"success": True, "message": message, **get_hardware(printer_id).status()}


# --- Phase 5: GPIO Hardware-Taster, Entprellung & Servo-Kalibrierung ---


@router.get("/hardware/gpio/status")
async def get_gpio_status(_=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ)):
    """Liefert den aktuellen Zustand der physischen GPIO-Pins und des Not-Halts."""
    from backend.app.services.gpio_hardware import gpio_service

    return gpio_service.get_status()


@router.put("/hardware/gpio/config")
async def update_gpio_config(
    payload: dict,
    _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
):
    """Speichert die GPIO-Pinbelegung, Entprellung und Betriebsmodi."""
    from backend.app.services.gpio_hardware import gpio_service

    saved = gpio_service.save_config(payload or {})
    return {"success": True, "config": saved, "status": gpio_service.get_status()}


@router.post("/hardware/gpio/estop/trigger")
async def trigger_gpio_estop(
    user=Depends(get_current_user_optional),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
):
    """Löst den Not-Halt manuell über API aus."""
    from backend.app.services.gpio_hardware import gpio_service

    username = getattr(user, "username", "web_user")
    status = gpio_service.trigger_emergency_stop(source=f"web_ui ({username})", user=username)
    return {"success": True, "status": status}


@router.post("/hardware/gpio/estop/reset")
async def reset_gpio_estop(
    user=Depends(get_current_user_optional),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
):
    """Quittiert den Not-Halt und gibt das System wieder frei."""
    from backend.app.services.gpio_hardware import gpio_service

    username = getattr(user, "username", "web_user")
    ok, message = gpio_service.reset_emergency_stop(user=username)
    if not ok:
        raise HTTPException(400, message)
    return {"success": True, "message": message, "status": gpio_service.get_status()}


@router.post("/hardware/servo/test")
async def test_servo(
    payload: dict,
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
):
    """Fährt das Tür-Servo zu Testzwecken auf einen gewünschten Winkel."""
    from backend.app.services.gpio_hardware import gpio_service

    angle = float(payload.get("angle", 90.0))
    ok, message = gpio_service.test_servo_angle(angle)
    if not ok:
        raise HTTPException(400, message)
    return {"success": True, "message": message, "angle": angle}


@router.post("/hardware/servo/calibrate")
async def calibrate_servo(
    payload: dict,
    _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
):
    """Speichert die kalibrierten Servowinkel für Tür-ZU und Tür-OFFEN."""
    from backend.app.services.gpio_hardware import gpio_service

    min_a = float(payload.get("min_angle", 10.0))
    max_a = float(payload.get("max_angle", 154.0))
    ok, message = gpio_service.save_servo_calibration(min_a, max_a)
    if not ok:
        raise HTTPException(400, message)
    return {"success": True, "message": message, "status": gpio_service.get_status()}
