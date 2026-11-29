"""T8e-Härtung der Meldungs-Routen: Web-Push-Endpoint-Guard, Bug-Report-
Nutzlastgrenzen, Geheimnis-Maskierung und eingehender Webhook mit optionaler
(bei gesetztem Geheimnis: Pflicht-)HMAC-Signatur.

Befunde T8e-06, T8e-12, T8e-13 und T8e-18 aus ``docs/analyse/T8-integrationen-betrieb.md``.
"""

import base64
import hashlib
import hmac
import json
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.app.core.auth import generate_api_key
from backend.app.models.api_key import APIKey

# ============================================================================
# T8e-06: Web-Push — Endpoint-Guard und Testversand-Limite
# ============================================================================


@pytest.mark.asyncio
async def test_push_subscribe_rejects_unsafe_endpoint(async_client: AsyncClient):
    p256dh = base64.urlsafe_b64encode(b"A" * 65).rstrip(b"=").decode()
    auth = base64.urlsafe_b64encode(b"0123456789abcdef").rstrip(b"=").decode()

    for endpoint in (
        "gopher://169.254.169.254/x",
        "http://2130706433/subscription/abc",
        "https://metadata.google.internal/s/abc",
    ):
        response = await async_client.post(
            "/api/v1/push/subscribe",
            json={"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}},
        )
        assert response.status_code == 400, f"{endpoint}: {response.text}"


@pytest.mark.asyncio
async def test_push_subscribe_accepts_a_normal_push_service_endpoint(async_client: AsyncClient):
    p256dh = base64.urlsafe_b64encode(b"A" * 65).rstrip(b"=").decode()
    auth = base64.urlsafe_b64encode(b"0123456789abcdef").rstrip(b"=").decode()
    response = await async_client.post(
        "/api/v1/push/subscribe",
        json={"endpoint": "https://push.example.com/subscription/def", "keys": {"p256dh": p256dh, "auth": auth}},
    )
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_push_test_is_rate_limited_per_caller(async_client: AsyncClient, monkeypatch):
    from backend.app.api.routes import push as push_routes
    from backend.app.services import web_push

    push_routes._test_times.clear()
    monkeypatch.setattr(push_routes, "TEST_LIMIT", 2)

    async def fake_test_delivery(user_id=None):
        return 0, 0

    monkeypatch.setattr(web_push, "test_delivery", fake_test_delivery)

    first = await async_client.post("/api/v1/push/test")
    second = await async_client.post("/api/v1/push/test")
    third = await async_client.post("/api/v1/push/test")

    assert first.status_code == 200
    assert second.status_code == 200
    assert third.status_code == 429


# ============================================================================
# T8e-18: Anbieter-Geheimnisse maskiert, Rest der config im Klartext
# ============================================================================


@pytest.mark.asyncio
async def test_provider_config_masks_secrets_but_keeps_plain_fields(async_client: AsyncClient, db_session):
    from backend.app.models.notification import NotificationProvider

    provider = NotificationProvider(
        name="Bot",
        provider_type="telegram",
        enabled=True,
        config=json.dumps({"bot_token": "123456:secret", "chat_id": "-1002520100736", "message_thread_id": "3"}),
    )
    db_session.add(provider)
    await db_session.commit()

    response = await async_client.get("/api/v1/notifications/")
    row = next(p for p in response.json() if p["name"] == "Bot")

    assert row["config"]["bot_token"] == "***"
    assert row["config"]["chat_id"] == "-1002520100736"
    assert row["config"]["message_thread_id"] == "3"

    # Schreiben bleibt unverändert (Klartext wird angenommen).
    create_response = await async_client.post(
        "/api/v1/notifications/",
        json={
            "name": "Telegram neu",
            "provider_type": "telegram",
            "enabled": True,
            "config": {"bot_token": "999:wert", "chat_id": "42"},
        },
    )
    assert create_response.status_code == 200
    stored = await db_session.execute(select(NotificationProvider).where(NotificationProvider.name == "Telegram neu"))
    assert json.loads(stored.scalar_one().config)["bot_token"] == "999:wert"


# ============================================================================
# T9-04: Maskierte Geheimnisse heißen beim PATCH "unverändert"
# ============================================================================


@pytest.mark.asyncio
async def test_patch_with_masked_secret_keeps_the_stored_value(async_client: AsyncClient, db_session, test_engine):
    """Das Provider-Formular nimmt die config mit "***" an und schickt sie beim
    Speichern ohne Berührung zurück — der gespeicherte Bot-Token darf dabei
    nicht durch das Maskieren ersetzt werden (T8e-18 × Formular)."""
    from backend.app.models.notification import NotificationProvider

    provider = NotificationProvider(
        name="Wohnzimmer",
        provider_type="telegram",
        enabled=True,
        config=json.dumps({"bot_token": "123456:echt", "chat_id": "-42"}),
    )
    db_session.add(provider)
    await db_session.commit()

    # GET liefert das Maskieren: formularidenter Zustand geht zurück als PATCH.
    read = await async_client.get(f"/api/v1/notifications/{provider.id}")
    assert read.json()["config"]["bot_token"] == "***"

    patch_response = await async_client.patch(
        f"/api/v1/notifications/{provider.id}",
        json={"name": "Wohnzimmer", "config": {"bot_token": "***", "chat_id": "-42"}},
    )
    assert patch_response.status_code == 200

    # Frische Session lesen: db_session hält den Row im Identity-Map
    # (expire_on_commit=False) und würde sonst den PATCH-Zustand verschweigen.
    fresh = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with fresh() as session:
        row = await session.get(NotificationProvider, provider.id)
        config = json.loads(row.config)
    assert config["bot_token"] == "123456:echt"  # Bestand bleibt
    assert config["chat_id"] == "-42"


@pytest.mark.asyncio
async def test_patch_with_new_secret_updates_the_value(async_client: AsyncClient, db_session, test_engine):
    """Ein frisch getipptes Geheimnis ersetzt den Bestand weiterhin."""
    from backend.app.models.notification import NotificationProvider

    provider = NotificationProvider(
        name="Garage",
        provider_type="email",
        enabled=True,
        config=json.dumps({"password": "alt", "host": "smtp.example.com"}),
    )
    db_session.add(provider)
    await db_session.commit()

    patch_response = await async_client.patch(
        f"/api/v1/notifications/{provider.id}",
        json={"config": {"password": "frisch", "host": "smtp.example.com"}},
    )
    assert patch_response.status_code == 200
    fresh = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with fresh() as session:
        row = await session.get(NotificationProvider, provider.id)
        config = json.loads(row.config)
    assert config["password"] == "frisch"


@pytest.mark.asyncio
async def test_patch_masked_secret_without_a_stored_value_is_cleared(
    async_client: AsyncClient, db_session, test_engine
):
    """Ohne Bestand (z. B. Provider-Typ-Wechsel im selben Formular) läuft das
    Maskieren nicht ins Leere: es wird geleert statt "***" zu speichern."""
    from backend.app.models.notification import NotificationProvider

    provider = NotificationProvider(
        name="Wechsel",
        provider_type="telegram",
        enabled=True,
        config=json.dumps({"bot_token": "123456:alt"}),
    )
    db_session.add(provider)
    await db_session.commit()

    # Neuer Anbietertyp mit Feld, zu dem kein Bestand existiert: das maskierte
    # Feld (aus einem früheren Lese-Zustand) kann nicht aufgelöst werden.
    patch_response = await async_client.patch(
        f"/api/v1/notifications/{provider.id}",
        json={"provider_type": "pushover", "config": {"user_key": "***", "app_token": "***"}},
    )
    assert patch_response.status_code == 200
    fresh = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with fresh() as session:
        row = await session.get(NotificationProvider, provider.id)
        config = json.loads(row.config)
    assert config["user_key"] == ""
    assert config["app_token"] == ""


# ============================================================================
# T8e-12: Bug-Report — Nutzlastgrenzen und je-IP-Limite
# ============================================================================


@pytest.mark.asyncio
async def test_bug_report_rejects_oversized_description(async_client: AsyncClient, monkeypatch):
    from backend.app.api.routes import bug_report as bug_routes

    bug_routes._SUBMIT_KEYS.clear()
    monkeypatch.setattr(
        bug_routes,
        "submit_report",
        AsyncMock(return_value={"success": True, "message": "ok", "issue_url": None, "issue_number": 1}),
    )

    response = await async_client.post("/api/v1/bug-report/submit", json={"description": "x" * 10_001})
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_bug_report_rejects_oversized_screenshot(async_client: AsyncClient, monkeypatch):
    from backend.app.api.routes import bug_report as bug_routes

    bug_routes._SUBMIT_KEYS.clear()
    monkeypatch.setattr(
        bug_routes,
        "submit_report",
        AsyncMock(return_value={"success": True, "message": "ok", "issue_url": None, "issue_number": 1}),
    )

    # ~21 MB dekodiert → über der Grenze von 20 MB (28 Mio base64-Zeichen ≈ 21 MB)
    payload = "A" * (28 * 1024 * 1024)
    response = await async_client.post(
        "/api/v1/bug-report/submit",
        json={"description": "kaputt", "screenshot_base64": payload, "include_support_info": False},
    )
    assert response.status_code == 413


@pytest.mark.asyncio
async def test_bug_report_rate_limits_per_client_ip(async_client: AsyncClient, monkeypatch):
    from backend.app.api.routes import bug_report as bug_routes

    bug_routes._SUBMIT_KEYS.clear()
    monkeypatch.setattr(bug_routes, "_SUBMIT_LIMIT", 2)
    monkeypatch.setattr(
        bug_routes,
        "submit_report",
        AsyncMock(return_value={"success": True, "message": "ok", "issue_url": None, "issue_number": 1}),
    )

    for _ in range(2):
        await async_client.post("/api/v1/bug-report/submit", json={"description": "hinweis"})
    blocked = await async_client.post("/api/v1/bug-report/submit", json={"description": "hinweis"})

    assert blocked.status_code == 429


# ============================================================================
# T8e-13: eingehender Webhook — last_used nur am Zustellversuch, optionaler
# HMAC (mit gesetztem Geheimnis Pflicht)
# ============================================================================


@pytest.fixture
async def webhook_key(db_session):
    full_key, key_hash, key_prefix = generate_api_key()
    entry = APIKey(
        name="webhook-key",
        key_hash=key_hash,
        key_prefix=key_prefix,
        enabled=True,
        user_id=None,
        can_queue=True,
        can_control_printer=True,
        can_read_status=True,
    )
    db_session.add(entry)
    await db_session.commit()
    await db_session.refresh(entry)
    return {"full_key": full_key, "row": entry}


@pytest.fixture
def mock_running_printer():
    from backend.app.api.routes import webhook as webhook_routes

    status = MagicMock(connected=True, state="RUNNING", progress=50, current_print=None, remaining_time=None)
    stop = AsyncMock(return_value=None)
    with (
        patch.object(webhook_routes.printer_manager, "get_status", MagicMock(return_value=status)),
        patch.object(webhook_routes.printer_manager, "stop_print", stop),
    ):
        yield stop


def _signature(secret: str, body: bytes) -> tuple[str, str]:
    stamp = int(time.time())
    mac = hmac.new(secret.encode("utf-8"), f"{stamp}.".encode() + body, hashlib.sha256).hexdigest()
    return f"sha256={mac}", str(stamp)


@pytest.mark.asyncio
async def test_webhook_get_does_not_touch_last_used_but_post_does(
    async_client: AsyncClient, db_session, webhook_key, mock_running_printer
):
    headers = {"X-API-Key": webhook_key["full_key"]}

    get_response = await async_client.get("/api/v1/webhook/printer/1/status", headers=headers)
    assert get_response.status_code in (200, 404)  # Drucker fehlt → 404, egal: Lesen

    await db_session.refresh(webhook_key["row"])
    assert webhook_key["row"].last_used is None, "ein reines Lesen darf last_used nicht committen"

    post_response = await async_client.post("/api/v1/webhook/printer/1/stop", headers=headers)
    assert post_response.status_code == 200

    await db_session.refresh(webhook_key["row"])
    assert webhook_key["row"].last_used is not None, "der Zustellversuch markiert last_used"


@pytest.mark.asyncio
async def test_webhook_with_secret_enforces_the_signature(
    async_client: AsyncClient, db_session, webhook_key, mock_running_printer
):
    headers = {"X-API-Key": webhook_key["full_key"]}

    secret_response = await async_client.get("/api/v1/webhook/signature-secret", headers=headers)
    assert secret_response.status_code == 200
    secret = secret_response.json()["secret"]

    # Pflicht: ohne Signatur abgewiesen
    unsigned = await async_client.post("/api/v1/webhook/printer/1/stop", headers=headers)
    assert unsigned.status_code == 401

    # Fälschung abgewiesen
    forged = await async_client.post(
        "/api/v1/webhook/printer/1/stop",
        headers={**headers, "X-PrintLab-Signature": "sha256=deadbeef", "X-PrintLab-Timestamp": str(int(time.time()))},
    )
    assert forged.status_code == 401

    # Gültige Signatur zulassen
    signature, stamp = _signature(secret, b"")
    signed = await async_client.post(
        "/api/v1/webhook/printer/1/stop",
        headers={**headers, "X-PrintLab-Signature": signature, "X-PrintLab-Timestamp": stamp},
    )
    assert signed.status_code == 200
    assert signed.json()["message"] == "Print stopped"


@pytest.mark.asyncio
async def test_webhook_stale_timestamp_is_replayed_away(
    async_client: AsyncClient, db_session, webhook_key, mock_running_printer
):
    headers = {"X-API-Key": webhook_key["full_key"]}

    secret = (await async_client.get("/api/v1/webhook/signature-secret", headers=headers)).json()["secret"]

    old_stamp = int(time.time()) - 10_000
    mac = hmac.new(secret.encode("utf-8"), f"{old_stamp}.".encode(), hashlib.sha256).hexdigest()
    stale = await async_client.post(
        "/api/v1/webhook/printer/1/stop",
        headers={**headers, "X-PrintLab-Signature": f"sha256={mac}", "X-PrintLab-Timestamp": str(old_stamp)},
    )
    assert stale.status_code == 401
