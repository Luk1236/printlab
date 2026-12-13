"""Was der Drucker seit dem Druckstart gemacht hat: Schritte mit Beginn, Dauer und Summe.

Der Drucker meldet nur die aktuelle Phase (``stg_cur``). PrintLab schreibt die Wechsel mit, damit sich nachsehen lässt,
was schon lief und wie lange der jetzige Schritt dauert. Nur im Speicher: nach einem Neustart beginnt der Verlauf mit
dem gerade laufenden Schritt.

Ein Schritt heißt wie in der Oberfläche: die Phasennummer als Text (``"2"`` = Heizbett vorheizen) oder einer der Namen,
die PrintLab selbst ableitet, wenn der Drucker keine Phase meldet (``heating_bed``, ``heating_nozzle``, ``preparing``,
``paused``).
"""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, field

from backend.app.services.bambu_mqtt_types import STAGE_NAMES

# Ein Mehrfarbdruck wechselt hunderte Male das Filament; die Summen zählen alle, einzeln bleiben die letzten.
MAX_STEPS = 80

_ACTIVE_STATES = frozenset({"RUNNING", "PAUSE", "PREPARE"})
_DERIVED = {"Heating heatbed": "heating_bed", "Heating nozzle": "heating_nozzle", "Preparing": "preparing"}


@dataclass
class _Run:
    name: str
    started_at: float
    ended_at: float | None = None
    current: str | None = None
    since: float = 0.0
    done: deque = field(default_factory=lambda: deque(maxlen=MAX_STEPS))
    totals: dict[str, list[float]] = field(default_factory=dict)  # Schritt -> [Anzahl, Sekunden]


_runs: dict[int, _Run] = {}
_lock = threading.Lock()


def step_key(state, derived_name: str | None) -> str | None:
    """Der laufende Schritt oder ``None``, wenn gerade kein Druck läuft."""
    if state.state not in _ACTIVE_STATES:
        return None
    stage = state.stg_cur
    if isinstance(stage, int) and 0 < stage < 255:
        return str(stage) if stage in STAGE_NAMES else "preparing"
    # Phase 0 heißt „Drucken“ und bleibt bei mehreren Modellen auch in der Pause stehen.
    if state.state == "PAUSE":
        return "paused"
    if derived_name in _DERIVED:
        return _DERIVED[derived_name]
    return "0" if state.state == "RUNNING" else "preparing"


def _close(run: _Run, now: float) -> None:
    if run.current is None:
        return
    seconds = max(0.0, now - run.since)
    run.done.append({"step": run.current, "started_at": run.since, "seconds": round(seconds)})
    total = run.totals.setdefault(run.current, [0, 0.0])
    total[0] += 1
    total[1] += seconds
    run.current = None


def record(printer_id: int, state, derived_name: str | None, now: float | None = None) -> None:
    """Bei jeder Statusmeldung aufrufen; ohne Schrittwechsel passiert nichts."""
    now = time.time() if now is None else now
    # Ohne Verbindung ist der Status alt. Der Druck läuft weiter, also bleibt auch der Schritt stehen.
    if not state.connected:
        return
    key = step_key(state, derived_name)
    with _lock:
        run = _runs.get(printer_id)
        if key is None:
            if run is not None and run.ended_at is None:
                _close(run, now)
                run.ended_at = now
            return
        name = state.subtask_name or state.gcode_file or ""
        if run is None or run.ended_at is not None or (name and run.name and name != run.name):
            run = _runs[printer_id] = _Run(name=name, started_at=now)
        elif name and not run.name:
            run.name = name
        if run.current != key:
            _close(run, now)
            run.current = key
            run.since = now


def current_since(printer_id: int) -> float | None:
    """Beginn des laufenden Schritts als Unix-Zeit."""
    with _lock:
        run = _runs.get(printer_id)
        return run.since if run is not None and run.current is not None else None


def current_step(printer_id: int) -> str | None:
    with _lock:
        run = _runs.get(printer_id)
        return run.current if run is not None else None


def snapshot(printer_id: int) -> dict:
    """Der Verlauf des laufenden oder zuletzt beendeten Drucks."""
    with _lock:
        run = _runs.get(printer_id)
        if run is None:
            return {"name": None, "started_at": None, "ended_at": None, "current": None, "steps": [], "totals": []}
        return {
            "name": run.name or None,
            "started_at": run.started_at,
            "ended_at": run.ended_at,
            "current": {"step": run.current, "started_at": run.since} if run.current is not None else None,
            "steps": list(run.done),
            "totals": [
                {"step": step, "count": int(count), "seconds": round(seconds)}
                for step, (count, seconds) in run.totals.items()
            ],
        }


def forget(printer_id: int) -> None:
    with _lock:
        _runs.pop(printer_id, None)
