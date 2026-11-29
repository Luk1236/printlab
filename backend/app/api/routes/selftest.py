"""Systemprüfung: ein Aufruf prüft, ob die wichtigen Teile von PrintLab laufen (siehe ``services/selftest.py``).

Die Prüfung liest nur, mit zwei Ausnahmen, die bewusst mitlaufen: eine Probemeldung über die Kanäle, die „Termin in Gefahr"
wollen, und eine Probefrage an das Modell des Assistenten.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.auth import RequirePermissionIfAuthEnabled, is_auth_enabled
from backend.app.core.config import settings
from backend.app.core.database import get_db
from backend.app.core.permissions import Permission
from backend.app.i18n.fork_messages import wants_english
from backend.app.services import assistant_config, assistant_llm, pi_health, queue_due_watch, selftest, update_guard
from backend.app.services.print_scheduler import scheduler as print_scheduler
from backend.app.services.printer_manager import printer_manager

router = APIRouter(prefix="/selftest", tags=["selftest"])

# Läuft gerade eine Prüfung? Geprüft und gesetzt in derselben await-freien Region (T8f-15): Ein
# asyncio.Lock mit Locked-Prüfung außerhalb lässt zwei gleichzeitige POSTs nacheinander durch —
# mit einem plain bool auf einem Event-Loop und keiner Suspensions-Point zwischen Lesen und
# Schreiben kann die zweite Anfrage das Fenster nicht mehr durchrutschen.
_selftest_running = False


def _guard_state() -> str:
    """Unit ohne hartkodierte Pfad-Annahme ermitteln (T8f-17), dann den Eintrag im Unit-File prüfen."""
    unit = update_guard.discover_user_unit()
    if not unit.is_file():
        return "no_unit"
    return "ok" if update_guard.guard_in_unit(unit) else "missing"


def _obico_last_error() -> str | None:
    """Letzter Fehler der Spaghetti-Erkennung (nur Text, nie die Adresse mit Zugangsschlüssel)."""
    try:
        from backend.app.services.obico_detection import obico_detection_service

        error = getattr(obico_detection_service, "_last_error", None)
    except Exception:  # noqa: BLE001 - die Systemprüfung darf daran nicht scheitern
        return None
    return str(error)[:200] if error else None


@router.post("")
async def run_selftest(
    request: Request,
    db: AsyncSession = Depends(get_db),
    _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
):
    """Alle Prüfungen einmal ausführen (mit Probemeldung und Probefrage); Texte in der Sprache der Anfrage."""
    global _selftest_running
    # Atomar „setzen, wenn untätig“ (T8f-15): ein zweiter Parallel-Lauf bekommt 429, statt hinter
    # dem ersten Lauf unsichtbar zu warten und dann doppelt Probemeldung und Probefrage loszuschicken.
    if _selftest_running:
        raise HTTPException(429, "Die Systemprüfung läuft bereits.")
    _selftest_running = True
    try:
        deps = selftest.Deps(
            db=db,
            data_dir=settings.base_dir,
            now=datetime.now(timezone.utc),
            scheduler_running=lambda: bool(getattr(print_scheduler, "_running", False)),
            printer_connected=printer_manager.is_connected,
            due_watch_state=queue_due_watch.STATE,
            assistant_config=assistant_config.read(settings.base_dir),
            assistant_status=assistant_llm.status,
            assistant_probe=assistant_llm.probe,
            send_test_notification=queue_due_watch.send_test,
            health=pi_health.snapshot,
            guard_state=_guard_state,
            auth_enabled=is_auth_enabled,
            due_watch_interval=queue_due_watch.CHECK_INTERVAL_SECONDS,
            extra={"obico_last_error": _obico_last_error()},
        )
        language = "en" if wants_english(request.headers.get("accept-language")) else "de"
        return await selftest.run(deps, language)
    finally:
        _selftest_running = False
