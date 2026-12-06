"""API-Endpunkte fuer FIDO2 / WebAuthn Passkeys."""

import os
from datetime import timedelta
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.api.routes.auth import LoginResponse, _user_to_response
from backend.app.core.auth import (
    create_access_token,
    get_current_active_user,
    resolve_session_max_minutes,
)
from backend.app.core.database import get_db
from backend.app.models.user import User
from backend.app.services import webauthn_service

router = APIRouter(prefix="/auth/passkeys", tags=["passkeys"])


def _allowed_origins() -> set[str]:
    raw = os.getenv("PRINTLAB_WEBAUTHN_ORIGINS", "")
    return {o.strip().rstrip("/") for o in raw.split(",") if o.strip()}


def _request_rp_id_and_origin(request: Request) -> tuple[str, str]:
    """Ermittelt RP-ID und erwartete Origin.

    Die Origin muss immer mitkommen. Ist PRINTLAB_WEBAUTHN_ORIGINS gesetzt, gilt nur diese Liste,
    sonst muss der Host der Origin zum Host der Anfrage passen (kein fremder Ursprung hinter einem Proxy).
    """
    origin = (request.headers.get("origin") or "").rstrip("/")
    parsed = urlparse(origin)
    if not origin or parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Passkeys require an Origin header")
    allowed = _allowed_origins()
    if allowed:
        if origin not in allowed:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Origin not allowed for passkeys")
    elif parsed.hostname != (request.url.hostname or ""):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Origin does not match host")
    return parsed.hostname, origin


class RegisterOptionsRequest(BaseModel):
    label: str | None = Field(default="Passkey", max_length=80)


class RegisterVerifyRequest(BaseModel):
    credential_id: str
    client_data_json: str
    attestation_object: str | None = None
    public_key_spki: str | None = None
    label: str = Field(default="Passkey", max_length=80)
    transports: list[str] | None = None


class LoginOptionsRequest(BaseModel):
    username: str | None = None


class LoginVerifyRequest(BaseModel):
    credential_id: str
    authenticator_data: str
    client_data_json: str
    signature: str


@router.get("")
async def list_passkeys(current_user: User = Depends(get_current_active_user)):
    """Listet alle registrierten Passkeys des angemeldeten Benutzers."""
    return {"passkeys": webauthn_service.list_user_passkeys(current_user.id)}


@router.post("/register/options")
async def register_passkey_options(
    request: Request,
    _body: RegisterOptionsRequest | None = None,
    current_user: User = Depends(get_current_active_user),
):
    rp_id, _ = _request_rp_id_and_origin(request)
    return webauthn_service.create_registration_options(
        user_id=current_user.id,
        username=current_user.username,
        rp_id=rp_id,
    )


@router.post("/register/verify")
async def register_passkey_verify(
    body: RegisterVerifyRequest,
    request: Request,
    current_user: User = Depends(get_current_active_user),
):
    _, origin = _request_rp_id_and_origin(request)
    try:
        saved = webauthn_service.verify_registration(
            user_id=current_user.id,
            credential_id=body.credential_id,
            client_data_json_b64=body.client_data_json,
            attestation_object_b64=body.attestation_object,
            public_key_spki_b64=body.public_key_spki,
            label=body.label,
            transports=body.transports,
            expected_origin=origin,
        )
        return {"status": "ok", "passkey": saved}
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete("/{credential_id}")
async def delete_passkey(
    credential_id: str,
    current_user: User = Depends(get_current_active_user),
):
    removed = webauthn_service.delete_user_passkey(current_user.id, credential_id)
    if not removed:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Passkey not found")
    return {"status": "deleted", "credential_id": credential_id}


@router.post("/login/options")
async def login_passkey_options(
    request: Request,
    body: LoginOptionsRequest | None = None,
    db: AsyncSession = Depends(get_db),
):
    rp_id, _ = _request_rp_id_and_origin(request)
    user_id = None
    username = body.username.strip() if body and body.username else None
    if username:
        res = await db.execute(select(User).where(User.username == username, User.is_active == True))  # noqa: E712
        user = res.scalar_one_or_none()
        if user is not None:
            user_id = user.id
    return webauthn_service.create_authentication_options(rp_id=rp_id, username=username, user_id=user_id)


@router.post("/login/verify", response_model=LoginResponse)
async def login_passkey_verify(
    body: LoginVerifyRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    _, origin = _request_rp_id_and_origin(request)
    try:
        user_id = webauthn_service.verify_authentication(
            credential_id=body.credential_id,
            authenticator_data_b64=body.authenticator_data,
            client_data_json_b64=body.client_data_json,
            signature_b64=body.signature,
            expected_origin=origin,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc

    res = await db.execute(select(User).where(User.id == user_id, User.is_active == True))  # noqa: E712
    user = res.scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User inactive or not found")

    access_token_expires = timedelta(minutes=await resolve_session_max_minutes(db))
    access_token = create_access_token(data={"sub": user.username}, expires_delta=access_token_expires)
    return LoginResponse(
        access_token=access_token,
        token_type="bearer",
        user=_user_to_response(user),
    )
