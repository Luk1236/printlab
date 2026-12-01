"""Automatischer Plattenwechsel nach Druckende (Roadmap P2).

Nach einem erfolgreich beendeten Druck wartet dieser Dienst auf das Abkühlen
der Druckplatte, prüft die Tür (Endschalter muss „geschlossen“ melden) und
stößt den Plattenwechsel aus ``hardware_extension`` an. Schlägt ein Schritt
fehl oder läuft die Wartezeit ab, endet der Versuch mit Fehlerzustand; der
Hardware-Status meldet das Ergebnis und die Weboberfläche bekommt eine
WebSocket-Meldung. Der nächste Druck startet erst, wenn PrintLabs
Platte-frei-Gatter ohnehin bestätigt ist — der Wechsel ist also nie eine
Voraussetzung, sondern nur eine Automatik.

Konfiguration in ``data/hardware.json`` (unter dem Schlüssel
``auto_plate_change``; wird beim ersten Lesen mit den Standardwerten ergänzt):

.. code-block:: json

    {
      "auto_plate_change": {
          "enabled": false,           # nie ohne bewusstes Einschalten
          "cooldown_bed_temp": 45.0,  # °C; unter diesem Wert wird gewechselt
          "max_wait_seconds": 1800,   # Wartezeit auf die Abkühlung
          "poll_seconds": 10,         # Temperatur-Abfrageabstand
          "skip_if_offline": true
      }
    }
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

CONFIG_PATH = None  # spät gesetzt, siehe _set_config_path()
_LAST: dict[int, dict[str, Any]] = {}
_TASKS: dict[int, asyncio.Task] = {}
_BROADCAST_TASKS: set[asyncio.Task] = set()

DEFAULTS: dict[str, Any] = {
    "enabled": False,
    "mode": "plate_changer",  # plate_changer | toolhead_sweep | gpio_ejector
    "cooldown_bed_temp": 45.0,
    "cooldown_dwell_seconds": 0,  # wie lange Bett stabil <= cooldown_bed_temp bleiben muss (24/7-Hysterese)
    "max_wait_seconds": 1800,
    "poll_seconds": 10,
    "skip_if_offline": True,
    "only_with_queue": False,
    "low_supply_warning": 1,  # Warnung, wenn nach dem Wechsel höchstens so viele frische Platten bleiben
    "notify": True,  # Fehler und Magazin-Warnungen über die Benachrichtigungskanäle melden
    # Nach erfolgreichem Wechsel „Platte frei“ selbst bestätigen, wenn die Kamera ein leeres Bett sieht.
    # Standard aus: PrintLab fragt sonst nach, bevor der nächste Auftrag startet.
    "auto_confirm_plate_clear": False,
    "plate_clear_min_confidence": 0.6,  # darunter (oder ohne Referenz/Kamerabild) wird NICHT bestätigt
    "max_eject_retries": 0,  # Closed-Loop-Wiederholung falls Kamera noch Bauteil erkennt
    "retry_delay_seconds": 15,
    "max_consecutive_failures": 3,  # Circuit Breaker nach N Fehlversuchen in Folge (0 = aus)
    "filament_type": "PLA",  # Material-Schwelle im Modus toolhead_sweep / gpio_ejector
    "use_plate_station": False,  # V1: Direktanbindung an plate_station_service statt gpio_mechanik swap
    "desired_plate_type": None,  # V7: Ziel-Plattentyp (z. B. textured_pei, smooth_pei, high_temp)
    "part_height_mm": None,  # V7: Optionale Bauteilhöhe für Fachwahl im Magazin
}


def _config_path(printer_id: int | None = None) -> Path:
    """Datei mit dem Abschnitt ``auto_plate_change``.

    Mit ``printer_id`` liegt die Einstellung neben der Hardware dieses Druckers (``hardware_{id}.json``),
    ohne in der gemeinsamen ``hardware.json``. Bis v1.16 war sie immer global; ein vorhandener globaler
    Eintrag gilt weiter als Vorlage, solange der Drucker noch keine eigene Einstellung hat.
    """
    from backend.app.services.hardware_extension import CONFIG_PATH, printer_config_path

    return CONFIG_PATH if printer_id is None else printer_config_path(printer_id)


def _read_section(path: Path) -> dict[str, Any] | None:
    """Der ``auto_plate_change``-Abschnitt einer Datei, wenn er da ist (sonst None)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    section = data.get("auto_plate_change") if isinstance(data, dict) else None
    return section if isinstance(section, dict) else None


def _read_config(section_path: Path) -> dict[str, Any]:
    cfg: dict[str, Any] = dict(DEFAULTS)
    section = _read_section(section_path)
    if section:
        cfg.update({k: section[k] for k in DEFAULTS if k in section})
    return cfg


def read_config(printer_id: int | None = None) -> dict[str, Any]:
    """Aktuelle Automatik-Konfiguration (mit Standardwerten)."""
    path = _config_path(printer_id)
    cfg = _read_config(path)
    if printer_id is not None and _read_section(path) is None:
        # Bestandsinstallation: die Einstellung lag global, gilt weiter bis der Drucker eine eigene bekommt.
        cfg = _read_config(_config_path())
    try:
        cfg["cooldown_bed_temp"] = float(cfg["cooldown_bed_temp"])
        cfg["cooldown_dwell_seconds"] = max(0, int(cfg.get("cooldown_dwell_seconds", 0)))
        cfg["max_wait_seconds"] = max(0, int(cfg["max_wait_seconds"]))
        cfg["poll_seconds"] = max(1, int(cfg["poll_seconds"]))
        cfg["low_supply_warning"] = max(0, int(cfg["low_supply_warning"]))
        cfg["plate_clear_min_confidence"] = min(1.0, max(0.0, float(cfg["plate_clear_min_confidence"])))
        cfg["max_eject_retries"] = max(0, min(5, int(cfg.get("max_eject_retries", 0))))
        cfg["retry_delay_seconds"] = max(1, min(300, int(cfg.get("retry_delay_seconds", 15))))
        cfg["max_consecutive_failures"] = max(0, min(20, int(cfg.get("max_consecutive_failures", 3))))
        if cfg.get("mode") not in ("plate_changer", "toolhead_sweep", "gpio_ejector"):
            cfg["mode"] = "plate_changer"
        cfg["filament_type"] = str(cfg.get("filament_type") or "PLA").strip().upper()[:20] or "PLA"
        if cfg.get("part_height_mm") is not None:
            cfg["part_height_mm"] = max(0.0, float(cfg["part_height_mm"]))
    except (TypeError, ValueError):
        cfg = dict(DEFAULTS)
    return cfg


def write_config(update: dict[str, Any], printer_id: int | None = None) -> dict[str, Any]:
    """Konfiguration abspeichern (nur bekannte Schlüssel, Werte typisiert).

    Ohne ``printer_id`` global, sonst in der Datei dieses Druckers. Ein globaler Bestand dient dabei als
    Ausgangspunkt, damit ein Drucker nicht plötzlich auf Standardwerte zurückfällt.
    """
    path = _config_path(printer_id)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    section = data.get("auto_plate_change") if isinstance(data.get("auto_plate_change"), dict) else None
    if section is None:
        section = dict(_read_section(_config_path()) or {})
    if "enabled" in update:
        section["enabled"] = bool(update["enabled"])
    for key in ("skip_if_offline", "only_with_queue", "notify", "auto_confirm_plate_clear", "use_plate_station"):
        if key in update:
            section[key] = bool(update[key])
    if "mode" in update and update["mode"] in ("plate_changer", "toolhead_sweep", "gpio_ejector"):
        section["mode"] = str(update["mode"])
    if "filament_type" in update and update["filament_type"]:
        section["filament_type"] = str(update["filament_type"]).strip().upper()[:20]
    if "desired_plate_type" in update:
        section["desired_plate_type"] = str(update["desired_plate_type"]) if update["desired_plate_type"] else None
    for key, kind in (
        ("cooldown_bed_temp", float),
        ("cooldown_dwell_seconds", int),
        ("max_wait_seconds", int),
        ("poll_seconds", int),
        ("low_supply_warning", int),
        ("plate_clear_min_confidence", float),
        ("max_eject_retries", int),
        ("retry_delay_seconds", int),
        ("max_consecutive_failures", int),
        ("part_height_mm", float),
    ):
        if key in update:
            if key == "part_height_mm" and update[key] is None:
                section[key] = None
                continue
            # Ungültige Werte nicht speichern: read_config() würde sonst auf ALLE Standardwerte
            # zurückfallen und damit auch die Automatik stillschweigend ausschalten.
            try:
                section[key] = kind(update[key])
            except (TypeError, ValueError):
                continue
    data["auto_plate_change"] = section
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    return read_config(printer_id)


def last_run(printer_id: int) -> dict[str, Any] | None:
    """Letzter Versuch pro Drucker (für Status und UI); nach einem Neustart aus dem Audit-Log."""
    if printer_id in _LAST:
        return _LAST[printer_id]
    try:
        from backend.app.services import audit_log

        for entry in audit_log.entries(limit=200, printer_id=printer_id):
            if entry.get("action") == "auto_plate_change":
                details = entry.get("details") or {}
                restored = {
                    "printer_id": printer_id,
                    "job": details.get("job", ""),
                    "ok": bool(entry.get("ok")),
                    "message": entry.get("message", ""),
                }
                if details.get("warning"):
                    restored["warning"] = details["warning"]
                return restored
    except Exception as exc:  # pragma: no cover - Audit-Log ist optional
        logger.debug("[AutoPlateChange] Audit-Log nicht lesbar: %s", exc)
    return None


def _audit(entry: dict[str, Any]) -> None:
    """Ergebnis ins Audit-Log schreiben, damit es einen Neustart übersteht."""
    try:
        from backend.app.services import audit_log

        details = {"job": entry.get("job", "")}
        if entry.get("warning"):
            details["warning"] = entry["warning"]
        audit_log.record("auto_plate_change", bool(entry["ok"]), entry["message"], entry["printer_id"], None, details)
    except Exception as exc:  # pragma: no cover - Protokoll darf den Ablauf nie stören
        logger.debug("[AutoPlateChange] Audit-Log fehlgeschlagen: %s", exc)


async def _notify(printer_id: int, entry: dict[str, Any]) -> None:
    """Fehler und Magazin-Warnungen an die Kanäle senden, die „Nachrichten verbundener Apps“ erlauben."""
    try:
        from backend.app.core.database import async_session
        from backend.app.services.notification_service import notification_service

        title = "Plattenwechsel: Fehler" if not entry["ok"] else "Plattenwechsel: Magazin"
        text = entry["message"] if not entry["ok"] else entry.get("warning", "")
        if entry["ok"] is False and entry.get("warning"):
            text = f"{text}\n{entry['warning']}"
        async with async_session() as db:
            await notification_service.on_app_message(db, sender="PrintLab", title=title, message=text)
    except Exception as exc:  # Benachrichtigung ist optional
        logger.debug("[AutoPlateChange] Benachrichtigung fehlgeschlagen für Drucker %s: %s", printer_id, exc)


def _broadcast(payload: dict[str, Any]) -> None:
    try:
        from backend.app.main import ws_manager

        # Referenz halten: der Event-Loop hält nur schwache Referenzen auf Aufgaben.
        task = asyncio.get_running_loop().create_task(ws_manager.broadcast(payload))
        _BROADCAST_TASKS.add(task)
        task.add_done_callback(_BROADCAST_TASKS.discard)
    except Exception as exc:  # pragma: no cover - Broadcast ist optional
        logger.debug("[AutoPlateChange] Broadcast fehlgeschlagen: %s", exc)


def _bed_temp(state: Any) -> float | None:
    """Betttemperatur aus dem Druckerstatus; je nach Quelle heißt das Feld unterschiedlich."""
    temps = getattr(state, "temperatures", None)
    if isinstance(temps, dict):
        for key in ("bed_temp", "bedTemp", "bed"):
            if isinstance(temps.get(key), (int, float)):
                return float(temps[key])
    return None


async def _run_change(printer_id: int, job_name: str, cfg: dict[str, Any]) -> None:
    from backend.app.services.hardware_extension import get_hardware
    from backend.app.services.printer_manager import printer_manager

    async def record(ok: bool, message: str, warning: str | None = None) -> None:
        entry = {
            "printer_id": printer_id,
            "job": job_name,
            "ok": ok,
            "message": message,
        }
        if warning:
            entry["warning"] = warning
        _LAST[printer_id] = entry
        _broadcast({"type": "auto_plate_change", **entry})
        logger.info("[AutoPlateChange] Drucker %s: %s%s", printer_id, "OK" if ok else "FEHLER", f" — {message}")
        _audit(entry)
        if cfg.get("notify", True) and (not ok or warning):
            await _notify(printer_id, entry)

    try:
        await _wait_and_change(printer_id, job_name, cfg, record, printer_manager, get_hardware)
    except asyncio.CancelledError:
        # Abbruch während der Abkühlwartezeit (Not-Halt, manueller Abbruch, neuer Auftrag).
        # Ein bereits laufender Hardware-Schritt (Thread) lässt sich nur per Not-Halt stoppen.
        await record(False, "Automatischer Plattenwechsel abgebrochen.")
        raise


async def _execute_single_eject_step(
    printer_id: int,
    job_name: str,
    cfg: dict[str, Any],
    printer_manager: Any,
    get_hardware: Any,
) -> tuple[bool, str, str | None, bool]:
    """Führt genau einen Auswurf-/Plattenwechsel-Schritt aus.

    Rückgabe: ``(ok, message, warning, executed_hardware)``.
    ``executed_hardware=False`` bei reinen Vorprüfungs-Sperren (z. B. Tür offen, beschäftigt, Einmessung).
    """
    mode = str(cfg.get("mode") or "plate_changer")
    if mode in ("toolhead_sweep", "gpio_ejector"):
        from backend.app.services import auto_ejector

        # Not-Halt, Druckzustand und gemessene Betttemperatur prüft der Auswerfer selbst (fail-closed).
        eject_mode = "toolhead_sweep" if mode == "toolhead_sweep" else "gpio_servo"
        part_h = cfg.get("part_height_mm")
        res = await asyncio.to_thread(
            auto_ejector.execute_part_ejection,
            printer_id=printer_id,
            filament_type=str(cfg.get("filament_type") or "PLA"),
            force=False,
            mode_override=eject_mode,
            part_height_mm=float(part_h) if part_h is not None else None,
        )
        ok = bool(res.get("success") and res.get("ejected"))
        message = str(res.get("message") or res.get("reason") or "Auswurf ausgeführt.")
        return ok, message, None, bool(res.get("hardware_executed", ok))

    if cfg.get("use_plate_station"):
        from backend.app.services import plate_changer
        from backend.app.services.gpio_hardware import gpio_service
        from backend.app.services.plate_station_service import PlateType, get_plate_station

        station = get_plate_station(printer_id)
        if station.state.is_swapping or station.state.is_washing:
            return False, "Hardware-Vorgang läuft bereits — kein automatischer Wechsel.", None, False
        # Dieselben Sperren wie beim Wechsel über die Oberfläche: Not-Halt, Druck läuft, Bett zu heiß.
        now = printer_manager.get_status(printer_id)
        problems = plate_changer.interlock_problems(
            printer_state=getattr(now, "state", None),
            bed_temp=_bed_temp(now),
            estop_active=gpio_service.is_estop_active(),
        )
        if problems:
            return False, f"{' '.join(problems)} Plattenwechsel nicht angetreten.", None, False
        raw_type, part_h = await _resolve_swap_params(printer_id, cfg)
        plate_enum = None
        if raw_type:
            try:
                plate_enum = PlateType(raw_type)
            except ValueError:
                plate_enum = None
        res = await station.swap_plate(target_plate_type=plate_enum, part_height_mm=part_h, blocked_by=problems)
        ok = res.get("status") == "ok"
        message = str(res.get("message", ""))
        mag = station.get_status()["magazine"]
        warning = (
            _low_supply_warning({"supply_ready": mag["ready_count"], "storage_empty": mag["empty_count"]}, cfg)
            if ok
            else None
        )
        return ok, message, warning, True

    hw = get_hardware(printer_id)
    # Die Tür wird hier frisch geprüft: mit konfiguriertem Endschalter wird ``door_status_command``
    # ausgeführt, ohne Endschalter bleibt es beim gespeicherten Zustand (dann steht das im Ergebnis).
    door_ok, door_note = await asyncio.to_thread(hw.verify_door_closed)
    if not door_ok:
        return False, f"Tür ist offen bzw. unbestätigt ({door_note}) — Plattenwechsel nicht angetreten.", None, False
    hw_status = hw.status()
    if hw_status.get("busy"):
        return False, "Hardware-Vorgang läuft bereits — kein automatischer Wechsel.", None, False

    ok, message = await asyncio.to_thread(hw.change_plate, job_name)
    if ok and "ohne Endschalter" in door_note:
        message = f"{message} ({door_note})"
    warning = _low_supply_warning(hw.status(), cfg) if ok else None
    return bool(ok), message, warning, True


async def _wait_and_change(printer_id, job_name, cfg, record, printer_manager, get_hardware) -> None:
    from backend.app.services import farm_loop_guard, plate_wizard

    max_consec = max(0, int(cfg.get("max_consecutive_failures", 3)))
    if max_consec > 0:
        locked, lockout_reason = farm_loop_guard.is_locked_out(printer_id)
        if locked:
            await record(False, f"24/7-Schutzsperre aktiv: {lockout_reason}")
            return

    started = time.monotonic()
    max_wait = max(0, int(cfg["max_wait_seconds"]))
    poll = max(1, int(cfg["poll_seconds"]))
    dwell_required = max(0, int(cfg.get("cooldown_dwell_seconds", 0)))
    threshold = float(cfg["cooldown_bed_temp"])
    if cfg.get("use_plate_station") and str(cfg.get("mode") or "plate_changer") == "plate_changer":
        from backend.app.services import plate_changer

        # Die Station sperrt über MAX_SWAP_BED_TEMP; so lange abwarten, statt nach 45 °C an der Sperre zu scheitern.
        threshold = min(threshold, plate_changer.MAX_SWAP_BED_TEMP)

    waited = 0
    dwell_elapsed = 0
    while True:
        state = printer_manager.get_status(printer_id)
        if state is None or not getattr(state, "connected", False):
            if bool(cfg["skip_if_offline"]):
                await record(False, "Drucker getrennt — Automatik übersprungen.")
                return
            break
        if getattr(state, "state", None) in ("RUNNING", "PREPARE", "PAUSE"):
            await record(False, "Neuer Druck hat begonnen — Plattenwechsel abgebrochen.")
            return
        bed = _bed_temp(state)
        if bed is None:
            # Fail-closed: ohne Betttemperatur ist die Abkühlung nicht belegt.
            await record(False, "Betttemperatur unbekannt — Plattenwechsel nicht angetreten (Sicherheit).")
            return
        if bed <= threshold:
            if dwell_required <= 0 or dwell_elapsed >= dwell_required:
                break
            step = min(poll, dwell_required - dwell_elapsed)
            if waited >= max_wait:
                await record(
                    False,
                    f"Druckplatte konnte {dwell_required}s Haltezeit nicht innerhalb {max_wait}s stabilisieren.",
                )
                return
            await asyncio.sleep(step)
            dwell_elapsed += step
            waited += step
            continue

        dwell_elapsed = 0
        if waited >= max_wait:
            await record(
                False,
                f"Druckplatte bleibt über {max_wait}s über {threshold}°C (aktuell {bed}°C) — kein Wechsel.",
            )
            return
        await asyncio.sleep(poll)
        waited += poll

    # Ein begonnener, nicht abgeschlossener Einmess-Assistent sperrt auch die Automatik.
    blocked = plate_wizard.blocks_plate_change(printer_id)
    if blocked:
        await record(False, f"{blocked} Plattenwechsel nicht angetreten.")
        return

    max_retries = max(0, int(cfg.get("max_eject_retries", 0)))
    retry_delay = max(1, int(cfg.get("retry_delay_seconds", 15)))
    ok = False
    message = ""
    warning: str | None = None
    executed_hardware = False

    for attempt in range(max_retries + 1):
        ok, message, warning, executed_hardware = await _execute_single_eject_step(
            printer_id,
            job_name,
            cfg,
            printer_manager,
            get_hardware,
        )
        if not executed_hardware or not ok:
            break
        if str(cfg.get("mode") or "plate_changer") == "plate_changer":
            from backend.app.services import plugin_hooks

            plugin_hooks.emit(
                "on_plate_swapped",
                {"printer_id": printer_id, "source": "auto", "job": job_name, "message": message},
            )
        if cfg.get("auto_confirm_plate_clear"):
            confirmed, note = await _confirm_plate_clear(printer_id, float(cfg["plate_clear_min_confidence"]))
            if confirmed:
                message = f"{message} {note}"
                break
            if attempt < max_retries:
                logger.info(
                    "[AutoPlateChange] Drucker %s: Platte noch nicht frei (%s) — neuer Versuch %d/%d nach %ds.",
                    printer_id,
                    note,
                    attempt + 1,
                    max_retries,
                    retry_delay,
                )
                await asyncio.sleep(retry_delay)
                continue
            warning = f"{warning} {note}" if warning else note
            if max_retries > 0:
                ok = False
        break

    if executed_hardware:
        stats = farm_loop_guard.record_cycle(
            printer_id,
            ok=bool(ok),
            duration_seconds=time.monotonic() - started,
            max_consecutive_failures=max_consec,
            reason=message,
        )
        if stats.get("locked_out"):
            lock_msg = str(stats.get("lockout_reason") or "24/7-Schutzsperre ausgelöst.")
            warning = f"{warning} {lock_msg}" if warning else lock_msg

    await record(bool(ok), message, warning)


async def _resolve_swap_params(printer_id: int, cfg: dict[str, Any]) -> tuple[str | None, float | None]:
    """Ermittelt optional Ziel-Plattentyp (Queue) und Bauteilhöhe aus cfg oder Queue/Job (V7)."""
    desired_type = cfg.get("desired_plate_type")
    part_height = cfg.get("part_height_mm")
    if desired_type is None:
        try:
            from sqlalchemy import select

            from backend.app.core.database import async_session
            from backend.app.models.print_queue import PrintQueueItem

            async with async_session() as db:
                row = (
                    await db.execute(
                        select(PrintQueueItem)
                        .where(PrintQueueItem.printer_id == printer_id, PrintQueueItem.status == "pending")
                        .order_by(PrintQueueItem.position.asc())
                        .limit(1)
                    )
                ).scalar_one_or_none()
                if row is not None and getattr(row, "required_plate_type", None):
                    desired_type = str(row.required_plate_type)
        except Exception as exc:
            logger.debug("[AutoPlateChange] Plattentyp aus der Warteschlange nicht lesbar: %s", exc)
    return (str(desired_type) if desired_type else None, float(part_height) if part_height is not None else None)


async def _load_printer(printer_id: int):
    from sqlalchemy import select

    from backend.app.core.database import async_session
    from backend.app.models.printer import Printer

    async with async_session() as db:
        result = await db.execute(select(Printer).where(Printer.id == printer_id))
        return result.scalar_one_or_none()


async def _confirm_plate_clear(printer_id: int, min_confidence: float, *, plate_check: Any = None) -> tuple[bool, str]:
    """„Platte frei“ nur bestätigen, wenn die Kamera sicher ein leeres Bett erkennt (sonst bleibt die Sperre).

    Fail-closed: kein Drucker, keine Referenz, kein Kamerabild, niedrige Sicherheit oder jeder Fehler
    führen dazu, dass die Bestätigung von Hand erfolgen muss.

    ``plate_check`` ist die Prüffunktion (Standard: die Kamera-Prüfung). Tests reichen hier ihre eigene
    herein, statt den Import zu ersetzen — so kann in keinem Fall die echte Kamera anlaufen.
    """
    manual = "Platte-frei bitte von Hand bestätigen."
    try:
        from backend.app.services.printer_manager import printer_manager

        check = plate_check
        if check is None:
            from backend.app.services.plate_detection import check_plate_empty

            check = check_plate_empty

        if not printer_manager.is_awaiting_plate_clear(printer_id):
            return True, "Platte-frei war nicht angefordert."
        printer = await _load_printer(printer_id)
        if printer is None:
            return False, f"Drucker nicht gefunden. {manual}"
        roi = None
        if all(getattr(printer, f"plate_detection_roi_{k}", None) is not None for k in ("x", "y", "w", "h")):
            roi = tuple(getattr(printer, f"plate_detection_roi_{k}") for k in ("x", "y", "w", "h"))
        result = await check(
            printer_id=printer_id,
            ip_address=printer.ip_address,
            access_code=printer.access_code,
            model=printer.model,
            include_debug_image=False,
            external_camera_url=printer.external_camera_url,
            external_camera_type=printer.external_camera_type,
            use_external=printer.external_camera_enabled,
            roi=roi,
            external_camera_snapshot_url=printer.external_camera_snapshot_url,
        )
        if result.needs_calibration:
            return False, f"Keine Referenz für die Leerbett-Prüfung. {manual}"
        if not result.is_empty:
            return False, f"Kamera sieht Objekte auf der Platte. {manual}"
        if result.confidence < min_confidence:
            return False, f"Leerbett-Prüfung unsicher ({result.confidence:.0%}). {manual}"
        printer_manager.set_awaiting_plate_clear(printer_id, False)
        return True, f"Platte frei automatisch bestätigt (Kamera, {result.confidence:.0%})."
    except Exception as exc:
        logger.warning("[AutoPlateChange] Platte-frei-Prüfung fehlgeschlagen für Drucker %s: %s", printer_id, exc)
        return False, f"Leerbett-Prüfung nicht möglich. {manual}"


def _low_supply_warning(hw_status: dict[str, Any], cfg: dict[str, Any]) -> str | None:
    """Warntext, wenn nach dem Wechsel kaum noch frische Platten oder freie Ablagefächer bleiben."""
    limit = int(cfg.get("low_supply_warning", 0))
    supply = hw_status.get("supply_ready")
    storage = hw_status.get("storage_empty")
    parts: list[str] = []
    if isinstance(supply, int) and supply <= limit:
        parts.append("keine frische Platte mehr" if supply == 0 else f"nur noch {supply} frische Platte(n)")
    if isinstance(storage, int) and storage <= limit:
        parts.append("kein freies Ablagefach mehr" if storage == 0 else f"nur noch {storage} freies Ablagefach/-fächer")
    if not parts:
        return None
    return "Magazin: " + ", ".join(parts) + " — bitte auffüllen bzw. leeren."


def cancel(printer_id: int | None = None, reason: str = "") -> int:
    """Wartende Automatik abbrechen (``None`` = alle Drucker); gibt die Zahl abgebrochener Aufträge zurück.

    Greift während der Abkühlwartezeit. Ein schon laufender Hardware-Schritt
    läuft in einem Thread weiter und wird nur durch den Not-Halt gestoppt.
    """
    cancelled = 0
    for pid, task in list(_TASKS.items()):
        if printer_id is not None and pid != printer_id:
            continue
        if not task.done():
            task.cancel()
            cancelled += 1
            logger.info("[AutoPlateChange] Drucker %s abgebrochen%s", pid, f" ({reason})" if reason else "")
    return cancelled


def schedule(printer_id: int, job_name: str = "") -> bool:
    """Automatik nach Druckende antreten (nur wenn eingeschaltet)."""
    cfg = read_config(printer_id)
    if not cfg.get("enabled"):
        return False
    if cfg.get("only_with_queue"):
        pending = _has_pending_queue_item(printer_id)
        if pending is False:
            _note_no_queue(printer_id)
            return False
        if pending is None:
            # DB nicht erreichbar: es läuft weiter (fail-open, bewusst), aber sichtbar
            # im Protokoll statt stillschweigend — sonst verschwindet die Lücke.
            _note_queue_check_failed(printer_id)
    old = _TASKS.get(printer_id)
    if old and not old.done():
        old.cancel()
    _TASKS[printer_id] = asyncio.create_task(_run_change(printer_id, job_name, cfg))
    return True


def _has_pending_queue_item(printer_id: int) -> bool | None:
    """True/False, wenn die DB nicht erreichbar ist None (dann weiterlaufen)."""
    try:
        import sqlite3

        from backend.app.models.print_queue import PrintQueueItem
        from backend.app.services.hardware_extension import settings as app_settings

        if not app_settings.database_url.startswith("sqlite"):
            return None  # PostgreSQL & Co.: sqlite3.connect() würde sonst eine Fantasie-Datei anlegen
        db_path = app_settings.database_url.replace("sqlite:///", "").replace("sqlite+aiosqlite:///", "")
        db_file = db_path or str(app_settings.base_dir / "printlab.db")
        con = sqlite3.connect(db_file, timeout=5.0)
        try:
            row = con.execute(
                f"SELECT 1 FROM {PrintQueueItem.__tablename__} WHERE printer_id=? AND status='pending' LIMIT 1",
                (printer_id,),
            ).fetchone()
        finally:
            con.close()
        return row is not None
    except Exception as exc:
        logger.debug("[AutoPlateChange] Warteschlangen-Prüfung fehlgeschlagen: %s", exc)
        return None


async def _has_pending_queue_item_async(printer_id: int) -> bool | None:
    """Asynchrone Queue-Prüfung über SQLAlchemy (funktioniert mit SQLite und PostgreSQL, V9)."""
    try:
        from sqlalchemy import select

        from backend.app.core.database import async_session
        from backend.app.models.print_queue import PrintQueueItem

        async with async_session() as db:
            row = (
                await db.execute(
                    select(PrintQueueItem.id)
                    .where(PrintQueueItem.printer_id == printer_id, PrintQueueItem.status == "pending")
                    .limit(1)
                )
            ).first()
            return row is not None
    except Exception as exc:
        logger.debug("[AutoPlateChange] Asynchrone Warteschlangen-Prüfung fehlgeschlagen: %s", exc)
        return None


def _note_no_queue(printer_id: int) -> None:
    _LAST[printer_id] = {
        "printer_id": printer_id,
        "job": "",
        "ok": True,
        "message": "Kein weiterer Auftrag wartet — Wechsel übersprungen (only_with_queue).",
    }
    _audit(_LAST[printer_id])


def _note_queue_check_failed(printer_id: int) -> None:
    """Warteschlangen-Prüfung nicht möglich (DB): sichtbar protokollieren, nicht still weiterlaufen."""
    entry = {
        "printer_id": printer_id,
        "job": "",
        "ok": True,
        "message": "Warteschlangen-Prüfung nicht möglich (Datenbank nicht erreichbar)"
        " — Automatik läuft weiter, ohne die Auftragsprüfung zu kennen.",
        "warning": "only_with_queue war nicht prüfbar.",
    }
    _LAST[printer_id] = entry
    _audit(entry)
