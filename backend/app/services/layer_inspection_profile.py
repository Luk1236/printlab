"""Normalprofil der Schichtanalyse.

Sammelt die Messwerte jeder Schichtprüfung eines laufenden Drucks als vorläufig. Endet der Druck erfolgreich,
gelten sie als Beispiele für „normal“ an diesem Drucker und wandern ins Profil. Die Schichtanalyse pausiert dann
nur noch, wenn ein Bild deutlich über dem liegt, was bei vergleichbarem Druckfortschritt bisher normal war.

Das Profil liegt in ``data/layer_inspection_profile.json``; vorläufige Werte nur im Speicher.
"""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Any

import numpy as np

from backend.app.core.config import settings

logger = logging.getLogger(__name__)

PROFILE_PATH = settings.base_dir / "layer_inspection_profile.json"

PROGRESS_WINDOW = 10.0
MIN_WINDOW_SAMPLES = 8
PERCENTILE = 98
MARGIN = 0.05
MAX_SAMPLES = 400
MIN_PRINTS = 2
MIN_SAMPLES = 20
CHAOS_CEILING = 1.0

Sample = dict[str, float]
_SAMPLE_KEYS = ("chaos_score", "orientation_entropy", "edge_density", "progress")


def _clean_sample(raw: Any) -> Sample | None:
    if not isinstance(raw, dict):
        return None
    try:
        return {key: float(raw.get(key) or 0.0) for key in _SAMPLE_KEYS}
    except (TypeError, ValueError):
        return None


class LayerProfileStore:
    """Normalwerte je Drucker, thread-sicher und atomar gespeichert."""

    def __init__(self, path: Path = PROFILE_PATH):
        self.path = Path(path)
        self._lock = threading.RLock()
        self._profiles: dict[str, dict[str, Any]] = self._load()
        self._pending: dict[int, list[Sample]] = {}

    def _load(self) -> dict[str, dict[str, Any]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        printers = data.get("printers") if isinstance(data, dict) else None
        if not isinstance(printers, dict):
            return {}
        profiles: dict[str, dict[str, Any]] = {}
        for key, entry in printers.items():
            if not isinstance(entry, dict) or not isinstance(entry.get("samples"), list):
                continue
            samples = [s for s in (_clean_sample(raw) for raw in entry["samples"]) if s is not None]
            try:
                prints = max(0, int(entry.get("prints") or 0))
            except (TypeError, ValueError):
                prints = 0
            profiles[str(key)] = {"prints": prints, "samples": samples[-MAX_SAMPLES:]}
        return profiles

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(json.dumps({"printers": self._profiles}, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)
        except OSError as exc:
            logger.warning("[Schichtanalyse] Normalprofil nicht speicherbar: %s", exc)

    def _profile(self, printer_id: int) -> dict[str, Any]:
        return self._profiles.setdefault(str(printer_id), {"prints": 0, "samples": []})

    def _append(self, printer_id: int, samples: list[Sample]) -> None:
        profile = self._profile(printer_id)
        profile["samples"] = (profile["samples"] + samples)[-MAX_SAMPLES:]

    def add_pending(self, printer_id: int, sample: Sample) -> None:
        clean = _clean_sample(sample)
        if clean is None:
            return
        with self._lock:
            self._pending.setdefault(printer_id, []).append(clean)

    def discard_pending(self, printer_id: int) -> None:
        with self._lock:
            self._pending.pop(printer_id, None)

    def commit_print(self, printer_id: int) -> int:
        with self._lock:
            pending = self._pending.pop(printer_id, [])
            if not pending:
                return 0
            self._append(printer_id, pending)
            self._profile(printer_id)["prints"] += 1
            self._save()
            return len(pending)

    def add_normal(self, printer_id: int, sample: Sample) -> None:
        clean = _clean_sample(sample)
        if clean is None:
            return
        with self._lock:
            self._append(printer_id, [clean])
            self._save()

    def reset(self, printer_id: int) -> None:
        with self._lock:
            self._profiles.pop(str(printer_id), None)
            self._pending.pop(printer_id, None)
            self._save()

    def is_learning(self, printer_id: int) -> bool:
        with self._lock:
            profile = self._profiles.get(str(printer_id))
            if not profile:
                return True
            return profile["prints"] < MIN_PRINTS or len(profile["samples"]) < MIN_SAMPLES

    def limit_for(self, printer_id: int, progress: float, base_threshold: float) -> float | None:
        """Grenze für den Chaos-Score bei diesem Fortschritt; ``None`` in der Lernphase."""
        with self._lock:
            if self.is_learning(printer_id):
                return None
            samples = self._profiles[str(printer_id)]["samples"]
            window = [s for s in samples if abs(s["progress"] - progress) <= PROGRESS_WINDOW]
            if len(window) < MIN_WINDOW_SAMPLES:
                window = samples
            chaos = [s["chaos_score"] for s in window]
        return max(float(base_threshold), float(np.percentile(chaos, PERCENTILE)) + MARGIN)

    def is_saturated(self, printer_id: int) -> bool:
        """Das Profil lässt keine Erkennung mehr zu: der Chaos-Score kann die Grenze nie überschreiten."""
        with self._lock:
            if self.is_learning(printer_id):
                return False
            chaos = [s["chaos_score"] for s in self._profiles[str(printer_id)]["samples"]]
        return float(np.percentile(chaos, PERCENTILE)) + MARGIN >= CHAOS_CEILING

    def summary(self, printer_id: int) -> dict[str, Any]:
        with self._lock:
            profile = self._profiles.get(str(printer_id)) or {"prints": 0, "samples": []}
            return {
                "samples": len(profile["samples"]),
                "prints": profile["prints"],
                "learning": self.is_learning(printer_id),
                "pending": len(self._pending.get(printer_id, [])),
                "saturated": self.is_saturated(printer_id),
            }


layer_profile_store = LayerProfileStore()
