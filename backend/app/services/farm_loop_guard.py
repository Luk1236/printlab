"""24/7 Farm-Loop-Wächter: Circuit Breaker & Zyklus-Telemetrie für Endlos-Auswurf (AutoFarm3D-Muster).

Schützt 24/7-Farmen vor Endlos-Fehler-Schleifen (z. B. Bauteil klebt fest, Wechsler klemmt),
indem fehlgeschlagene Auswurf-/Wechsel-Zyklen pro Drucker gezählt werden und beim Erreichen
von ``max_consecutive_failures`` automatisch eine Sicherheits-Sperre (``locked_out``)
einrastet, bis der Betreiber eingreift und zurücksetzt.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.app.core.config import settings

logger = logging.getLogger(__name__)

_STATE_FILE: Path = settings.base_dir / "farm_loop_state.json"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _empty_entry(printer_id: int) -> dict[str, Any]:
    return {
        "printer_id": int(printer_id),
        "total_cycles": 0,
        "successful_cycles": 0,
        "failed_cycles": 0,
        "consecutive_failures": 0,
        "locked_out": False,
        "lockout_reason": "",
        "last_cycle_seconds": None,
        "avg_cycle_seconds": None,
        "last_status": None,
        "last_message": "",
        "last_updated": None,
    }


def _load_state() -> dict[str, dict[str, Any]]:
    try:
        raw = json.loads(_STATE_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        logger.warning("Farm-Loop-Status %s nicht lesbar, starte leer: %s", _STATE_FILE.name, exc)
        return {}
    if not isinstance(raw, dict):
        return {}
    return {str(k): v for k, v in raw.items() if isinstance(v, dict)}


def _save_state(state: dict[str, dict[str, Any]]) -> None:
    _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = _STATE_FILE.with_name(_STATE_FILE.name + ".tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    tmp.replace(_STATE_FILE)


def get_printer_stats(printer_id: int) -> dict[str, Any]:
    """Liefert den aktuellen 24/7-Zyklus- und Sperrstatus eines Druckers."""
    store = _load_state()
    entry = store.get(str(int(printer_id)))
    if not entry:
        return _empty_entry(printer_id)
    merged = _empty_entry(printer_id)
    merged.update(entry)
    return merged


def is_locked_out(printer_id: int) -> tuple[bool, str]:
    """Prüft, ob der 24/7 Circuit Breaker diesen Drucker gesperrt hat."""
    stats = get_printer_stats(printer_id)
    if bool(stats.get("locked_out")):
        reason = str(stats.get("lockout_reason") or "Serienfehler im automatischen Auswurf/Wechsel")
        return True, reason
    return False, ""


def record_cycle(
    printer_id: int,
    *,
    ok: bool,
    duration_seconds: float,
    max_consecutive_failures: int = 3,
    reason: str = "",
) -> dict[str, Any]:
    """Verbucht einen abgeschlossenen Auswurf-/Plattenwechsel-Zyklus und prüft den Circuit Breaker."""
    key = str(int(printer_id))
    store = _load_state()
    entry = _empty_entry(printer_id)
    if key in store:
        entry.update(store[key])

    dur = max(0.0, round(float(duration_seconds), 2))
    prev_total = int(entry.get("total_cycles", 0))
    prev_avg = entry.get("avg_cycle_seconds")
    new_total = prev_total + 1
    if isinstance(prev_avg, (int, float)) and prev_total > 0:
        new_avg = round(((float(prev_avg) * prev_total) + dur) / new_total, 2)
    else:
        new_avg = dur

    entry["total_cycles"] = new_total
    entry["last_cycle_seconds"] = dur
    entry["avg_cycle_seconds"] = new_avg
    entry["last_status"] = "ok" if ok else "failed"
    entry["last_message"] = str(reason or "")[:300]
    entry["last_updated"] = _now_iso()

    if ok:
        entry["successful_cycles"] = int(entry.get("successful_cycles", 0)) + 1
        entry["consecutive_failures"] = 0
        entry["locked_out"] = False
        entry["lockout_reason"] = ""
    else:
        entry["failed_cycles"] = int(entry.get("failed_cycles", 0)) + 1
        consec = int(entry.get("consecutive_failures", 0)) + 1
        entry["consecutive_failures"] = consec
        limit = max(0, int(max_consecutive_failures))
        if limit > 0 and consec >= limit:
            entry["locked_out"] = True
            entry["lockout_reason"] = (
                f"Circuit Breaker nach {consec} Fehlversuchen in Folge ausgelöst: {str(reason or 'Unbekannter Fehler')[:180]}"
            )

    store[key] = entry
    _save_state(store)
    return entry


def reset_lockout(printer_id: int) -> dict[str, Any]:
    """Hebt eine 24/7 Circuit-Breaker-Sperre nach Prüfung durch den Betreiber wieder auf."""
    key = str(int(printer_id))
    store = _load_state()
    entry = _empty_entry(printer_id)
    if key in store:
        entry.update(store[key])
    entry["consecutive_failures"] = 0
    entry["locked_out"] = False
    entry["lockout_reason"] = ""
    entry["last_updated"] = _now_iso()
    store[key] = entry
    _save_state(store)
    return entry
