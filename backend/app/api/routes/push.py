"""Browser-Meldungen: Schlüssel, Abo und Testversand.

Angemeldete Benutzer abonnieren ihr Gerät; die Meldungen selbst sind betriebsweit (wie die vorhandenen
Meldungswege). Alle Routen verlangen dieselbe Anmeldung wie die übrigen Einstellungen (``require_auth_if_enabled``);
der veröffentlichte VAPID-Schlüssel selbst ist kein Geheimnis.
"""

from __future__ import annotations

import base64
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.auth import require_auth_if_enabled
from backend.app.core.database import get_db
from backend.app.models.push_subscription import PushSubscription
from backend.app.models.settings import Settings
from backend.app.services import web_push

router = APIRouter(prefix="/push", tags=["push"])

# Ratenlimite nach dem Vorbild der Kontaktstellen-Routen
# (notification_templates-/quote-Testversand): je Anrufer, in-memory, kleine
# Fenster — der Testversand wartet sonst inline auf jeden Abo-Endpunkt
# (10-s-Timeout / Abo) und ist ohne Limite ein Kanalflut-Vektor (T8e-06).
TEST_LIMIT = 3
TEST_WINDOW_SECONDS = 60
_test_times: dict[str, deque[float]] = defaultdict(deque)


def _caller_key(request: Request, current_user) -> str:
    if current_user is not None:
        return f"user:{current_user.id}"
    client = request.client
    return f"ip:{client.host if client else 'unknown'}"


def _check_rate_limit(key: str) -> None:
    times = _test_times[key]
    cutoff = time.monotonic() - TEST_WINDOW_SECONDS
    while times and times[0] < cutoff:
        times.popleft()
    if len(times) >= TEST_LIMIT:
        raise HTTPException(status_code=429, detail="Zu viele Testversendungen; versuche es gleich nochmal.")
    times.append(time.monotonic())


class SubscriptionKeys(BaseModel):
    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=10, max_length=100)


class SubscribeRequest(BaseModel):
    endpoint: str = Field(min_length=10, max_length=500)
    keys: SubscriptionKeys


class UnsubscribeRequest(BaseModel):
    endpoint: str = Field(min_length=10, max_length=500)


def _decode_key(value: str, length: int) -> None:
    try:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except Exception:
        raise HTTPException(400, "Ungültiger Abo-Schlüssel.") from None
    if len(raw) != length:
        raise HTTPException(400, "Ungültiger Abo-Schlüssel.")


@router.get("/key")
async def push_key(db: AsyncSession = Depends(get_db), _current_user=Depends(require_auth_if_enabled)):
    """Öffentlicher VAPID-Schlüssel für ``pushManager.subscribe``.

    Der Schlüssel selbst ist kein Geheimnis, die Route hängt aber wie alle anderen an der Anmeldung — die
    Einrichtung passiert ohnehin in den Einstellungen.
    """
    _, public = await web_push.ensure_keys(db)
    return {"public_key": public}


@router.post("/subscribe")
async def subscribe(
    payload: SubscribeRequest,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_auth_if_enabled),
):
    """Abo anlegen oder auffrischen (der Browser liefert beim erneuten Abonnieren denselben Endpunkt)."""
    # T8e-06: der Endpunkt ist POST-Ziel für verschlüsselte Pushes — er
    # passiert denselben URL-Guard wie jedes andere benutzerkonfigurierte
    # Meldungsziel (Schemata, numerische IP-Kodierungen, Metadaten-Endpunkte).
    try:
        web_push.assert_safe_push_endpoint(payload.endpoint)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    _decode_key(payload.keys.p256dh, 65)
    _decode_key(payload.keys.auth, 16)

    existing = (
        await db.execute(select(PushSubscription).where(PushSubscription.endpoint == payload.endpoint))
    ).scalar_one_or_none()
    if existing is None:
        existing = PushSubscription(endpoint=payload.endpoint, p256dh=payload.keys.p256dh, auth=payload.keys.auth)
        db.add(existing)
    else:
        existing.p256dh = payload.keys.p256dh
        existing.auth = payload.keys.auth
        existing.failure_count = 0
        existing.last_error = None
    if current_user is not None:
        existing.user_id = current_user.id
    await db.commit()
    return {"ok": True}


@router.post("/unsubscribe")
async def unsubscribe(
    payload: UnsubscribeRequest,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_auth_if_enabled),
):
    """Abo entfernen. Ohne Anmeldung (auth aus) darf jedes Gerät sein Abo abmelden."""
    conditions = [PushSubscription.endpoint == payload.endpoint]
    if current_user is not None and not current_user.is_admin:
        conditions.append(PushSubscription.user_id == current_user.id)
    await db.execute(delete(PushSubscription).where(*conditions))
    await db.commit()
    return {"ok": True}


@router.post("/test")
async def test_push(
    request: Request,
    current_user=Depends(require_auth_if_enabled),
):
    """Testmeldung an die eigenen Abos; ohne Anmeldung an alle."""
    _check_rate_limit(_caller_key(request, current_user))
    sent, failed = await web_push.test_delivery(current_user.id if current_user is not None else None)
    return {"sent": sent, "failed": failed}


@router.get("/status")
async def push_status(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_auth_if_enabled),
):
    """Wie viele Abos dieses Benutzerkonto hat (für die Karte in den Einstellungen)."""
    query = select(PushSubscription)
    if current_user is not None:
        query = query.where(PushSubscription.user_id == current_user.id)
    subscriptions = list((await db.execute(query)).scalars().all())
    configured = (
        await db.execute(select(Settings).where(Settings.key == web_push.PRIVATE_KEY_SETTING))
    ).scalar_one_or_none() is not None
    return {
        "subscriptions": len(subscriptions),
        "last_success_at": max((sub.last_success_at for sub in subscriptions if sub.last_success_at), default=None),
        "configured": configured,
    }
