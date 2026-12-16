"""Lokaler KI-Assistent: Einstellungen, Erreichbarkeit des Modell-Servers und Chat.

Das Modell läuft auf einem lokalen Modell-Server (Ollama o. ä., siehe ``services/assistant_llm.py``). Der Assistent liest eine
kleine Datenübersicht (Drucker, Warteschlange, Prognose) und kann Änderungen nur *vorschlagen*; ausgeführt werden sie erst
nach Bestätigung in der Oberfläche über die normalen Warteschlangen-Funktionen.
"""

from __future__ import annotations

import json
import logging
import time
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.config import settings
from backend.app.core.database import get_db
from backend.app.core.permissions import Permission
from backend.app.services import (
    assistant_actions,
    assistant_autoconfig,
    assistant_config,
    assistant_context,
    assistant_llm,
    slice_advisor,
)
from backend.app.services.printer_manager import printer_manager

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/assistant", tags=["assistant"])

_lock = assistant_llm.LOCK  # der Pi schafft nur eine Antwort zur Zeit


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=12)
    lang: Literal["de", "en"] = "de"


class SliceAdviceRequest(BaseModel):
    purpose: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    # Werte, mit denen der Dialog jetzt slicen würde (Profil plus eigene Änderungen); gelesen werden nur bekannte Schlüssel.
    current: dict[str, Any] = Field(default_factory=dict, max_length=500)
    material: str = Field(default="", max_length=80)
    nozzle: float = Field(default=slice_advisor.DEFAULT_NOZZLE, ge=0.1, le=2.0)
    lang: Literal["de", "en"] = "de"
    # Antworten auf Rückfragen (Frage → Antwort); Unbekanntes wird übergangen.
    answers: dict[str, str] = Field(default_factory=dict, max_length=20)
    # Einordnung des Modells aus der ersten Antwort zum selben Text: dann wird das Modell nicht noch einmal gefragt.
    model_traits: dict[str, Any] | None = Field(default=None, max_length=20)


@router.get("/status")
async def get_status(_=RequirePermissionIfAuthEnabled(Permission.SETTINGS_READ)):
    """Einstellungen und ob der Modell-Server erreichbar ist (und das gewählte Modell hat)."""
    config = assistant_config.read(settings.base_dir)
    return {"config": config, "server": await assistant_llm.status(config)}


@router.put("/config")
async def set_config(payload: dict, _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE)):
    try:
        config = assistant_config.write(settings.base_dir, payload)
    except assistant_config.AssistantConfigError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"config": config, "server": await assistant_llm.status(config)}


@router.post("/auto-setup")
async def auto_setup(_=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE)):
    """Ein Klick: Modell-Server suchen, installiertes Modell wählen, Assistent einschalten und Modell vorladen.

    ``result.state``: ``ready`` (eingerichtet), ``no_model`` (Server läuft, aber kein Chat-Modell installiert) oder
    ``no_server`` (kein Ollama gefunden). ``hint`` sagt in einem Satz, was der Benutzer tun kann.
    """
    result = await assistant_autoconfig.autoconfigure(settings.base_dir)
    config = assistant_config.read(settings.base_dir)
    default_model = assistant_config.DEFAULTS["model"]
    hints = {
        "ready": f"KI-Assistent ist bereit (Modell {result.get('model')}).",
        "no_model": f"Ollama läuft, aber es ist kein Chat-Modell installiert. Auf dem Pi: ollama pull {default_model}",
        "no_server": "Kein Ollama gefunden. Installieren mit: curl -fsSL https://ollama.com/install.sh | sh "
        f"— danach: ollama pull {default_model}",
    }
    if result["state"] == "ready":
        warmed = await assistant_autoconfig.warmup(config)
    else:
        warmed = False
    return {
        "result": {
            "state": result["state"],
            "model": result.get("model"),
            "base_url": result.get("base_url"),
            "models": result.get("models", []),
            "warmed": warmed,
            "hint": hints.get(result["state"], ""),
        },
        "config": config,
        "server": await assistant_llm.status(config),
    }


@router.post("/warmup")
async def warmup(_=RequirePermissionIfAuthEnabled(Permission.QUEUE_READ_ALL)):
    """Modell in den Speicher laden, damit die nächste Antwort schnell kommt (wirft nie)."""
    config = assistant_config.read(settings.base_dir)
    if not config["enabled"] or _lock.locked():
        return {"warmed": False, "model": config.get("model", ""), "duration_ms": 0, "error": None}
    started = time.monotonic()
    ok = await assistant_autoconfig.warmup(config)
    duration_ms = round((time.monotonic() - started) * 1000)
    return {
        "warmed": ok,
        "model": config.get("model", ""),
        "duration_ms": duration_ms,
        "error": None if ok else "Modell konnte nicht vorgeladen werden",
    }


@router.post("/chat")
async def chat(
    body: ChatRequest,
    db: AsyncSession = Depends(get_db),
    _=RequirePermissionIfAuthEnabled(Permission.QUEUE_READ_ALL),
):
    """Eine Frage an den Assistenten; Antwort mit geprüften Aktionsvorschlägen (ohne etwas zu ändern)."""
    config = assistant_config.read(settings.base_dir)
    if not config["enabled"]:
        raise HTTPException(409, "Der Assistent ist ausgeschaltet. Schalte ihn unter Wartung → Assistent ein.")
    if body.messages[-1].role != "user":
        raise HTTPException(400, "Die letzte Nachricht muss vom Benutzer sein.")
    if _lock.locked():
        raise HTTPException(429, "Der Assistent beantwortet gerade eine andere Frage. Bitte kurz warten.")
    async with _lock:
        started = time.monotonic()
        data, pending = await assistant_context.snapshot(db, printer_manager.get_status)
        header = "DATEN" if body.lang != "en" else "DATA"
        messages = [{"role": "system", "content": f"{assistant_context.system_prompt(body.lang)}\n\n{header}:\n{data}"}]
        messages += [{"role": m.role, "content": m.content} for m in body.messages]
        try:
            reply = await assistant_llm.chat(config, messages)
        except assistant_llm.AssistantError as exc:
            raise HTTPException(502, str(exc)) from exc
    text, raw_actions = assistant_actions.split_reply(reply)
    actions, rejected = assistant_actions.validate(raw_actions, pending, body.lang)
    return {"reply": text, "actions": actions, "rejected": rejected, "seconds": round(time.monotonic() - started, 1)}


@router.post("/slice-advice")
async def slice_advice(
    body: SliceAdviceRequest,
    _=RequirePermissionIfAuthEnabled(Permission.LIBRARY_UPLOAD),
):
    """Slicer-Werte zu einer Beschreibung vorschlagen (ohne etwas zu ändern).

    ``ai`` sagt, ob das Modell mitgeholfen hat: ``used``, ``off`` (Assistent aus), ``busy`` (beantwortet gerade etwas
    anderes), ``failed`` oder ``reused`` (Einordnung aus ``model_traits`` übernommen). In jedem Fall gibt es Vorschläge
    aus den Stichwörtern. ``questions`` sind offene Rückfragen; ihre Antworten kommen beim nächsten Aufruf in
    ``answers``, zusammen mit ``model_traits`` aus dieser Antwort.
    """
    config = assistant_config.read(settings.base_dir)
    model_traits = None
    if body.model_traits is not None:
        # Nur bekannte Schlüssel mit gültigen Werten, genau wie bei einer frischen Modellantwort.
        model_traits = slice_advisor.parse_model_traits(json.dumps(body.model_traits)) or {}
        ai = "reused"
    elif not config["enabled"]:
        ai = "off"
    elif _lock.locked():
        ai = "busy"
    else:
        # Der Dialog wartet auf die Antwort: kurz halten, sonst zählen die Stichwörter.
        short = {**config, "max_tokens": 200, "timeout_seconds": min(int(config["timeout_seconds"]), 60)}
        async with _lock:
            try:
                model_traits = slice_advisor.parse_model_traits(
                    await assistant_llm.chat(short, slice_advisor.model_messages(body.purpose))
                )
            except assistant_llm.AssistantError as exc:
                logger.info("Slice-Berater ohne Modell: %s", exc)
        ai = "failed" if model_traits is None else "used"
    traits = slice_advisor.resolve_traits(slice_advisor.detect_traits(body.purpose), model_traits, body.answers)
    advice = slice_advisor.build_advice(
        traits, body.current, material=body.material, nozzle=body.nozzle, lang=body.lang, answers=body.answers
    )
    return {"ai": ai, "model_traits": model_traits, **advice}


# Das Modell hängt seine Aktionsliste an ``ACTIONS:`` an — dieser Teil wird im
# Live-Text zurückgehalten und nur im Abschluss-Ereignis geprüft ausgegeben.
_ACTION_MARKER = "ACTIONS:"
_ACTION_MARKER_PREFIXES = [_ACTION_MARKER[: i + 1] for i in range(len(_ACTION_MARKER))]


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


@router.post("/chat-stream")
async def chat_stream(
    body: ChatRequest,
    db: AsyncSession = Depends(get_db),
    _=RequirePermissionIfAuthEnabled(Permission.QUEUE_READ_ALL),
):
    """Wie /chat, aber die Antwort kommt Wort für Wort (SSE); Aktionen nur im Abschluss-Ereignis.

    Ereignisse: ``{type: "delta", text}``, ``{type: "done", reply, actions, rejected, seconds}``,
    ``{type: "error", detail}``. Die Bestätigungslogik bleibt unangetastet — ein Delta kann
    keinerlei Änderung auslösen; Aktionen kommen geprüft und nur am Ende.
    """
    config = assistant_config.read(settings.base_dir)
    if not config["enabled"]:
        raise HTTPException(409, "Der Assistent ist ausgeschaltet. Schalte ihn unter Wartung → Assistent ein.")
    if body.messages[-1].role != "user":
        raise HTTPException(400, "Die letzte Nachricht muss vom Benutzer sein.")
    if _lock.locked():
        raise HTTPException(429, "Der Assistent beantwortet gerade eine andere Frage. Bitte kurz warten.")

    started = time.monotonic()

    async def _events():
        await _lock.acquire()
        try:
            try:
                data, pending = await assistant_context.snapshot(db, printer_manager.get_status)
                header = "DATEN" if body.lang != "en" else "DATA"
                messages = [
                    {"role": "system", "content": f"{assistant_context.system_prompt(body.lang)}\n\n{header}:\n{data}"}
                ]
                messages += [{"role": m.role, "content": m.content} for m in body.messages]
                buffer = ""
                sent_upto = 0
                async for piece in assistant_llm.chat_stream(config, messages):
                    buffer += piece
                    marker_at = buffer.find(_ACTION_MARKER)
                    if marker_at == -1:
                        # einen möglichen unvollständigen Marker am Ende zurückhalten
                        emit_to = len(buffer)
                        for prefix in _ACTION_MARKER_PREFIXES[:-1]:
                            if buffer.endswith(prefix):
                                emit_to = len(buffer) - len(prefix)
                                break
                        if emit_to > sent_upto:
                            yield _sse({"type": "delta", "text": buffer[sent_upto:emit_to]})
                            sent_upto = emit_to
                    else:
                        if marker_at > sent_upto:
                            yield _sse({"type": "delta", "text": buffer[sent_upto:marker_at]})
                            sent_upto = marker_at
                text, raw_actions = assistant_actions.split_reply(buffer)
                actions, rejected = assistant_actions.validate(raw_actions, pending, body.lang)
                yield _sse(
                    {
                        "type": "done",
                        "reply": text,
                        "actions": actions,
                        "rejected": rejected,
                        "seconds": round(time.monotonic() - started, 1),
                    }
                )
            except assistant_llm.AssistantError as exc:
                yield _sse({"type": "error", "detail": str(exc)})
        finally:
            _lock.release()

    return StreamingResponse(
        _events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
