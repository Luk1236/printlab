import hashlib
import hmac
import logging
import secrets
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.auth import check_printer_access, check_webhook_permission, verify_password
from backend.app.core.database import get_db
from backend.app.core.db_dialect import upsert_setting
from backend.app.models.api_key import APIKey
from backend.app.models.archive import PrintArchive
from backend.app.models.print_queue import PrintQueueItem
from backend.app.models.printer import Printer
from backend.app.models.settings import Settings
from backend.app.schemas.printer import HMSErrorResponse, hms_error_responses
from backend.app.services.fault_auto_ignore import fault_auto_ignore
from backend.app.services.print_confirmation import confirm_outcome_for_new_queue_item
from backend.app.services.printer_manager import printer_manager
from backend.app.services.queue_position import next_queue_position
from backend.app.services.secret_codec import decrypt_secret, encrypt_secret

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhook", tags=["webhook"])

# ----------------------------------------------------------------------------
# T8e-13: eingehende Webhook-Routen härten.
#
# Vorher: Authentifizierung ausschließlich statischer Bearer-Key; GET-Routen
# committen ``last_used`` bei jedem Lesen (get_api_key); stop/cancel gaben
# ``detail=str(e)`` an den Client; Nutzlastgröße unbegrenzt.
#
# Jetzt:
# - die Schlüsselauflösung läuft über ``_webhook_api_key`` — sie schreibt
#   ``last_used`` NICHT; nur POST-Routen (Zustellversucht) markieren es, das
#   End-of-Request-Commit von ``get_db`` persistiert die Markierung.
# - optionale HMAC-Signatur: sobald für den API-Key ein Geheimnis hinterlegt
#   ist (Settings-Zeile, per ``secret_codec`` verschlüsselt), ist eine
#   gültige ``X-PrintLab-Signature: sha256=<hex>`` PFLICHT; es ist nie
#   gesetzt → verhält sich wie vorher, eine mitgelieferte Signatur wird
#   aber trotzdem strikt geprüft. ``GET /webhook/signature-secret`` liefert
#   das Geheimnis an den Schlüsselinhaber (generiert es beim ersten Abruf).
# - Nutzlastgrenze 64 KB; ``detail`` bleibt generisch, der Grund steht im Log.
# ----------------------------------------------------------------------------

_SIGNATURE_HEADER = "X-PrintLab-Signature"
_TIMESTAMP_HEADER = "X-PrintLab-Timestamp"
_SIGNATURE_WINDOW_SECONDS = 300
_MAX_BODY_BYTES = 64 * 1024


def _secret_setting_key(api_key_id: int) -> str:
    return f"webhook_hmac_secret:{api_key_id}"


async def _load_webhook_secret(db: AsyncSession, api_key_id: int) -> str:
    row = (
        await db.execute(select(Settings).where(Settings.key == _secret_setting_key(api_key_id)))
    ).scalar_one_or_none()
    if row is None or not row.value:
        return ""
    return decrypt_secret(row.value)


async def _store_webhook_secret(db: AsyncSession, api_key_id: int, secret: str) -> None:
    await upsert_setting(db, Settings, _secret_setting_key(api_key_id), encrypt_secret(secret))


def _extract_api_key_value(
    authorization: str | None,
    x_api_key: str | None,
) -> str | None:
    """Header-Auswertung wie in ``get_api_key`` (Bearer oder X-API-Key)."""
    if x_api_key:
        return x_api_key
    if authorization and authorization.startswith("Bearer "):
        return authorization.replace("Bearer ", "", 1)
    return None


async def _webhook_api_key(
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> APIKey:
    """API-Key auflösen, OHNE ``last_used`` bei jedem Lesen zu schreiben.

    get_api_key committete den Schreibzugriff bei jedem Request — auch bei
    reinen Status-Lesen (T8e-13). Hier wird die Markierung nur von den
    POST-Routen über ``_mark_key_used`` gesetzt; der End-of-Request-Commit
    von ``get_db`` persistiert sie für die Zustellversuchs-Route.
    """
    api_key_value = _extract_api_key_value(authorization, x_api_key)
    if not api_key_value:
        raise HTTPException(
            status_code=401, detail="API key required. Provide 'X-API-Key' header or 'Authorization: Bearer <key>'"
        )

    # Pre-filter by key_prefix to avoid O(n) pbkdf2 hashes across all enabled keys.
    key_lookup = api_key_value[:8] if len(api_key_value) >= 8 else api_key_value
    result = await db.execute(
        select(APIKey).where(
            APIKey.enabled.is_(True),
            APIKey.key_prefix.like(
                key_lookup.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%",
                escape="\\",
            ),
        )
    )
    api_keys = result.scalars().all()

    for api_key in api_keys:
        if verify_password(api_key_value, api_key.key_hash):
            if api_key.expires_at:
                expires = api_key.expires_at
                if expires.tzinfo is None:
                    expires = expires.replace(tzinfo=timezone.utc)
                if expires < datetime.now(timezone.utc):
                    raise HTTPException(status_code=401, detail="API key has expired")
            return api_key

    raise HTTPException(status_code=401, detail="Invalid API key")


def _mark_key_used(api_key: APIKey) -> None:
    """Zustellversuch am Schlüssel markieren; get_db committet am Request-Ende."""
    api_key.last_used = datetime.now(timezone.utc)


def _verify_webhook_signature(raw: bytes, signature: str, timestamp: str, secret: str) -> None:
    """HMAC-SHA256 über ``timestamp.body`` — Replay-Fenster gegen Wiederholung.

    Erwartet ``X-PrintLab-Signature: sha256=<hex>`` und
    ``X-PrintLab-Timestamp`` als Unix-Sekunden; Abweichung über
    ``_SIGNATURE_WINDOW_SECONDS`` wird verworfen. Der Vergleich läuft
    konstant-zeit.
    """
    if not signature.startswith("sha256="):
        raise HTTPException(status_code=400, detail="Ungültiges Signaturformat; erwartet 'sha256=<hex>'.")
    try:
        stamp = int(timestamp)
    except ValueError:
        raise HTTPException(status_code=400, detail="Ungültiger Signatur-Zeitstempel.") from None
    if abs(time.time() - stamp) > _SIGNATURE_WINDOW_SECONDS:
        raise HTTPException(status_code=401, detail="Signatur-Zeitstempel liegt außerhalb des Fensters.")
    expected = hmac.new(secret.encode("utf-8"), f"{stamp}.".encode() + raw, hashlib.sha256).hexdigest()
    provided = signature[len("sha256=") :].strip().lower()
    if not hmac.compare_digest(expected, provided):
        raise HTTPException(status_code=401, detail="Ungültige Signatur für den API-Schlüssel.")


async def _enforce_webhook_signature(db: AsyncSession, api_key: APIKey, request: Request, *, required: bool) -> bytes:
    """Signatur prüfen und Rohkörper zurückgeben (Größe begrenzt).

    required=True (POST-Routen): mit hinterlegtem Geheimnis ist die Signatur
    Pflicht. required=False (Lesen): eine mitgelieferte Signatur wird
    trotzdem strikt geprüft.
    """
    raw = await request.body()
    if len(raw) > _MAX_BODY_BYTES:
        raise HTTPException(status_code=413, detail="Webhook-Payload zu groß (max. 64 KB).")
    signature = request.headers.get(_SIGNATURE_HEADER) or ""
    timestamp = request.headers.get(_TIMESTAMP_HEADER) or ""
    secret = await _load_webhook_secret(db, api_key.id)
    if not secret:
        if signature or timestamp:
            raise HTTPException(status_code=400, detail="Für diesen API-Schlüssel ist keine Signatur eingerichtet.")
        return raw
    if not signature or not timestamp:
        if required:
            raise HTTPException(status_code=401, detail="Signatur erforderlich (X-PrintLab-Signature + Timestamp).")
        return raw
    _verify_webhook_signature(raw, signature, timestamp, secret)
    return raw


@router.get("/signature-secret")
async def webhook_signature_secret(
    api_key: APIKey = Depends(_webhook_api_key),
    db: AsyncSession = Depends(get_db),
):
    """HMAC-Geheimnis des API-Schlüssels abholen oder erstmals erzeugen.

    Der Aufrufer ist per API-Schlüssel authentifiziert — er kann denselben
    Schlüssel ohnehin einsetzen, deshalb verlässt das Geheimnis den
    Schlüsselinhaber hier auf dessen eigenem Kanal. Nach dem ersten Abruf
    verlangt die Signaturprüfung (Pflicht) gültig signierte Requests.
    """
    secret = await _load_webhook_secret(db, api_key.id)
    if not secret:
        secret = secrets.token_urlsafe(32)
        await _store_webhook_secret(db, api_key.id, secret)
        logger.info("Webhook-HMAC-Geheimnis für API-Schlüssel %s erzeugt (Signaturpflicht aktiv)", api_key.key_prefix)
    return {"secret": secret, "header": _SIGNATURE_HEADER, "timestamp_header": _TIMESTAMP_HEADER}


# Request schemas
class QueueAddRequest(BaseModel):
    archive_id: int
    printer_id: int
    project_id: int | None = None
    scheduled_time: str | None = None  # ISO format datetime
    require_previous_success: bool = False
    auto_off_after: bool = False


class QueueAddResponse(BaseModel):
    id: int
    archive_id: int
    printer_id: int
    position: int
    status: str
    message: str


class PrinterStatusResponse(BaseModel):
    id: int
    name: str
    # The printer's own serial, so a client can tell printers apart by what
    # they report rather than by PrintLab's row id (#2919).
    serial_number: str
    connected: bool
    state: str | None
    current_print: str | None
    progress: float | None
    # Minutes, as the printer reports it. Kept for existing clients;
    # remaining_seconds is the same estimate in seconds, the unit the
    # notification pipeline uses (#2919).
    remaining_time: int | None
    remaining_seconds: int | None = None
    layer_num: int | None = None
    total_layers: int | None = None
    # Bambu's id for the running job. A new value marks a new print, even when
    # two prints of the same file run back to back between two polls. None
    # when the job has no id: Bambu reports "0" or "" for local prints (for
    # example one started on the printer), the same reading main.py uses.
    subtask_id: str | None = None
    # Live HMS faults, in the same shape as GET /printers/{id}/status. They
    # tell a filament runout apart from someone pressing pause.
    hms_errors: list[HMSErrorResponse] = []


class QueueStatusResponse(BaseModel):
    printer_id: int
    printer_name: str
    pending: int
    printing: int
    items: list[dict]


def _job_id(subtask_id) -> str | None:
    """The printer's job id as text, or None when the job has none.

    Stored as the printer sent it, so coerce: a numeric id would fail
    validation and turn a status poll into a 500.
    """
    if subtask_id is None:
        return None
    value = str(subtask_id).strip()
    return None if value in ("", "0") else value


# Webhook endpoints


@router.post("/queue/add", response_model=QueueAddResponse)
async def webhook_add_to_queue(
    data: QueueAddRequest,
    request: Request,
    api_key: APIKey = Depends(_webhook_api_key),
    db: AsyncSession = Depends(get_db),
):
    """Add a print to the queue via webhook.

    Requires 'can_queue' permission.
    """
    _mark_key_used(api_key)
    await _enforce_webhook_signature(db, api_key, request, required=True)
    await check_webhook_permission(db, api_key, "queue")
    check_printer_access(api_key, data.printer_id)

    # Verify archive exists
    result = await db.execute(select(PrintArchive).where(PrintArchive.id == data.archive_id))
    archive = result.scalar_one_or_none()
    if not archive:
        raise HTTPException(status_code=404, detail="Archive not found")

    # Verify printer exists
    result = await db.execute(select(Printer).where(Printer.id == data.printer_id))
    printer = result.scalar_one_or_none()
    if not printer:
        raise HTTPException(status_code=404, detail="Printer not found")

    # Append to the end of the queue: positions are one sequence across all
    # pending items, not one per printer (#3200).
    next_position = await next_queue_position(db)

    # Parse scheduled time if provided
    scheduled_time = None
    if data.scheduled_time:
        from datetime import datetime

        try:
            scheduled_time = datetime.fromisoformat(data.scheduled_time.replace("Z", "+00:00"))
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid scheduled_time format")

    # Create queue item
    queue_item = PrintQueueItem(
        printer_id=data.printer_id,
        archive_id=data.archive_id,
        project_id=data.project_id,
        position=next_position,
        scheduled_time=scheduled_time,
        require_previous_success=data.require_previous_success,
        auto_off_after=data.auto_off_after,
        # No dialog to pick this per job, so the install-wide default decides
        # whether the finished print asks for a verdict (#1898).
        confirm_outcome=await confirm_outcome_for_new_queue_item(db),
        # Attribute to the key's owner so the item shows up under `queue:read_own`
        # for the person whose key it is. Legacy keys predating per-user ownership
        # have no `user_id`, and those rows stay ownerless.
        created_by_id=api_key.user_id,
    )
    db.add(queue_item)
    await db.flush()
    await db.refresh(queue_item)

    return QueueAddResponse(
        id=queue_item.id,
        archive_id=queue_item.archive_id,
        printer_id=queue_item.printer_id,
        position=queue_item.position,
        status=queue_item.status,
        message=f"Added to queue at position {queue_item.position}",
    )


@router.post("/printer/{printer_id}/start")
async def webhook_start_print(
    printer_id: int,
    request: Request,
    api_key: APIKey = Depends(_webhook_api_key),
    db: AsyncSession = Depends(get_db),
):
    """Trigger the next manual-start queue item on a printer.

    Mirrors `POST /print-queue/{item_id}/start`: clears `manual_start` on
    the next pending item so the scheduler picks it up — which handles
    FTP upload, AMS mapping, and all print options (timelapse,
    bed_levelling, etc.) correctly via the queue's stored fields. The
    previous implementation called `printer_manager.start_print()`
    directly with `archive_id` as the filename arg and no print options,
    bypassing the upload step entirely and discarding the user's
    workflow choices — it 500'd before ever reaching the printer.

    Requires 'can_control_printer' permission.
    """
    _mark_key_used(api_key)
    await _enforce_webhook_signature(db, api_key, request, required=True)
    await check_webhook_permission(db, api_key, "control_printer")
    check_printer_access(api_key, printer_id)

    # Get printer
    result = await db.execute(select(Printer).where(Printer.id == printer_id))
    printer = result.scalar_one_or_none()
    if not printer:
        raise HTTPException(status_code=404, detail="Printer not found")

    # Get next pending queue item
    result = await db.execute(
        select(PrintQueueItem)
        .where(
            PrintQueueItem.printer_id == printer_id,
            PrintQueueItem.status == "pending",
        )
        .order_by(PrintQueueItem.position)
        .limit(1)
    )
    queue_item = result.scalar_one_or_none()
    if not queue_item:
        raise HTTPException(status_code=404, detail="No pending prints in queue")

    # Clear manual_start so the scheduler will dispatch. If the item was
    # already auto-dispatchable this is a no-op; the scheduler will still
    # pick it up on its next tick.
    queue_item.manual_start = False
    await db.commit()
    await db.refresh(queue_item)

    logger.info("Webhook started queue item %s on printer %s", queue_item.id, printer_id)
    return {"message": "Print started", "queue_item_id": queue_item.id}


@router.post("/printer/{printer_id}/stop")
async def webhook_stop_print(
    printer_id: int,
    request: Request,
    api_key: APIKey = Depends(_webhook_api_key),
    db: AsyncSession = Depends(get_db),
):
    """Stop the current print on a printer.

    Requires 'can_control_printer' permission.
    """
    _mark_key_used(api_key)
    await _enforce_webhook_signature(db, api_key, request, required=True)
    await check_webhook_permission(db, api_key, "control_printer")
    check_printer_access(api_key, printer_id)

    status = printer_manager.get_status(printer_id)
    # `printer_manager.get_status(...)` returns a ``PrinterState`` dataclass
    # (see backend/app/services/bambu_mqtt.py), not a dict — `.get(...)` on it
    # raises AttributeError and surfaces as a generic 500 (#1584).
    if not status or not status.connected:
        raise HTTPException(status_code=503, detail="Printer not connected")

    if status.state != "RUNNING":
        raise HTTPException(status_code=409, detail="No print in progress")

    try:
        sent = printer_manager.stop_print(printer_id)
    except Exception as e:
        # T8e-13: der Ausnahme-Text geht nicht an den Client (T5-06-Muster).
        logger.error("Failed to stop print via webhook: %s", e)
        raise HTTPException(status_code=500, detail="Failed to stop the print") from None
    if not sent:
        raise HTTPException(status_code=502, detail="Printer did not accept the stop command")

    return {"message": "Print stopped"}


@router.post("/printer/{printer_id}/cancel")
async def webhook_cancel_print(
    printer_id: int,
    request: Request,
    api_key: APIKey = Depends(_webhook_api_key),
    db: AsyncSession = Depends(get_db),
):
    """Cancel the current print on a printer.

    Requires 'can_control_printer' permission.
    """
    _mark_key_used(api_key)
    await _enforce_webhook_signature(db, api_key, request, required=True)
    await check_webhook_permission(db, api_key, "control_printer")
    check_printer_access(api_key, printer_id)

    status = printer_manager.get_status(printer_id)
    # Same dataclass-not-dict shape as stop_print above (#1584).
    if not status or not status.connected:
        raise HTTPException(status_code=503, detail="Printer not connected")

    if status.state not in ["RUNNING", "PAUSE"]:
        raise HTTPException(status_code=409, detail="No print to cancel")

    try:
        sent = printer_manager.stop_print(printer_id)
    except Exception as e:
        # T8e-13: der Ausnahme-Text geht nicht an den Client (T5-06-Muster).
        logger.error("Failed to cancel print via webhook: %s", e)
        raise HTTPException(status_code=500, detail="Failed to cancel the print") from None
    if not sent:
        raise HTTPException(status_code=502, detail="Printer did not accept the cancel command")

    return {"message": "Print cancelled"}


@router.get("/printer/{printer_id}/status", response_model=PrinterStatusResponse)
async def webhook_get_printer_status(
    printer_id: int,
    request: Request,
    api_key: APIKey = Depends(_webhook_api_key),
    db: AsyncSession = Depends(get_db),
):
    """Get status of a printer.

    Requires 'can_read_status' permission.
    """
    # Lesen: keine last_used-Markierung; eine mitgelieferte Signatur wird
    # trotzdem geprüft (Pflicht besteht nur für POST-Routen).
    await _enforce_webhook_signature(db, api_key, request, required=False)
    await check_webhook_permission(db, api_key, "read_status")
    check_printer_access(api_key, printer_id)

    # Get printer
    result = await db.execute(select(Printer).where(Printer.id == printer_id))
    printer = result.scalar_one_or_none()
    if not printer:
        raise HTTPException(status_code=404, detail="Printer not found")

    status = printer_manager.get_status(printer_id)

    # `printer_manager.get_status(...)` returns a ``PrinterState`` dataclass —
    # attribute access, not dict lookup. The previous `.get(...)` calls raised
    # AttributeError and surfaced as a generic 500 for any printer that
    # actually had a status row (#1584).
    if status is None:
        return PrinterStatusResponse(
            id=printer.id,
            name=printer.name,
            serial_number=printer.serial_number,
            connected=False,
            state=None,
            current_print=None,
            progress=None,
            remaining_time=None,
        )
    return PrinterStatusResponse(
        id=printer.id,
        name=printer.name,
        serial_number=printer.serial_number,
        connected=status.connected,
        state=status.state,
        current_print=status.current_print,
        progress=status.progress,
        remaining_time=status.remaining_time,
        remaining_seconds=status.remaining_time * 60 if status.remaining_time is not None else None,
        layer_num=status.layer_num,
        total_layers=status.total_layers,
        subtask_id=_job_id(status.subtask_id),
        hms_errors=hms_error_responses(status.hms_errors, fault_auto_ignore.suppressed(printer_id, status)),
    )


@router.get("/queue", response_model=list[QueueStatusResponse])
async def webhook_get_queue_status(
    request: Request,
    printer_id: int | None = None,
    api_key: APIKey = Depends(_webhook_api_key),
    db: AsyncSession = Depends(get_db),
):
    """Get queue status for all printers or a specific printer.

    Requires 'can_read_status' permission.
    """
    await _enforce_webhook_signature(db, api_key, request, required=False)
    await check_webhook_permission(db, api_key, "read_status")

    # Get printers
    if printer_id:
        check_printer_access(api_key, printer_id)
        result = await db.execute(select(Printer).where(Printer.id == printer_id))
        printers = result.scalars().all()
    else:
        result = await db.execute(select(Printer))
        printers = result.scalars().all()
        # Filter by allowed printers if limited
        if api_key.printer_ids is not None:
            printers = [p for p in printers if p.id in api_key.printer_ids]

    response = []
    for printer in printers:
        # Get queue items
        result = await db.execute(
            select(PrintQueueItem)
            .where(
                PrintQueueItem.printer_id == printer.id,
                PrintQueueItem.status.in_(["pending", "printing"]),
            )
            .order_by(PrintQueueItem.position)
        )
        items = result.scalars().all()

        pending_count = sum(1 for i in items if i.status == "pending")
        printing_count = sum(1 for i in items if i.status == "printing")

        response.append(
            QueueStatusResponse(
                printer_id=printer.id,
                printer_name=printer.name,
                pending=pending_count,
                printing=printing_count,
                items=[
                    {
                        "id": item.id,
                        "archive_id": item.archive_id,
                        "position": item.position,
                        "status": item.status,
                    }
                    for item in items
                ],
            )
        )

    return response
