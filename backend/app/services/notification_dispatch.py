"""Zustell- und Digest-Maschinerie der Meldungskanäle (T8e-01/-03/-04).

Trennt den Zustellapparat vom Ereignis-Layer des ``NotificationService``:
Budget/Retry/Dead-Letter für den Kanalversand, die drei Schreibpfade
(Anbieter-Status, Log, Digest-Queue) auf eigenen Sessions und den
Tagesdigest mit "Queue erst nach bestätigtem Erfolg leeren".

Regeln, angelehnt an die ausgehende Webhook-Engine (``outbound_webhooks.py``,
dieselbe Backoff-/Dead-Letter-Familie):

- **Timeout-Budget**: ein Kanalruf bekommt ein Gesamtbudget; wird es
  überschritten, bricht der Versand ab statt den Aufrufer weiter aufzuhalten.
- **Retry mit Backoff** für flüchtige Fehler (Netzwerk, 5xx, 429). 4xx ist
  dauerhaft falsch konfiguriert — kein weiterer Versuch, sondern verwerfen.
- **Dead-Letter** nach wiederholten Fehlsendungen in Folge: der Anbieter wird
  deaktiviert (``enabled=False``, Grund in ``last_error``) statt dauernd
  weiter auf einen toten Kanal zu senden. Jeder Erfolg setzt die Serie zurück.
- **Digest**: die Queue wird erst gelöscht, wenn der Zustellversuch bestätigt
  ist; Fehlversuch hält die Einträge, das Zustellfenster wiederholt sie.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from backend.app.models.notification import (
    NotificationDigestQueue,
    NotificationLog,
    NotificationProvider,
)
from backend.app.services.notification_utils import redact_secret

logger = logging.getLogger(__name__)

# Gesamtbudget je Anbieter-Send (mit allen Versuchen). Liegt unter dem
# doppelten Read-Timeout des Clients, aber über einem Versuch mit Bild —
# ein hängender Kanal hält den Aufrufer nicht mehr bei 30 s × N Anbietern fest.
SEND_BUDGET_SECONDS = 45.0
# Ein Retry nach kurzem Backoff; der zweite Fehlversuch entscheidet.
MAX_ATTEMPTS = 2
RETRY_BACKOFF_SECONDS = 2.0
# Serie von Fehlsendungen in Folge, nach der ein Anbieter stillgelegt wird.
DEAD_LETTER_AFTER = 5

# T8e-01/-14: das Zustellfenster ab der eingestellten Digest-Zeit gibt den
# Retries Raum (jede Minute ein Versuch) und ersetzt den exakten Minute-
# Treffer; der Queue-Deckel begrenzt die Tabelle, wenn ein Kanal still steht.
DIGEST_RETRY_WINDOW = timedelta(minutes=15)
DIGEST_MAX_ATTEMPTS = 14
DIGEST_QUEUE_CAP = 500

# Fluchtmarken der Kanalfehler: Netz-/Timeout-Wörter aus den Ausnahmen der
# Kanalaufrufe und der SMTP-Fail-Wortlaut (ein Relay, das gerade nicht
# antwortet, ist flüchtig). Statuscodes werden separat gelesen.
_RETRIABLE_MARKERS = (
    "timed out",
    "timeout",
    "connection",
    "connect",
    "disconnected",
    "reset by peer",
    "broken pipe",
    "network",
    "unreachable",
    "smtp error",
    "temporarily",
)
_HTTP_CODE_RE = re.compile(r"HTTP (\d{3})", re.IGNORECASE)

# provider id -> Fehlsendungen in Folge (prozessbewusst: ein Neustart setzt
# sie zurück, der Dead-Letter tritt dann später ein).
_failure_streaks: dict[int, int] = {}


def is_retryable_error(error: str) -> bool:
    """Ob ein Kanalfehlertext einen flüchtigen Ausfall anzeigt.

    „HTTP 503 from the configured …“ (5xx/429) und Netz-/Timeout-Ausnahmetexte
    kommen zurück; 4xx (außer 429) sind dauerhaft verworfen — falsch
    konfigurierte Kanäle werden durch Wiederholungen nicht besser.
    """
    text = (error or "").lower()
    match = _HTTP_CODE_RE.search(text)
    if match:
        code = int(match.group(1))
        return code >= 500 or code == 429
    return any(marker in text for marker in _RETRIABLE_MARKERS)


def note_send_result(provider_id: int, success: bool) -> bool:
    """Versandergebnis in die Fehlserie einrechnen.

    Returns ``True``, wenn exakt jetzt die Dead-Letter-Schwelle erreicht ist
    (der Aufrufer legt den Anbieter still); bei Erfolg wird die Serie
    zurückgesetzt.
    """
    if success:
        _failure_streaks.pop(provider_id, None)
        return False
    streak = _failure_streaks.get(provider_id, 0) + 1
    _failure_streaks[provider_id] = streak
    return streak == DEAD_LETTER_AFTER


def failure_streak(provider_id: int) -> int:
    """Aktuelle Fehlserie (für Meldungen/Logs)."""
    return _failure_streaks.get(provider_id, 0)


# ============================================================================
# Schreibpfade (T8e-04): Status, Log, Digest-Queue je auf eigener Session
# ============================================================================


@contextlib.asynccontextmanager
async def _own_session():
    """Eigene Session öffnen — nie die Aufrufer-Session committen.

    Der Aufrufer (AMS-Loop, Druckpfad) hält Routinen mit pending Writes; die
    ersten drei Commits je Anbieter und Ereignis halbierten die Transaktion
    hinter seinem Rücken (#2770-Familie).
    """
    from backend.app.core.database import async_session

    async with async_session() as session:
        yield session


async def update_provider_status(provider_id: int, success: bool, error: str | None = None) -> None:
    """Anbieter-Zustellstatus schreiben (``last_success`` / ``last_error``)."""
    async with _own_session() as status_db:
        provider = await status_db.get(NotificationProvider, provider_id)
        if provider:
            if success:
                provider.last_success = datetime.now(timezone.utc)
            else:
                provider.last_error = error
                provider.last_error_at = datetime.now(timezone.utc)
            await status_db.commit()


async def log_notification(
    provider_id: int,
    event_type: str,
    title: str,
    message: str,
    success: bool,
    error_message: str | None = None,
    printer_id: int | None = None,
    printer_name: str | None = None,
) -> None:
    """Meldungslog schreiben; Logfehler dürfen die Meldung nicht killen."""
    try:
        async with _own_session() as log_db:
            log_db.add(
                NotificationLog(
                    provider_id=provider_id,
                    event_type=event_type,
                    title=title,
                    message=message,
                    success=success,
                    error_message=error_message,
                    printer_id=printer_id,
                    printer_name=printer_name,
                )
            )
            await log_db.commit()
    except Exception as e:
        logger.warning("Failed to log notification: %s", e)


async def queue_for_digest(
    provider_id: int,
    provider_name: str,
    event_type: str,
    title: str,
    message: str,
    printer_id: int | None = None,
    printer_name: str | None = None,
) -> None:
    """Digest-Queue-Eintrag mit Deckel anlegen (T8e-01)."""
    try:
        async with _own_session() as queue_db:
            total = (
                await queue_db.execute(
                    select(func.count(NotificationDigestQueue.id)).where(
                        NotificationDigestQueue.provider_id == provider_id
                    )
                )
            ).scalar() or 0
            if total >= DIGEST_QUEUE_CAP:
                logger.warning(
                    "Digest queue for provider %s is full (%d); dropping event %s instead of queueing it",
                    provider_name,
                    total,
                    event_type,
                )
                return
            queue_db.add(
                NotificationDigestQueue(
                    provider_id=provider_id,
                    event_type=event_type,
                    title=title,
                    message=message,
                    printer_id=printer_id,
                    printer_name=printer_name,
                )
            )
            await queue_db.commit()
        logger.info("Queued notification for digest: %s for provider %s", event_type, provider_name)
    except Exception as e:
        logger.warning("Failed to queue notification for digest: %s", e)


# ============================================================================
# Kanalversand (T8e-03)
# ============================================================================


async def dispatch_with_budget(coro, deadline_monotonic: float) -> tuple[bool, str]:
    """Kanalversand unter Budget laufen lassen.

    Liefert das ``(ok, error)`` des Aufrufs oder, bei Budgetsprengung, einen
    ehrlichen Fehltext.
    """
    remaining = max(1.0, deadline_monotonic - time.monotonic())
    try:
        return await asyncio.wait_for(coro, timeout=remaining)
    except asyncio.TimeoutError:
        return False, f"Kanalversand überschritt das Budget von {SEND_BUDGET_SECONDS:.0f}s"


def _provider_error(provider, config: dict | None, error: str) -> str:
    """Fehlertext kanalabhängig redigieren (T8e-10): Telegram-Tokens raus."""
    if provider.provider_type == "telegram":
        return redact_secret(error, (config or {}).get("bot_token"))
    return error


def _provider_config(provider) -> dict:
    if not isinstance(provider.config, str):
        return provider.config or {}
    import json

    try:
        return json.loads(provider.config)
    except ValueError:
        return {}


async def _dispatch_one_provider(
    service,
    provider,
    title: str,
    message: str,
    db,
    event_type: str,
    printer_id: int | None,
    printer_name: str | None,
    force_immediate: bool,
    image_data: bytes | None,
    variables: dict | None,
    photo_cache: dict,
) -> tuple[bool, str]:
    """Ein Kanalversand mit Budget-, Retry- und Schreibpfad-Schicht."""
    deadline = time.monotonic() + SEND_BUDGET_SECONDS
    error = ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        send = service._send_to_provider(
            provider,
            title,
            message,
            db,
            image_data=image_data,
            event_type=event_type,
            variables=variables,
            photo_cache=photo_cache,
        )
        success, error = await dispatch_with_budget(send, deadline)
        # Status/Log/Digest über die Aufrufer-Methoden (eigene Sessions im
        # Dispatch-Modul) — auch im Fehlerfall, damit der Zustellstatus
        # ehrlich bleibt. Digest nur, wenn die Meldung nicht als "sofort"
        # geflagt ist (T8e-02).
        if provider.daily_digest_enabled and provider.daily_digest_time and not force_immediate:
            await service._queue_for_digest(
                provider,
                event_type,
                title,
                message,
                db,
                printer_id,
                printer_name,
            )
        await service._update_provider_status(db, provider.id, success, error if not success else None)
        await service._log_notification(
            db,
            provider.id,
            event_type,
            title,
            message,
            success,
            error if not success else None,
            printer_id,
            printer_name,
        )
        note_provider_result(provider, success, error if not success else None)
        if success or not is_retryable_error(error):
            return success, error
        if attempt < MAX_ATTEMPTS:
            logger.info("Transient send failure via %s; retrying in %ss", provider.name, RETRY_BACKOFF_SECONDS)
            await asyncio.sleep(RETRY_BACKOFF_SECONDS)
    return False, error


def note_provider_result(provider, success: bool, error: str | None) -> None:
    """Erfolg/Fehlschlag in die Dead-Letter-Serie einrechnen (T8e-03).

    Erst nach ``DEAD_LETTER_AFTER`` Fehlsendungen in Folge wird der Anbieter
    stillgelegt — wie beim ausgehenden Webhook: ``enabled=False`` mit Grund in
    ``last_error``, der Betreiber reaktiviert in der Anbieter-Verwaltung.
    """

    async def _dead_letter():
        reason = (
            f"Dead-Letter: Provider nach {DEAD_LETTER_AFTER} Fehlsendungen in "
            f"Folge deaktiviert. Letzter Fehler: {error or 'unbekannt'}"
        )
        try:
            async with _own_session() as dead_db:
                row = await dead_db.get(NotificationProvider, provider.id)
                if row is not None:
                    row.enabled = False
                    row.last_error = reason
                    row.last_error_at = datetime.now(timezone.utc)
                await dead_db.commit()
            logger.warning("Provider %s disabled after repeated send failures (dead letter)", provider.name)
        except Exception as e:
            logger.warning("Failed to dead-letter provider %s: %s", provider.name, e)

    if success:
        note_send_result(provider.id, True)
        return
    if note_send_result(provider.id, False):
        from backend.app.core.tasks import spawn_background_task

        spawn_background_task(_dead_letter(), name=f"notification_dead_letter_{provider.id}")


async def dispatch_providers(
    service,
    providers,
    title: str,
    message: str,
    db,
    event_type: str = "unknown",
    printer_id: int | None = None,
    printer_name: str | None = None,
    force_immediate: bool = False,
    image_data: bytes | None = None,
    variables: dict | None = None,
) -> list[tuple[bool, str]]:
    """Alle Anbieter eines Ereignisses ausliefern; ``(success, error)`` je Kanal."""
    photo_cache: dict = {}
    results: list[tuple[bool, str]] = []
    for provider in providers:
        try:
            success, error = await _dispatch_one_provider(
                service,
                provider,
                title,
                message,
                db,
                event_type,
                printer_id,
                printer_name,
                force_immediate,
                image_data,
                variables,
                photo_cache,
            )
            results.append((success, error or ""))
            if success:
                logger.info("Sent notification via %s", provider.name)
            else:
                logger.warning("Failed to send notification via %s: %s", provider.name, error)
        except Exception as e:
            logger.exception("Error sending notification via %s", provider.name)
            detail = _provider_error(provider, _provider_config(provider), str(e))
            await service._update_provider_status(db, provider.id, False, detail)
            await service._log_notification(
                db,
                provider.id,
                event_type,
                title,
                message,
                False,
                detail,
                printer_id,
                printer_name,
            )
            results.append((False, detail))
    return results


# ============================================================================
# Tagesdigest (T8e-01/-14)
# ============================================================================


def digest_window_active(daily_digest_time: str, now_utc: datetime) -> bool:
    """Liegt jetzt im Zustellfenster aus ``daily_digest_time``?

    Der Zeitpunkt wird aus der eingestellten Lokalzeit (dem "Namen" der
    Einstellung) in einen UTC-Moment übersetzt und mit ``<=``-Fenster
    verglichen — die Sekunde ``HH:MM:00`` kann nicht mehr übersprungen
    werden, wenn ein Loop-Zyklus hängt, und das Fenster nimmt die
    Retry-Versuche der Erfolg-erst-dann-löschen-Reihenfolge auf.
    ``created_at`` der Queue-Einträge ist UTC.
    """
    try:
        hour, minute = (int(part) for part in str(daily_digest_time).split(":"))
    except (ValueError, AttributeError, TypeError):
        return False
    now_local = now_utc.astimezone()
    start = now_local.replace(hour=hour, minute=minute, second=0, microsecond=0).astimezone(timezone.utc)
    return start <= now_utc < start + DIGEST_RETRY_WINDOW


async def send_digest(service, provider_id: int, digest_attempts: dict[int, int]):
    """Alle Queue-Einträge als einen Digest zustellen.

    T8e-01: die Queue wird erst nach bestätigtem Erfolg geleert und
    committet — der Fehlversuch hält die Einträge (Zustellstatus im Log,
    Versuchszähler in ``digest_attempts``) und das Zustellfenster wiederholt
    den Versand bis zum Fensterende.
    """
    from backend.app.core.database import async_session

    async with async_session() as db:
        result = await db.execute(select(NotificationProvider).where(NotificationProvider.id == provider_id))
        provider = result.scalar_one_or_none()

        if not provider or not provider.enabled:
            return

        result = await db.execute(
            select(NotificationDigestQueue)
            .where(NotificationDigestQueue.provider_id == provider_id)
            .order_by(NotificationDigestQueue.created_at)
        )
        queue_entries = list(result.scalars().all())

        if not queue_entries:
            # Queue ist zugestellt: der Versuchszähler fällt zurück.
            digest_attempts.pop(provider_id, None)
            logger.debug("No queued notifications for provider %s", provider.name)
            return

        title = f"Daily Digest - {len(queue_entries)} Events"

        # Group by event type
        events_by_type: dict[str, list] = {}
        for entry in queue_entries:
            events_by_type.setdefault(entry.event_type, []).append(entry)

        # Format the digest body
        body_parts = []
        for event_type, entries in events_by_type.items():
            event_label = event_type.replace("_", " ").title()
            body_parts.append(f"== {event_label} ({len(entries)}) ==")
            for entry in entries:
                time_str = entry.created_at.strftime("%H:%M")
                printer_info = f"[{entry.printer_name}] " if entry.printer_name else ""
                body_parts.append(f"  {time_str} {printer_info}{entry.title}")
            body_parts.append("")

        body = "\n".join(body_parts)

        # Send the digest
        success, error = await dispatch_with_budget(
            service._send_to_provider(provider, title, body, db),
            time.monotonic() + SEND_BUDGET_SECONDS,
        )
        if provider.provider_type == "telegram":
            error = redact_secret(error, _provider_config(provider).get("bot_token"))

        # Log the digest (eigene Session)
        await service._log_notification(
            db,
            provider.id,
            "daily_digest",
            title,
            body,
            success,
            error if not success else None,
        )

        if success:
            # Erst jetzt: Queue leeren — der Erfolg ist bestätigt (T8e-01).
            for entry in queue_entries:
                await db.delete(entry)
            await db.commit()
            digest_attempts.pop(provider_id, None)
            logger.info("Sent daily digest with %s events to %s", len(queue_entries), provider.name)
        else:
            # Queue bleibt (T8e-01); das Fenster wiederholt.
            attempts = digest_attempts.get(provider_id, 0) + 1
            digest_attempts[provider_id] = attempts
            logger.warning(
                "Failed to send daily digest to %s (attempt %d): %s — queue stays, retrying within the window",
                provider.name,
                attempts,
                error,
            )


async def send_digests_for_window(
    service,
    providers: list,
    now_utc: datetime,
    digest_attempts: dict[int, int],
) -> None:
    """Anbieter im Fenster abliefern (Werte-Filter in Python, T8e-14)."""
    for provider in providers:
        if not digest_window_active(provider.daily_digest_time, now_utc):
            continue
        if digest_attempts.get(provider.id, 0) >= DIGEST_MAX_ATTEMPTS:
            # Dead-Letter nach wiederholten Fehlversuchen (Schwesternregel
            # der Webhook-Engine): der tote Kanal wird nicht jede Minute
            # weiter angesprochen; die Einträge wandern in das Digest des
            # nächsten Tages.
            continue
        try:
            await send_digest(service, provider.id, digest_attempts)
        except Exception as e:
            logger.error("Error sending digest for provider %s: %s", provider.id, e)
