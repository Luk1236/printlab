"""Verbindung zum lokalen Modell-Server (OpenAI-kompatible Schnittstelle, z. B. Ollama).

Nur ``POST /v1/chat/completions`` (blockierend und als SSE-Stream) und ``GET /v1/models``. Fehler werden in
verständliche Meldungen übersetzt, damit die Oberfläche sagen kann, was zu tun ist (Server starten, Modell laden,
mehr Zeit geben).
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx

logger = logging.getLogger(__name__)

LOCK = asyncio.Lock()  # der Pi schafft nur eine Antwort zur Zeit (Chat und Probefrage der Systemprüfung teilen sie)
# Modelle mit Denkmodus. Ohne Abschalten denken sie auf dem Pi minutenlang und lassen die Antwort oft leer: LFM3 schrieb
# im Test 200 Token Englisch ins ``reasoning`` und nichts in ``content``. Ohne Doppelpunkt, damit auch ``lfm3`` ohne
# Größe und ``qwen3-vl`` zählen.
_THINKING_PREFIXES = ("qwen3", "deepseek-r1", "lfm3", "gemma4")


def _chat_body(config: dict[str, Any], messages: list[dict[str, str]], *, stream: bool) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": config["model"],
        "messages": messages,
        "max_tokens": config["max_tokens"],
        "temperature": 0.2,
        "stream": stream,
    }
    if str(config.get("model") or "").strip().lower().startswith(_THINKING_PREFIXES):
        # Denkmodelle (z. B. qwen3/qwen3.5) verbrauchen auf dem Pi sonst Minuten für interne <think>-Tokens.
        # Ollama wertet unter /v1 nur ``reasoning_effort`` aus; ``think`` gilt dort nicht (nur unter /api/chat).
        body["think"] = False
        body["reasoning_effort"] = "none"
    return body


def model_installed(model: str | None, names: list[str]) -> bool:
    """Ob ``model`` unter den Namen des Servers ist; Ollama meldet ``lfm3`` als ``lfm3:latest``."""

    def plain(name: str) -> str:
        return name.strip().lower().removesuffix(":latest")

    return bool(model) and plain(str(model)) in {plain(n) for n in names if isinstance(n, str)}


class AssistantError(RuntimeError):
    """Der Modell-Server ist nicht erreichbar oder hat nicht brauchbar geantwortet."""


def _client(timeout: float, transport: httpx.AsyncBaseTransport | None = None) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=timeout, transport=transport, follow_redirects=False)


async def status(config: dict[str, Any], transport: httpx.AsyncBaseTransport | None = None) -> dict[str, Any]:
    """Erreichbarkeit und vorhandene Modelle des Servers."""
    result: dict[str, Any] = {"reachable": False, "models": [], "model_present": False, "error": ""}
    try:
        async with _client(8.0, transport) as client:
            response = await client.get(f"{config['base_url']}/v1/models")
        if response.status_code != 200:
            result["error"] = f"Der Modell-Server hat mit Fehler {response.status_code} geantwortet."
            return result
        data = response.json().get("data", [])
        names = [str(m.get("id", "")) for m in data if isinstance(m, dict) and m.get("id")]
    except (httpx.HTTPError, ValueError) as exc:
        logger.debug("assistant status failed: %s", exc)
        result["error"] = f"Kein Modell-Server unter {config['base_url']} erreichbar. Läuft Ollama?"
        return result
    result.update(reachable=True, models=names[:50], model_present=model_installed(config["model"], names))
    return result


async def chat(
    config: dict[str, Any], messages: list[dict[str, str]], transport: httpx.AsyncBaseTransport | None = None
) -> str:
    """Eine Antwort des Modells (ohne Streaming)."""
    body = _chat_body(config, messages, stream=False)
    try:
        async with _client(float(config["timeout_seconds"]), transport) as client:
            response = await client.post(f"{config['base_url']}/v1/chat/completions", json=body)
    except httpx.TimeoutException as exc:
        raise AssistantError(
            f"Das Modell hat nicht rechtzeitig geantwortet (nach {config['timeout_seconds']} Sekunden)."
        ) from exc
    except httpx.HTTPError as exc:
        raise AssistantError(f"Kein Modell-Server unter {config['base_url']} erreichbar. Läuft Ollama?") from exc
    if response.status_code == 404:
        raise AssistantError(f"Modell „{config['model']}“ nicht gefunden. Auf dem Pi: ollama pull {config['model']}")
    if response.status_code != 200:
        raise AssistantError(f"Der Modell-Server hat mit Fehler {response.status_code} geantwortet.")
    try:
        content = response.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise AssistantError("Die Antwort des Modells war leer oder unlesbar.") from exc
    if not isinstance(content, str) or not content.strip():
        raise AssistantError("Die Antwort des Modells war leer oder unlesbar.")
    return content.strip()


async def chat_stream(
    config: dict[str, Any], messages: list[dict[str, str]], transport: httpx.AsyncBaseTransport | None = None
) -> AsyncIterator[str]:
    """Antwort des Modells als Text-Deltas (OpenAI-SSE, ``stream: true``).

    Wirft AssistantError bei Verbindungsproblemen oder Fehlerantworten; ein
    abgebrochener Stream endet einfach, der bereits empfangene Text bleibt.
    """
    body = _chat_body(config, messages, stream=True)
    try:
        async with (
            _client(float(config["timeout_seconds"]), transport) as client,
            client.stream("POST", f"{config['base_url']}/v1/chat/completions", json=body) as response,
        ):
            if response.status_code == 404:
                raise AssistantError(
                    f"Modell „{config['model']}“ nicht gefunden. Auf dem Pi: ollama pull {config['model']}"
                )
            if response.status_code != 200:
                raise AssistantError(f"Der Modell-Server hat mit Fehler {response.status_code} geantwortet.")
            async for line in response.aiter_lines():
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    return
                try:
                    chunk = json.loads(payload)
                except ValueError:
                    continue  # Kommentarzeile des Servers
                choices = chunk.get("choices") or [{}]
                piece = (choices[0].get("delta") or {}).get("content")
                if isinstance(piece, str) and piece:
                    yield piece
    except httpx.TimeoutException as exc:
        raise AssistantError(
            f"Das Modell hat nicht rechtzeitig geantwortet (nach {config['timeout_seconds']} Sekunden)."
        ) from exc
    except httpx.HTTPError as exc:
        raise AssistantError(f"Kein Modell-Server unter {config['base_url']} erreichbar. Läuft Ollama?") from exc


async def probe(config: dict[str, Any], transport: httpx.AsyncBaseTransport | None = None) -> float | None:
    """Probefrage für die Systemprüfung: Dauer der Antwort in Sekunden, oder None, wenn das Modell gerade beschäftigt ist."""
    if LOCK.locked():
        return None
    async with LOCK:
        started = time.monotonic()
        trial = {**config, "max_tokens": 20, "timeout_seconds": min(int(config["timeout_seconds"]), 120)}
        await chat(trial, [{"role": "user", "content": "Antworte mit einem Wort: Hallo"}], transport)
        return time.monotonic() - started
