"""T8e-Härtung der Meldungskanäle: Telegram-Freischaltung, Digest-Reihen-
folge, Zustellpolitik (Budget/Retry/Dead-Letter), Escaping und Redaktion.

Die Tests greifen die Befunde T8e-01, T8e-02, T8e-03, T8e-07, T8e-09,
T8e-10 und T8e-11 aus ``docs/analyse/T8-integrationen-betrieb.md`` auf.
"""

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from backend.app.models.notification import NotificationDigestQueue, NotificationProvider
from backend.app.services import notification_dispatch
from backend.app.services.notification_service import NotificationService
from backend.app.services.notification_utils import (
    clean_header_value,
    config_int,
    redact_secret,
    render_template_text,
    telegram_markdown_escape,
)
from backend.app.services.telegram_bot_commands import (
    handle_telegram_callback_query,
    handle_telegram_message,
)

BOT_TOKEN = "123456:AAbbCC"
CHAT_ID = "-1002520100736"


class _CaptureClient:
    """Stellt den Bot-API-Client; nimmt die Aufrufe auf."""

    def __init__(self):
        self.is_closed = False
        self.calls: list[dict] = []

    async def post(self, url, json=None, data=None, files=None):
        self.calls.append({"url": url, "json": json, "data": data, "files": files})
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    async def put(self, url, content=None, headers=None):
        self.calls.append({"url": url, "content": content, "headers": headers})
        return httpx.Response(200, json={"ok": True})


def _provider(**overrides) -> MagicMock:
    provider = MagicMock()
    provider.id = 7
    provider.name = "Test Kanal"
    provider.provider_type = "ntfy"
    provider.enabled = True
    provider.config = json.dumps({"server": "https://ntfy.sh", "topic": "t"})
    provider.attach_photo = True
    provider.daily_digest_enabled = False
    provider.daily_digest_time = None
    provider.quiet_hours_enabled = False
    for key, value in overrides.items():
        setattr(provider, key, value)
    return provider


# ============================================================================
# T8e-07: leere Allowlist weist ab
# ============================================================================


@pytest.mark.asyncio
async def test_empty_allowlist_rejects_every_command():
    """Mit leerer Chat-Liste bleibt kein Befehl übrig — inkl. klarer Meldung."""
    client = _CaptureClient()
    await handle_telegram_message(
        bot_token=BOT_TOKEN,
        message={"chat": {"id": 99999}, "text": "/stop"},
        allowed_chat_ids=set(),
        http_client=client,
    )

    assert len(client.calls) == 1
    assert client.calls[0]["url"].endswith("/sendMessage")
    assert "freigeschaltet" in client.calls[0]["json"]["text"]


@pytest.mark.asyncio
async def test_empty_allowlist_rejects_callback_queries_with_answer():
    client = _CaptureClient()
    await handle_telegram_callback_query(
        bot_token=BOT_TOKEN,
        callback_query={"id": "q1", "data": "cmd:stop", "message": {"chat": {"id": 99999}}},
        allowed_chat_ids=set(),
        http_client=client,
    )

    urls = [c["url"].rsplit("/", 1)[-1] for c in client.calls]
    assert "answerCallbackQuery" in urls
    answer = next(c for c in client.calls if c["url"].endswith("/answerCallbackQuery"))
    assert "freigeschaltet" in answer["json"]["text"]


@pytest.mark.asyncio
async def test_callback_from_unknown_chat_is_ignored():
    client = _CaptureClient()
    await handle_telegram_callback_query(
        bot_token=BOT_TOKEN,
        callback_query={"id": "q1", "data": "cmd:stop_confirm:1", "message": {"chat": {"id": 99999}}},
        allowed_chat_ids={CHAT_ID},
        http_client=client,
    )
    # Klick aus einem nicht freigeschalteten Chat bleibt wirkungslos.
    assert all(not c["url"].endswith("/sendMessage") for c in client.calls)


# ============================================================================
# T8e-02: force_immediate hält Alarme aus dem Digest
# ============================================================================


@pytest.mark.asyncio
async def test_force_immediate_keeps_alarms_out_of_the_digest_queue():
    service = NotificationService()
    provider = _provider(daily_digest_enabled=True, daily_digest_time="08:00")
    with (
        patch.object(service, "_send_to_provider", new_callable=AsyncMock, return_value=(True, "")),
        patch.object(service, "_queue_for_digest", new_callable=AsyncMock) as mock_queue,
        patch.object(service, "_update_provider_status", new_callable=AsyncMock),
        patch.object(service, "_log_notification", new_callable=AsyncMock),
    ):
        await service._send_to_providers(
            [provider], "Alarm", "AMS feucht", MagicMock(), "ams_humidity_high", force_immediate=True
        )

    mock_queue.assert_not_called()
    assert notification_dispatch.failure_streak(provider.id) == 0


@pytest.mark.asyncio
async def test_regular_events_still_reach_the_digest_queue():
    service = NotificationService()
    provider = _provider(daily_digest_enabled=True, daily_digest_time="08:00")
    with (
        patch.object(service, "_send_to_provider", new_callable=AsyncMock, return_value=(True, "")),
        patch.object(service, "_queue_for_digest", new_callable=AsyncMock) as mock_queue,
        patch.object(service, "_update_provider_status", new_callable=AsyncMock),
        patch.object(service, "_log_notification", new_callable=AsyncMock),
    ):
        await service._send_to_providers([provider], "Fertig", "ok", MagicMock(), "print_complete")

    mock_queue.assert_awaited_once()


# ============================================================================
# T8e-03: Retry-Politik und Budget
# ============================================================================


@pytest.mark.asyncio
async def test_transient_5xx_failure_is_retried(monkeypatch):
    monkeypatch.setattr(notification_dispatch, "RETRY_BACKOFF_SECONDS", 0.0)
    service = NotificationService()
    provider = _provider()
    with (
        patch.object(
            service,
            "_send_to_provider",
            new_callable=AsyncMock,
            side_effect=[(False, "HTTP 503 from the configured ntfy server"), (True, "")],
        ) as mock_send,
        patch.object(service, "_update_provider_status", new_callable=AsyncMock),
        patch.object(service, "_log_notification", new_callable=AsyncMock),
    ):
        results = await service._send_to_providers_with_results([provider], "t", "m", MagicMock())

    assert results == [(True, "")]
    assert mock_send.await_count == 2


@pytest.mark.asyncio
async def test_permanent_4xx_failure_is_not_retried():
    service = NotificationService()
    provider = _provider()
    with (
        patch.object(
            service,
            "_send_to_provider",
            new_callable=AsyncMock,
            return_value=(False, "HTTP 401 from the configured endpoint"),
        ) as mock_send,
        patch.object(service, "_update_provider_status", new_callable=AsyncMock),
        patch.object(service, "_log_notification", new_callable=AsyncMock),
    ):
        results = await service._send_to_providers_with_results([provider], "t", "m", MagicMock())

    assert results == [(False, "HTTP 401 from the configured endpoint")]
    assert mock_send.await_count == 1


def test_is_retryable_error_separates_transient_from_permanent():
    assert notification_dispatch.is_retryable_error("HTTP 503 from the configured webhook endpoint") is True
    assert notification_dispatch.is_retryable_error("HTTP 429 from the configured webhook endpoint") is True
    assert notification_dispatch.is_retryable_error("All connection attempts failed") is True
    # Budgetsprengung: Ende der Deadline, kein weiterer Versuch.
    assert notification_dispatch.is_retryable_error("Kanalversand überschritt das Budget von 45s") is False
    assert notification_dispatch.is_retryable_error("HTTP 401 from the configured webhook endpoint") is False
    assert notification_dispatch.is_retryable_error("Telegram error: Not Found") is False


@pytest.mark.asyncio
async def test_dead_letter_disables_provider_after_repeated_failures(test_engine, db_session):
    """Fünf Fehlsendungen in Folge legt den Anbieter still (wie am ausgehenden Webhook)."""
    from sqlalchemy.ext.asyncio import async_sessionmaker

    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    service = NotificationService()
    db_provider = NotificationProvider(
        name="Dead Ntfy",
        provider_type="ntfy",
        enabled=True,
        config=json.dumps({"server": "https://ntfy.sh", "topic": "t"}),
    )
    db_session.add(db_provider)
    await db_session.commit()
    await db_session.refresh(db_provider)

    provider = _provider(id=db_provider.id, name="Dead Ntfy")
    with (
        patch.object(
            service,
            "_send_to_provider",
            new_callable=AsyncMock,
            return_value=(False, "HTTP 503 from the configured ntfy server"),
        ),
        patch.object(service, "_update_provider_status", new_callable=AsyncMock),
        patch.object(service, "_log_notification", new_callable=AsyncMock),
        patch("backend.app.core.database.async_session", session_maker),
    ):
        for _ in range(notification_dispatch.DEAD_LETTER_AFTER):
            await service._send_to_providers_with_results([provider], "t", "m", MagicMock())
        await asyncio.sleep(0.1)

    await db_session.refresh(db_provider)
    assert db_provider.enabled is False
    assert "Dead-Letter" in (db_provider.last_error or "")


@pytest.mark.asyncio
async def test_send_budget_bounds_a_hanging_channel(monkeypatch):
    monkeypatch.setattr(notification_dispatch, "SEND_BUDGET_SECONDS", 0.01)
    service = NotificationService()
    provider = _provider()

    async def _hanging(*args, **kwargs):
        await asyncio.sleep(30)
        return True, ""

    with (
        patch.object(service, "_send_to_provider", new_callable=AsyncMock, side_effect=_hanging) as mock_send,
        patch.object(service, "_update_provider_status", new_callable=AsyncMock),
        patch.object(service, "_log_notification", new_callable=AsyncMock),
    ):
        results = await service._send_to_providers_with_results([provider], "t", "m", MagicMock())

    assert results[0][0] is False
    assert "Budget" in results[0][1]
    assert mock_send.await_count == 1


# ============================================================================
# T8e-01/-14: Digest-Reihenfolge (Queue-Status in der echten Test-DB)
# ============================================================================


@pytest.mark.asyncio
async def test_digest_failure_keeps_the_queue_and_retry_delivers(test_engine, db_session):
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import async_sessionmaker

    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)

    provider = NotificationProvider(
        name="Digest Ntfy",
        provider_type="ntfy",
        enabled=True,
        config=json.dumps({"server": "https://ntfy.sh", "topic": "t"}),
        daily_digest_enabled=True,
        daily_digest_time="08:00",
    )
    db_session.add(provider)
    await db_session.commit()
    await db_session.refresh(provider)
    for event in ("print_start", "print_complete"):
        db_session.add(NotificationDigestQueue(provider_id=provider.id, event_type=event, title=event, message="x"))
    await db_session.commit()

    service = NotificationService()
    with (
        patch.object(
            service,
            "_send_to_provider",
            new_callable=AsyncMock,
            side_effect=[(False, "HTTP 503 from the configured ntfy server"), (True, "")],
        ) as mock_send,
        patch.object(service, "_update_provider_status", new_callable=AsyncMock),
        patch.object(service, "_log_notification", new_callable=AsyncMock),
        patch("backend.app.core.database.async_session", session_maker),
    ):
        # 1. Versuch: Fehlversuch — die Queue MUSS (T8e-01) bestehen bleiben
        # und der Versuchszähler steigt (Zustellstatus im Log). Direkt über
        # ``send_digest``, damit der Test nicht am Uhrzeitfenster hängt.
        await service.send_digest(provider.id)
        remaining = list(
            (
                await db_session.execute(
                    select(NotificationDigestQueue).where(NotificationDigestQueue.provider_id == provider.id)
                )
            ).scalars()
        )
        assert len(remaining) == 2
        assert service._digest_attempts.get(provider.id, 0) == 1

        # 2. Versuch — Erfolg: erst jetzt wird die Queue geleert und committet.
        await service.send_digest(provider.id)
        remaining = list(
            (
                await db_session.execute(
                    select(NotificationDigestQueue).where(NotificationDigestQueue.provider_id == provider.id)
                )
            ).scalars()
        )
        assert remaining == []
        assert provider.id not in service._digest_attempts
        assert mock_send.await_count == 2


def test_digest_window_is_a_window_not_a_second():
    """Eine Minute Übersprung (T8e-14) ist repariert: eine Zeit bleibt im Fenster."""
    from datetime import datetime, timedelta, timezone

    from backend.app.services.notification_dispatch import DIGEST_RETRY_WINDOW, digest_window_active

    now_local = datetime.now().astimezone()
    scheduled = (now_local - timedelta(minutes=3)).strftime("%H:%M")
    assert digest_window_active(scheduled, datetime.now(timezone.utc)) is True
    edge = (now_local - DIGEST_RETRY_WINDOW).astimezone(timezone.utc)
    assert digest_window_active(scheduled, edge) is False


# ============================================================================
# T8e-09/-10/-11: Escaping, Redaktion, Header-/Renderer-Hygiene
# ============================================================================


def test_telegram_markdown_escape_covers_all_special_characters():
    """Namen mit den legacy-Markdown-Sonderzeichen brechen die Sendung nicht mehr."""
    body = "Datei: A_*[BOM]`.gcode (2)! [fehler]"
    escaped = telegram_markdown_escape(f"*Titel*\n{body}")
    content = escaped.split("\n", 1)[1]
    for char in ("_", "*", "`", "["):
        assert f"\\{char}" in content, f"{char} bleibt unescaped: {content}"
    # Ein Backslash im Inhalt wirkt als Escape-Zeichen im legacy-Parsen und
    # wird selbst escaped.
    assert "\\\\" in telegram_markdown_escape("*T*\nC:\\pfad").split("\n", 1)[1]
    # Die Zeichen ( ) ! > sind im legacy-Parsen literal — unescaped zulässig
    # und sichtbar im Klartext.
    content = telegram_markdown_escape("*T*\nName (2)! Wichtig>").split("\n", 1)[1]
    assert "Name (2)! Wichtig>" in content
    first_line = telegram_markdown_escape(f"*Titel*\n{body}").split("\n", 1)[0]
    assert first_line == "*Titel*"


def test_telegram_markdown_escape_is_idempotent_and_does_not_double_escape():
    raw = "*Titel*\nA1_plate_8 (2) [fehler]"
    once = telegram_markdown_escape(raw)
    twice = telegram_markdown_escape(once)
    assert once == twice


def test_clean_header_value_removes_crlf():
    assert clean_header_value("Fertig\r\nBCC: evil@example.com") == "Fertig BCC: evil@example.com"


def test_render_template_text_does_not_rerescan_values():
    rendered = render_template_text("{printer}: {filename}", {"printer": "{filename}", "filename": "a.3mf"})
    assert rendered == "{filename}: a.3mf"


def test_render_template_text_removes_mixed_case_leftovers():
    assert render_template_text("Hi {Name} and {x_1}", {}) == "Hi  and "


def test_config_int_survives_nonsense():
    assert config_int({"smtp_port": "not-a-number"}, "smtp_port", 587) == 587
    assert config_int({}, "smtp_port", 465) == 465
    assert config_int({"smtp_port": 465}, "smtp_port", 587) == 465


def test_redact_secret_removes_the_bot_token():
    text = "https://api.telegram.org/bot123456:AAbbCC/sendMessage failed"
    assert redact_secret(text, "123456:AAbbCC") == "https://api.telegram.org/bot***/sendMessage failed"


@pytest.mark.asyncio
async def test_telegram_send_failure_reports_no_token_in_last_error():
    """Ein Bot-URL-Fehler (httpx nennt die URL) taucht redigiert auf (T8e-10)."""
    service = NotificationService()
    provider = NotificationProvider(
        id=1,
        name="TG",
        provider_type="telegram",
        enabled=True,
        config=json.dumps({"bot_token": BOT_TOKEN, "chat_id": CHAT_ID}),
        on_print_complete=True,
        quiet_hours_enabled=False,
        daily_digest_enabled=False,
    )
    db = MagicMock()
    with (
        patch.object(service, "_get_providers_for_event", new_callable=AsyncMock, return_value=[provider]),
        patch(
            "backend.app.services.notification_service.httpx.AsyncClient.post",
            new_callable=AsyncMock,
            side_effect=httpx.ConnectError(f"connecting to https://api.telegram.org/bot{BOT_TOKEN}/sendMessage failed"),
        ),
        patch.object(service, "_build_message_from_template", new_callable=AsyncMock, return_value=("T", "M")),
        patch(
            "backend.app.services.notification_dispatch.update_provider_status", new_callable=AsyncMock
        ) as mock_status,
        patch("backend.app.services.notification_dispatch.log_notification", new_callable=AsyncMock),
        patch.object(notification_dispatch, "SEND_BUDGET_SECONDS", 5.0),
    ):
        await service.on_print_complete(1, "X1C", "completed", {"filename": "a.3mf"}, db)

    recorded_error = mock_status.await_args.args[2]
    assert BOT_TOKEN not in (recorded_error or "")
    assert recorded_error  # der Fehlertext bleibt ehrlich, nur ohne Token
