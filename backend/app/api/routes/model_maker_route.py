"""Modell-Werkstatt: Teile aus Maßen oder einer Beschreibung bauen, ansehen und in den Dateien speichern."""

from __future__ import annotations

import asyncio
import io
import logging
import re
import uuid
from collections import OrderedDict
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.auth import RequirePermissionIfAuthEnabled, require_permission_if_auth_enabled
from backend.app.core.config import settings
from backend.app.core.database import get_db
from backend.app.core.permissions import Permission
from backend.app.models.user import User
from backend.app.services import assistant_config, assistant_llm, model_maker, model_planner

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/model-maker", tags=["model-maker"])

# Die letzten Vorschauen bleiben im Speicher, damit genau das gespeichert wird, was zu sehen war.
_KEEP = 12
_built: OrderedDict[str, model_maker.Model] = OrderedDict()
# Eine Bauliste ist länger als eine Chat-Antwort.
_PLAN_TOKENS = 1500


class PlanRequest(BaseModel):
    text: str = Field(min_length=3, max_length=600)
    previous: dict[str, Any] | None = None


class BuildRequest(BaseModel):
    generator: str | None = Field(default=None, max_length=20)
    params: dict[str, Any] = Field(default_factory=dict, max_length=20)
    parts: list[dict[str, Any]] | None = Field(default=None, max_length=model_maker.MAX_PARTS)

    @model_validator(mode="after")
    def _one_source(self) -> BuildRequest:
        if (self.generator is None) == (self.parts is None):
            raise ValueError("generator oder parts angeben")
        return self


class SaveRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    folder_id: int | None = None


def _error(exc: model_maker.ModelMakerError, status: int = 422) -> HTTPException:
    """Die Oberfläche übersetzt ``code``; ``message`` ist die Notlösung für andere Aufrufer."""
    return HTTPException(status, {"code": f"model_maker_{exc.code}", "message": str(exc), "detail": exc.detail})


@router.get("/generators")
async def list_generators(_=RequirePermissionIfAuthEnabled(Permission.LIBRARY_UPLOAD)) -> dict[str, Any]:
    config = assistant_config.read(settings.base_dir)
    return {"generators": model_maker.GENERATORS, "ai": bool(config["enabled"]), "ai_model": config["model"]}


@router.post("/plan")
async def plan_model(body: PlanRequest, _=RequirePermissionIfAuthEnabled(Permission.LIBRARY_UPLOAD)) -> dict[str, Any]:
    """Beschreibung in einen Bauplan übersetzen (baut noch nichts).

    ``source`` ist ``rules`` oder ``ai``. ``partial`` heißt: Ohne KI ließ sich nur ein Teil des Wunsches umsetzen.
    """
    previous = None
    if body.previous is not None:
        try:
            previous = {
                "name": str(body.previous.get("name") or "")[:60],
                "parts": model_maker.clean_parts(body.previous.get("parts")),
            }
        except model_maker.ModelMakerError as exc:
            raise _error(exc) from exc
    ruled = None if previous else model_planner.plan_by_rules(body.text)
    if ruled and ruled[1]:
        return {"source": "rules", "partial": False, **ruled[0]}

    config = assistant_config.read(settings.base_dir)
    if not config["enabled"]:
        if ruled:
            return {"source": "rules", "partial": True, **ruled[0]}
        raise _error(model_maker.ModelMakerError("ai_off"), 409)
    if assistant_llm.LOCK.locked():
        raise _error(model_maker.ModelMakerError("ai_busy"), 409)

    config = {**config, "max_tokens": max(int(config["max_tokens"]), _PLAN_TOKENS)}
    chat = model_planner.messages(body.text, previous)
    async with assistant_llm.LOCK:
        for attempt in (1, 2):
            try:
                reply = await assistant_llm.chat(config, chat)
            except assistant_llm.AssistantError as exc:
                raise _error(model_maker.ModelMakerError("ai_failed", str(exc)), 502) from exc
            try:
                plan = model_planner.parse_reply(reply)
                await asyncio.to_thread(model_maker.build_parts, plan["parts"])
                return {"source": "ai", "partial": False, **plan}
            except model_maker.ModelMakerError as exc:
                logger.info("Bauliste unbrauchbar (Versuch %d): %s", attempt, exc)
                # Einmal nachbessern lassen: Kleine Modelle vergessen gern ein Maß.
                chat = [
                    *chat,
                    {"role": "assistant", "content": reply[:4000]},
                    {"role": "user", "content": f"Fehler: {exc}. Gib das korrigierte JSON vollständig zurück."},
                ]
    raise _error(model_maker.ModelMakerError("ai_unusable"))


@router.post("/build")
async def build_model(
    body: BuildRequest, _=RequirePermissionIfAuthEnabled(Permission.LIBRARY_UPLOAD)
) -> dict[str, Any]:
    try:
        if body.generator is not None:
            model = await asyncio.to_thread(model_maker.build_generator, body.generator, body.params)
        else:
            model = await asyncio.to_thread(model_maker.build_parts, body.parts)
    except model_maker.ModelMakerError as exc:
        raise _error(exc) from exc
    return remember(model)


def remember(model: model_maker.Model) -> dict[str, Any]:
    """Modell für Vorschau und Speichern bereithalten; auch für Teile, die woanders entstehen."""
    build_id = uuid.uuid4().hex
    _built[build_id] = model
    while len(_built) > _KEEP:
        _built.popitem(last=False)
    return {
        "id": build_id,
        "size": model.size,
        "volume_cm3": model.volume_cm3,
        "pieces": model.pieces,
        "triangles": model.triangles,
    }


def _get(build_id: str) -> model_maker.Model:
    model = _built.get(build_id)
    if model is None:
        raise _error(model_maker.ModelMakerError("expired"), 404)
    return model


@router.get("/build/{build_id}")
async def get_model(build_id: str, _=RequirePermissionIfAuthEnabled(Permission.LIBRARY_UPLOAD)) -> Response:
    return Response(_get(build_id).stl, media_type="model/stl")


@router.post("/build/{build_id}/save")
async def save_model(
    build_id: str,
    body: SaveRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(require_permission_if_auth_enabled(Permission.LIBRARY_UPLOAD)),
) -> dict[str, Any]:
    """Als STL in den Dateien ablegen – über denselben Weg wie ein normaler Upload."""
    from backend.app.api.routes.library import upload_file

    model = _get(build_id)
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", body.name)
    name = " ".join(name.split()).removesuffix(".stl").strip(" .") or "Modell"
    file = UploadFile(io.BytesIO(model.stl), filename=f"{name}.stl", size=len(model.stl))
    saved = await upload_file(
        file=file, folder_id=body.folder_id, generate_stl_thumbnails=True, db=db, current_user=current_user
    )
    return {"id": saved.id, "filename": saved.filename}
