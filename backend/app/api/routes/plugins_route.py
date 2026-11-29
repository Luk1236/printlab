"""API-Endpunkte für Plugin-/Lifecycle-Hooks und sichere MCP-Entwürfe (E6/E5)."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.permissions import Permission
from backend.app.services import plugin_hooks

router = APIRouter(prefix="/plugins", tags=["plugins"])


class HookCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    event: str = Field(..., min_length=1, max_length=80)
    url: str = Field(..., min_length=1, max_length=500)
    enabled: bool = True
    secret_header: str = Field("", max_length=300)


class HookDispatchRequest(BaseModel):
    event: str = Field(..., min_length=1, max_length=80)
    payload: dict[str, Any] = Field(default_factory=dict)


class ProposalCreateRequest(BaseModel):
    kind: str = Field(..., min_length=1, max_length=60)
    title: str = Field(..., min_length=1, max_length=160)
    details: dict[str, Any] = Field(default_factory=dict)
    source: str = Field("mcp", max_length=40)


class ProposalResolveRequest(BaseModel):
    status: Literal["approved", "dismissed"]


@router.get("/events")
async def list_lifecycle_events(
    _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_READ),
) -> dict[str, Any]:
    return {"events": list(plugin_hooks.LIFECYCLE_EVENTS)}


@router.get("/hooks")
async def list_hooks(
    _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
) -> dict[str, Any]:
    hooks = plugin_hooks.list_hooks()
    return {"hooks": hooks, "count": len(hooks)}


@router.post("/hooks")
async def create_hook(
    body: HookCreateRequest,
    _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
) -> dict[str, Any]:
    try:
        hook = plugin_hooks.add_hook(
            name=body.name,
            event=body.event,
            url=body.url,
            enabled=body.enabled,
            secret_header=body.secret_header,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"hook": hook}


@router.delete("/hooks/{hook_id}")
async def remove_hook(
    hook_id: str,
    _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
) -> dict[str, Any]:
    if not plugin_hooks.delete_hook(hook_id):
        raise HTTPException(404, "Hook nicht gefunden.")
    return {"deleted": True, "id": hook_id}


@router.post("/hooks/dispatch")
async def trigger_hook_dispatch(
    body: HookDispatchRequest,
    _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
) -> dict[str, Any]:
    try:
        return await plugin_hooks.dispatch_event(body.event, body.payload)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/proposals")
async def list_proposals(
    status: str | None = None,
    _=RequirePermissionIfAuthEnabled(Permission.QUEUE_READ),
) -> dict[str, Any]:
    proposals = plugin_hooks.list_proposals(status=status)
    return {"proposals": proposals, "count": len(proposals)}


@router.post("/proposals")
async def create_proposal(
    body: ProposalCreateRequest,
    _=RequirePermissionIfAuthEnabled(Permission.QUEUE_READ),
) -> dict[str, Any]:
    try:
        proposal = plugin_hooks.create_proposal(
            kind=body.kind,
            title=body.title,
            details=body.details,
            source=body.source,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"proposal": proposal}


@router.post("/proposals/{proposal_id}/resolve")
async def resolve_proposal(
    proposal_id: str,
    body: ProposalResolveRequest,
    _=RequirePermissionIfAuthEnabled(Permission.QUEUE_UPDATE_ALL),
) -> dict[str, Any]:
    resolved = plugin_hooks.resolve_proposal(proposal_id, body.status)
    if resolved is None:
        raise HTTPException(404, "Entwurf nicht gefunden.")
    return {"proposal": resolved}
