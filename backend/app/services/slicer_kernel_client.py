"""Klient für den Slicer-Kernel-Service (three-slicer headless, Node).

Der Kern rechnet die echte Schichtfolge (Werkzeuge/`slicer_kernel/server.mjs`,
Port 3010). Die Sofort-Kalkulation verfeinert ihre Volumen-Schätzung mit den
Ergebnissen, wenn der Service erreichbar ist — und läuft sonst unverändert
weiter (**fail-open**): ein nicht erreichter Kernel ist kein Fehler, nur ein
Schätzwert weniger. Zeit-/Materialzahlen kommen aus dem Kernel (Zeit aus
`time_estimate` des portierten GCodeProcessors, Material aus
`filament_mm × π × r² × Dichte` im Service).

Der kleine Antwort-Cache (SHA-256 der Bytes + Parameter, LRU 16) verhindert
doppelte Kernaläufe für dieselbe Datei im Portal-Fluss.
"""

from __future__ import annotations

import hashlib
import logging
import os
from collections import OrderedDict
from typing import Any

import httpx

logger = logging.getLogger(__name__)

KERNEL_URL = os.environ.get("PRINTLAB_KERNEL_URL", "http://127.0.0.1:3010")
_ESTIMATE_TIMEOUT_SECONDS = 45.0
_CONNECT_TIMEOUT_SECONDS = 2.0

_shared_http_client: httpx.AsyncClient | None = None
_cache: OrderedDict[str, dict[str, Any]] = OrderedDict()
_CACHE_MAX = 16


def set_shared_http_client(client: httpx.AsyncClient | None) -> None:
    """Tests/Mocks stecken hier den httpx-Klienten; None = echten Netzwerkweg."""
    global _shared_http_client
    _shared_http_client = client
    _cache.clear()


def _client() -> httpx.AsyncClient:
    global _shared_http_client
    if _shared_http_client is None:
        _shared_http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(_ESTIMATE_TIMEOUT_SECONDS, connect=_CONNECT_TIMEOUT_SECONDS)
        )
    return _shared_http_client


def _cache_key(stl_bytes: bytes, filament_type: str, layer_height: float, infill_percent: int) -> str:
    digest = hashlib.sha256(stl_bytes).hexdigest()
    return f"{digest}:{filament_type}:{layer_height}:{infill_percent}"


async def estimate_stl(
    stl_bytes: bytes,
    *,
    filament_type: str = "PLA",
    layer_height: float = 0.2,
    infill_percent: int = 15,
) -> dict[str, Any] | None:
    """Slicet die STL im Kernel-Service und liefert die Statistik — oder None.

    None heißt bewusst „kein Verfeinerungsweg" (nicht erreichbar, keine
    Antwort gültig, Fehler im Kern wie ein außerhalb des Betts liegendes
    Modell): der Aufrufer fällt auf die Volumen-Schätzung zurück.
    """
    key = _cache_key(stl_bytes, filament_type, layer_height, infill_percent)
    cached = _cache.get(key)
    if cached is not None:
        _cache.move_to_end(key)
        return cached

    try:
        import base64 as _base64

        response = await _client().post(
            f"{KERNEL_URL}/estimate",
            json={
                "stl_base64": _base64.b64encode(stl_bytes).decode("ascii"),
                "filament_type": filament_type,
                "layer_height": layer_height,
                "infill_percent": infill_percent,
            },
        )
        response.raise_for_status()
        payload = response.json()
        if not payload.get("ok"):
            raise ValueError(str(payload.get("error", "kernel refused")))
    except Exception as error:  # noqa: BLE001 — fail-open: None = Volumen-Schätzung
        logger.warning("Slicer-Kernel nicht nutzbar (%s) — Volumen-Schätzung bleibt.", error)
        return None

    result = {
        "time_seconds": int(payload.get("time_seconds") or 0),
        "filament_mm": float(payload.get("filament_mm") or 0),
        "filament_grams": float(payload.get("filament_grams") or 0),
        "layers": int(payload.get("layers") or 0),
        "warnings": list(payload.get("warnings") or []),
    }
    _cache[key] = result
    while len(_cache) > _CACHE_MAX:
        _cache.popitem(last=False)
    return result
