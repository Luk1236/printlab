"""Unit- & API-Tests für den Edge-Vision-Warnbild-Verlauf & Schwellen-Feedback (P3A)."""

from __future__ import annotations

import io

import pytest
from httpx import AsyncClient
from PIL import Image

from backend.app.services import edge_vision_history, local_ai_watch


def _sample_jpeg_bytes(width: int = 640, height: int = 360) -> bytes:
    img = Image.new("RGB", (width, height), color=(180, 90, 40))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


@pytest.fixture(autouse=True)
def _isolated_history_file(tmp_path, monkeypatch):
    monkeypatch.setattr(edge_vision_history, "HISTORY_FILE", tmp_path / "edge_vision_alerts.json")
    monkeypatch.setattr(local_ai_watch, "CONFIG_PATH", tmp_path / "ai_watch.json", raising=False)


def test_ring_buffer_cap_and_compact_thumbnail():
    jpeg = _sample_jpeg_bytes()
    for i in range(edge_vision_history.MAX_ALERTS + 5):
        edge_vision_history.record_edge_alert(
            printer_id=1,
            confidence=0.72,
            threshold=0.65,
            is_failure=True,
            engine="opencv",
            message=f"Alert #{i}",
            image_bytes=jpeg if i == edge_vision_history.MAX_ALERTS + 4 else None,
        )

    listed = edge_vision_history.list_edge_alerts(limit=edge_vision_history.MAX_ALERTS)
    alerts = listed["alerts"]
    assert len(alerts) == edge_vision_history.MAX_ALERTS
    assert alerts[0]["message"] == f"Alert #{edge_vision_history.MAX_ALERTS + 4}"
    assert alerts[0]["thumbnail_b64"] is not None
    assert alerts[0]["thumbnail_b64"].startswith("data:image/jpeg;base64,")
    assert len(alerts[0]["thumbnail_b64"]) <= edge_vision_history.MAX_THUMBNAIL_B64_LEN


def test_feedback_and_threshold_recommendation_on_false_positives():
    first = edge_vision_history.record_edge_alert(
        1,
        confidence=0.72,
        threshold=0.65,
        is_failure=True,
        engine="opencv",
        source="live_test",
    )
    second = edge_vision_history.record_edge_alert(
        1,
        confidence=0.76,
        threshold=0.65,
        is_failure=True,
        engine="opencv",
        source="ai_watch",
    )

    assert edge_vision_history.set_edge_alert_feedback("missing-id", "false_positive") is None
    upd1 = edge_vision_history.set_edge_alert_feedback(first["event_id"], "false_positive", note="Nur Schatten")
    upd2 = edge_vision_history.set_edge_alert_feedback(second["event_id"], "false_positive")
    assert upd1 is not None and upd1["feedback"] == "false_positive"
    assert upd1["note"] == "Nur Schatten"
    assert upd2 is not None and upd2["feedback"] == "false_positive"

    snapshot = edge_vision_history.list_edge_alerts(current_threshold=0.65)
    stats = snapshot["stats"]
    assert stats["false_positives"] == 2
    assert stats["true_positives"] == 0
    assert stats["recommended_threshold"] is not None
    assert stats["recommended_threshold"] >= 0.80
    assert stats["recommendation_reason"] is not None


@pytest.mark.asyncio
async def test_edge_alerts_api_endpoints(async_client: AsyncClient, monkeypatch):
    monkeypatch.setattr(local_ai_watch, "load_config", lambda: {"edge_threshold": 0.65})
    entry = edge_vision_history.record_edge_alert(
        3,
        confidence=0.81,
        threshold=0.65,
        is_failure=True,
        engine="opencv",
        image_bytes=_sample_jpeg_bytes(200, 120),
    )

    res_list = await async_client.get("/api/v1/error-help/edge/alerts")
    assert res_list.status_code == 200
    body = res_list.json()
    assert len(body["alerts"]) == 1
    assert body["alerts"][0]["event_id"] == entry["event_id"]

    res_fb = await async_client.post(
        f"/api/v1/error-help/edge/alerts/{entry['event_id']}/feedback",
        json={"feedback": "true_positive", "note": "Spaghetti erkannt"},
    )
    assert res_fb.status_code == 200
    assert res_fb.json()["alert"]["feedback"] == "true_positive"

    res_404 = await async_client.post(
        "/api/v1/error-help/edge/alerts/nonexistent/feedback",
        json={"feedback": "false_positive"},
    )
    assert res_404.status_code == 404
