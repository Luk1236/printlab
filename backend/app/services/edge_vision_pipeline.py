"""Zweistufige Edge-Vision-Pipeline für schnelle Fehlererkennung auf dem Raspberry Pi 5.

Stufe 1 läuft lokal in < 50 ms auf der CPU (OpenCV-Entropie/Kanten über
``SpaghettiDetector`` oder optional ein ONNX-Modell unter ``data/models/spaghetti.onnx``,
sofern ``onnxruntime`` installiert ist). Erst bei einem Verdacht (oder ``force_vlm=True``)
wird optional Stufe 2 — das deutlich langsamere lokale VLM (``ai_error_scan.classify``) —
zur detaillierten Einordnung aufgerufen.
"""

from __future__ import annotations

import asyncio
import importlib
import importlib.util
import logging
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from backend.app.core.config import settings
from backend.app.services.spaghetti_detector import OPENCV_AVAILABLE, SpaghettiDetector

logger = logging.getLogger(__name__)

DEFAULT_ONNX_MODEL_PATH = settings.base_dir / "models" / "spaghetti.onnx"
DEFAULT_THRESHOLD = 0.65


def is_onnx_available() -> bool:
    """Prüft, ob ``onnxruntime`` in dieser Umgebung installierbar/vorhanden ist."""
    return importlib.util.find_spec("onnxruntime") is not None


def get_edge_status(onnx_model_path: Path | None = None) -> dict[str, Any]:
    """Status der Edge-Vision-Stufe (OpenCV, optionales ONNX-Modell, Schwelle)."""
    model_path = onnx_model_path or DEFAULT_ONNX_MODEL_PATH
    onnx_ok = is_onnx_available()
    model_present = bool(model_path.is_file())
    return {
        "opencv_available": OPENCV_AVAILABLE,
        "onnx_available": onnx_ok,
        "onnx_model_present": model_present,
        "onnx_active": onnx_ok and model_present,
        "default_threshold": DEFAULT_THRESHOLD,
    }


def _run_onnx_stage1(image_bytes: bytes, threshold: float, model_path: Path) -> dict[str, Any]:
    """Optionaler ONNX-Inference-Pfad auf CPU (nur aktiv, wenn onnxruntime + Modell vorhanden)."""
    import io

    import numpy as np
    import onnxruntime as ort
    from PIL import Image

    session = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
    input_meta = session.get_inputs()[0]
    shape = input_meta.shape
    height = int(shape[2]) if len(shape) >= 4 and isinstance(shape[2], int) and shape[2] > 0 else 224
    width = int(shape[3]) if len(shape) >= 4 and isinstance(shape[3], int) and shape[3] > 0 else 224

    with Image.open(io.BytesIO(image_bytes)) as img:
        resized = img.convert("RGB").resize((width, height))
        arr = np.asarray(resized, dtype=np.float32) / 255.0
    chw = np.transpose(arr, (2, 0, 1))[np.newaxis, ...]
    outputs = session.run(None, {input_meta.name: chw})
    raw_score = float(np.asarray(outputs[0]).reshape(-1)[0])
    score = max(0.0, min(1.0, raw_score))
    return {
        "stage1_engine": "onnx",
        "is_failure": score >= threshold,
        "confidence": round(score, 3),
        "chaos_score": round(score, 3),
        "message": f"ONNX-Edge-Score {score:.3f} (Schwelle {threshold:.2f})",
    }


def _run_stage1_sync(
    image_bytes: bytes,
    threshold: float,
    onnx_model_path: Path | None = None,
) -> dict[str, Any]:
    model_path = onnx_model_path or DEFAULT_ONNX_MODEL_PATH
    if is_onnx_available() and model_path.is_file():
        try:
            return _run_onnx_stage1(image_bytes, threshold, model_path)
        except Exception as exc:  # noqa: BLE001 — bei kaputtem ONNX sauber auf OpenCV zurückfallen
            logger.warning("Edge-Vision ONNX fehlgeschlagen, falle auf OpenCV zurück: %s", exc, exc_info=True)

    detector = SpaghettiDetector(default_threshold=threshold)
    result = detector.analyze_image(image_bytes, threshold=threshold)
    payload = result.to_dict(include_image_b64=False)
    payload["stage1_engine"] = "opencv"
    return payload


async def _default_vlm_classify(image_bytes: bytes) -> dict[str, Any]:
    from backend.app.services import ai_error_scan

    return await ai_error_scan.classify(image_bytes)


async def screen_and_classify(
    image_bytes: bytes,
    *,
    threshold: float = DEFAULT_THRESHOLD,
    escalate_to_vlm: bool = True,
    force_vlm: bool = False,
    vlm_fn: Callable[[bytes], Awaitable[dict[str, Any]]] | None = None,
    onnx_model_path: Path | None = None,
) -> dict[str, Any]:
    """Stufe-1-Edge-Screening mit optionaler Stufe-2-VLM-Eskalation bei Verdacht."""
    started = time.monotonic()
    stage1 = await asyncio.to_thread(_run_stage1_sync, image_bytes, threshold, onnx_model_path)

    should_escalate = escalate_to_vlm and (bool(stage1.get("is_failure")) or force_vlm)
    vlm_result: dict[str, Any] | None = None
    escalated = False

    if should_escalate:
        escalated = True
        classifier = vlm_fn or _default_vlm_classify
        vlm_result = await classifier(image_bytes)

    is_failure = bool(stage1.get("is_failure"))
    if isinstance(vlm_result, dict) and vlm_result.get("pattern_id"):
        is_failure = vlm_result.get("pattern_id") != "none"

    duration_ms = round((time.monotonic() - started) * 1000, 1)

    if is_failure:
        try:
            from backend.app.services import plugin_hooks

            await plugin_hooks.dispatch_event(
                "on_edge_failure_detected",
                {
                    "stage1_engine": stage1.get("stage1_engine"),
                    "confidence": stage1.get("confidence"),
                    "escalated": escalated,
                    "vlm_pattern": vlm_result.get("pattern_id") if isinstance(vlm_result, dict) else None,
                },
            )
        except Exception as exc:  # noqa: BLE001 — Hook-Fehler dürfen die Prüfung nie abbrechen
            logger.debug("Edge-Vision Hook-Dispatch übersprungen: %s", exc, exc_info=True)

    return {
        "stage1": stage1,
        "escalated": escalated,
        "vlm": vlm_result,
        "is_failure": is_failure,
        "duration_ms": duration_ms,
    }
