# -*- coding: utf-8 -*-
"""Teams-Webhook-Zweig (payload_format "teams"): Adaptive-Card-Körper mit
Titel/Text, Byte-Fotos NICHT eingebettet (Teams-JSON-Grenze), URL-Hinweis
stattdessen. Das bestehende "slack"-Format deckt Slack/Mattermost ab."""

from types import SimpleNamespace

import pytest

from backend.app.services.notification_service import notification_service


class _CaptureClient:
    def __init__(self):
        self.captured = {}

    async def post(self, url, json=None, headers=None):
        self.captured = {"url": url, "json": json, "headers": headers}
        return SimpleNamespace(
            status_code=200,
            text="",
        )


@pytest.fixture
def capture_client(monkeypatch):
    client = _CaptureClient()

    async def _get_client():
        return client

    monkeypatch.setattr(notification_service, "_get_client", _get_client)
    return client


@pytest.mark.asyncio
async def test_teams_payload_builds_adaptive_card(capture_client):
    ok, message = await notification_service._send_webhook(
        {"webhook_url": "https://outlook.office.com/webhook/abc", "payload_format": "teams"},
        "Druck fertig",
        "Wuerfel ist fertig\nZeit: 2 h",
    )
    assert ok is True
    card = capture_client.captured["json"]["attachments"][0]["content"]
    assert card["type"] == "AdaptiveCard"
    assert card["body"][0]["text"] == "Druck fertig"
    # Zeilenumbrüche sind als <br> erhalten, Markup escaped.
    assert "Wuerfel ist fertig<br>Zeit: 2 h" in card["body"][1]["text"]
    assert "finish_photo" not in capture_client.captured["json"]


@pytest.mark.asyncio
async def test_teams_payload_carries_image_url_hint(capture_client):
    ok, _ = await notification_service._send_webhook(
        {"webhook_url": "https://outlook.office.com/webhook/abc", "payload_format": "teams"},
        "Druck fertig",
        "Text",
        image_url="https://printlab.local/photo.jpg",
    )
    assert ok is True
    card = capture_client.captured["json"]["attachments"][0]["content"]
    assert any("photo.jpg" in block.get("text", "") for block in card["body"])


@pytest.mark.asyncio
async def test_slack_payload_unchanged_and_ignores_teams_card(capture_client):
    ok, _ = await notification_service._send_webhook(
        {"webhook_url": "https://hooks.slack.com/services/x", "payload_format": "slack"},
        "Titel",
        "Text",
    )
    assert ok is True
    body = capture_client.captured["json"]
    assert body["text"] == "*Titel*\nText"
    assert "attachments" not in body
