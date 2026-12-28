"""Störungen, die je Drucker schon vor dem Druck freigegeben sind: PrintLab drückt dann selbst auf „Ignorieren“.

Freigeben lassen sich nur die Gruppen in ``GROUPS``, ab Werk ist keine an. Störungen an Heizung, Motoren, Tür, Düse oder
durch Gegenstände auf dem Druckbett stehen absichtlich nicht darin. Liegt neben der freigegebenen eine andere schwere
Störung an, greift PrintLab nicht ein, denn „Weiter“ gilt immer für den ganzen Druck.

Jede Störung wird je Druck höchstens ``MAX_ATTEMPTS``-mal übergangen. Danach erscheint sie wie jede andere als Fenster
und Benachrichtigung. Einstellungen und Verlauf liegen in ``data/fault_auto_ignore.json``.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from backend.app.core.config import settings
from backend.app.core.tasks import spawn_background_task
from backend.app.services.build_plates import build_plates
from backend.app.services.hms_actions import HMSAction
from backend.app.services.printer_manager import printer_manager

logger = logging.getLogger(__name__)

CONFIG_PATH = settings.base_dir / "fault_auto_ignore.json"
MAX_ATTEMPTS = 3
RETRY_SECONDS = 10.0
# Die Störung kommt oft eine Meldung vor der Pause an. So lange bleibt das Fenster zu.
PAUSE_GRACE_SECONDS = 15.0
# Steht die Störung nach dem Weiterdrucken noch so lange da, gehört eine spätere Pause nicht mehr zu ihr.
STALE_SECONDS = 30.0
HISTORY_LENGTH = 20
_ACTIVE_STATES = frozenset({"PREPARE", "SLICING", "RUNNING", "PAUSE"})


@dataclass(frozen=True)
class Group:
    codes: frozenset[str]
    # Dauerhinweise zur selben Ursache. Sie lösen nichts aus, sperren aber auch nicht.
    companions: frozenset[str] = frozenset()
    # Ignorieren kann den Druck oder das Druckbett kosten. Die Oberfläche warnt davor.
    risky: bool = False


GROUPS: dict[str, Group] = {
    "plate_type": Group(frozenset({"03008011", "05008051", "050080D2"})),
    "plate_marker": Group(frozenset({"03008006", "05008062", "0C008009"}), frozenset({"0C0003000002000C"})),
    "plate_missing": Group(frozenset({"03008019", "05008061"}), risky=True),
    "camera": Group(
        frozenset(
            {
                "05008072",
                "0500807A",
                "05008084",
                "05008085",
                "05008086",
                "05008087",
                "05008088",
                "05008092",
                "050080DF",
                "0C008016",
                "0C008018",
                "0C008034",
            }
        ),
        frozenset(
            {
                "0500010000020002",
                "0500040000020042",
                "0500040000020043",
                "0500060000020001",
                "0500060000020004",
                "0500060000020031",
                "0500060000020034",
                "0C00010000020002",
                "0C00010000020008",
                "0C00030000020012",
                "0C00030000020015",
                "0C00030000020016",
                "0C0003000002001D",
            }
        ),
    ),
    "first_layer": Group(frozenset({"03008002", "0C008001"}), risky=True),
    "spaghetti": Group(frozenset({"03008003", "05008099", "0C008042"}), risky=True),
}

# Was „Ignorieren“ bei der jeweiligen Störung heißt. Nennt Bambus Katalog keinen Knopf, setzt „Weiter“ den Druck fort.
_ACTIONS = (
    HMSAction.IGNORE_RESUME,
    HMSAction.IGNORE_NO_REMINDER_NEXT_TIME,
    HMSAction.RESUME_PRINTING_DEFECTS,
    HMSAction.RESUME_PRINTING_PROBELM_SOLVED,
)


def _code(error: Any) -> str:
    return str(getattr(error, "full_code", "") or "").upper()


def _faults(state: Any) -> list[Any]:
    return list(getattr(state, "hms_errors", None) or [])


def _action(error: Any) -> str:
    offered = set(getattr(error, "actions", None) or [])
    return next((str(action) for action in _ACTIONS if action in offered), str(HMSAction.RESUME_PRINTING))


@dataclass
class _Run:
    """Was bei einem Drucker im laufenden Druck schon übergangen wurde."""

    job: str = ""
    attempts: Counter = field(default_factory=Counter)
    given_up: set[str] = field(default_factory=set)
    first_seen: dict[str, float] = field(default_factory=dict)
    running_since: dict[str, float] = field(default_factory=dict)
    working: bool = False


class FaultAutoIgnore:
    def __init__(self, path=CONFIG_PATH):
        self.path = path
        self._lock = threading.RLock()
        self._data: dict[str, dict[str, Any]] | None = None
        self._runs: dict[int, _Run] = {}

    # ── Einstellungen ────────────────────────────────────────────────

    def _load(self) -> dict[str, dict[str, Any]]:
        if self._data is None:
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
            self._data = data if isinstance(data, dict) else {}
        return self._data

    def _entry(self, printer_id: int) -> dict[str, Any]:
        entry = self._load().get(str(printer_id))
        return entry if isinstance(entry, dict) else {}

    def _update(self, printer_id: int, **changes: Any) -> None:
        data = {**self._load(), str(printer_id): {**self._entry(printer_id), **changes}}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)
        self._data = data

    def enabled(self, printer_id: int) -> list[str]:
        with self._lock:
            chosen = self._entry(printer_id).get("groups") or []
            return [name for name in GROUPS if name in chosen]

    def _active_groups(self, printer_id: int) -> list[str]:
        """Freigegebene Gruppen des Druckers und die der eingelegten eigenen Druckplatte."""
        chosen = {*self.enabled(printer_id), *build_plates.ignored_groups(printer_id)}
        return [name for name in GROUPS if name in chosen]

    def status(self, printer_id: int) -> dict[str, Any]:
        with self._lock:
            enabled = self.enabled(printer_id)
            return {
                "groups": [{"key": k, "enabled": k in enabled, "risky": g.risky} for k, g in GROUPS.items()],
                "history": list(self._entry(printer_id).get("history") or []),
            }

    def configure(self, printer_id: int, groups: list[str]) -> dict[str, Any]:
        with self._lock:
            self._update(printer_id, groups=[name for name in GROUPS if name in groups])
            return self.status(printer_id)

    def _remember(self, printer_id: int, error: Any) -> None:
        entry = {
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "code": _code(error),
            "description": getattr(error, "description", None),
        }
        with self._lock:
            try:
                history = [entry, *(self._entry(printer_id).get("history") or [])]
                self._update(printer_id, history=history[:HISTORY_LENGTH])
            except OSError as exc:  # der Verlauf darf das Weiterdrucken nicht verhindern
                logger.warning("[Fehler vorab] Verlauf nicht speicherbar: %s", exc)

    # ── Ablauf ───────────────────────────────────────────────────────

    def _is_stale(self, run: _Run, code: str) -> bool:
        since = run.running_since.get(code)
        return since is not None and time.monotonic() - since >= STALE_SECONDS

    def _released(self, printer_id: int, state: Any) -> tuple[list[Any], set[str]]:
        """Freigegebene Störungen, die gerade übergangen werden dürfen, und die Codes ihrer Begleithinweise."""
        enabled = self._active_groups(printer_id)
        if not enabled or getattr(state, "state", None) not in _ACTIVE_STATES:
            return [], set()
        codes = frozenset().union(*(GROUPS[name].codes for name in enabled))
        companions = frozenset().union(*(GROUPS[name].companions for name in enabled))
        run = self._runs.get(printer_id) or _Run()
        faults = _faults(state)
        released = [f for f in faults if _code(f) in codes]
        if any(_code(f) in run.given_up or self._is_stale(run, _code(f)) for f in released):
            return [], set()
        if any(f.severity in (1, 2) and _code(f) not in codes | companions for f in faults):
            return [], set()
        return released, {_code(f) for f in faults if _code(f) in companions} if released else set()

    def suppressed(self, printer_id: int | None, state: Any) -> set[str]:
        """Codes, für die weder Fenster noch Benachrichtigung kommen, weil PrintLab sie gerade selbst übergeht."""
        if printer_id is None:
            return set()
        released, companions = self._released(printer_id, state)
        if not released:
            return set()
        run = self._runs.get(printer_id) or _Run()
        now = time.monotonic()
        waiting = {
            _code(f)
            for f in released
            if state.state == "PAUSE"
            or run.attempts[_code(f)]
            or now - run.first_seen.get(_code(f), now) < PAUSE_GRACE_SECONDS
        }
        return waiting | companions if waiting else set()

    def note_status(self, printer_id: int, state: Any) -> None:
        """Bei jeder Druckermeldung aufrufen. Startet das Übergehen, sobald der Druck an einer Freigabe hängt."""
        if not self._active_groups(printer_id):
            self._runs.pop(printer_id, None)
            return
        run = self._runs.setdefault(printer_id, _Run())
        job = str(getattr(state, "subtask_id", None) or getattr(state, "gcode_file", None) or "")
        if job != run.job:
            run.job = job
            for seen in (run.attempts, run.given_up, run.first_seen, run.running_since):
                seen.clear()
        now = time.monotonic()
        present = {_code(f) for f in _faults(state)}
        for times in (run.first_seen, run.running_since):
            for code in [code for code in times if code not in present]:
                del times[code]
        for code in present:
            run.first_seen.setdefault(code, now)
            if state.state == "RUNNING":
                run.running_since.setdefault(code, now)
            elif not self._is_stale(run, code):
                run.running_since.pop(code, None)
        if state.state == "PAUSE" and not run.working and self._released(printer_id, state)[0]:
            run.working = True
            spawn_background_task(self._work(printer_id, run), name=f"fault-auto-ignore-{printer_id}")

    async def _work(self, printer_id: int, run: _Run) -> None:
        try:
            while True:
                state = printer_manager.get_status(printer_id)
                client = printer_manager.get_client(printer_id)
                if state is None or client is None or not state.connected or state.state != "PAUSE":
                    return
                released, _ = self._released(printer_id, state)
                if not released:
                    return
                error = released[0]
                code = _code(error)
                if run.attempts[code] >= MAX_ATTEMPTS:
                    run.given_up.add(code)
                    logger.warning("[Fehler vorab] Drucker %s: %s bleibt bestehen, bitte ansehen", printer_id, code)
                    # Holt eine frische Meldung, damit Fenster und Benachrichtigung jetzt kommen.
                    client.request_status_update()
                    return
                run.attempts[code] += 1
                action = _action(error)
                logger.info(
                    "[Fehler vorab] Drucker %s: %s übergangen (%s, Versuch %s)",
                    printer_id,
                    code,
                    action,
                    run.attempts[code],
                )
                if client.execute_hms_action(code, action, error.job_id) and run.attempts[code] == 1:
                    self._remember(printer_id, error)
                await asyncio.sleep(RETRY_SECONDS)
        finally:
            run.working = False


fault_auto_ignore = FaultAutoIgnore()
