"""Abnahme am eigenen Drucker: Welche Funktionen dort schon bestätigt sind.

Einiges lässt sich nur am echten Gerät prüfen. Bis jemand das getan hat, trägt die Funktion in der Oberfläche das
Kennzeichen „Erprobung“. Was zu tun ist, steht in der Oberfläche (AcceptanceCard.tsx); hier steht nur das Ergebnis, in
``data/acceptance.json``.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from typing import Any

from backend.app.core.config import APP_VERSION, settings

PATH = settings.base_dir / "acceptance.json"
FEATURES = (
    "emergency_stop",
    "spool_backup",
    "fault_ignore",
    "build_plates",
    "print_rest",
    "object_layout",
    "support_interface",
    "small_tower",
    "loaded_first",
    "pause_notice",
)
_lock = threading.Lock()


def _load() -> dict[str, Any]:
    try:
        data = json.loads(PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def overview() -> dict[str, Any]:
    saved = _load()
    return {"features": [{"key": key, **(saved.get(key) or {"result": None})} for key in FEATURES]}


def record(feature: str, result: str | None, note: str = "") -> dict[str, Any]:
    """``ok`` oder ``failed`` festhalten; ``None`` nimmt das Ergebnis zurück."""
    if feature not in FEATURES:
        raise KeyError(feature)
    with _lock:
        saved = _load()
        saved.pop(feature, None)
        if result is not None:
            at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            saved[feature] = {"result": result, "note": note, "at": at, "version": APP_VERSION}
        PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = PATH.with_name(PATH.name + ".tmp")
        tmp.write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(PATH)
    return overview()
