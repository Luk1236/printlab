"""Drucker: Vorschaubild des laufenden Drucks.

Ausgelagert aus ``printers.py``; die Routen hängen unverändert am selben Router.
"""

import asyncio
import logging
import re
import zipfile
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import select

from backend.app.core import database
from backend.app.core.auth import (
    require_media_token_permission,
)
from backend.app.core.config import settings
from backend.app.core.permissions import Permission
from backend.app.models.printer import Printer
from backend.app.models.user import User
from backend.app.services.bambu_ftp import (
    cache_3mf_download,
    download_file_try_paths_async,
    ftps_handshake_blocked,
    get_cached_3mf,
)
from backend.app.services.print_storage import ftp_probe_paths, print_file_reachable_over_ftp
from backend.app.services.printer_manager import (
    printer_manager,
    resolve_plate_id,
)
from backend.app.utils.zip_limits import read_member

logger = logging.getLogger("backend.app.api.routes.printers")
router = APIRouter()


# Cache for cover images (printer_id -> {(subtask_name, view_key) -> image_bytes}).
# Cleared on every print start by main.py::on_print_start, so re-dispatches with
# different plates always fetch a fresh thumbnail without needing plate in the key.
_cover_cache: dict[int, dict[tuple[str, str], bytes]] = {}


# Negative cache (#1420): when a cover lookup exhausts every FTP path with 550
# (file sliced on SD card, not on printer storage), remember the failure so the
# next request short-circuits to 404 instead of re-hammering FTP 8 paths deep.
# Cleared on print start alongside _cover_cache.
_cover_404_cache: dict[int, set[tuple[str, str]]] = {}


# In-flight cover downloads, keyed by (printer_id, subtask_name, view_key) (#2572).
# The farm dashboard mounts a cover tile per printer card, so several browsers
# request the same printer's cover in the same instant, all miss the cache, and
# each runs the full multi-path FTP lookup + 3MF extraction (one observed live
# transfer pulled an 81 MB 3MF while real print uploads were in flight). The
# first request to miss becomes the leader; concurrent requests await its future
# and then serve from the positive/negative cache it filled.
_cover_inflight: dict[tuple[int, str, str], asyncio.Future] = {}


def clear_cover_cache(printer_id: int) -> None:
    """Clear cached cover images for a printer. Call on print start to avoid stale thumbnails."""
    _cover_cache.pop(printer_id, None)
    _cover_404_cache.pop(printer_id, None)


async def _running_print_archive_file(printer_id: int, state) -> Path | None:
    """Path to the 3MF of the print this printer is running, if we have it.

    PrintLab archives the sliced file when the print starts, so the copy the
    printer is executing is usually already on disk. Anchored on ``subtask_id``,
    which the firmware mints per print: a leftover ``status="printing"`` row from
    a completion that was never seen must not lend its file to another job.

    Opens its own short-lived session, like the caller does, so the pooled
    connection is not held across the FTP work that follows.
    """
    subtask_id = str(getattr(state, "subtask_id", "") or "").strip()
    if subtask_id in ("", "0"):
        return None

    from backend.app.models.archive import PrintArchive

    async with database.async_session() as db:
        archive = await db.scalar(
            select(PrintArchive)
            .where(
                PrintArchive.printer_id == printer_id,
                PrintArchive.status == "printing",
                PrintArchive.subtask_id == subtask_id,
            )
            .order_by(PrintArchive.created_at.desc())
            .limit(1)
        )
    if archive is None or not archive.file_path:
        return None

    path = settings.base_dir / archive.file_path
    return path if path.is_file() and str(path).endswith(".3mf") else None


@router.get("/{printer_id}/cover")
async def get_printer_cover(
    printer_id: int,
    view: str | None = None,
    _: User | None = Depends(require_media_token_permission(Permission.PRINTERS_READ)),
):
    """Get the cover image for the current print job.

    Requires a media token query param (?token=xxx) when auth is enabled, plus
    ``printers:read`` -- the permission that governs every other read of this
    printer. It used to require ``camera:view`` by way of the camera-stream
    token, which is a different question from "may this user see what is on the
    plate" (#3025).

    Args:
        view: Optional view type. Use "top" for the top-down build plate view or
              "pick" for the slicer's object-ID mask used by skip objects.
              Default returns angled 3D perspective view.
    """
    # Fetch the printer in a short-lived session and release the pooled DB
    # connection BEFORE the FTP download below. Previously this route took its
    # row via Depends(get_db), whose session stays open for the whole request —
    # so a 3MF cover download (up to 8 paths × 3 retries with backoff, minutes
    # under FTP contention) pinned one pooled connection idle-in-transaction the
    # entire time (issue #2572). db is used only for this one SELECT; everything
    # after reads already-loaded printer.* scalars (expire_on_commit=False keeps
    # them readable), printer_manager, and FTP/zip — no lazy loads.
    #
    # Reference async_session via the module so the maker is looked up at call
    # time — keeps it in sync with reinitialize_database() and lets the test
    # harness's patch of backend.app.core.database.async_session take effect.
    async with database.async_session() as db:
        result = await db.execute(select(Printer).where(Printer.id == printer_id))
        printer = result.scalar_one_or_none()
    if not printer:
        raise HTTPException(404, "Printer not found")

    state = printer_manager.get_status(printer_id)
    if not state:
        raise HTTPException(404, "Printer not connected")

    # Use subtask_name as the 3MF filename (gcode_file is the path inside the 3MF)
    subtask_name = state.subtask_name
    if not subtask_name:
        raise HTTPException(404, f"No subtask_name in printer state (state={state.state})")

    # Resolve the active plate. Precedence (#1166):
    #   1. The plate PrintLab dispatched (authoritative when we sent the print)
    #   2. plate_(\d+)\.gcode regex on state.gcode_file (works on firmware that
    #      reflects the full path, e.g. some X1C builds)
    #   3. Scan the downloaded 3MF for a unique Metadata/plate_*.gcode (covers
    #      per-plate archives sliced separately in Bambu Studio, where the
    #      printer's gcode_file echo is just the .3mf filename)
    #   4. Fall back to plate 1
    # The 3MF-scan fallback runs later — after the file is on disk.
    plate_num = resolve_plate_id(state)
    if plate_num is not None:
        logger.info("Cover: resolved plate %s before download (subtask=%s)", plate_num, subtask_name)

    # Normalize view parameter
    view_key = view or "default"

    # Check cache. Cache by (subtask_name, view_key) only — clear_cover_cache()
    # runs on every print start, so a re-dispatch with a different plate gets
    # a fresh image regardless. Pre-#1166 the key included plate_num, but with
    # late plate resolution the cache check would always miss.
    cache_key = (subtask_name, view_key)
    if printer_id in _cover_cache and cache_key in _cover_cache[printer_id]:
        return Response(content=_cover_cache[printer_id][cache_key], media_type="image/png")

    # Negative-cache short-circuit (#1420): if a prior lookup for this same
    # subtask + view already failed, don't replay 8 FTP retries on every page
    # refresh. _cover_404_cache is cleared on print start.
    if printer_id in _cover_404_cache and cache_key in _cover_404_cache[printer_id]:
        raise HTTPException(404, f"No cover available for '{subtask_name}' (cached)")

    # Coalesce concurrent downloads for the same cover (#2572). The positive and
    # negative caches were just checked above; if another request is already
    # downloading this exact cover, wait for it and serve from the cache it fills
    # instead of launching a duplicate multi-path FTP + 3MF extraction.
    inflight_key = (printer_id, subtask_name, view_key)
    leader = _cover_inflight.get(inflight_key)
    if leader is not None:
        # shield() so our own cancellation can't cancel the shared leader.
        try:
            await asyncio.shield(leader)
        except Exception:
            logger.debug("Cover request follower failed or was cancelled", exc_info=True)
        if printer_id in _cover_cache and cache_key in _cover_cache[printer_id]:
            return Response(content=_cover_cache[printer_id][cache_key], media_type="image/png")
        if printer_id in _cover_404_cache and cache_key in _cover_404_cache[printer_id]:
            raise HTTPException(404, f"No cover available for '{subtask_name}' (cached)")
        # Leader finished without filling either cache (a transient 503) — fall
        # through and try the download ourselves.

    fut: asyncio.Future = asyncio.get_event_loop().create_future()
    _cover_inflight[inflight_key] = fut
    try:
        image_data = await _produce_cover_image(
            printer,
            printer_id,
            subtask_name,
            view,
            view_key,
            plate_num,
            cache_key,
            archive_path=await _running_print_archive_file(printer_id, state),
        )
        return Response(content=image_data, media_type="image/png")
    finally:
        if not fut.done():
            fut.set_result(None)
        _cover_inflight.pop(inflight_key, None)


async def _produce_cover_image(
    printer: Printer,
    printer_id: int,
    subtask_name: str,
    view: str | None,
    view_key: str,
    plate_num: int | None,
    cache_key: tuple[str, str],
    archive_path: Path | None = None,
) -> bytes:
    """Download the active-print 3MF and extract its cover thumbnail (#2572).

    Split out of ``get_printer_cover`` so concurrent requests for the same cover
    can single-flight through it (see ``_cover_inflight``). Returns the PNG bytes
    on success (also filling ``_cover_cache``) and raises ``HTTPException`` on
    failure (filling ``_cover_404_cache`` for the definitive 404s). Does no DB
    work — the caller already released the pooled connection before this runs,
    which is also why ``archive_path`` arrives resolved rather than looked up
    here.
    """
    # Build possible 3MF filenames from subtask_name
    # Bambu printers may store files as "name.gcode.3mf" (sliced via Bambu Studio)
    # or just "name.3mf" (uploaded directly)
    possible_filenames = []
    if subtask_name.endswith(".3mf"):
        possible_filenames.append(subtask_name)
    else:
        # Try both naming patterns
        possible_filenames.append(f"{subtask_name}.gcode.3mf")
        possible_filenames.append(f"{subtask_name}.3mf")

    # Also try with spaces converted to underscores (Bambu Studio may normalize filenames)
    if " " in subtask_name:
        normalized = subtask_name.replace(" ", "_")
        if normalized.endswith(".3mf"):
            possible_filenames.append(normalized)
        else:
            possible_filenames.append(f"{normalized}.gcode.3mf")
            possible_filenames.append(f"{normalized}.3mf")

    # Build list of all remote paths to try
    remote_paths = []
    for filename in possible_filenames:
        remote_paths.extend(
            [
                f"/{filename}",  # Root directory (most common)
                f"/cache/{filename}",
                f"/model/{filename}",
                f"/data/{filename}",
            ]
        )

    # Use first filename for temp path (will be reused)
    temp_filename = possible_filenames[0]
    temp_path = settings.archive_dir / "temp" / f"cover_{printer_id}_{temp_filename}"
    temp_path.parent.mkdir(parents=True, exist_ok=True)

    storage = print_file_reachable_over_ftp(printer_manager.get_status(printer_id))

    # Cache check (#972): the archive-metadata flow in main.py may have already
    # downloaded this 3MF during the print-start handler. Reusing that file
    # avoids a second 36MB transfer competing with the printer's single FTP
    # socket (which produces the 425 errors that feed the retry storm).
    #
    # The dispatch's own filename is a candidate too: it is what the archive
    # flow's probe cached the file under, and it does not always survive the
    # trip through subtask_name (#2856).
    downloaded = False
    using_cached = False

    def _cached_source() -> Path | None:
        """The 3MF another flow has already published for this print, if any."""
        for candidate_name in (*possible_filenames, storage.probe_filename):
            if not candidate_name:
                continue
            cached = get_cached_3mf(printer_id, candidate_name)
            if cached:
                return cached
        return None

    cached = _cached_source()
    if cached:
        logger.info("Cover using cached 3MF from %s (avoided duplicate FTP)", cached)
        temp_path = cached
        downloaded = True
        using_cached = True

    if not downloaded:
        # Same idea, one step further back: that in-memory cache dies with the
        # process, but the archive of the print that is still running holds the
        # very 3MF on disk. Without this, reopening a card or the skip-objects
        # plate after a restart pulls the whole file back off a printer that is
        # mid-print — measured at three concurrent fan-outs, thirteen seconds
        # and a 0-byte read on the maintainer's H2C, which is exactly the
        # single-socket contention #972 was about.
        if archive_path is not None:
            logger.info("Cover using the running print's archived 3MF at %s (no FTP)", archive_path)
            temp_path = archive_path
            downloaded = True
            using_cached = True

    if not downloaded:
        # The cover lives inside the 3MF, so it is only reachable if the 3MF is.
        # When the printer kept the print on internal storage there is nothing
        # at any of these paths, and walking all sixteen of them just to end on
        # a 404 that reads as "this print has no cover" helps nobody (#2780).
        #
        # Unless the printer is wrong about that, which an H2D with a card in
        # routinely is (#2856). The dispatch names the file, so when it does,
        # trade the immediate 404 for a five-path probe of that one name — same
        # single connection, and it is the only way this endpoint ever recovers
        # a cover for a print the archive flow did not see start.
        max_retries = 2
        if not storage.reachable:
            if not storage.probe_filename:
                _cover_404_cache.setdefault(printer_id, set()).add(cache_key)
                raise HTTPException(
                    404,
                    f"The print file for '{subtask_name}' is not on storage PrintLab can read over FTPS "
                    f"({storage.reason}), so it has no cover to extract.",
                )
            remote_paths = ftp_probe_paths(storage.probe_filename)
            # The dispatch's name is the authoritative one — a print whose
            # subtask_name has been normalized or truncated would otherwise be
            # cached under a key the archive flow never looks up.
            temp_filename = storage.probe_filename
            temp_path = settings.archive_dir / "temp" / f"cover_{printer_id}_{temp_filename}"
            # One look, not three: the printer has already said this file is not
            # here, so a retry storm on top of a hunch is exactly what #2780 was.
            max_retries = 0

        logger.info(
            f"Trying to download cover for '{subtask_name}' from {printer.ip_address} (trying {len(remote_paths)} paths)"
        )

        # Retry logic for transient FTP failures
        last_error = None

        for attempt in range(max_retries + 1):
            if attempt:
                # Look again before spending another transfer. The entry check
                # above only settles the race when the two flows do not
                # overlap, and on a P1S at print start they overlap for
                # minutes: a reported run had the archive flow publish the file
                # 42 seconds into this endpoint's 2.5-minute retry sequence,
                # and the third attempt still pulled its own 5 MB copy of it
                # over the same socket the printer was serving the print from
                # (#2957).
                cached = _cached_source()
                if cached:
                    logger.info(
                        "Cover picked up the 3MF another flow finished downloading (%s) — skipping retry %s",
                        cached,
                        attempt + 1,
                    )
                    temp_path = cached
                    downloaded = True
                    using_cached = True
                    break
            if ftps_handshake_blocked(printer.ip_address):
                # Nothing to retry: the printer is not completing a TLS
                # handshake on port 990, so no path and no attempt reaches it
                # (#2780). Report the real cause instead of the 404 below,
                # which would read as "this print has no cover".
                raise HTTPException(
                    503,
                    f"Printer {printer.ip_address} is not answering its file service over TLS. "
                    "PrintLab will try again shortly.",
                )
            try:
                downloaded = await download_file_try_paths_async(
                    printer.ip_address,
                    printer.access_code,
                    remote_paths,
                    temp_path,
                    printer_model=printer.model,
                )
                if downloaded:
                    break
            except Exception as e:
                last_error = e
                if attempt < max_retries:
                    logger.warning("FTP download attempt %s failed: %s, retrying...", attempt + 1, e)
                    await asyncio.sleep(0.5 * (attempt + 1))  # Brief backoff
                else:
                    logger.error("FTP download failed after %s attempts: %s", max_retries + 1, e)

        if last_error and not downloaded:
            raise HTTPException(503, f"FTP download temporarily unavailable: {last_error}")

        if not downloaded:
            # Remember this failure so subsequent requests for the same print
            # skip the 8-path FTP fan-out (#1420).
            _cover_404_cache.setdefault(printer_id, set()).add(cache_key)
            if not storage.reachable:
                # The probe looked and found nothing, so the printer's own
                # account of where the file went is the answer after all —
                # keep saying so rather than reporting a generic miss (#2780).
                raise HTTPException(
                    404,
                    f"The print file for '{subtask_name}' is not on storage PrintLab can read over FTPS "
                    f"({storage.reason}), so it has no cover to extract.",
                )
            raise HTTPException(
                404,
                f"Could not download 3MF file for '{subtask_name}' from printer {printer.ip_address}. Tried: {possible_filenames}",
            )

        # Share the fresh download with the archive flow — unless the file is
        # already theirs, in which case re-registering it under this endpoint's
        # own name would only add a second key pointing at the same bytes.
        if not using_cached:
            cache_3mf_download(printer_id, temp_filename, temp_path)

    # Verify file actually exists and has content
    if not temp_path.exists():
        raise HTTPException(500, f"Download reported success but file not found: {temp_path}")

    file_size = temp_path.stat().st_size
    logger.info("Downloaded file size: %s bytes", file_size)

    if file_size == 0:
        if not using_cached:
            temp_path.unlink()
        raise HTTPException(500, f"Downloaded file is empty for '{subtask_name}'")

    # Offer the file to the archive flow before extracting the thumbnail. When
    # the print started inside the printer's FTPS cool-off, the archive flow
    # gave up without a single connection and this endpoint holds the very file
    # it wanted — which used to be read for a thumbnail and then deleted at
    # print completion, leaving a permanently empty archive (#2957). Covers the
    # cached branch as well as a fresh download: whoever fetched it, the running
    # print's archive should have it. A no-op unless that archive is a fallback.
    from backend.app.main import try_recover_fallback_archive

    await try_recover_fallback_archive(printer_id, temp_filename, temp_path)

    try:
        # Extract thumbnail from 3MF (which is a ZIP file)
        try:
            zf = zipfile.ZipFile(temp_path, "r")
        except zipfile.BadZipFile:
            raise HTTPException(500, "Downloaded file is not a valid 3MF/ZIP archive")
        except OSError as e:
            logger.error("Failed to open 3MF file: %s", e, exc_info=True)
            raise HTTPException(500, "Failed to open 3MF file. Check server logs for details.")

        try:
            # 3MF-scan fallback for plate detection (#1166). Per-plate archives
            # sliced separately in Bambu Studio contain a single
            # Metadata/plate_N.gcode for the active plate, even though
            # thumbnails for all plates are bundled. Using that gcode's plate
            # number prevents falling back to plate_1.png.
            if plate_num is None:
                plate_gcodes = [name for name in zf.namelist() if re.match(r"^Metadata/plate_\d+\.gcode$", name)]
                if len(plate_gcodes) == 1:
                    match = re.search(r"plate_(\d+)\.gcode", plate_gcodes[0])
                    if match:
                        plate_num = int(match.group(1))
                        logger.info("Cover: detected plate %s from 3MF contents", plate_num)
            if plate_num is None:
                plate_num = 1

            # Try common thumbnail paths in 3MF files
            # Use plate_num to get the correct plate's thumbnail for multi-plate projects
            # Use top-down view if requested (better for skip objects modal)
            if view == "pick":
                # Only the active plate's mask, with no fallback: every other view
                # falls back to plate 1 because a slightly wrong picture is better
                # than none, but a mask is coordinates, not decoration. Plate 1's
                # mask over plate 3's layout would resolve clicks to whichever
                # object happened to occupy that pixel on a different plate.
                thumbnail_paths = [f"Metadata/pick_{plate_num}.png"]
            elif view == "top":
                thumbnail_paths = [
                    f"Metadata/top_{plate_num}.png",
                    # Fall back to plate 1 if specific plate not found
                    "Metadata/top_1.png",
                    f"Metadata/plate_{plate_num}.png",
                    "Metadata/plate_1.png",
                    "Metadata/thumbnail.png",
                ]
            else:
                thumbnail_paths = [
                    f"Metadata/plate_{plate_num}.png",
                    # Fall back to plate 1 if specific plate not found
                    "Metadata/plate_1.png",
                    "Metadata/thumbnail.png",
                    f"Metadata/plate_{plate_num}_small.png",
                    "Metadata/plate_1_small.png",
                    "Thumbnails/thumbnail.png",
                    "thumbnail.png",
                ]

            for thumb_path in thumbnail_paths:
                try:
                    image_data = read_member(zf, thumb_path)
                    if printer_id not in _cover_cache:
                        _cover_cache[printer_id] = {}
                    _cover_cache[printer_id][(subtask_name, view_key)] = image_data
                    return image_data
                except KeyError:
                    continue

            # If no specific thumbnail found, try any PNG in Metadata. Never for
            # "pick": handing back a rendered thumbnail in place of the object-ID
            # mask is worse than nothing, because the caller can't tell the
            # difference and decodes the render's pixel colours as object IDs —
            # dark pixels yield small integers that collide with real IDs, so a
            # click would select an arbitrary object and skip it irreversibly.
            # A 404 is what tells the UI to fall back to the checklist.
            if view != "pick":
                for name in zf.namelist():
                    if name.startswith("Metadata/") and name.endswith(".png"):
                        image_data = read_member(zf, name)
                        if printer_id not in _cover_cache:
                            _cover_cache[printer_id] = {}
                        _cover_cache[printer_id][(subtask_name, view_key)] = image_data
                        return image_data

            _cover_404_cache.setdefault(printer_id, set()).add(cache_key)
            raise HTTPException(404, "No thumbnail found in 3MF file")
        finally:
            zf.close()

    finally:
        # Only delete when this invocation owns the file. A cached path is
        # shared with the archive flow — removing it would force a refetch
        # the next time either flow needs the 3MF.
        if not using_cached and temp_path.exists():
            temp_path.unlink()
