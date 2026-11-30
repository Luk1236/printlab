"""Laufende Fehlerüberwachung mit dem lokalen Bildmodell (Ersatz für Obico, rein lokal).

Während ein Druck läuft, holt PrintLab im eingestellten Abstand ein Kamerabild,
lässt es vom lokalen Vision-Modell einem Fehlerbild zuordnen und handelt erst,
wenn dasselbe Fehlerbild mehrfach hintereinander erkannt wurde. Dann wird das
Bild in der Fehlerbild-Sammlung abgelegt, ein Treffer für die Fehlerhilfe
festgehalten und eine Meldung geschickt; optional pausiert PrintLab den Druck.

Standardmäßig aus. Die Analyse ist deutlich langsamer als Obicos ML-API
(Minuten pro Bild), deshalb ist der Abstand großzügig und die Bestätigung über
mehrere Bilder vorgeschaltet.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from datetime import datetime, timezone
from typing import Any

from backend.app.core.config import settings
from backend.app.services import ai_error_scan, assistant_config, error_patterns
from backend.app.utils import failure_images

logger = logging.getLogger(__name__)

CONFIG_PATH = settings.base_dir / "local_ai_watch.json"
DEFAULTS: dict[str, Any] = {
    "enabled": False,
    "interval_seconds": 600,
    "min_confidence": 60,
    "min_consecutive": 2,
    "action": "notify",  # notify | pause
    "cooldown_minutes": 30,
    "printers": [],  # leer = alle aktiven Drucker
    "frames": 2,  # Bilder je Prüfung (Mehrheitsentscheid)
    "frame_gap_seconds": 2,
    "thresholds": {},  # Sicherheit je Fehlerbild, überschreibt min_confidence
    "min_progress_percent": 5,  # erste Schichten/ Aufheizen auslassen
    "mode": "vlm_only",  # edge_fast (<1s) | edge_then_vlm (<1s + VLM bei Verdacht) | vlm_only
    "edge_threshold": 0.65,
}
ACTIONS = ("notify", "pause")
MODES = ("edge_fast", "edge_then_vlm", "vlm_only")
MIN_INTERVAL = 120
MIN_EDGE_INTERVAL = 10

STATE: dict[str, Any] = {"started": None, "last_run": None, "last_error": None}
_printer_state: dict[int, dict[str, Any]] = {}
_run_lock = asyncio.Lock()
_config_lock = threading.RLock()


def _merge(base: dict, override: dict) -> dict:
    merged = dict(base)
    for key, value in (override or {}).items():
        if key in DEFAULTS:
            merged[key] = value
    return merged


def load_config() -> dict[str, Any]:
    with _config_lock:
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        config = _merge(DEFAULTS, data if isinstance(data, dict) else {})
        config["printers"] = [int(p) for p in config.get("printers") or []]
        config["thresholds"] = {
            str(key): int(value)
            for key, value in (config.get("thresholds") or {}).items()
            if isinstance(value, int) and not isinstance(value, bool)
        }
        if config.get("mode") not in MODES:
            config["mode"] = DEFAULTS["mode"]
        try:
            config["edge_threshold"] = max(0.1, min(0.99, float(config.get("edge_threshold", 0.65))))
        except (TypeError, ValueError):
            config["edge_threshold"] = DEFAULTS["edge_threshold"]
        return config


def save_config(update: dict[str, Any]) -> dict[str, Any]:
    with _config_lock:
        config = load_config()
        for key, value in update.items():
            if key not in DEFAULTS:
                continue
            if key == "enabled":
                config[key] = bool(value)
            elif key == "action":
                if value not in ACTIONS:
                    raise ValueError("action muss 'notify' oder 'pause' sein")
                config[key] = value
            elif key == "mode":
                if value not in MODES:
                    raise ValueError("mode muss 'edge_fast', 'edge_then_vlm' oder 'vlm_only' sein")
                config[key] = value
            elif key == "edge_threshold":
                config[key] = max(0.1, min(0.99, float(value)))
            elif key == "printers":
                config[key] = sorted({int(p) for p in value or []})
            elif key == "thresholds":
                allowed = {pattern["id"] for pattern in error_patterns.PATTERNS}
                cleaned: dict[str, int] = {}
                for pattern_id, threshold in (value or {}).items():
                    if pattern_id not in allowed:
                        continue
                    value_int = int(threshold)
                    if 0 <= value_int <= 100:
                        cleaned[str(pattern_id)] = value_int
                config[key] = cleaned
            else:
                value = int(value)
                config[key] = value
        min_iv = MIN_EDGE_INTERVAL if config.get("mode") != "vlm_only" else MIN_INTERVAL
        config["interval_seconds"] = max(min_iv, int(config["interval_seconds"]))
        config["min_confidence"] = max(0, min(100, int(config["min_confidence"])))
        config["min_consecutive"] = max(1, min(10, int(config["min_consecutive"])))
        config["cooldown_minutes"] = max(0, min(1440, int(config["cooldown_minutes"])))
        config["frames"] = max(1, min(3, int(config["frames"])))
        config["frame_gap_seconds"] = max(1, min(15, int(config["frame_gap_seconds"])))
        config["min_progress_percent"] = max(0, min(95, int(config["min_progress_percent"])))
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = CONFIG_PATH.with_name(CONFIG_PATH.name + ".tmp")
        tmp.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(CONFIG_PATH)
        return config


def _reset(printer_id: int, key: str) -> dict[str, Any]:
    state = {
        "key": key,
        "pattern": None,
        "count": 0,
        "last_checked": None,
        "last_confidence": None,
        "last_error": None,
        "last_action": None,
    }
    _printer_state[printer_id] = state
    return state


def status() -> dict[str, Any]:
    try:
        from backend.app.services.printer_manager import printer_manager

        printers = [
            {
                "id": pid,
                "name": (printer_manager.get_printer(pid).name if printer_manager.get_printer(pid) else f"#{pid}"),
            }
            for pid in _printer_state
        ]
    except Exception:  # noqa: BLE001 - Statusanzeige darf nicht scheitern
        printers = []
    by_id = {entry["id"]: entry for entry in printers}
    for pid, state in _printer_state.items():
        by_id.setdefault(pid, {"id": pid, "name": f"#{pid}"}).update(
            {
                "pattern": state.get("pattern"),
                "count": state.get("count"),
                "last_checked": state.get("last_checked"),
                "last_confidence": state.get("last_confidence"),
                "last_error": state.get("last_error"),
                "last_action": state.get("last_action"),
                "last_duration_ms": state.get("last_duration_ms"),
                "last_engine": state.get("last_engine"),
            }
        )
    return {"config": load_config(), "state": dict(STATE), "printers": list(by_id.values())}


def _cooldown_over(state: dict[str, Any], cooldown_minutes: int, now: datetime) -> bool:
    last = state.get("last_action")
    if not last:
        return True
    try:
        moment = datetime.fromisoformat(last)
    except ValueError:
        return True
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return (now - moment).total_seconds() >= cooldown_minutes * 60


async def _pause(printer_id: int) -> bool:
    from backend.app.services.printer_manager import printer_manager

    client = printer_manager.get_client(printer_id)
    if not client:
        return False
    try:
        return bool(client.pause_print())
    except Exception:  # noqa: BLE001 - Pause ist eine Zugabe, kein Grund abzubrechen
        logger.warning("Local AI watch: pause failed for printer %s", printer_id, exc_info=True)
        return False


async def _classify_frame_for_watch(
    frame: bytes,
    config: dict[str, Any],
    assistant_cfg: dict[str, Any],
    has_vision_model: bool,
) -> dict[str, Any]:
    mode = str(config.get("mode") or "vlm_only")
    if mode == "vlm_only":
        res = await ai_error_scan.classify(frame, assistant_cfg)
        return {**res, "engine": "vlm", "duration_ms": None}

    from backend.app.services import edge_vision_pipeline

    edge_res = await edge_vision_pipeline.screen_and_classify(
        frame,
        threshold=float(config.get("edge_threshold", 0.65)),
        escalate_to_vlm=(mode == "edge_then_vlm" and has_vision_model),
        vlm_fn=lambda img: ai_error_scan.classify(img, assistant_cfg),
    )
    stage1 = edge_res.get("stage1") or {}
    s1_engine = str(stage1.get("stage1_engine") or "opencv")
    duration_ms = edge_res.get("duration_ms")
    vlm = edge_res.get("vlm")
    if isinstance(vlm, dict) and vlm.get("pattern_id"):
        return {**vlm, "engine": f"{s1_engine}+vlm", "duration_ms": duration_ms}

    is_failure = bool(edge_res.get("is_failure"))
    return {
        "pattern_id": "spaghetti" if is_failure else None,
        "confidence": float(stage1.get("confidence", 0.0)),
        "reason": str(stage1.get("message") or ("Edge-Verdacht" if is_failure else "Normal")),
        "model": s1_engine,
        "engine": s1_engine,
        "duration_ms": duration_ms,
    }


async def check_once(only_printer: int | None = None) -> list[dict[str, Any]]:
    """Eine Runde: alle laufenden Drucker prüfen; Ergebnisse für die Oberfläche."""
    from backend.app.services.printer_manager import printer_manager

    config = load_config()
    mode = str(config.get("mode") or "vlm_only")
    assistant_cfg = assistant_config.read(settings.base_dir)
    has_vision_model = bool(str(assistant_cfg.get("vision_model") or assistant_cfg.get("model") or "").strip())
    if mode == "vlm_only" and not has_vision_model:
        raise ai_error_scan.AiScanError("Für die laufende Überwachung ist kein Bildmodell eingestellt.")
    allowed = set(config["printers"]) or None
    results: list[dict[str, Any]] = []
    now = datetime.now(timezone.utc)

    async with _run_lock:
        for printer_id, printer_status in list(printer_manager.get_all_statuses().items()):
            if only_printer is not None and printer_id != only_printer:
                continue
            if allowed is not None and printer_id not in allowed:
                continue
            if getattr(printer_status, "state", None) != "RUNNING" or not printer_manager.is_connected(printer_id):
                _printer_state.pop(printer_id, None)
                continue
            progress = float(getattr(printer_status, "progress", 0) or 0)
            if progress < int(config["min_progress_percent"]):
                continue
            key = getattr(printer_status, "gcode_file", None) or getattr(printer_status, "subtask_name", None) or "?"
            state = _printer_state.get(printer_id)
            if state is None or state.get("key") != key:
                state = _reset(printer_id, key)
            try:
                from backend.app.services.obico_detection import capture_frame_for_printer

                frames: list[bytes] = []
                for index in range(int(config["frames"])):
                    frame = await capture_frame_for_printer(printer_id)
                    if frame:
                        frames.append(frame)
                    if index + 1 < int(config["frames"]):
                        await asyncio.sleep(int(config["frame_gap_seconds"]))
            except Exception as exc:  # noqa: BLE001
                state["last_error"] = str(exc)[:200]
                results.append({"printer_id": printer_id, "error": state["last_error"]})
                continue
            if not frames:
                state["last_error"] = "Kein Kamerabild erhalten."
                results.append({"printer_id": printer_id, "error": state["last_error"]})
                continue
            state["last_checked"] = now.isoformat()
            state["last_error"] = None
            attempts: list[tuple[bytes, dict[str, Any]]] = []
            last_exc: Exception | None = None
            for frame in frames:
                try:
                    attempts.append(
                        (frame, await _classify_frame_for_watch(frame, config, assistant_cfg, has_vision_model))
                    )
                except Exception as exc:  # noqa: BLE001 - ein Bild darf die Runde nicht beenden
                    last_exc = exc
            if not attempts:
                state["last_error"] = str(last_exc or "Die Bildanalyse ist fehlgeschlagen.")[:200]
                results.append({"printer_id": printer_id, "error": state["last_error"]})
                continue

            # Nur Treffer über der Schwelle des jeweiligen Fehlerbilds zählen;
            # danach entscheidet die Mehrheit der aufgenommenen Bilder.
            qualified = []
            for frame, result in attempts:
                pid = result.get("pattern_id")
                if not pid:
                    continue
                if pid in config["thresholds"]:
                    min_pct = int(config["thresholds"][pid])
                elif result.get("engine") in ("opencv", "onnx"):
                    min_pct = int(float(config.get("edge_threshold", 0.65)) * 100)
                else:
                    min_pct = int(config["min_confidence"])
                if float(result.get("confidence", 0)) * 100 >= min_pct:
                    qualified.append((frame, result))

            chosen: tuple[bytes, dict[str, Any]] | None = None
            if qualified:
                from collections import Counter

                counts = Counter(result["pattern_id"] for _frame, result in qualified)
                top_pattern, top_count = counts.most_common(1)[0]
                if top_count * 2 > len(attempts):
                    chosen = max(
                        (pair for pair in qualified if pair[1]["pattern_id"] == top_pattern),
                        key=lambda pair: float(pair[1].get("confidence", 0)),
                    )
            display = chosen or max(attempts, key=lambda pair: float(pair[1].get("confidence", 0)))
            display_result = display[1]
            pattern_id = display_result.get("pattern_id")
            confidence = float(display_result.get("confidence", 0))
            state["last_confidence"] = confidence
            state["last_pattern"] = pattern_id
            state["last_duration_ms"] = display_result.get("duration_ms")
            state["last_engine"] = display_result.get("engine")
            entry = {
                "printer_id": printer_id,
                "pattern_id": pattern_id,
                "confidence": confidence,
                "reason": display_result.get("reason", ""),
                "action": None,
                "confirmed": chosen is not None,
                "engine": display_result.get("engine"),
                "duration_ms": display_result.get("duration_ms"),
            }
            if chosen is None:
                state["pattern"] = None
                state["count"] = 0
                results.append(entry)
                continue
            frame, result = chosen
            try:
                from backend.app.services import edge_vision_history

                await edge_vision_history.record_edge_alert_async(
                    printer_id,
                    confidence=confidence,
                    threshold=float(config.get("edge_threshold", 0.65)),
                    is_failure=True,
                    engine=str(display_result.get("engine") or "unknown"),
                    pattern_id=str(pattern_id) if pattern_id else None,
                    message=str(display_result.get("reason") or ""),
                    source="ai_watch",
                    image_bytes=frame,
                    duration_ms=display_result.get("duration_ms"),
                )
            except Exception as exc:  # noqa: BLE001 — Verlauf darf Überwachung nicht stören
                logger.debug("Edge-Vision Verlaufseintrag übersprungen: %s", exc)
            state["count"] = state["count"] + 1 if state.get("pattern") == pattern_id else 1
            state["pattern"] = pattern_id

            if state["count"] >= config["min_consecutive"] and _cooldown_over(state, config["cooldown_minutes"], now):
                image_name = None
                try:
                    image_name = await asyncio.to_thread(
                        failure_images.save_failure_image, frame, f"ai_watch_{pattern_id}"
                    )
                except Exception:  # noqa: BLE001
                    logger.warning("Local AI watch: saving the failure image failed", exc_info=True)
                ai_error_scan.record(result, source="watch", printer_id=printer_id, image_name=image_name)
                await ai_error_scan.announce_finding(result, image_name)
                entry["action"] = "notify"
                if config["action"] == "pause" and await _pause(printer_id):
                    entry["action"] = "pause"
                state["last_action"] = now.isoformat()
                state["count"] = 0
            results.append(entry)
    return results


async def run() -> None:
    """Dauerschleife; liest Einstellungen in jedem Zyklus neu."""
    STATE["started"] = datetime.now(timezone.utc)
    await asyncio.sleep(180)
    while True:
        try:
            config = load_config()
            if config["enabled"]:
                await check_once()
                STATE["last_run"] = datetime.now(timezone.utc)
            STATE["last_error"] = None
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - Schleife darf nicht sterben
            logger.exception("Local AI watch failed")
            STATE["last_error"] = str(exc)[:200]
        await asyncio.sleep(max(MIN_INTERVAL, int(load_config()["interval_seconds"])))
