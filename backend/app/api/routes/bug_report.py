"""Bug report endpoint for submitting user bug reports to GitHub."""

import logging
import re

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from backend.app.api.routes.support import (
    _apply_log_level,
    _collect_support_info,
    _get_debug_setting,
    _get_recent_sanitized_logs,
    _set_debug_setting,
)
from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.database import async_session
from backend.app.core.permissions import Permission
from backend.app.models.user import User
from backend.app.services.bug_report import submit_report
from backend.app.services.printer_manager import printer_manager

router = APIRouter(prefix="/bug-report", tags=["bug-report"])
logger = logging.getLogger(__name__)

# T8e-12: Nutzlastgrenzen. Der Report geht unkomprimiert als JSON ans Relay
# (60-s-Timeout) — ohne Grenzen war das ein Beliebig-groß-POST auf ein
# fremdes System. Grenzen sind grob gewählt: Beschreibung fließt als
# GitHub-Issue-Körper, Logs als Support-Paket, Screenshot ≤ MAX_BUG_SCREENSHOT_BYTES.
MAX_DESCRIPTION_CHARS = 10_000
MAX_DEBUG_LOG_CHARS = 200_000
MAX_BUG_SCREENSHOT_BYTES = 20 * 1024 * 1024

# Je Anrufer (IP) statt prozessglobal (T8e-12): der Service-Limiter bleibt
# als installweite Rückfallebene bestehen; hier begrenzt die Routengruppe
# zusätzlich je Quell-IP, auch wenn Auth aus ist.
_SUBMIT_LIMIT = 5
_SUBMIT_WINDOW_SECONDS = 3600
_submit_times: dict[str, float] = {}
_SUBMIT_KEYS: list[tuple[str, float]] = []


def _check_ip_rate_limit(key: str) -> None:
    import time

    now = time.monotonic()
    keys = [(k, t) for k, t in _SUBMIT_KEYS if now - t < _SUBMIT_WINDOW_SECONDS]
    _SUBMIT_KEYS[:] = keys
    recent = sum(1 for k, _ in keys if k == key)
    if recent >= _SUBMIT_LIMIT:
        raise HTTPException(status_code=429, detail="Zu viele Fehlerberichte; bitte später erneut versuchen.")
    _SUBMIT_KEYS.append((key, now))


class BugReportRequest(BaseModel):
    description: str = Field(max_length=MAX_DESCRIPTION_CHARS)
    email: str | None = Field(default=None, max_length=320)
    screenshot_base64: str | None = Field(default=None, max_length=40_000_000)
    include_support_info: bool = True
    debug_logs: str | None = Field(default=None, max_length=MAX_DEBUG_LOG_CHARS)


class BugReportResponse(BaseModel):
    success: bool
    message: str
    issue_url: str | None = None
    issue_number: int | None = None


class StartLoggingResponse(BaseModel):
    started: bool
    was_debug: bool


class StopLoggingResponse(BaseModel):
    logs: str


@router.post("/start-logging", response_model=StartLoggingResponse)
async def start_logging(
    _: User | None = RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
):
    """Enable debug logging and push all printers for fresh data."""
    async with async_session() as db:
        was_debug, _ = await _get_debug_setting(db)

    if not was_debug:
        async with async_session() as db:
            await _set_debug_setting(db, True)
        _apply_log_level(True)
        logger.info("Bug report: enabled debug logging")

    for printer_id in list(printer_manager._clients.keys()):
        try:
            printer_manager.request_status_update(printer_id)
        except Exception:
            logger.debug("Failed to push_all for printer %s", printer_id)

    return StartLoggingResponse(started=True, was_debug=was_debug)


@router.post("/stop-logging", response_model=StopLoggingResponse)
async def stop_logging(
    was_debug: bool = Query(default=False),
    _: User | None = RequirePermissionIfAuthEnabled(Permission.SETTINGS_READ),
):
    """Collect logs and restore previous log level."""
    logs = await _get_recent_sanitized_logs()

    if not was_debug:
        async with async_session() as db:
            await _set_debug_setting(db, False)
        _apply_log_level(False)
        logger.info("Bug report: restored normal logging")

    return StopLoggingResponse(logs=logs)


@router.get("/status")
async def bug_report_status(
    _: User | None = RequirePermissionIfAuthEnabled(Permission.SETTINGS_READ),
):
    """Ob Fehlerberichte eingerichtet sind (BUG_REPORT_RELAY_URL); sonst blendet die UI den Knopf aus."""
    from backend.app.core.config import BUG_REPORT_RELAY_URL

    return {"enabled": bool(BUG_REPORT_RELAY_URL)}


@router.post("/submit", response_model=BugReportResponse)
async def submit_bug_report(
    report: BugReportRequest,
    request: Request,
    _: User | None = RequirePermissionIfAuthEnabled(Permission.SETTINGS_READ),
):
    """Submit a bug report. Requires auth when authentication is enabled."""
    client = request.client
    _check_ip_rate_limit(f"ip:{client.host if client else 'unknown'}")

    # Screenshot-Größe prüfen: max. 20 MB dekodiert (T8e-12).
    if report.screenshot_base64:
        try:
            decoded = re.sub(r"^data:image/[a-zA-Z+]+;base64,", "", report.screenshot_base64)
            screenshot_bytes = len(decoded) * 3 // 4 - decoded.count("=", -2)
        except Exception:
            screenshot_bytes = None
        if screenshot_bytes is None or screenshot_bytes > MAX_BUG_SCREENSHOT_BYTES:
            raise HTTPException(status_code=413, detail="Screenshot ist zu groß (max. 20 MB).")

    support_info = None
    if report.include_support_info:
        try:
            support_info = await _collect_support_info()
            if report.debug_logs:
                support_info["recent_logs"] = report.debug_logs
        except Exception:
            logger.exception("Failed to collect support info for bug report")

    result = await submit_report(
        description=report.description,
        reporter_email=report.email,
        screenshot_base64=report.screenshot_base64,
        support_info=support_info,
    )
    return BugReportResponse(**result)
