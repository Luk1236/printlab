"""Einheitlicher Multi-Brand-Queue-Dispatch fuer externe Drucker (Moonraker/Klipper, PrusaLink, Creality, OctoPrint)."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from backend.app.services import plugin_hooks
from backend.app.services.printer_backends import registry

logger = logging.getLogger(__name__)

_IDLE_STATES = frozenset({"IDLE", "READY", "STANDBY", "FINISH", "COMPLETE", "OPERATIONAL"})
_PRINTING_STATES = frozenset({"RUNNING", "PRINTING"})
_PAUSED_STATES = frozenset({"PAUSE", "PAUSED"})
_ERROR_STATES = frozenset({"FAILED", "ERROR"})


def normalize_external_status(raw_status: dict[str, Any]) -> dict[str, Any]:
    """Normiert Statuswerte verschiedener Backends in ein einheitliches Flottenschema."""
    connected = bool(raw_status.get("connected"))
    raw_state = str(raw_status.get("state") or "OFFLINE").strip().upper()
    if not connected:
        state = "offline"
    elif raw_state in _PRINTING_STATES:
        state = "printing"
    elif raw_state in _PAUSED_STATES:
        state = "paused"
    elif raw_state in _ERROR_STATES or raw_status.get("error"):
        state = "error"
    elif raw_state in _IDLE_STATES:
        state = "idle"
    else:
        state = "idle"

    progress_raw = raw_status.get("progress")
    try:
        progress_pct = round(max(0.0, min(100.0, float(progress_raw or 0.0))), 1)
    except (TypeError, ValueError):
        progress_pct = 0.0

    return {
        "id": raw_status.get("id") or raw_status.get("printer_id"),
        "name": raw_status.get("name") or "",
        "backend_type": str(raw_status.get("backend_type") or "").lower(),
        "connected": connected,
        "state": state,
        "progress_pct": progress_pct,
        "nozzle_temp": raw_status.get("nozzle_temp"),
        "bed_temp": raw_status.get("bed_temp"),
        "filename": raw_status.get("current_file"),
        "remaining_seconds": raw_status.get("remaining_seconds"),
        "ready_for_job": connected and state == "idle",
        "error": raw_status.get("error"),
        "camera_snapshot_url": raw_status.get("camera_snapshot_url"),
    }


def find_ready_external_printer(
    statuses: list[dict[str, Any]],
    *,
    preferred_backend: str | None = None,
) -> dict[str, Any] | None:
    """Waehlt den ersten freien externen Drucker (optional nach Backend gefiltert)."""
    wanted = (preferred_backend or "").strip().lower()
    normalized = [normalize_external_status(s) for s in statuses]
    for item in normalized:
        if not item["ready_for_job"]:
            continue
        if wanted and item["backend_type"] != wanted:
            continue
        return item
    return None


async def dispatch_file_to_external_printer(
    printer_raw: dict[str, Any],
    filename: str,
    file_bytes: bytes,
    *,
    start_print: bool = True,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Laedt eine Druckdatei auf das ausgewaehlte Backend hoch und startet optional den Druck."""
    if not file_bytes:
        raise ValueError("Die Druckdatei ist leer.")

    backend = registry.build_backend(printer_raw, transport=transport)
    if start_print:
        ok = await backend.upload_and_start(filename, file_bytes)
    else:
        ok = True

    if ok:
        try:
            plugin_hooks.emit(
                "on_external_print_started",
                {
                    "printer_id": printer_raw.get("id"),
                    "printer_name": printer_raw.get("name"),
                    "backend_type": printer_raw.get("backend_type"),
                    "filename": filename,
                },
            )
        except Exception:
            logger.warning("Lifecycle-Hook on_external_print_started konnte nicht gesendet werden", exc_info=True)

    return {
        "dispatched": bool(ok),
        "printer_id": printer_raw.get("id"),
        "printer_name": printer_raw.get("name"),
        "backend_type": printer_raw.get("backend_type"),
        "filename": filename,
        "started": bool(ok and start_print),
    }
