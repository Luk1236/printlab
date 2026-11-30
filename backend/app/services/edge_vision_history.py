"""Persistenter Edge-Vision Warnbild-Ringpuffer & Feedback-Kalibrierung (P3A).

Speichert die letzten ``MAX_ALERTS`` Prüfschnappschüsse (Live-Test & AI-Watch)
atomar in ``edge_vision_alerts.json`` mit kompakten JPEG-Thumbnails und Nutzer-Feedback
(``true_positive`` / ``false_positive``), um anhand wiederkehrender Fehlalarme eine
bessere ``edge_threshold``-Schwelle vorzuschlagen.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Literal

from backend.app.core.config import settings

logger = logging.getLogger(__name__)

HISTORY_FILE = settings.base_dir / "edge_vision_alerts.json"
MAX_ALERTS = 20
MAX_THUMBNAIL_B64_LEN = 48_000
FeedbackKind = Literal["true_positive", "false_positive"]

_lock = threading.Lock()


def _read_alerts() -> list[dict[str, Any]]:
    if not HISTORY_FILE.is_file():
        return []
    try:
        raw = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            return [entry for entry in raw if isinstance(entry, dict)]
        if isinstance(raw, dict) and isinstance(raw.get("alerts"), list):
            return [entry for entry in raw["alerts"] if isinstance(entry, dict)]
    except Exception as exc:
        logger.debug("Konnte edge_vision_alerts.json nicht laden: %s", exc)
    return []


def _write_alerts(alerts: list[dict[str, Any]]) -> None:
    try:
        HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = HISTORY_FILE.with_name(HISTORY_FILE.name + ".tmp")
        tmp.write_text(json.dumps(alerts[:MAX_ALERTS], indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(HISTORY_FILE)
    except Exception as exc:
        logger.error("Fehler beim Speichern von edge_vision_alerts.json: %s", exc)


def make_compact_thumbnail_b64(
    image_bytes: bytes,
    max_width: int = 320,
    quality: int = 72,
) -> str | None:
    """Skaliert ein Kamerabild auf eine kompakte JPEG-Data-URL (<= 48 KB Base64)."""
    if not image_bytes:
        return None
    try:
        from PIL import Image

        with Image.open(io.BytesIO(image_bytes)) as img:
            rgb = img.convert("RGB")
            if rgb.width > max_width:
                target_h = max(1, round(rgb.height * (max_width / rgb.width)))
                rgb = rgb.resize((max_width, target_h), Image.Resampling.LANCZOS)

            for q in (quality, max(45, quality - 18), 35):
                buf = io.BytesIO()
                rgb.save(buf, format="JPEG", quality=q, optimize=True)
                encoded = base64.b64encode(buf.getvalue()).decode("ascii")
                data_uri = f"data:image/jpeg;base64,{encoded}"
                if len(data_uri) <= MAX_THUMBNAIL_B64_LEN:
                    return data_uri
    except Exception as exc:
        logger.debug("Kompaktes Edge-Vision-Thumbnail fehlgeschlagen: %s", exc)
    return None


def _normalize_thumbnail(thumbnail_b64: str | None, image_bytes: bytes | None) -> str | None:
    if thumbnail_b64:
        clean = thumbnail_b64.strip()
        if not clean.startswith("data:image/"):
            clean = f"data:image/jpeg;base64,{clean}"
        if len(clean) <= MAX_THUMBNAIL_B64_LEN:
            return clean
    if image_bytes:
        return make_compact_thumbnail_b64(image_bytes)
    return None


def record_edge_alert(
    printer_id: int | None,
    *,
    confidence: float,
    threshold: float,
    is_failure: bool,
    engine: str,
    pattern_id: str | None = None,
    message: str = "",
    source: str = "live_test",
    thumbnail_b64: str | None = None,
    image_bytes: bytes | None = None,
    duration_ms: float | None = None,
) -> dict[str, Any]:
    """Speichert einen Edge-Vision-Prüfschnappschuss im Ringpuffer."""
    thumb = _normalize_thumbnail(thumbnail_b64, image_bytes)
    entry: dict[str, Any] = {
        "event_id": uuid.uuid4().hex[:12],
        "printer_id": printer_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "confidence": round(max(0.0, min(1.0, float(confidence))), 3),
        "threshold": round(max(0.0, min(1.0, float(threshold))), 3),
        "is_failure": bool(is_failure),
        "engine": str(engine or "opencv"),
        "pattern_id": pattern_id,
        "message": str(message or "")[:240],
        "source": str(source or "live_test"),
        "duration_ms": round(float(duration_ms), 1) if duration_ms is not None else None,
        "thumbnail_b64": thumb,
        "feedback": None,
        "feedback_at": None,
        "note": "",
    }
    with _lock:
        alerts = _read_alerts()
        alerts.insert(0, entry)
        alerts = alerts[:MAX_ALERTS]
        _write_alerts(alerts)
    return entry


def set_edge_alert_feedback(
    event_id: str,
    feedback: FeedbackKind | None,
    note: str = "",
) -> dict[str, Any] | None:
    """Speichert Nutzer-Feedback (Echter Fehler / Fehlalarm) zu einem Schnappschuss."""
    clean_id = str(event_id or "").strip()
    if not clean_id:
        return None
    with _lock:
        alerts = _read_alerts()
        for entry in alerts:
            if entry.get("event_id") == clean_id:
                entry["feedback"] = feedback
                entry["feedback_at"] = datetime.now(timezone.utc).isoformat() if feedback else None
                entry["note"] = str(note or "")[:200]
                _write_alerts(alerts)
                return dict(entry)
    return None


def compute_threshold_recommendation(
    alerts: list[dict[str, Any]],
    current_threshold: float = 0.65,
) -> dict[str, Any]:
    """Berechnet Feedback-Statistik und ggf. einen konkreten Schwellen-Vorschlag."""
    tp_confs: list[float] = []
    fp_confs: list[float] = []
    unreviewed = 0

    for entry in alerts:
        fb = entry.get("feedback")
        conf = float(entry.get("confidence", 0.0) or 0.0)
        if fb == "true_positive":
            tp_confs.append(conf)
        elif fb == "false_positive":
            fp_confs.append(conf)
        else:
            unreviewed += 1

    recommended_threshold: float | None = None
    reason: str | None = None
    cur = round(max(0.0, min(1.0, float(current_threshold))), 2)

    if len(fp_confs) >= 2:
        max_fp = max(fp_confs)
        suggested = min(0.90, max(0.35, round(round((max_fp + 0.05) * 20) / 20, 2)))
        if suggested > cur + 0.02:
            recommended_threshold = suggested
            reason = (
                f"{len(fp_confs)} Fehlalarme bis {int(round(max_fp * 100))} % markiert — "
                f"Empfehlung: Schwelle auf {int(round(suggested * 100))} % anheben."
            )
    elif len(tp_confs) >= 2 and not fp_confs:
        min_tp = min(tp_confs)
        if min_tp < cur + 0.05 and cur > 0.45:
            suggested = max(0.45, round(round((min_tp - 0.05) * 20) / 20, 2))
            if suggested < cur - 0.02:
                recommended_threshold = suggested
                reason = (
                    f"{len(tp_confs)} echte Fehler ohne Fehlalarme erkannt — "
                    f"Empfehlung: Schwelle auf {int(round(suggested * 100))} % senken."
                )

    return {
        "total": len(alerts),
        "true_positives": len(tp_confs),
        "false_positives": len(fp_confs),
        "unreviewed": unreviewed,
        "recommended_threshold": recommended_threshold,
        "recommendation_reason": reason,
    }


def list_edge_alerts(limit: int = MAX_ALERTS, current_threshold: float = 0.65) -> dict[str, Any]:
    """Liefert gespeicherte Warnbilder sowie die Feedback-Empfehlung."""
    safe_limit = max(1, min(MAX_ALERTS, int(limit)))
    with _lock:
        alerts = _read_alerts()
    return {
        "alerts": alerts[:safe_limit],
        "stats": compute_threshold_recommendation(alerts, current_threshold=current_threshold),
    }


async def record_edge_alert_async(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """:func:`record_edge_alert` per ``asyncio.to_thread``."""
    return await asyncio.to_thread(record_edge_alert, *args, **kwargs)


async def list_edge_alerts_async(limit: int = MAX_ALERTS, current_threshold: float = 0.65) -> dict[str, Any]:
    """:func:`list_edge_alerts` per ``asyncio.to_thread``."""
    return await asyncio.to_thread(list_edge_alerts, limit, current_threshold)


async def set_edge_alert_feedback_async(
    event_id: str,
    feedback: FeedbackKind | None,
    note: str = "",
) -> dict[str, Any] | None:
    """:func:`set_edge_alert_feedback` per ``asyncio.to_thread``."""
    return await asyncio.to_thread(set_edge_alert_feedback, event_id, feedback, note)
