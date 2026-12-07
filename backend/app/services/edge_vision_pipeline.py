"""Zweistufige Edge-Vision-Pipeline für schnelle Fehlererkennung auf dem Raspberry Pi 5.

Stufe 1 läuft lokal in < 50 ms auf der CPU (OpenCV-Entropie/Kanten über
``SpaghettiDetector`` oder ein gecachtes ONNX-/YOLO-Modell unter ``data/models/spaghetti.onnx``,
sofern ``onnxruntime`` installiert ist). Erst bei einem Verdacht (oder ``force_vlm=True``)
wird optional Stufe 2 — das deutlich langsamere lokale VLM (``ai_error_scan.classify``) —
zur detaillierten Einordnung aufgerufen.
"""

from __future__ import annotations

import asyncio
import importlib.util
import logging
import math
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from backend.app.core.config import settings
from backend.app.services.spaghetti_detector import OPENCV_AVAILABLE, SpaghettiDetector

logger = logging.getLogger(__name__)

DEFAULT_ONNX_MODEL_PATH = settings.base_dir / "models" / "spaghetti.onnx"
DEFAULT_THRESHOLD = 0.65
MAX_ONNX_MODEL_BYTES = 80 * 1024 * 1024

_ONNX_SESSION_CACHE: dict[str, tuple[int, Any]] = {}
_METRICS: dict[str, Any] = {
    "frames_screened": 0,
    "failures_detected": 0,
    "vlm_escalations": 0,
    "vlm_escalations_saved": 0,
    "sub_second_frames": 0,
    "last_duration_ms": 0.0,
    "total_duration_ms": 0.0,
}


def is_onnx_available() -> bool:
    """Prüft, ob ``onnxruntime`` in dieser Umgebung installierbar/vorhanden ist."""
    return importlib.util.find_spec("onnxruntime") is not None


def clear_onnx_cache() -> None:
    """Leert den gecachten ONNX-Session-Speicher (z. B. nach Modell-Upload)."""
    _ONNX_SESSION_CACHE.clear()


def reset_metrics() -> None:
    """Setzt die Laufzeit-Telemetrie der Edge-Vision-Pipeline zurück (Tests/Diagnose)."""
    _METRICS.update(
        {
            "frames_screened": 0,
            "failures_detected": 0,
            "vlm_escalations": 0,
            "vlm_escalations_saved": 0,
            "sub_second_frames": 0,
            "last_duration_ms": 0.0,
            "total_duration_ms": 0.0,
        }
    )


def get_edge_status(onnx_model_path: Path | None = None) -> dict[str, Any]:
    """Status der Edge-Vision-Stufe inkl. Latenz-Telemetrie (OpenCV, ONNX, Cache)."""
    model_path = onnx_model_path or DEFAULT_ONNX_MODEL_PATH
    onnx_ok = is_onnx_available()
    model_present = bool(model_path.is_file())
    model_size_bytes = model_path.stat().st_size if model_present else 0
    screened = int(_METRICS["frames_screened"])
    avg_ms = round(_METRICS["total_duration_ms"] / screened, 1) if screened else 0.0
    sub_sec_pct = round((_METRICS["sub_second_frames"] / screened) * 100.0, 1) if screened else 100.0
    return {
        "opencv_available": OPENCV_AVAILABLE,
        "onnx_available": onnx_ok,
        "onnx_model_present": model_present,
        "onnx_model_size_bytes": model_size_bytes,
        "onnx_active": onnx_ok and model_present,
        "active_engine": "onnx" if (onnx_ok and model_present) else "opencv",
        "default_threshold": DEFAULT_THRESHOLD,
        "metrics": {
            "frames_screened": screened,
            "failures_detected": int(_METRICS["failures_detected"]),
            "vlm_escalations": int(_METRICS["vlm_escalations"]),
            "vlm_escalations_saved": int(_METRICS["vlm_escalations_saved"]),
            "last_duration_ms": float(_METRICS["last_duration_ms"]),
            "avg_duration_ms": avg_ms,
            "sub_second_rate_pct": sub_sec_pct,
        },
    }


def save_onnx_model(model_bytes: bytes, target_path: Path | None = None) -> dict[str, Any]:
    """Speichert ein ONNX-Spaghetti-/Fehlererkennungsmodell atomar und invalidiert den Session-Cache."""
    if not model_bytes:
        raise ValueError("Die ONNX-Modelldatei ist leer.")
    if len(model_bytes) > MAX_ONNX_MODEL_BYTES:
        raise ValueError(f"ONNX-Modell zu groß (maximal {MAX_ONNX_MODEL_BYTES // (1024 * 1024)} MB).")

    dest = target_path or DEFAULT_ONNX_MODEL_PATH
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    tmp.write_bytes(model_bytes)
    tmp.replace(dest)
    clear_onnx_cache()
    return get_edge_status(dest)


def delete_onnx_model(target_path: Path | None = None) -> bool:
    """Löscht ein hochgeladenes ONNX-Modell und leert den Session-Cache."""
    dest = target_path or DEFAULT_ONNX_MODEL_PATH
    if not dest.is_file():
        return False
    dest.unlink()
    clear_onnx_cache()
    return True


# Kuratierte Presets für die 1-Klick-Installation. Ein Eintrag gehört nur hierher, wenn die
# Download-Adresse öffentlich erreichbar ist und die SHA-256-Prüfsumme der Datei feststeht —
# sonst installiert der Knopf nichts oder ein ungeprüftes Modell. Die beiden bisherigen Einträge
# zeigten auf Hugging-Face-Repositories, die nicht (öffentlich) existieren (HTTP 401), und hatten
# keine Prüfsumme; sie sind deshalb entfernt. Eigene Modelle lassen sich weiter per URL installieren.
ONNX_MODEL_CATALOG: list[dict[str, Any]] = []


def get_onnx_model_catalog() -> list[dict[str, Any]]:
    """Liefert kuratierte ONNX-Preset-Metadaten für die 1-Klick-/URL-Installation."""
    return [dict(entry) for entry in ONNX_MODEL_CATALOG]


async def _assert_host_resolves_public(url: str) -> None:
    """Löst den Hostnamen auf und lehnt interne Ziele ab (LAN, Loopback, Link-Local, Metadaten-Dienste).

    Ergänzt die reine URL-Prüfung, die Hostnamen bewusst nicht auflöst: ein öffentlicher Name,
    der auf eine interne Adresse zeigt, soll keinen Download aus dem LAN auslösen.
    """
    import asyncio
    import ipaddress
    import socket
    from urllib.parse import urlparse

    host = urlparse(url).hostname or ""
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError(f"Host {host!r} ist nicht auflösbar.") from exc
    for info in infos:
        addr = ipaddress.ip_address(info[4][0].split("%", 1)[0])
        if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
            addr = addr.ipv4_mapped
        if not addr.is_global:
            raise ValueError(f"Host {host!r} zeigt auf eine interne Adresse; Download abgelehnt.")


async def install_onnx_model_from_url(
    url: str,
    *,
    expected_sha256: str | None = None,
    target_path: Path | None = None,
    transport: Any | None = None,
) -> dict[str, Any]:
    """Lädt ein ONNX-Modell über eine geprüfte HTTPS-URL, verifiziert SHA-256 (Pflicht) und aktiviert es.

    Ohne Prüfsumme würde ungeprüfter Code aus dem Netz in onnxruntime geladen.
    """
    import hashlib

    import httpx

    from backend.app.api.routes._oidc_helpers import assert_safe_public_https_url

    clean_url = str(url or "").strip()
    assert_safe_public_https_url(clean_url)
    clean_sha = (expected_sha256 or "").strip().lower()
    if not clean_sha:
        raise ValueError("SHA-256-Prüfsumme ist Pflicht (64 Hex-Zeichen), damit nur das erwartete Modell geladen wird.")
    if transport is None:
        await _assert_host_resolves_public(clean_url)
    if len(clean_sha) != 64 or any(c not in "0123456789abcdef" for c in clean_sha):
        raise ValueError("Ungültige SHA-256 Prüfsumme (64 Hex-Zeichen erwartet).")

    buf = bytearray()
    async with (
        httpx.AsyncClient(timeout=30.0, follow_redirects=False, transport=transport) as client,
        client.stream("GET", clean_url) as resp,
    ):
        if resp.status_code >= 400:
            raise ValueError(f"Download fehlgeschlagen (HTTP {resp.status_code}).")
        async for chunk in resp.aiter_bytes(chunk_size=65536):
            buf.extend(chunk)
            if len(buf) > MAX_ONNX_MODEL_BYTES:
                raise ValueError(f"ONNX-Modell zu groß (maximal {MAX_ONNX_MODEL_BYTES // (1024 * 1024)} MB).")

    model_bytes = bytes(buf)
    if not model_bytes:
        raise ValueError("Die heruntergeladene Datei ist leer.")

    actual_sha = hashlib.sha256(model_bytes).hexdigest()
    if actual_sha != clean_sha:
        raise ValueError(f"SHA-256 stimmt nicht überein (erwartet {clean_sha[:12]}…, erhalten {actual_sha[:12]}…).")

    status = save_onnx_model(model_bytes, target_path=target_path)
    return {**status, "sha256": actual_sha, "source_url": clean_url}


def _get_onnx_session(model_path: Path) -> Any:
    """Liefert eine gecachte ONNX-InferenceSession (Neu-Laden nur bei geänderter Datei-mtime)."""
    import onnxruntime as ort

    key = str(model_path.resolve())
    mtime_ns = model_path.stat().st_mtime_ns
    cached = _ONNX_SESSION_CACHE.get(key)
    if cached is not None and cached[0] == mtime_ns:
        return cached[1]
    session = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
    _ONNX_SESSION_CACHE[key] = (mtime_ns, session)
    return session


def _sigmoid(x: float) -> float:
    if x >= 0:
        z = math.exp(-min(x, 60.0))
        return 1.0 / (1.0 + z)
    z = math.exp(max(x, -60.0))
    return z / (1.0 + z)


def _parse_onnx_output(
    outputs: list[Any],
    threshold: float,
    img_width: int = 640,
    img_height: int = 640,
) -> dict[str, Any]:
    """Interpretiert binäre Klassifikatoren, 2-Klassen-Logits und YOLO-Detektor-Tensoren."""
    import numpy as np

    arr = np.asarray(outputs[0], dtype=np.float32)
    bbox: list[int] | None = None
    det_count = 0

    # Fall A: YOLO-Ausgabe (1, N, 5+C) oder (1, 5+C, N) mit N > 1
    if arr.ndim == 3 and max(arr.shape[1], arr.shape[2]) > 4 and min(arr.shape[1], arr.shape[2]) >= 5:
        preds = arr[0]
        # Falls Kanäle vor Boxen stehen (z. B. YOLOv8 (1, 5+C, N) oder kleines N) -> transponieren
        if preds.shape[0] < preds.shape[1] or preds.shape[1] < 5:
            preds = preds.T
        # YOLOv5: [cx, cy, w, h, obj, cls...] (cols >= 6) vs YOLOv8: [cx, cy, w, h, cls0, ...]
        if preds.shape[1] >= 6:
            obj = preds[:, 4]
            cls_scores = np.max(preds[:, 5:], axis=1)
            scores = obj * cls_scores
        else:
            scores = np.max(preds[:, 4:], axis=1)
        if scores.size > 0:
            best_idx = int(np.argmax(scores))
            score = float(scores[best_idx])
            det_count = int(np.sum(scores >= threshold))
            cx, cy, bw, bh = [float(v) for v in preds[best_idx, :4]]
            # Koordinaten ggf. von 0..1 auf Pixel normieren
            scale_x = float(img_width) if max(abs(cx), abs(bw)) <= 1.5 else 1.0
            scale_y = float(img_height) if max(abs(cy), abs(bh)) <= 1.5 else 1.0
            x0 = max(0, int((cx - bw / 2.0) * scale_x))
            y0 = max(0, int((cy - bh / 2.0) * scale_y))
            w_px = max(1, int(bw * scale_x))
            h_px = max(1, int(bh * scale_y))
            bbox = [x0, y0, w_px, h_px]
        else:
            score = 0.0
    else:
        flat = arr.reshape(-1)
        if flat.size == 2:
            a, b = float(flat[0]), float(flat[1])
            if 0.0 <= a <= 1.0 and 0.0 <= b <= 1.0 and abs((a + b) - 1.0) <= 0.05:
                score = b
            else:
                ea, eb = math.exp(min(a, 50.0)), math.exp(min(b, 50.0))
                score = eb / (ea + eb)
        else:
            raw = float(flat[0]) if flat.size else 0.0
            score = raw if 0.0 <= raw <= 1.0 else _sigmoid(raw)

    score = max(0.0, min(1.0, score))
    return {
        "stage1_engine": "onnx",
        "is_failure": score >= threshold,
        "confidence": round(score, 3),
        "chaos_score": round(score, 3),
        "detections": det_count,
        "bounding_box": bbox if score >= threshold else None,
        "message": f"ONNX-Edge-Score {score:.3f} (Schwelle {threshold:.2f})",
    }


def _run_onnx_stage1(image_bytes: bytes, threshold: float, model_path: Path) -> dict[str, Any]:
    """Optionaler gecachter ONNX-Inference-Pfad auf CPU (< 1s auf Pi 5)."""
    import io

    import numpy as np
    from PIL import Image

    session = _get_onnx_session(model_path)
    input_meta = session.get_inputs()[0]
    shape = input_meta.shape
    height = int(shape[2]) if len(shape) >= 4 and isinstance(shape[2], int) and shape[2] > 0 else 224
    width = int(shape[3]) if len(shape) >= 4 and isinstance(shape[3], int) and shape[3] > 0 else 224

    with Image.open(io.BytesIO(image_bytes)) as img:
        resized = img.convert("RGB").resize((width, height))
        arr = np.asarray(resized, dtype=np.float32) / 255.0
    chw = np.transpose(arr, (2, 0, 1))[np.newaxis, ...]
    outputs = session.run(None, {input_meta.name: chw})
    return _parse_onnx_output(outputs, threshold, img_width=width, img_height=height)


def _run_stage1_sync(
    image_bytes: bytes,
    threshold: float,
    onnx_model_path: Path | None = None,
    *,
    include_debug_image: bool = False,
) -> dict[str, Any]:
    model_path = onnx_model_path or DEFAULT_ONNX_MODEL_PATH
    if is_onnx_available() and model_path.is_file():
        try:
            return _run_onnx_stage1(image_bytes, threshold, model_path)
        except Exception as exc:  # noqa: BLE001 — bei kaputtem ONNX sauber auf OpenCV zurückfallen
            logger.warning("Edge-Vision ONNX fehlgeschlagen, falle auf OpenCV zurück: %s", exc, exc_info=True)

    detector = SpaghettiDetector(default_threshold=threshold)
    result = detector.analyze_image(image_bytes, threshold=threshold)
    payload = result.to_dict(include_image_b64=include_debug_image)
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
    include_debug_image: bool = False,
    vlm_fn: Callable[[bytes], Awaitable[dict[str, Any]]] | None = None,
    onnx_model_path: Path | None = None,
) -> dict[str, Any]:
    """Stufe-1-Edge-Screening mit optionaler Stufe-2-VLM-Eskalation bei Verdacht."""
    started = time.monotonic()
    stage1 = await asyncio.to_thread(
        _run_stage1_sync,
        image_bytes,
        threshold,
        onnx_model_path,
        include_debug_image=include_debug_image,
    )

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

    _METRICS["frames_screened"] += 1
    if is_failure:
        _METRICS["failures_detected"] += 1
    if escalated:
        _METRICS["vlm_escalations"] += 1
    else:
        _METRICS["vlm_escalations_saved"] += 1
    if duration_ms < 1000.0:
        _METRICS["sub_second_frames"] += 1
    _METRICS["last_duration_ms"] = duration_ms
    _METRICS["total_duration_ms"] += duration_ms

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
