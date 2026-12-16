"""Automatische Einrichtung des lokalen KI-Assistenten (Ollama & Co.).

Ziel: Der Assistent ist nach dem Start ohne Handgriff nutzbar, sobald auf dem Gerät (oder unter der eingetragenen
Adresse) ein Modell-Server läuft.

- ``pick_model``: wählt aus den installierten Modellen ein passendes Chat-Modell (bevorzugt kleine, schnelle Modelle,
  Embedding-Modelle werden nie gewählt). Ein bereits eingetragenes, vorhandenes Modell bleibt.
- ``pick_vision_model``: ein Bildmodell für die KI-Fehlererkennung, falls eines installiert ist.
- ``autoconfigure``: sucht den Server (eingetragene Adresse zuerst, dann ``127.0.0.1:11434``), trägt Adresse und
  Modell ein und schaltet den Assistenten ein.
- ``ensure_on_startup``: dasselbe beim Start, aber nur, wenn der Benutzer den Assistenten nicht ausdrücklich
  ausgeschaltet hat (Datei fehlt) oder das eingetragene Modell fehlt. Danach wird das Modell vorgeladen.
- ``warmup``: lädt das Modell in den Speicher (Ollama ``/api/generate`` mit ``keep_alive``), damit die erste Antwort
  nicht erst nach dem Laden kommt.
"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import httpx

from backend.app.services import assistant_config, assistant_llm

logger = logging.getLogger(__name__)

CANDIDATE_URLS = ("http://127.0.0.1:11434", "http://localhost:11434")

# Reihenfolge = Vorliebe: möglichst schnelle Antwortzeit auf dem Raspberry Pi 5, gutes Deutsch.
# LFM3 (1,7 Mrd., Liquid AI) ist für strukturierte Antworten gebaut und war im Test des Slice-Beraters am treffsichersten
# bei gleicher Geschwindigkeit; Messung in docs/KI-EINRICHTUNG.md.
PREFERRED_MODELS = (
    "lfm3",
    "lfm3:1.7b",
    "qwen2.5:1.5b",
    "gemma3:1b",
    "llama3.2:1b",
    "qwen3:1.7b",
    "qwen3.5:2b",
    "qwen2.5:3b",
    "llama3.2:3b",
    "qwen3:4b",
    "qwen3.5:4b",
    "gemma3:4b",
    "phi4-mini",
    "qwen2.5:7b",
    "qwen3:8b",
    "llama3.1:8b",
    "gemma4:12b",
)
_FAMILIES = ("lfm", "qwen", "llama", "gemma", "phi", "mistral", "granite", "deepseek")
_NOT_CHAT = ("embed", "bge", "minilm", "rerank", "nomic", "snowflake", "whisper")
_VISION_HINTS = ("vl", "llava", "vision", "gemma3", "gemma4", "minicpm-v", "moondream")
# Bildmodelle in dieser Reihenfolge vor allen anderen: LFM3-VL prüft ein Kamerabild in Sekunden statt Minuten.
PREFERRED_VISION_MODELS = ("lfm3-vl:2b", "lfm3-vl", "qwen2.5vl:3b")
KEEP_ALIVE = "30m"

StatusFn = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


def _size_billion(name: str) -> float:
    """Parametergröße aus dem Namen (``qwen2.5:3b`` → 3.0); unbekannt = 99 (wird hinten einsortiert)."""
    match = re.search(r"[:\-_](\d+(?:\.\d+)?)b\b", name.lower())
    return float(match.group(1)) if match else 99.0


def _is_chat(name: str) -> bool:
    lowered = name.lower()
    return not any(word in lowered for word in _NOT_CHAT)


def _plain(name: str) -> str:
    """Ollama meldet ``lfm3`` als ``lfm3:latest``; für den Vergleich ist das derselbe Name."""
    return name.lower().removesuffix(":latest")


def _first_preferred(usable: list[str], preferred: tuple[str, ...]) -> str | None:
    by_plain = {_plain(m): m for m in usable}
    for name in preferred:
        if name in by_plain:
            return by_plain[name]
    return None


def pick_model(models: list[str], current: str | None = None) -> str | None:
    """Passendes Chat-Modell aus der Liste oder None, wenn keines brauchbar ist."""
    usable = [m for m in models if isinstance(m, str) and m and _is_chat(m)]
    if not usable:
        return None
    if current:
        same = [m for m in usable if _plain(m) == _plain(current)]
        if same:
            return same[0]
    preferred = _first_preferred(usable, PREFERRED_MODELS)
    if preferred:
        return preferred
    known = [m for m in usable if m.lower().startswith(_FAMILIES)]
    pool = known or usable
    # Kleinstes Modell ab 1 Mrd. Parametern zuerst: auf dem Pi zählt die Antwortzeit.
    sized = sorted(pool, key=lambda m: (_size_billion(m) < 1.0, _size_billion(m)))
    return sized[0]


def pick_vision_model(models: list[str]) -> str:
    """Schnellstes bekanntes, sonst erstes installiertes Bildmodell (für die KI-Fehlererkennung) oder ``""``."""
    vision = [
        name
        for name in models
        if isinstance(name, str) and _is_chat(name) and any(hint in name.lower() for hint in _VISION_HINTS)
    ]
    return _first_preferred(vision, PREFERRED_VISION_MODELS) or (vision[0] if vision else "")


def _candidate_urls(config: dict[str, Any]) -> list[str]:
    urls: list[str] = []
    for url in (config.get("base_url"), *CANDIDATE_URLS):
        if isinstance(url, str) and url and url.rstrip("/") not in urls:
            urls.append(url.rstrip("/"))
    return urls


async def autoconfigure(
    data_dir: Path | str,
    status_fn: StatusFn | None = None,
    *,
    enable: bool = True,
) -> dict[str, Any]:
    """Server suchen, Modell wählen, eintragen. Liefert ``state``: ``ready`` | ``no_model`` | ``no_server``."""
    status_fn = status_fn or assistant_llm.status
    config = assistant_config.read(data_dir)
    tried: list[str] = []
    for url in _candidate_urls(config):
        tried.append(url)
        status = await status_fn({**config, "base_url": url})
        if not status.get("reachable"):
            continue
        models = [str(m) for m in status.get("models") or []]
        model = pick_model(models, config.get("model"))
        if model is None:
            return {"state": "no_model", "base_url": url, "models": models, "config": config, "changed": False}
        update: dict[str, Any] = {"base_url": url, "model": model}
        if enable:
            update["enabled"] = True
        if not config.get("vision_model"):
            vision = pick_vision_model(models)
            if vision:
                update["vision_model"] = vision
        saved = assistant_config.write(data_dir, update)
        return {
            "state": "ready",
            "base_url": url,
            "model": model,
            "models": models,
            "config": saved,
            "changed": saved != config,
        }
    return {"state": "no_server", "tried": tried, "models": [], "config": config, "changed": False}


async def warmup(config: dict[str, Any], transport: httpx.AsyncBaseTransport | None = None) -> bool:
    """Modell vorladen (Ollama-Schnittstelle). Wirft nie; False, wenn es nicht ging (z. B. kein Ollama)."""
    try:
        async with httpx.AsyncClient(timeout=float(config.get("timeout_seconds", 180)), transport=transport) as client:
            response = await client.post(
                f"{config['base_url']}/api/generate",
                json={"model": config["model"], "prompt": "", "keep_alive": KEEP_ALIVE, "stream": False},
            )
        return response.status_code == 200
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        logger.debug("Assistent-Vorladen übersprungen: %s", exc)
        return False


def _needs_startup_setup(data_dir: Path | str) -> bool:
    """Beim Start nur eingreifen, wenn der Benutzer noch nichts entschieden hat oder das Modell fehlen könnte."""
    if not Path(data_dir).joinpath(assistant_config.FILE_NAME).is_file():  # SEC-PATH-OK: feste Namenskonstante
        return True
    cfg = assistant_config.read(data_dir)
    return bool(cfg.get("enabled")) and not str(cfg.get("model") or "").strip()


async def ensure_on_startup(data_dir: Path | str, status_fn: StatusFn | None = None) -> dict[str, Any]:
    """Beim Start: Assistent einrichten (falls noch kein Modell gewählt).

    WICHTIG: Kein automatisches ``warmup()`` beim Systemstart! Das Vorladen eines
    3B–8B-Sprachmodells über Ollama belegt auf einem Raspberry Pi sofort 2,5–4,5 GB RAM
    und 100 % CPU auf allen Kernen, was unmittelbar nach dem Booten zum OOM-Freeze oder
    Unterspannungs-Reset führt. Optional erzwingbar via ``PRINTLAB_ASSISTANT_WARMUP=1``.
    """
    try:
        if not _needs_startup_setup(data_dir):
            return {"state": "skipped"}
        result = await autoconfigure(data_dir, status_fn)
        if result["state"] == "ready":
            logger.info("[PrintLab] KI-Assistent bereit: %s unter %s", result["model"], result["base_url"])
            if os.environ.get("PRINTLAB_ASSISTANT_WARMUP", "").strip().lower() in ("1", "true", "yes"):
                await warmup(result["config"])
        else:
            logger.info("[PrintLab] KI-Assistent nicht eingerichtet (%s)", result["state"])
        return result
    except Exception as exc:  # noqa: BLE001 - darf den Start nie verhindern
        logger.debug("[PrintLab] KI-Auto-Einrichtung übersprungen: %s", exc)
        return {"state": "failed"}
