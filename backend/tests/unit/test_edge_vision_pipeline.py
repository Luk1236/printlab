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


def test_parse_onnx_output_yolo_and_two_class():
    import numpy as np

    # 1) YOLO-Output (1, 6, 10): 10 Ankerboxen, 1 Box mit hoher Konfidenz
    yolo_tensor = np.zeros((1, 6, 10), dtype=np.float32)
    yolo_tensor[0, :4, 1] = [0.5, 0.5, 0.25, 0.25]
    yolo_tensor[0, 4, 1] = 0.92
    yolo_tensor[0, 5, 1] = 0.85
    yolo_res = edge_vision_pipeline._parse_onnx_output([yolo_tensor], threshold=0.65, img_width=640, img_height=640)
    assert yolo_res["is_failure"] is True
    assert yolo_res["detections"] == 1
    assert yolo_res["bounding_box"] is not None

    # 2) 2-Klassen-Wahrscheinlichkeiten [ok, failure]
    cls_tensor = np.array([[0.15, 0.85]], dtype=np.float32)
    cls_res = edge_vision_pipeline._parse_onnx_output([cls_tensor], threshold=0.65)
    assert cls_res["is_failure"] is True
    assert cls_res["confidence"] == 0.85


@pytest.mark.asyncio
async def test_onnx_model_upload_delete_and_metrics(async_client, tmp_path, monkeypatch):
    edge_vision_pipeline.reset_metrics()
    model_dest = tmp_path / "spaghetti.onnx"
    monkeypatch.setattr(edge_vision_pipeline, "DEFAULT_ONNX_MODEL_PATH", model_dest)

    # Metrics nach einem Screen-Lauf (< 1000 ms)
    res = await edge_vision_pipeline.screen_and_classify(
        _blank_jpeg_bytes(),
        threshold=0.65,
        escalate_to_vlm=True,
        onnx_model_path=model_dest,
    )
    assert res["duration_ms"] < 1000.0
    st = edge_vision_pipeline.get_edge_status(model_dest)
    assert st["metrics"]["frames_screened"] >= 1
    assert st["metrics"]["vlm_escalations_saved"] >= 1

    # Modell-Upload & Löschen über API
    bad_resp = await async_client.post(
        "/api/v1/error-help/edge/model",
        files={"file": ("bad.txt", b"123", "text/plain")},
    )
    assert bad_resp.status_code == 400

    up_resp = await async_client.post(
        "/api/v1/error-help/edge/model",
        files={"file": ("yolov8_spaghetti.onnx", b"ONNX-FAKE-MODEL", "application/octet-stream")},
    )
    assert up_resp.status_code == 200
    assert up_resp.json()["onnx_model_present"] is True
    assert model_dest.is_file()

    del_resp = await async_client.delete("/api/v1/error-help/edge/model")
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted"] is True
    assert not model_dest.is_file()


@pytest.mark.asyncio
async def test_edge_debug_image_and_screen_printer_route(async_client, monkeypatch, tmp_path):
    from io import BytesIO

    from PIL import Image

    from backend.app.services import edge_vision_pipeline, obico_detection

    buf = BytesIO()
    Image.new("RGB", (64, 64), color=(140, 140, 140)).save(buf, format="JPEG")
    jpg_bytes = buf.getvalue()

    res = await edge_vision_pipeline.screen_and_classify(jpg_bytes, include_debug_image=True)
    b64 = res["stage1"].get("debug_image_b64")
    assert isinstance(b64, str) and len(b64) > 20

    async def fake_capture(_printer_id: int) -> bytes:
        return jpg_bytes

    monkeypatch.setattr(obico_detection, "capture_frame_for_printer", fake_capture)
    monkeypatch.setattr(edge_vision_pipeline, "DEFAULT_ONNX_MODEL_PATH", tmp_path / "missing.onnx")

    resp = await async_client.post("/api/v1/error-help/edge/screen-printer/1")
    assert resp.status_code == 200
    body = resp.json()
    assert isinstance(body["stage1"].get("debug_image_b64"), str)
    assert body["duration_ms"] < 1000.0
