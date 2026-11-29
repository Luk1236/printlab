"""Unit-Tests für die zweistufige Edge-Vision-Pipeline (P1)."""

from __future__ import annotations

import io

import pytest
from PIL import Image

from backend.app.services import edge_vision_pipeline


def _blank_jpeg_bytes() -> bytes:
    img = Image.new("RGB", (160, 120), color=(240, 240, 240))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def test_edge_status_reports_capabilities(tmp_path):
    status = edge_vision_pipeline.get_edge_status(onnx_model_path=tmp_path / "missing.onnx")
    assert "opencv_available" in status
    assert "onnx_available" in status
    assert status["onnx_model_present"] is False
    assert status["onnx_active"] is False
    assert status["default_threshold"] == 0.65


@pytest.mark.asyncio
async def test_screen_skips_vlm_on_clean_frame(tmp_path):
    called = False

    async def _fake_vlm(_data: bytes):
        nonlocal called
        called = True
        return {"pattern_id": "spaghetti", "confidence": 0.9}

    result = await edge_vision_pipeline.screen_and_classify(
        _blank_jpeg_bytes(),
        threshold=0.65,
        escalate_to_vlm=True,
        force_vlm=False,
        vlm_fn=_fake_vlm,
        onnx_model_path=tmp_path / "missing.onnx",
    )
    assert result["stage1"]["stage1_engine"] == "opencv"
    assert result["escalated"] is False
    assert result["vlm"] is None
    assert result["is_failure"] is False
    assert called is False


@pytest.mark.asyncio
async def test_screen_escalates_when_forced_or_threshold_zero(tmp_path):
    calls: list[int] = []

    async def _fake_vlm(data: bytes):
        calls.append(len(data))
        return {"pattern_id": "stringing", "confidence": 0.88}

    forced = await edge_vision_pipeline.screen_and_classify(
        _blank_jpeg_bytes(),
        escalate_to_vlm=True,
        force_vlm=True,
        vlm_fn=_fake_vlm,
        onnx_model_path=tmp_path / "missing.onnx",
    )
    assert forced["escalated"] is True
    assert forced["vlm"]["pattern_id"] == "stringing"
    assert forced["is_failure"] is True

    by_threshold = await edge_vision_pipeline.screen_and_classify(
        _blank_jpeg_bytes(),
        threshold=0.0,
        escalate_to_vlm=True,
        force_vlm=False,
        vlm_fn=_fake_vlm,
        onnx_model_path=tmp_path / "missing.onnx",
    )
    assert by_threshold["escalated"] is True
    assert len(calls) == 2
