"""Archiv: Medien vom Drucker und Zeitraffer.

Ausgelagert aus ``archives.py``; die Routen hängen unverändert am selben Router.
"""

import asyncio
import logging
import re as _re
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.api.routes.archive_helpers import _ensure_archive_visible, _safe_filename
from backend.app.core import database
from backend.app.core.auth import (
    RequirePermissionIfAuthEnabled,
    check_printer_access,
    current_api_key_if_present,
    probe_permissions_if_auth_enabled,
    require_media_token_ownership,
    require_ownership_permission,
)
from backend.app.core.config import settings
from backend.app.core.database import get_db
from backend.app.core.permissions import Permission
from backend.app.models.api_key import APIKey
from backend.app.models.archive import PrintArchive
from backend.app.models.printer import Printer
from backend.app.models.user import User
from backend.app.services.archive import ArchiveService
from backend.app.services.bambu_ftp import ftps_handshake_blocked, list_files_result_async
from backend.app.services.filament_requirements import annotate_rack_groups  # noqa: F401
from backend.app.services.printer_media import VIDEO_SUFFIXES, match_ipcam_chunks
from backend.app.utils.http import build_content_disposition, download_error_response, safe_download_filename
from backend.app.utils.upload_limits import (
    MAX_AUDIO_UPLOAD_BYTES,
    max_upload_bytes,
    read_upload_limited,
)

logger = logging.getLogger("backend.app.api.routes.archives")
router = APIRouter()


_PRINTER_MEDIA_LIST_TIMEOUT_SECONDS = 8.0


_TIMELAPSE_FILENAME_TS_RE = _re.compile(r"(\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2})")


_DEFAULT_TIMELAPSE_OFFSETS_HOURS: tuple[int, ...] = (0, 8, -8, 7, -7, 1, -1)


_DEFAULT_TIMELAPSE_TOLERANCE = timedelta(hours=4)


_DEFAULT_TIMELAPSE_AMBIGUITY_MARGIN = timedelta(minutes=15)


def _match_timelapse_by_timestamp(
    video_files: list[dict],
    archive_start: datetime | None,
    *,
    tolerance: timedelta = _DEFAULT_TIMELAPSE_TOLERANCE,
    ambiguity_margin: timedelta = _DEFAULT_TIMELAPSE_AMBIGUITY_MARGIN,
    offsets_hours: tuple[int, ...] = _DEFAULT_TIMELAPSE_OFFSETS_HOURS,
) -> tuple[dict | None, timedelta | None]:
    """Pick the timelapse whose filename timestamp best matches the print start time.

    Bambu timelapse filenames embed the printer-local START time (e.g.
    "video_2026-05-08_09-41-29.mp4"). The printer's clock may be offset from the
    server's — especially in LAN-Only mode where NTP is unreachable — so we try a
    small set of common UTC offsets and keep the (video, offset) pair with the
    smallest absolute distance from archive_start. We deliberately do NOT consider
    archive_end here: the filename is start time, not end time, so comparing it to
    completion is not a real signal (Strategy 3 handles end via file mtime).

    Because the offset list densely covers a wide span, an unrelated video's
    filename can coincidentally land near a later print's start at some offset.
    To avoid that false positive, we require the best (video, offset) pair to
    beat the next-best pair *from a different video* by at least `ambiguity_margin`.
    When the top two candidates from different videos are too close to call,
    we return None and let the caller fall back to manual selection.
    """
    if archive_start is None:
        return None, None

    # (diff, video) for every (video, offset) pair within tolerance.
    candidates: list[tuple[timedelta, dict]] = []

    for f in video_files:
        fname = f.get("name", "")
        m = _TIMELAPSE_FILENAME_TS_RE.search(fname)
        if not m:
            continue
        try:
            file_time = datetime.strptime(m.group(1), "%Y-%m-%d_%H-%M-%S")
        except ValueError:
            continue

        for hour_offset in offsets_hours:
            adjusted = file_time - timedelta(hours=hour_offset)
            diff = abs(adjusted - archive_start)
            if diff <= tolerance:
                candidates.append((diff, f))

    if not candidates:
        return None, None

    candidates.sort(key=lambda c: c[0])
    best_diff, best_video = candidates[0]
    best_name = best_video.get("name")

    for diff, video in candidates[1:]:
        if video.get("name") != best_name and (diff - best_diff) < ambiguity_margin:
            # Another video matches almost as well — refuse to auto-pick.
            return None, None

    return best_video, best_diff


async def _claimed_timelapse_stems(db, printer_id: int | None, exclude_archive_id: int) -> set[str]:
    """Video filenames already attached to another archive of this printer (#2704).

    Lets the baseline diff drop a previous print's late-landing video from the
    candidate list without ordering the candidates — ordering could only be done
    on mtime or the filename timestamp, and both come from a clock the printer
    can't sync in LAN-only mode. ``attach_timelapse`` stores the video under the
    printer's own filename and the MP4 conversion keeps the stem, so the stem of
    ``timelapse_path`` is what was claimed.
    """
    if printer_id is None:
        return set()
    rows = await db.execute(
        select(PrintArchive.timelapse_path).where(
            PrintArchive.printer_id == printer_id,
            PrintArchive.id != exclude_archive_id,
            PrintArchive.timelapse_path.is_not(None),
        )
    )
    return {Path(p).stem for p in rows.scalars().all() if p}


@router.get("/{archive_id}/printer-media")
async def get_archive_printer_media(
    archive_id: int,
    auth_result: tuple[User | None, bool] = Depends(
        require_ownership_permission(
            Permission.ARCHIVES_READ_ALL,
            Permission.ARCHIVES_READ_OWN,
        )
    ),
    can_list_printer_files: bool = Depends(probe_permissions_if_auth_enabled(Permission.PRINTERS_FILES)),
    api_key: APIKey | None = Depends(current_api_key_if_present),
):
    """Find downloadable timelapse and `/ipcam` files for one print.

    Local attached timelapses are returned without touching the printer.
    Printer directories are listed only when the caller also has
    ``printers:files``; otherwise the local result is returned with a warning.
    Files are downloaded only after the user explicitly selects them in the UI.
    """

    user, can_read_all = auth_result
    async with database.async_session() as db:
        archive = _ensure_archive_visible(await ArchiveService(db).get_archive(archive_id), user, can_read_all)
        printer = None
        claimed_timelapse_stems: set[str] = set()
        if archive.printer_id is not None:
            printer = (await db.execute(select(Printer).where(Printer.id == archive.printer_id))).scalar_one_or_none()
            if printer is not None and archive.timelapse_path is None:
                claimed_timelapse_stems = await _claimed_timelapse_stems(db, archive.printer_id, archive_id)

    local_timelapse = None
    if archive.timelapse_path:
        local_path = settings.base_dir / archive.timelapse_path
        if await asyncio.to_thread(local_path.is_file):
            local_timelapse = {
                "name": local_path.name,
                "size": (await asyncio.to_thread(local_path.stat)).st_size,
            }

    response = {
        "archive_id": archive.id,
        "printer_id": archive.printer_id,
        "local_timelapse": local_timelapse,
        "remote_files": [],
        "warnings": [],
    }
    if archive.printer_id is None or archive.started_at is None:
        return response
    if not can_list_printer_files:
        response["warnings"].append("printer_files_forbidden")
        return response

    if printer is None:
        response["warnings"].append("printer_missing")
        return response
    if api_key is not None:
        check_printer_access(api_key, printer.id)

    if ftps_handshake_blocked(printer.ip_address):
        if local_timelapse is None:
            response["warnings"].append("timelapse_unavailable")
        response["warnings"].append("ipcam_unavailable")
        return response

    remote_files: list[dict] = []

    # If no copy was attached to the archive, offer the matching printer-side
    # timelapse without mutating the archive or deleting anything from the SD.
    if local_timelapse is None:
        videos: list[dict] = []
        any_timelapse_directory_available = False
        for timelapse_dir in ("/timelapse", "/timelapse/video", "/record", "/recording"):
            if ftps_handshake_blocked(printer.ip_address):
                break
            listing = await list_files_result_async(
                printer.ip_address,
                printer.access_code,
                timelapse_dir,
                timeout=_PRINTER_MEDIA_LIST_TIMEOUT_SECONDS,
                printer_model=printer.model,
            )
            any_timelapse_directory_available |= listing.available
            candidates = [
                file
                for file in listing.files
                if not file.get("is_directory") and str(file.get("name") or "").lower().endswith(VIDEO_SUFFIXES)
            ]
            if candidates:
                videos = candidates
                break
        if not any_timelapse_directory_available:
            response["warnings"].append("timelapse_unavailable")
        if videos:
            baseline = set(archive.timelapse_baseline or [])
            eligible = [
                file
                for file in videos
                if str(file.get("name") or "") not in baseline
                and Path(str(file.get("name") or "")).stem not in claimed_timelapse_stems
            ]
            if archive.timelapse_baseline is not None:
                candidate = eligible[0] if len(eligible) == 1 else None
            else:
                candidate, _ = _match_timelapse_by_timestamp(eligible, archive.started_at)
            if candidate is not None:
                remote_files.append(
                    {
                        "name": candidate.get("name"),
                        "path": candidate.get("path"),
                        "size": candidate.get("size") or 0,
                        "mtime": candidate.get("mtime"),
                        "kind": "timelapse",
                    }
                )

    if ftps_handshake_blocked(printer.ip_address):
        response["warnings"].append("ipcam_unavailable")
        response["remote_files"] = remote_files
        return response

    ipcam_listing = await list_files_result_async(
        printer.ip_address,
        printer.access_code,
        "/ipcam",
        timeout=_PRINTER_MEDIA_LIST_TIMEOUT_SECONDS,
        printer_model=printer.model,
    )
    if ipcam_listing.available:
        for file in match_ipcam_chunks(ipcam_listing.files, archive.started_at, archive.completed_at):
            remote_files.append(
                {
                    "name": file.get("name"),
                    "path": file.get("path") or f"/ipcam/{file.get('name')}",
                    "size": file.get("size") or 0,
                    "mtime": file.get("mtime"),
                    "kind": "ipcam",
                }
            )
    else:
        response["warnings"].append("ipcam_unavailable")

    response["remote_files"] = remote_files
    return response


@router.post("/{archive_id}/media-download-token")
async def create_archive_media_download_token(
    archive_id: int,
    auth_result: tuple[User | None, bool] = Depends(
        require_ownership_permission(Permission.ARCHIVES_READ_ALL, Permission.ARCHIVES_READ_OWN)
    ),
):
    """Mint a single-use token bound to an archive's attached timelapse."""

    from backend.app.core.auth import create_slicer_download_token

    user, can_read_all = auth_result
    async with database.async_session() as db:
        archive = _ensure_archive_visible(await ArchiveService(db).get_archive(archive_id), user, can_read_all)
    if not archive.timelapse_path:
        raise HTTPException(404, "Timelapse not found")
    timelapse_path = settings.base_dir / archive.timelapse_path
    if not await asyncio.to_thread(timelapse_path.is_file):
        raise HTTPException(404, "Timelapse file not found")
    return {
        "token": await create_slicer_download_token("archive-timelapse", archive_id),
        "filename": timelapse_path.name,
    }


@router.get("/{archive_id}/media/dl/{token}/{filename}")
async def download_archive_media_with_token(
    archive_id: int,
    token: str,
    filename: str,
):
    """Consume a resource-bound token and stream an attached timelapse."""

    from backend.app.core.auth import verify_slicer_download_token

    if not await verify_slicer_download_token(token, "archive-timelapse", archive_id):
        return download_error_response(403, "This download link has already been used or has expired.")
    async with database.async_session() as db:
        archive = await ArchiveService(db).get_archive(archive_id)
    if not archive or not archive.timelapse_path:
        return download_error_response(404, "This print has no attached timelapse.")
    timelapse_path = settings.base_dir / archive.timelapse_path
    if not await asyncio.to_thread(timelapse_path.is_file):
        return download_error_response(404, "The attached timelapse is no longer on disk.")
    safe_filename = safe_download_filename(filename, fallback=timelapse_path.name)
    return FileResponse(
        path=timelapse_path,
        filename=safe_filename,
        headers={"Content-Disposition": build_content_disposition(safe_filename)},
    )


@router.get("/{archive_id}/timelapse")
async def get_timelapse(
    archive_id: int,
    db: AsyncSession = Depends(get_db),
    auth_result: tuple[User | None, bool] = Depends(
        require_media_token_ownership(
            Permission.ARCHIVES_READ_ALL,
            Permission.ARCHIVES_READ_OWN,
        )
    ),
):
    """Get the timelapse video.

    Requires a media token query param (?token=xxx) when auth is enabled, and
    returns 404 for an archive the caller may not read (#3025).
    """
    user, can_read_all = auth_result
    service = ArchiveService(db)
    archive = _ensure_archive_visible(await service.get_archive(archive_id), user, can_read_all)
    if not archive.timelapse_path:
        raise HTTPException(404, "Timelapse not found")

    timelapse_path = settings.base_dir / archive.timelapse_path
    if not timelapse_path.exists():
        raise HTTPException(404, "Timelapse file not found")

    # Use file modification time as ETag to bust cache after processing
    mtime = int(timelapse_path.stat().st_mtime)

    # Detect media type from file extension (AVI from P1S before background conversion)
    suffix = timelapse_path.suffix.lower()
    media_type = {".mp4": "video/mp4", ".avi": "video/x-msvideo", ".mkv": "video/x-matroska"}.get(suffix, "video/mp4")
    ext = suffix if suffix in (".mp4", ".avi", ".mkv") else ".mp4"

    return FileResponse(
        path=timelapse_path,
        media_type=media_type,
        filename=f"{archive.print_name or 'timelapse'}{ext}",
        headers={
            "Cache-Control": "no-cache, must-revalidate",
            "ETag": f'"{mtime}"',
        },
    )


@router.delete("/{archive_id}/timelapse")
async def delete_timelapse(
    archive_id: int,
    db: AsyncSession = Depends(get_db),
    auth_result: tuple[User | None, bool] = Depends(
        require_ownership_permission(
            Permission.ARCHIVES_DELETE_ALL,
            Permission.ARCHIVES_DELETE_OWN,
        )
    ),
):
    """Remove the timelapse video from an archive."""
    user, can_modify_all = auth_result
    result = await db.execute(select(PrintArchive).where(PrintArchive.id == archive_id))
    archive = _ensure_archive_visible(result.scalar_one_or_none(), user, can_modify_all)

    if not archive.timelapse_path:
        raise HTTPException(404, "No timelapse attached to this archive")

    # Delete the file
    timelapse_path = settings.base_dir / archive.timelapse_path
    if timelapse_path.exists():
        timelapse_path.unlink()

    # Clear the path in database
    archive.timelapse_path = None
    await db.commit()

    return {"status": "deleted"}


@router.post("/{archive_id}/timelapse/scan")
async def scan_timelapse(
    archive_id: int,
    _: User | None = RequirePermissionIfAuthEnabled(Permission.ARCHIVES_UPDATE_ALL),
):
    """Scan printer for timelapse matching this archive and attach it."""
    from backend.app.core.database import async_session
    from backend.app.models.printer import Printer
    from backend.app.services.bambu_ftp import (
        delete_archived_timelapse,
        download_file_bytes_async,
        ftps_handshake_blocked,
        get_ftp_retry_settings,
        list_files_async,
        remote_file_settled,
        with_ftp_retry,
    )

    # Read the archive + printer in a short session and release the pooled DB
    # connection BEFORE the FTP scan/download below — a timelapse pull walks
    # several directories and fetches a 100MB+ video, so holding Depends(get_db)
    # across it pinned one connection idle-in-transaction for minutes (#2572).
    # Scalar columns stay readable on the detached rows (expire_on_commit=False);
    # the attach at the end runs in its own fresh short session.
    async with async_session() as db:
        archive = await ArchiveService(db).get_archive(archive_id)
        if not archive:
            raise HTTPException(404, "Archive not found")

        if archive.timelapse_path:
            return {"status": "exists", "message": "Timelapse already attached"}

        if not archive.printer_id:
            raise HTTPException(400, "Archive has no associated printer")

        result = await db.execute(select(Printer).where(Printer.id == archive.printer_id))
        printer = result.scalar_one_or_none()
        if not printer:
            raise HTTPException(404, "Printer not found")

    # Get base name from archive filename (without .3mf extension)
    base_name = Path(archive.filename).stem

    # Scan timelapse directory on printer
    # Different printer models use different paths
    files = []
    for timelapse_path in ["/timelapse", "/timelapse/video", "/record", "/recording"]:
        if ftps_handshake_blocked(printer.ip_address):
            break
        try:
            files = await list_files_async(
                printer.ip_address, printer.access_code, timelapse_path, printer_model=printer.model
            )
            if files:
                break
        except Exception:
            continue
    if not files:
        # "Couldn't reach the printer" and "the printer has no timelapse
        # directory" are different problems with different fixes, and both used
        # to come back as one 500 (#2780). Nothing here will work while the
        # printer's file service is not answering over TLS, so say that rather
        # than reporting an empty directory.
        if ftps_handshake_blocked(printer.ip_address):
            raise HTTPException(
                503,
                f"Printer {printer.ip_address} is not answering its file service over TLS. "
                "PrintLab will try again shortly.",
            )
        raise HTTPException(404, "No timelapse directory found on the printer")

    # Look for matching timelapse
    matching_file = None
    video_files = [
        f for f in files if not f.get("is_directory") and f.get("name", "").lower().endswith((".mp4", ".avi"))
    ]

    # Strategy 0: snapshot diff against the baseline captured at print start
    # (#2704). This is the same comparison the automatic scan makes, and the
    # only one here that doesn't depend on the printer's clock — a printer in
    # LAN-only mode can't reach Bambu's NTP server, so the timestamps in both
    # the filename and the FTP mtime can be days out. One reporter's P1S was
    # six and a half days off, which defeats every strategy below.
    #
    # When a baseline exists it is authoritative and the clock-based strategies
    # are skipped entirely: they can only turn an honest "pick one yourself"
    # into a confident wrong answer. Those strategies stay for archives created
    # before the baseline was persisted.
    used_baseline = archive.timelapse_baseline is not None
    if used_baseline:
        baseline = set(archive.timelapse_baseline)
        async with async_session() as db:
            claimed = await _claimed_timelapse_stems(db, archive.printer_id, archive_id)
        candidates = [
            f for f in video_files if f.get("name", "") not in baseline and Path(f.get("name", "")).stem not in claimed
        ]
        if len(candidates) == 1:
            matching_file = candidates[0]
            logger.info("Matched timelapse by print-start baseline: %s", matching_file.get("name"))
        elif candidates:
            # Ambiguous — offer only the plausible files instead of guessing.
            video_files = candidates
            logger.info("Baseline left %s unclaimed candidates for archive %s", len(candidates), archive_id)
        else:
            logger.info("Baseline shows no unclaimed new video on the printer for archive %s", archive_id)

    # Strategy 1: Match by print name in filename
    if not used_baseline:
        for f in video_files:
            fname = f.get("name", "")
            if base_name.lower() in fname.lower():
                matching_file = f
                break

    # Strategy 2: Match by timestamp proximity against print START time.
    # Bambu timelapse filename embeds the print start time in printer-local clock.
    # See _match_timelapse_by_timestamp for the offset-search rationale and why we
    # intentionally don't try to match filename against end time here.
    if not used_baseline and not matching_file and archive.started_at:
        candidate, diff = _match_timelapse_by_timestamp(video_files, archive.started_at)
        if candidate is not None:
            matching_file = candidate
            logger.info("Matched timelapse by timestamp: %s (diff: %s)", candidate.get("name"), diff)

    # Strategy 3: Use file modification time from FTP listing
    # This handles cases where printer's filename timestamp is wrong but file mtime is correct
    if not used_baseline and not matching_file and (archive.started_at or archive.completed_at or archive.created_at):
        from datetime import datetime, timedelta

        _archive_start = archive.started_at
        archive_end = archive.completed_at or archive.created_at
        best_match = None
        best_diff = timedelta(hours=24)

        for f in video_files:
            mtime = f.get("mtime")
            if mtime:
                # Timelapse file should be modified during or shortly after the print
                # The mtime should be close to completion time (video finishes when print ends)
                if archive_end:
                    diff = abs(mtime - archive_end)
                    if diff < best_diff:
                        best_diff = diff
                        best_match = f
                        logger.debug(
                            f"Timelapse mtime match candidate: {f.get('name')}, mtime: {mtime}, diff from end: {diff}"
                        )

        if best_match and best_diff < timedelta(hours=2):
            matching_file = best_match
            logger.info("Matched timelapse by file mtime: %s (diff: %s)", best_match.get("name"), best_diff)

    # Strategy 4: If only one timelapse exists and archive was recently completed, use it
    # This handles cases where printer clock is wrong or timezone issues exist
    if not used_baseline and not matching_file and len(video_files) == 1:
        from datetime import datetime, timedelta, timezone

        archive_completed = archive.completed_at or archive.created_at
        if archive_completed:
            if archive_completed.tzinfo is None:
                archive_completed = archive_completed.replace(tzinfo=timezone.utc)
            time_since_completion = datetime.now(timezone.utc) - archive_completed
            # If archive was completed within the last hour, assume the single timelapse is for it
            if time_since_completion < timedelta(hours=1):
                matching_file = video_files[0]
                logger.info("Using single timelapse file as fallback: %s", video_files[0].get("name"))

    # Note: We intentionally don't use a "most recent file" fallback because
    # we can't verify if timelapse was actually enabled for this print.
    # Instead, return the list of available files for manual selection.

    if not matching_file:
        # Return available files for manual selection
        available_files = [
            {
                "name": f.get("name"),
                "path": f.get("path"),
                "size": f.get("size"),
                "mtime": f.get("mtime").isoformat() if f.get("mtime") else None,
            }
            for f in video_files
        ]
        # Sort by mtime descending (most recent first)
        available_files.sort(key=lambda x: x.get("mtime") or "", reverse=True)
        return {
            "status": "not_found",
            "message": "No matching timelapse found - please select manually",
            "available_files": available_files,
        }

    # Download the timelapse - use the full path from the file listing
    remote_path = matching_file.get("path") or f"/timelapse/{matching_file['name']}"

    # Get FTP retry settings
    ftp_retry_enabled, ftp_retry_count, ftp_retry_delay, ftp_timeout = await get_ftp_retry_settings()

    if ftp_retry_enabled:
        timelapse_data = await with_ftp_retry(
            download_file_bytes_async,
            printer.ip_address,
            printer.access_code,
            remote_path,
            socket_timeout=ftp_timeout,
            printer_model=printer.model,
            expected_size=matching_file.get("size"),
            max_retries=ftp_retry_count,
            retry_delay=ftp_retry_delay,
            operation_name=f"Download timelapse {matching_file['name']}",
            cooloff_ip=printer.ip_address,
        )
    else:
        timelapse_data = await download_file_bytes_async(
            printer.ip_address,
            printer.access_code,
            remote_path,
            socket_timeout=ftp_timeout,
            printer_model=printer.model,
            expected_size=matching_file.get("size"),
        )

    if not timelapse_data:
        raise HTTPException(500, "Failed to download timelapse")

    # Confirm the printer has finished writing before we commit to this file and
    # delete the original: matching the listing's size proves we got what it
    # said, not that the file was complete (#2704).
    if not await remote_file_settled(
        printer.ip_address,
        printer.access_code,
        remote_path,
        len(timelapse_data),
        printer_model=printer.model,
    ):
        raise HTTPException(409, "The printer is still writing this video — try again in a moment")

    # Attach in a fresh short session (the read session was released before FTP).
    async with async_session() as db:
        success = await ArchiveService(db).attach_timelapse(archive_id, timelapse_data, matching_file["name"])

    if not success:
        raise HTTPException(500, "Failed to attach timelapse")

    # Safe now, and only now: the transfer matched the size the listing reported
    # and the bytes are committed to the archive (#2704).
    await delete_archived_timelapse(
        printer.ip_address,
        printer.access_code,
        remote_path,
        verified=matching_file.get("size") is not None,
        printer_model=printer.model,
        printer_name=printer.name,
    )

    return {
        "status": "attached",
        "message": f"Timelapse '{matching_file['name']}' attached successfully",
        "filename": matching_file["name"],
    }


@router.post("/{archive_id}/timelapse/select")
async def select_timelapse(
    archive_id: int,
    filename: str = Query(..., description="Timelapse filename to attach"),
    _: User | None = RequirePermissionIfAuthEnabled(Permission.ARCHIVES_UPDATE_ALL),
):
    """Manually select a timelapse from the printer to attach."""
    from backend.app.core.database import async_session
    from backend.app.models.printer import Printer
    from backend.app.services.bambu_ftp import (
        delete_archived_timelapse,
        download_file_bytes_async,
        get_ftp_retry_settings,
        list_files_async,
        remote_file_settled,
        with_ftp_retry,
    )

    # Read the archive + printer in a short session and release the pooled DB
    # connection BEFORE the FTP scan/download below (#2572); scalars stay
    # readable after close (expire_on_commit=False), the attach reopens one.
    async with async_session() as db:
        archive = await ArchiveService(db).get_archive(archive_id)
        if not archive:
            raise HTTPException(404, "Archive not found")

        if not archive.printer_id:
            raise HTTPException(400, "Archive has no associated printer")

        result = await db.execute(select(Printer).where(Printer.id == archive.printer_id))
        printer = result.scalar_one_or_none()
        if not printer:
            raise HTTPException(404, "Printer not found")

    # Find the file on the printer
    files = []
    remote_path = None
    expected_size = None
    for timelapse_dir in ["/timelapse", "/timelapse/video", "/record", "/recording"]:
        try:
            files = await list_files_async(
                printer.ip_address, printer.access_code, timelapse_dir, printer_model=printer.model
            )
            for f in files:
                if f.get("name") == filename:
                    remote_path = f.get("path") or f"{timelapse_dir}/{filename}"
                    expected_size = f.get("size")
                    break
            if remote_path:
                break
        except Exception:
            continue

    if not remote_path:
        raise HTTPException(404, f"Timelapse '{filename}' not found on printer")

    # Download and attach
    ftp_retry_enabled, ftp_retry_count, ftp_retry_delay, ftp_timeout = await get_ftp_retry_settings()

    if ftp_retry_enabled:
        timelapse_data = await with_ftp_retry(
            download_file_bytes_async,
            printer.ip_address,
            printer.access_code,
            remote_path,
            socket_timeout=ftp_timeout,
            printer_model=printer.model,
            expected_size=expected_size,
            max_retries=ftp_retry_count,
            retry_delay=ftp_retry_delay,
            operation_name=f"Download timelapse {filename}",
            cooloff_ip=printer.ip_address,
        )
    else:
        timelapse_data = await download_file_bytes_async(
            printer.ip_address,
            printer.access_code,
            remote_path,
            socket_timeout=ftp_timeout,
            printer_model=printer.model,
            expected_size=expected_size,
        )

    if not timelapse_data:
        raise HTTPException(500, "Failed to download timelapse")

    # Confirm the printer has finished writing before we commit to this file and
    # delete the original: matching the listing's size proves we got what it
    # said, not that the file was complete (#2704).
    if not await remote_file_settled(
        printer.ip_address,
        printer.access_code,
        remote_path,
        len(timelapse_data),
        printer_model=printer.model,
    ):
        raise HTTPException(409, "The printer is still writing this video — try again in a moment")

    # Attach in a fresh short session (the read session was released before FTP).
    async with async_session() as db:
        success = await ArchiveService(db).attach_timelapse(archive_id, timelapse_data, filename)
    if not success:
        raise HTTPException(500, "Failed to attach timelapse")

    # Safe now, and only now: the transfer matched the size the listing reported
    # and the bytes are committed to the archive (#2704).
    await delete_archived_timelapse(
        printer.ip_address,
        printer.access_code,
        remote_path,
        verified=expected_size is not None,
        printer_model=printer.model,
        printer_name=printer.name,
    )

    return {
        "status": "attached",
        "message": f"Timelapse '{filename}' attached successfully",
        "filename": filename,
    }


@router.post("/{archive_id}/timelapse/upload")
async def upload_timelapse(
    archive_id: int,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    _: User | None = RequirePermissionIfAuthEnabled(Permission.ARCHIVES_UPDATE_ALL),
):
    """Manually upload a timelapse video to an archive."""
    service = ArchiveService(db)
    archive = await service.get_archive(archive_id)
    if not archive:
        raise HTTPException(404, "Archive not found")

    if not file.filename or not file.filename.endswith((".mp4", ".avi", ".mkv")):
        raise HTTPException(400, "File must be a video file (.mp4, .avi, .mkv)")

    content = await read_upload_limited(file, max_upload_bytes())
    safe_filename = _safe_filename(file.filename)
    success = await service.attach_timelapse(archive_id, content, safe_filename)

    if not success:
        raise HTTPException(500, "Failed to attach timelapse")

    return {"status": "attached", "filename": safe_filename}


@router.get("/{archive_id}/timelapse/info")
async def get_timelapse_info(
    archive_id: int,
    db: AsyncSession = Depends(get_db),
    auth_result: tuple[User | None, bool] = Depends(
        require_ownership_permission(
            Permission.ARCHIVES_READ_ALL,
            Permission.ARCHIVES_READ_OWN,
        )
    ),
):
    """Get timelapse video metadata for editor."""
    from backend.app.schemas.timelapse import TimelapseInfoResponse
    from backend.app.services.timelapse_processor import TimelapseProcessor

    user, can_read_all = auth_result
    service = ArchiveService(db)
    archive = _ensure_archive_visible(await service.get_archive(archive_id), user, can_read_all)
    if not archive.timelapse_path:
        raise HTTPException(404, "Timelapse not found")

    timelapse_path = settings.base_dir / archive.timelapse_path
    if not timelapse_path.exists():
        raise HTTPException(404, "Timelapse file not found")

    try:
        processor = TimelapseProcessor(timelapse_path)
        info = await processor.get_info()
        return TimelapseInfoResponse(**info)
    except Exception as e:
        logger.error("Failed to get timelapse info: %s", e)
        raise HTTPException(500, f"Failed to get video info: {str(e)}")


@router.get("/{archive_id}/timelapse/thumbnails")
async def get_timelapse_thumbnails(
    archive_id: int,
    count: int = Query(10, ge=1, le=30),
    width: int = Query(160, ge=80, le=320),
    db: AsyncSession = Depends(get_db),
    auth_result: tuple[User | None, bool] = Depends(
        require_ownership_permission(
            Permission.ARCHIVES_READ_ALL,
            Permission.ARCHIVES_READ_OWN,
        )
    ),
):
    """Generate timeline thumbnail frames for visual scrubbing."""
    import base64

    from backend.app.schemas.timelapse import ThumbnailResponse
    from backend.app.services.timelapse_processor import TimelapseProcessor

    user, can_read_all = auth_result
    service = ArchiveService(db)
    archive = _ensure_archive_visible(await service.get_archive(archive_id), user, can_read_all)
    if not archive.timelapse_path:
        raise HTTPException(404, "Timelapse not found")

    timelapse_path = settings.base_dir / archive.timelapse_path
    if not timelapse_path.exists():
        raise HTTPException(404, "Timelapse file not found")

    try:
        processor = TimelapseProcessor(timelapse_path)
        thumbnails = await processor.generate_thumbnails(count, width)

        return ThumbnailResponse(
            thumbnails=[base64.b64encode(data).decode() for _, data in thumbnails],
            timestamps=[ts for ts, _ in thumbnails],
        )
    except Exception as e:
        logger.error("Failed to generate thumbnails: %s", e)
        raise HTTPException(500, f"Failed to generate thumbnails: {str(e)}")


@router.post("/{archive_id}/timelapse/process")
async def process_timelapse(
    archive_id: int,
    trim_start: float = Form(0),
    trim_end: float = Form(None),
    speed: float = Form(1.0),
    save_mode: str = Form("new"),
    output_filename: str = Form(None),
    audio: UploadFile = File(None),
    db: AsyncSession = Depends(get_db),
    _: User | None = RequirePermissionIfAuthEnabled(Permission.ARCHIVES_UPDATE_ALL),
):
    """Process timelapse with trim, speed, and optional audio overlay."""
    import shutil
    import tempfile

    from backend.app.schemas.timelapse import ProcessResponse
    from backend.app.services.timelapse_processor import TimelapseProcessor

    # Validate speed
    if not 0.25 <= speed <= 4.0:
        raise HTTPException(400, "Speed must be between 0.25 and 4.0")

    if save_mode not in ("replace", "new"):
        raise HTTPException(400, "save_mode must be 'replace' or 'new'")

    service = ArchiveService(db)
    archive = await service.get_archive(archive_id)
    if not archive or not archive.timelapse_path:
        raise HTTPException(404, "Timelapse not found")

    timelapse_path = settings.base_dir / archive.timelapse_path
    if not timelapse_path.exists():
        raise HTTPException(404, "Timelapse file not found")

    archive_dir = timelapse_path.parent

    # Handle audio file
    audio_temp_path = None
    if audio and audio.filename:
        # Validate audio file extension
        if not audio.filename.lower().endswith((".mp3", ".wav", ".m4a", ".aac", ".ogg")):
            raise HTTPException(400, "Audio must be .mp3, .wav, .m4a, .aac, or .ogg")

        audio_content = await read_upload_limited(audio, MAX_AUDIO_UPLOAD_BYTES)
        # Extract and validate suffix to prevent path injection
        suffix = Path(audio.filename).suffix.lower()
        if suffix not in (".mp3", ".wav", ".m4a", ".aac", ".ogg"):
            raise HTTPException(400, "Invalid audio file extension")
        audio_temp_path = Path(tempfile.gettempdir()) / f"audio_{archive_id}{suffix}"
        audio_temp_path.write_bytes(audio_content)

    try:
        processor = TimelapseProcessor(timelapse_path)

        # Determine output path
        if save_mode == "replace":
            # Process to temp file first, then replace
            temp_output = Path(tempfile.gettempdir()) / f"processed_{archive_id}.mp4"
            output_path = temp_output
        else:
            # Save as new file alongside original
            filename = output_filename or f"{archive.print_name or 'timelapse'}_edited.mp4"
            # Sanitize filename - remove path separators and traversal sequences
            filename = "".join(c for c in filename if c.isalnum() or c in "._- ")
            # Prevent path traversal
            if ".." in filename or not filename or filename.startswith("."):
                filename = f"timelapse_{archive_id}_edited"
            if not filename.endswith(".mp4"):
                filename += ".mp4"
            output_path = archive_dir / filename  # SEC-PATH-OK: filename alnum-filtered + .. rejected above

        success = await processor.process(
            output_path=output_path,
            trim_start=trim_start,
            trim_end=trim_end,
            speed=speed,
            audio_path=audio_temp_path,
        )

        if not success:
            raise HTTPException(500, "Video processing failed")

        # Handle save mode
        if save_mode == "replace":
            # Replace original file
            shutil.move(str(output_path), str(timelapse_path))
            final_path = archive.timelapse_path
            message = "Timelapse replaced successfully"
        else:
            final_path = output_path.relative_to(settings.base_dir).as_posix()
            message = f"Saved as {output_path.name}"

        return ProcessResponse(
            status="completed",
            output_path=final_path,
            message=message,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Timelapse processing failed: %s", e)
        raise HTTPException(500, f"Processing failed: {str(e)}")
    finally:
        # Cleanup temp audio file
        if audio_temp_path and audio_temp_path.exists():
            audio_temp_path.unlink()
