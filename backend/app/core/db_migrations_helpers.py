"""Ausgelagerte Datenbank-Module aus database.py (Dateigroessen-Budget & Modularisierung)."""

from __future__ import annotations

import logging

from sqlalchemy.exc import OperationalError, ProgrammingError

from backend.app.core.config import settings


def is_sqlite() -> bool:
    """Delegate to backend.app.core.database.is_sqlite so test patches apply."""
    import backend.app.core.database as _db

    return _db.is_sqlite()


logger = logging.getLogger("backend.app.core.database")

_PG_ALREADY_APPLIED = frozenset(
    {
        "42701",  # duplicate_column — ALTER TABLE ADD COLUMN
        "42P07",  # duplicate_table — CREATE TABLE, CREATE INDEX
        "42710",  # duplicate_object — ADD CONSTRAINT, CREATE TRIGGER
        "23505",  # unique_violation — duplicate key
    }
)

# undefined_column. Idempotency only for RENAME COLUMN (the rename already ran);
# on any other statement a missing column means a broken schema, not a re-run.
_PG_UNDEFINED_COLUMN = "42703"


def _sqlstate(exc) -> str | None:
    """Return the PostgreSQL SQLSTATE behind a SQLAlchemy error, or None.

    None on SQLite, whose DBAPI exceptions carry no such code — and which never
    localises its messages, so the text match below stays correct there.
    """
    orig = getattr(exc, "orig", None)
    for attr in ("sqlstate", "pgcode"):
        code = getattr(orig, attr, None)
        if code:
            return str(code)
    return None


def _is_already_applied(exc, sql: str) -> bool:
    """Return True if a failed DDL statement had simply already been applied."""
    is_rename = "rename column" in sql.lower()

    state = _sqlstate(exc)
    if state is not None:
        return state in _PG_ALREADY_APPLIED or (state == _PG_UNDEFINED_COLUMN and is_rename)

    msg = str(exc).lower()
    if any(k in msg for k in ("already exists", "duplicate key", "duplicate column name", "no such column")):
        return True
    return is_rename and "column" in msg and "does not exist" in msg


async def _safe_execute(conn, sql):
    """Execute a DDL migration statement, silently ignoring idempotency errors.

    Statements that had already been applied are swallowed so that re-running DDL
    migrations is safe — see :func:`_is_already_applied` for how that is decided
    (SQLSTATE on PostgreSQL, message text on SQLite). Idempotency for a missing
    column is narrowed to RENAME COLUMN, so a missing column on ADD COLUMN or
    CREATE INDEX — which would indicate schema corruption, not a re-run — is never
    silently swallowed.
    Any other error is logged and re-raised — callers must not assume silent
    recovery, as a failure will abort the migration sequence and prevent
    application startup.

    Only use for DDL statements (ALTER TABLE, CREATE INDEX, etc.).
    For DML backfills (UPDATE, DELETE) use conn.execute() directly inside
    async with conn.begin_nested() so failures are never silently swallowed.

    Uses a savepoint so that a failed statement doesn't poison the surrounding
    transaction (required for PostgreSQL).
    """
    from sqlalchemy import text

    try:
        async with conn.begin_nested():
            await conn.execute(text(sql))
    except (OperationalError, ProgrammingError) as exc:
        if not _is_already_applied(exc, sql):
            logger.error("Migration statement failed: %s | SQL: %.200s", exc, sql)
            raise


async def _api_keys_column_exists(conn, column_name: str) -> bool:
    """Return True if the named column exists on ``api_keys``.

    Used to gate one-shot data backfills that must run only on the migration
    that adds a column — without this, repeating the UPDATE on every startup
    would silently overwrite values the user later edited in the UI.
    Dialect-specific because SQLite has no information_schema.
    """
    from sqlalchemy import text

    if is_sqlite():
        result = await conn.execute(text("PRAGMA table_info(api_keys)"))
        return any(row[1] == column_name for row in result)
    result = await conn.execute(
        text("SELECT 1 FROM information_schema.columns WHERE table_name = 'api_keys' AND column_name = :col"),
        {"col": column_name},
    )
    return result.scalar_one_or_none() is not None


async def _migrate_normalize_printer_ids(conn) -> None:
    from sqlalchemy import text

    async with conn.begin_nested():
        if is_sqlite():
            await conn.execute(text("UPDATE api_keys SET printer_ids = NULL WHERE printer_ids = '[]'"))
        else:
            await conn.execute(text("UPDATE api_keys SET printer_ids = NULL WHERE printer_ids::text = '[]'"))


async def _migrate_scope_force_color_overrides_to_plate(conn) -> None:
    """Re-scope queue items that carry another plate's filament overrides (#2551).

    Queueing several plates of one 3MF used to store the union of every selected
    plate's overrides on each item, so a ``force_color_match`` plate printing one
    colour sat at Waiting until a printer had the whole batch's palette loaded.
    The write paths now narrow to the plate, but items queued before the fix would
    stay stuck until the user deleted and re-added them by hand — with a waiting
    reason that gives no hint as to why. Repair them here instead.

    Only pending items are touched: a printing or finished item's overrides are a
    record of what it dispatched with, not an instruction. An item whose plate we
    cannot read keeps every override, per ``overrides_for_plate``. Idempotent —
    an already-scoped item narrows to itself and is not rewritten.
    """
    import json
    from pathlib import Path

    from sqlalchemy import text

    from backend.app.services.filament_requirements import overrides_for_plate

    rows = (
        await conn.execute(
            text(
                "SELECT q.id, q.plate_id, q.filament_overrides, "
                "a.file_path AS archive_path, l.file_path AS library_path "
                "FROM print_queue q "
                "LEFT JOIN print_archives a ON a.id = q.archive_id "
                "LEFT JOIN library_files l ON l.id = q.library_file_id "
                "WHERE q.status = 'pending' "
                "AND q.plate_id IS NOT NULL "
                "AND q.filament_overrides IS NOT NULL"
            )
        )
    ).fetchall()

    repaired = 0
    for row in rows:
        try:
            overrides = json.loads(row.filament_overrides)
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(overrides, list) or not overrides:
            continue

        stored_path = row.archive_path or row.library_path
        if not stored_path:
            continue
        path = Path(stored_path)
        if not path.is_absolute():
            path = settings.base_dir / stored_path

        scoped = overrides_for_plate(overrides, path, row.plate_id)
        if len(scoped) == len(overrides):
            continue

        async with conn.begin_nested():
            await conn.execute(
                text("UPDATE print_queue SET filament_overrides = :overrides WHERE id = :id"),
                {"overrides": json.dumps(scoped) if scoped else None, "id": row.id},
            )
        repaired += 1

    if repaired:
        logger.info(
            "Re-scoped the filament overrides of %d queued item(s) to the plate they print (#2551)",
            repaired,
        )


async def _migrate_scope_run_filament_to_plate(conn) -> None:
    """Repair completed print-log rows that stored a multi-plate 3MF's whole-file
    filament (and cost) instead of the printed plate's (#2614).

    When the AMS tracker measured nothing for a completed run, the per-run filament
    fell back to ``PrintArchive.filament_used_grams`` — the sum over EVERY plate of
    the source 3MF (right for the archive card / project rollup, wrong for one
    printed plate). So each printed plate of a 22-plate file logged the full ~12 kg,
    inflating lifetime / user / project / filament stats by the plate count. The
    forward fix scopes new rows; this repairs the rows already written.

    Only completed rows whose stored grams EXACTLY equal the archive's whole-file
    value are touched — that is the mis-copy signature. Tracker-measured rows (a
    rounded spool-delta sum) and partial-progress rows (scaled to progress) never
    match, so they are never clobbered. Cost is scaled by the plate's share of the
    whole so it stays consistent with the corrected grams. Runs AFTER the #2603
    archive plate_id backfill so ``print_archives.plate_id`` is populated.

    Gated to run **exactly once** via a settings flag. This is not merely for
    idempotency: a genuine single-plate print carries a ``plate_id`` too (the UI
    always sends one), and for it the plate estimate legitimately equals the
    whole-file value — so those rows match the signature on every boot. Without
    the one-shot gate we would re-parse every single-plate 3MF on the print log at
    each startup, a cost that grows without bound with print history. One pass is
    enough: the forward fix keeps all new rows correct.
    """
    from pathlib import Path

    from sqlalchemy import text

    from backend.app.utils.threemf_tools import extract_plate_metadata_from_3mf

    flag = "_backfill_2614_plate_filament_done"

    async with conn.begin_nested():
        already = (
            await conn.execute(text('SELECT value FROM settings WHERE "key" = :k'), {"k": flag})
        ).scalar_one_or_none()
        if already:
            return

        rows = (
            await conn.execute(
                text(
                    "SELECT ple.id AS entry_id, ple.filament_used_grams AS grams, ple.cost AS cost, "
                    "a.plate_id AS plate_id, a.filament_used_grams AS whole_grams, a.file_path AS file_path "
                    "FROM print_log_entries ple "
                    "JOIN print_archives a ON a.id = ple.archive_id "
                    "WHERE ple.status = 'completed' "
                    "AND a.plate_id IS NOT NULL "
                    "AND a.file_path IS NOT NULL "
                    "AND a.filament_used_grams IS NOT NULL "
                    "AND ple.filament_used_grams IS NOT NULL "
                    "AND ple.filament_used_grams = a.filament_used_grams"
                )
            )
        ).fetchall()

        corrected = 0
        grams_removed = 0.0
        for row in rows:
            path = Path(row.file_path)
            if not path.is_absolute():
                path = settings.base_dir / row.file_path
            if not path.exists():
                continue
            try:
                plate_grams = extract_plate_metadata_from_3mf(path, row.plate_id).filament_used_grams
            except Exception as exc:
                logger.warning(
                    "[#2614] could not read plate %s of %s for log entry %s: %s",
                    row.plate_id,
                    row.file_path,
                    row.entry_id,
                    exc,
                )
                continue
            if not plate_grams or plate_grams <= 0:
                continue
            new_grams = round(plate_grams, 2)
            if abs(new_grams - (row.grams or 0)) < 0.01:
                continue  # nothing to change (e.g. a genuine single-plate file)
            new_cost = row.cost
            whole = row.whole_grams or 0
            if row.cost and whole > 0:
                new_cost = round(row.cost * (plate_grams / whole), 2)
            await conn.execute(
                text("UPDATE print_log_entries SET filament_used_grams = :g, cost = :c WHERE id = :id"),
                {"g": new_grams, "c": new_cost, "id": row.entry_id},
            )
            corrected += 1
            grams_removed += (row.grams or 0) - new_grams

        if corrected:
            logger.info(
                "[#2614] Re-scoped %d completed print-log row(s) from whole-file to plate filament "
                "(removed %.0f g of over-counted usage from statistics)",
                corrected,
                grams_removed,
            )

        # Mark done unconditionally (even when nothing matched) so this one-shot
        # never re-scans the print log on subsequent boots. id/timestamps come
        # from the table's own defaults; "key" is quoted as it's a keyword.
        await conn.execute(
            text('INSERT INTO settings ("key", value) VALUES (:k, :v)'),
            {"k": flag, "v": "true"},
        )


async def _reclassify_sliced_3mf_library_files(conn) -> None:
    """Re-type library rows holding a sliced 3MF that does not say so (#2993).

    ``file_type`` was decided from the filename alone, so a sliced 3MF whose
    name lacks the ``.gcode`` infix landed as a source-only project. That is
    not a rare shape: a plate exported from Studio, or a print dispatched
    through the cloud, reaches the archive as ``Foo.3mf`` with its G-code
    intact, and downloading one and re-importing it produced a library file
    PrintLab refused to offer a Print button for. The forward fix classifies on
    content; this pass reaches the rows already stored.

    One-shot, for the same reason the #2614 backfill is: a genuine source 3MF
    keeps matching ``file_type = '3mf'`` forever, so without the gate every
    boot would re-open every model file in the library.

    External rows are deliberately skipped. They point at a mount that may be
    slow, unmounted, or enormous, and startup is the worst possible place to
    find that out -- the folder's own scan re-types them with no such risk.
    """
    from pathlib import Path

    from sqlalchemy import text

    from backend.app.utils.threemf_tools import carries_gcode

    flag = "_backfill_2993_sliced_3mf_type_done"

    async with conn.begin_nested():
        already = (
            await conn.execute(text('SELECT value FROM settings WHERE "key" = :k'), {"k": flag})
        ).scalar_one_or_none()
        if already:
            return

        rows = (
            await conn.execute(
                text(
                    "SELECT id, file_path FROM library_files "
                    "WHERE file_type = '3mf' AND deleted_at IS NULL "
                    "AND file_path IS NOT NULL AND file_path <> '' "
                    "AND (is_external IS NULL OR is_external = :false_val)"
                ),
                {"false_val": False},
            )
        ).fetchall()

        reclassified = 0
        for row in rows:
            path = Path(row.file_path)
            if not path.is_absolute():
                path = settings.base_dir / row.file_path
            # carries_gcode swallows a missing or unreadable file, so a library
            # with holes in it still finishes the pass.
            if not carries_gcode(path):
                continue
            await conn.execute(
                text("UPDATE library_files SET file_type = 'gcode.3mf' WHERE id = :id"),
                {"id": row.id},
            )
            reclassified += 1

        if reclassified:
            logger.info(
                "[#2993] Re-typed %d library file(s) from source 3MF to sliced -- they carry G-code",
                reclassified,
            )

        # Marked done even when nothing matched, so the scan never repeats.
        await conn.execute(
            text('INSERT INTO settings ("key", value) VALUES (:k, :v)'),
            {"k": flag, "v": "true"},
        )


async def _backfill_archive_bed_temperature(conn) -> None:
    """Fill in ``print_archives.bed_temperature`` for archives written before #2989.

    Bed temperature was read by looking for a ``bed_temperature`` key, which
    BambuStudio does not write -- it stores a per-filament array per plate type
    and names the fitted plate in ``curr_bed_type``. Every archive from a Bambu
    slice therefore stored NULL: 0 of 455 real 3MFs resolved on the install this
    was measured on. The forward fix reads the right array; without this, every
    archive made before it stays blank, and preheat keeps falling back to the
    keep-warm bed temperature when those jobs are reprinted from the queue.

    Only rows that are still NULL are touched, and only from the 3MF already on
    disk -- nothing is invented and nothing already recorded is overwritten. An
    archive whose file is gone (a no-3MF fallback, or one whose 3MF has been
    cleaned up) is skipped and stays NULL, which is the honest answer.

    Gated to run exactly once via a settings flag, like #2614's repair. The
    work itself is repeatable -- it only fills NULLs -- but the rows it cannot
    fill are exactly the ones it would re-open on every boot, and that set grows
    with print history.
    """
    from pathlib import Path

    from sqlalchemy import text

    from backend.app.utils.threemf_tools import extract_bed_temperature_from_3mf

    flag = "_backfill_2989_bed_temperature_done"

    async with conn.begin_nested():
        already = (
            await conn.execute(text('SELECT value FROM settings WHERE "key" = :k'), {"k": flag})
        ).scalar_one_or_none()
        if already is not None:
            # Presence, not truthiness. A flag row that somehow holds an empty
            # string would otherwise re-run and then fail the unique key on the
            # INSERT below -- which, at startup, is a boot loop.
            return

        rows = (
            await conn.execute(
                text(
                    "SELECT id, file_path FROM print_archives "
                    "WHERE bed_temperature IS NULL "
                    "AND file_path IS NOT NULL AND file_path != ''"
                )
            )
        ).fetchall()

        filled = 0
        for row in rows:
            # Per row, and broad, for the reason in the extractor's docstring:
            # nothing above this has a handler, so one unreadable archive must
            # not cost the user their boot. #2614's repair guards its rows the
            # same way.
            try:
                path = Path(row.file_path)
                if not path.is_absolute():
                    path = settings.base_dir / row.file_path
                if not path.exists():
                    continue
                temperature = extract_bed_temperature_from_3mf(path)
            except Exception as exc:
                logger.warning("[#2989] could not read %s for archive %s: %s", row.file_path, row.id, exc)
                continue
            if not temperature:
                continue
            await conn.execute(
                text("UPDATE print_archives SET bed_temperature = :t WHERE id = :id"),
                {"t": temperature, "id": row.id},
            )
            filled += 1

        if filled:
            logger.info(
                "[#2989] Read the bed temperature from the 3MF for %d archive(s) that had none",
                filled,
            )

        # Marked done even when nothing matched, so the rows it could not fill --
        # which are exactly the ones it would re-open every boot -- are not
        # rescanned forever. Same shape as #2614's one-shot.
        await conn.execute(
            text('INSERT INTO settings ("key", value) VALUES (:k, :v)'),
            {"k": flag, "v": "true"},
        )


async def _migrate_drop_library_print_name(conn) -> None:
    """Strip the embedded 3MF Title (``print_name``) from library file metadata (#1489).

    Library files stored the 3MF's ``<metadata name="Title">`` as
    ``file_metadata.print_name`` — generic ("Exported 3D Model") for Bambu
    Studio exports, a marketing title for MakerWorld downloads — and the
    FileManager wrongly preferred it over the filename for the card label,
    search and sort. New imports no longer store it; this clears it from rows
    imported before the fix so existing libraries don't need a rename
    round-trip. Idempotent — rows without the key are untouched.
    """
    from sqlalchemy import text

    async with conn.begin_nested():
        if is_sqlite():
            await conn.execute(
                text(
                    "UPDATE library_files SET file_metadata = json_remove(file_metadata, '$.print_name') "
                    "WHERE json_extract(file_metadata, '$.print_name') IS NOT NULL"
                )
            )
        else:
            # file_metadata is a JSON (not JSONB) column — cast to jsonb for the
            # key-exists test (jsonb_exists, avoiding the `?` operator which
            # clashes with driver parameter syntax) and the `- key` removal.
            await conn.execute(
                text(
                    "UPDATE library_files SET file_metadata = (file_metadata::jsonb - 'print_name')::json "
                    "WHERE jsonb_exists(file_metadata::jsonb, 'print_name')"
                )
            )


async def _migrate_update_auto_link_constraint(conn) -> None:
    """Update the auto_link CHECK constraint to allow Fall C (custom email claim).

    Old formula: auto_link = FALSE OR (require_ev = TRUE AND email_claim = 'email')
    New formula: auto_link = FALSE OR email_claim != 'email' OR require_ev = TRUE

    Only Fall B (email_claim='email' + require_ev=False) remains blocked.
    Fall C (custom claim, e.g. Azure preferred_username/upn) is now allowed.

    PostgreSQL: DROP CONSTRAINT IF EXISTS + ADD new formula via _safe_execute (idempotent).
    SQLite: table recreation when old formula is detected in sqlite_master (idempotent).
    """
    from sqlalchemy import text

    _NEW_FORMULA = "auto_link_existing_accounts = FALSE OR email_claim != 'email' OR require_email_verified = TRUE"
    _CONSTRAINT_NAME = "ck_auto_link_requires_verified_email_claim"

    if not is_sqlite():
        import backend.app.core.database as _db

        await _db._safe_execute(conn, f"ALTER TABLE oidc_providers DROP CONSTRAINT IF EXISTS {_CONSTRAINT_NAME}")
        await _db._safe_execute(
            conn,
            f"ALTER TABLE oidc_providers ADD CONSTRAINT {_CONSTRAINT_NAME} CHECK ({_NEW_FORMULA})",
        )
    else:
        row = (
            await conn.execute(text("SELECT sql FROM sqlite_master WHERE type='table' AND name='oidc_providers'"))
        ).fetchone()
        # Only recreate if the old (more restrictive) formula is still present.
        # Fresh installs created with the new __table_args__ already have the correct formula.
        # Installs without any constraint (pre-SEC-1 upgrades) are skipped — app-level guards suffice.
        if row and "require_email_verified = TRUE AND email_claim = 'email'" in row[0]:
            try:
                async with conn.begin_nested():
                    await conn.execute(text("DROP TABLE IF EXISTS oidc_providers_v2"))
                    await conn.execute(
                        text(
                            "CREATE TABLE oidc_providers_v2 ("
                            "id INTEGER NOT NULL, "
                            "name VARCHAR(100) NOT NULL, "
                            "issuer_url VARCHAR(500) NOT NULL, "
                            "client_id VARCHAR(255) NOT NULL, "
                            "client_secret VARCHAR(512) NOT NULL, "
                            "scopes VARCHAR(500), "
                            "is_enabled BOOLEAN, "
                            "auto_create_users BOOLEAN, "
                            "auto_link_existing_accounts BOOLEAN DEFAULT 0, "
                            "email_claim VARCHAR(64) DEFAULT 'email', "
                            "require_email_verified BOOLEAN DEFAULT 1, "
                            "icon_url TEXT, "
                            "created_at DATETIME DEFAULT CURRENT_TIMESTAMP, "
                            "updated_at DATETIME DEFAULT CURRENT_TIMESTAMP, "
                            "PRIMARY KEY (id), "
                            f"UNIQUE (name), "
                            f"CONSTRAINT {_CONSTRAINT_NAME} CHECK ({_NEW_FORMULA})"
                            ")"
                        )
                    )
                    await conn.execute(
                        text(
                            "INSERT INTO oidc_providers_v2 "
                            "(id, name, issuer_url, client_id, client_secret, scopes, is_enabled, "
                            "auto_create_users, auto_link_existing_accounts, email_claim, "
                            "require_email_verified, icon_url, created_at, updated_at) "
                            "SELECT id, name, issuer_url, client_id, client_secret, scopes, is_enabled, "
                            "auto_create_users, auto_link_existing_accounts, email_claim, "
                            "require_email_verified, icon_url, created_at, updated_at "
                            "FROM oidc_providers"
                        )
                    )
                    original = (await conn.execute(text("SELECT count(*) FROM oidc_providers"))).scalar_one()
                    copied = (await conn.execute(text("SELECT count(*) FROM oidc_providers_v2"))).scalar_one()
                    if copied != original:
                        raise RuntimeError(
                            f"auto_link constraint migration: row count mismatch after copy "
                            f"({original} in source, {copied} in copy)"
                        )
                    await conn.execute(text("DROP TABLE oidc_providers"))
                    await conn.execute(text("ALTER TABLE oidc_providers_v2 RENAME TO oidc_providers"))
            except Exception as exc:
                logger.error(
                    "auto_link constraint update (SQLite table recreation) FAILED: %s",
                    exc,
                    exc_info=True,
                )
                raise


async def _migrate_widen_spoolman_slot_ams_id_range(conn) -> None:
    """Widen ck_ams_id_range on spoolman_slot_assignments to admit AMS-HT (#1274).

    Old formula: (ams_id >= 0 AND ams_id <= 7) OR ams_id = 255
    New formula: (ams_id >= 0 AND ams_id <= 7) OR (ams_id >= 128 AND ams_id <= 191) OR ams_id = 255

    The H2C/H2D AMS-HT reports ams_id 128+. The old constraint rejected every
    AMS-HT slot link with `IntegrityError: CHECK constraint failed: ck_ams_id_range`.

    PostgreSQL: DROP CONSTRAINT IF EXISTS + ADD new formula via _safe_execute.
    SQLite: table recreation when the old (narrower) formula is detected in
    sqlite_master. Fresh installs already have the widened constraint from
    the CREATE TABLE migration above.
    """
    from sqlalchemy import text

    _NEW_FORMULA = "(ams_id >= 0 AND ams_id <= 7) OR (ams_id >= 128 AND ams_id <= 191) OR ams_id = 255"
    _CONSTRAINT_NAME = "ck_ams_id_range"

    if not is_sqlite():
        await _safe_execute(
            conn,
            f"ALTER TABLE spoolman_slot_assignments DROP CONSTRAINT IF EXISTS {_CONSTRAINT_NAME}",
        )
        await _safe_execute(
            conn,
            f"ALTER TABLE spoolman_slot_assignments ADD CONSTRAINT {_CONSTRAINT_NAME} CHECK ({_NEW_FORMULA})",
        )
        return

    row = (
        await conn.execute(
            text("SELECT sql FROM sqlite_master WHERE type='table' AND name='spoolman_slot_assignments'")
        )
    ).fetchone()
    if not row:
        return
    sql = row[0] or ""
    # Already widened by an earlier run or by the fresh-install CREATE TABLE above.
    if "ams_id >= 128" in sql:
        return
    # Pre-migration table without any CHECK constraint at all → leave alone;
    # the app-level validation handles correctness and we don't risk a
    # destructive table rebuild for a constraint that isn't blocking anyone.
    if "ck_ams_id_range" not in sql and "ams_id <= 7" not in sql:
        return

    try:
        async with conn.begin_nested():
            await conn.execute(text("DROP TABLE IF EXISTS spoolman_slot_assignments_v2"))
            await conn.execute(
                text(
                    "CREATE TABLE spoolman_slot_assignments_v2 ("
                    "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                    "printer_id INTEGER NOT NULL REFERENCES printers(id) ON DELETE CASCADE, "
                    f"ams_id INTEGER NOT NULL CHECK ({_NEW_FORMULA}), "
                    "tray_id INTEGER NOT NULL CHECK (tray_id >= 0 AND tray_id <= 3), "
                    "spoolman_spool_id INTEGER NOT NULL, "
                    "assigned_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
                    "CONSTRAINT uq_slot_assignment UNIQUE(printer_id, ams_id, tray_id)"
                    ")"
                )
            )
            await conn.execute(
                text(
                    "INSERT INTO spoolman_slot_assignments_v2 "
                    "(id, printer_id, ams_id, tray_id, spoolman_spool_id, assigned_at) "
                    "SELECT id, printer_id, ams_id, tray_id, spoolman_spool_id, assigned_at "
                    "FROM spoolman_slot_assignments"
                )
            )
            original = (await conn.execute(text("SELECT count(*) FROM spoolman_slot_assignments"))).scalar_one()
            copied = (await conn.execute(text("SELECT count(*) FROM spoolman_slot_assignments_v2"))).scalar_one()
            if copied != original:
                raise RuntimeError(
                    f"spoolman_slot_assignments migration: row count mismatch after copy "
                    f"({original} in source, {copied} in copy)"
                )
            await conn.execute(text("DROP TABLE spoolman_slot_assignments"))
            await conn.execute(text("ALTER TABLE spoolman_slot_assignments_v2 RENAME TO spoolman_slot_assignments"))
            # The index sits on the renamed table; recreate it idempotently
            # to handle older sqlite versions that don't auto-rename indexes.
            await conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_slot_assignment_spool "
                    "ON spoolman_slot_assignments (spoolman_spool_id)"
                )
            )
    except Exception as exc:
        logger.error(
            "spoolman_slot_assignments ck_ams_id_range widening (SQLite table recreation) FAILED: %s",
            exc,
            exc_info=True,
        )
        raise


# Historical failure-reason labels, mapped to the canonical key that replaced
# them (issue #2974).
#
# Three writers used to put three different spellings of one cause into
# ``failure_reason``: the backend wrote English display labels, older versions
# of the archive editor wrote the *translated* label in whatever locale that
# user was running, and two stale-archive paths wrote English prose sentences.
# The Failure Analysis widget groups on the raw column, so one real cause could
# occupy several buckets -- measured on a live install before this landed: 91
# rows reading "User cancelled" beside 1 reading "userCancelled", which in an
# English UI rendered as the same words twice with different counts.
#
# This is deliberately a FROZEN SNAPSHOT rather than something derived from the
# locale files at run time. It maps values as they were written historically; if
# a translation is reworded tomorrow, the old string is still what sits in the
# database and still has to map. Regenerating it from ``en.ts`` and friends
# would silently stop recognising the very rows it exists to convert.
#
# Every label here resolves to exactly one key -- verified across all 14 locales
# with no collisions -- so the conversion is exact rather than a best guess. A
# value that is NOT in this map (free text from an older build, a translation
# since edited) is deliberately left alone: it already renders through the
# ``defaultValue`` fallback in both the editor and the Statistics breakdown, and
# guessing at it would be worse than leaving one honest string in its own bucket.
_LEGACY_FAILURE_REASON_LABELS: dict[str, str] = {
    "Adhesion failure": "adhesionFailure",
    "Agotamiento del filamento": "filamentRunout",
    "Alabeo": "warping",
    "Altro": "other",
    "Annullato dall'utente": "userCancelled",
    "Annulé par l'utilisateur": "userCancelled",
    "Aucune mise à jour d'état reçue": "noStatusUpdate",
    "Autre": "other",
    "Az ekstrüzyon": "underExtrusion",
    "Bico entupido": "cloggedNozzle",
    "Boquilla obstruida": "cloggedNozzle",
    "Buse bouchée": "cloggedNozzle",
    "Bükülme": "warping",
    "Cancelada por el usuario": "userCancelled",
    "Cancelado pelo usuário": "userCancelled",
    "Clogged nozzle": "cloggedNozzle",
    "Corte de corriente": "powerFailure",
    "Coupure courant": "powerFailure",
    "Deformazione": "warping",
    "Deslocamento de camada": "layerShift",
    "Desplazamiento de capa": "layerShift",
    "Diğer": "other",
    "Door gebruiker geannuleerd": "userCancelled",
    "Draadvorming": "stringing",
    "Durum güncellemesi alınmadı": "noStatusUpdate",
    "Décalage de couche": "layerShift",
    "Défaut d'adhésion": "adhesionFailure",
    "Empenamento": "warping",
    "Espagueti / Desprendido": "spaghettiDetached",
    "Fadenziehen": "stringing",
    "Falha de adesão": "adhesionFailure",
    "Falha de energia": "powerFailure",
    "Fallimento adesione": "adhesionFailure",
    "Fallo de adhesión": "adhesionFailure",
    "Filament aufgebraucht": "filamentRunout",
    "Filament bitti": "filamentRunout",
    "Filament fini": "filamentRunout",
    "Filament op": "filamentRunout",
    "Filament runout": "filamentRunout",
    "Filamento": "stringing",
    "Filamento esaurito": "filamentRunout",
    "Fim do filamento": "filamentRunout",
    "Fios": "stringing",
    "Geen statusupdate ontvangen": "noStatusUpdate",
    "Güç kesintisi": "powerFailure",
    "Haftungsfehler": "adhesionFailure",
    "Hechtingsprobleem": "adhesionFailure",
    "Hilos": "stringing",
    "Katman kayması": "layerShift",
    "Kein Statusupdate empfangen": "noStatusUpdate",
    "Kromtrekken": "warping",
    "Kullanıcı iptal etti": "userCancelled",
    "Laagverschuiving": "layerShift",
    "Layer shift": "layerShift",
    "Mancanza corrente": "powerFailure",
    "Nenhuma atualização de status recebida": "noStatusUpdate",
    "Nessun aggiornamento di stato ricevuto": "noStatusUpdate",
    "No se recibió actualización de estado": "noStatusUpdate",
    "No status update received": "noStatusUpdate",
    "Onderextrusie": "underExtrusion",
    "Other": "other",
    "Otro": "other",
    "Outro": "other",
    "Overig": "other",
    "Power failure": "powerFailure",
    "Schichtversatz": "layerShift",
    "Sonstiges": "other",
    "Sotto-estrusione": "underExtrusion",
    "Sous-extrusion": "underExtrusion",
    "Spagetti / Ayrılmış": "spaghettiDetached",
    "Spaghetti / Abgelöst": "spaghettiDetached",
    "Spaghetti / Destacado": "spaghettiDetached",
    "Spaghetti / Detached": "spaghettiDetached",
    "Spaghetti / Détaché": "spaghettiDetached",
    "Spaghetti / losgeraakt": "spaghettiDetached",
    "Spaghetti / staccato": "spaghettiDetached",
    "Spostamento layer": "layerShift",
    "Stale - print likely cancelled or failed without status update": "noStatusUpdate",
    "Stale - reconciled after reconnect, end time unknown": "noStatusUpdate",
    "Stringing": "stringing",
    "Stringing (Cheveux d'ange)": "stringing",
    "Stromausfall": "powerFailure",
    "Stroomuitval": "powerFailure",
    "Subextrusión": "underExtrusion",
    "Subextrusão": "underExtrusion",
    "Tıkalı nozul": "cloggedNozzle",
    "Ugello intasato": "cloggedNozzle",
    "Under-extrusion": "underExtrusion",
    "Unterextrusion": "underExtrusion",
    "User cancelled": "userCancelled",
    "Verformung": "warping",
    "Verstopfte Düse": "cloggedNozzle",
    "Verstopte nozzle": "cloggedNozzle",
    "Vom Benutzer abgebrochen": "userCancelled",
    "Warping": "warping",
    "Warping (Déformation)": "warping",
    "Yapışma başarısız": "adhesionFailure",
    "İplik oluşumu": "stringing",
    "Биття філаменту": "filamentRunout",
    "Викривлення": "warping",
    "Другое": "other",
    "Закончился филамент": "filamentRunout",
    "Засмічене сопло": "cloggedNozzle",
    "Засор сопла": "cloggedNozzle",
    "Збій живлення": "powerFailure",
    "Зсув шару": "layerShift",
    "Користувач скасовано": "userCancelled",
    "Коробление": "warping",
    "Нанизування": "stringing",
    "Недоэкструзия": "underExtrusion",
    "Обновление статуса не получено": "noStatusUpdate",
    "Оновлення статусу не отримано": "noStatusUpdate",
    "Отменено пользователем": "userCancelled",
    "Плохая адгезия к столу": "adhesionFailure",
    "Порушення адгезії": "adhesionFailure",
    "Підвидавлювання": "underExtrusion",
    "Сбой питания": "powerFailure",
    "Сдвиг слоёв": "layerShift",
    "Спагетти / отрыв детали": "spaghettiDetached",
    "Спагетті / Відр": "spaghettiDetached",
    "Стрингинг": "stringing",
    "інше": "other",
    "その他": "other",
    "ステータス更新を受信できませんでした": "noStatusUpdate",
    "スパゲッティ / 剥離": "spaghettiDetached",
    "ノズル詰まり": "cloggedNozzle",
    "フィラメント切れ": "filamentRunout",
    "ユーザーによるキャンセル": "userCancelled",
    "レイヤーシフト": "layerShift",
    "使用者取消": "userCancelled",
    "其他": "other",
    "反り": "warping",
    "喷嘴堵塞": "cloggedNozzle",
    "噴嘴堵塞": "cloggedNozzle",
    "定着不良": "adhesionFailure",
    "层偏移": "layerShift",
    "層偏移": "layerShift",
    "押出不足": "underExtrusion",
    "拉丝": "stringing",
    "拉丝 / 脱落": "spaghettiDetached",
    "拉絲": "stringing",
    "拉絲 / 脫落": "spaghettiDetached",
    "挤出不足": "underExtrusion",
    "擠出不足": "underExtrusion",
    "断电": "powerFailure",
    "斷電": "powerFailure",
    "未收到状态更新": "noStatusUpdate",
    "未收到狀態更新": "noStatusUpdate",
    "用户取消": "userCancelled",
    "糸引き": "stringing",
    "翘曲": "warping",
    "翹曲": "warping",
    "耗材用完": "filamentRunout",
    "附着力失败": "adhesionFailure",
    "附著力失敗": "adhesionFailure",
    "電源障害": "powerFailure",
    "기타": "other",
    "노즐 막힘": "cloggedNozzle",
    "레이어 시프트": "layerShift",
    "사용자 취소": "userCancelled",
    "상태 업데이트를 받지 못함": "noStatusUpdate",
    "스트링": "stringing",
    "스파게티 / 분리": "spaghettiDetached",
    "압출 부족": "underExtrusion",
    "전원 실패": "powerFailure",
    "접착 실패": "adhesionFailure",
    "필라멘트 소진": "filamentRunout",
    "휨": "warping",
}


async def _table_has_column(conn, table: str, column: str) -> bool:
    """Whether ``table`` has ``column``, on either dialect.

    ``table`` is interpolated into the SQLite PRAGMA (it cannot be bound), so
    callers pass literals only.
    """
    from sqlalchemy import text

    if is_sqlite():
        result = await conn.execute(text(f"PRAGMA table_info({table})"))
        return any(row[1] == column for row in result)
    result = await conn.execute(
        text("SELECT 1 FROM information_schema.columns WHERE table_name = :table AND column_name = :col"),
        {"table": table, "col": column},
    )
    return result.first() is not None


async def _sqlite_table_exists(conn, name: str) -> bool:
    from sqlalchemy import text

    result = await conn.execute(text("SELECT 1 FROM sqlite_master WHERE name = :name"), {"name": name})
    return result.first() is not None


async def _migrate_failure_reason_vocabulary(conn):
    """Fold historical failure-reason labels onto the canonical keys (#2974).

    ``print_archives.failure_reason`` and ``print_log_entries.failure_reason``
    accumulated three spellings of the same cause -- see
    ``_LEGACY_FAILURE_REASON_LABELS`` for who wrote what. The PATCH route in
    ``api/routes/print_log.py`` has enforced the key vocabulary for a while and
    ``derive_failure_reason`` now produces it too, so this is the one-time pass
    that brings existing rows in line.

    Deliberately NOT gated behind a settings flag, unlike the #2614 backfill.
    The statement is self-terminating -- it only matches values in the map, and
    a key is never a label, so a second run updates nothing -- which makes the
    flag pure overhead. It would also be actively wrong: a user who restores an
    older database, or upgrades through this version twice, would carry the flag
    with none of the conversion, and their legacy rows would never be touched
    again. Cheap and repeatable beats one-shot here.
    """
    from collections import defaultdict

    from sqlalchemy import bindparam, text

    # Invert the map before issuing anything: 168 labels collapse onto 12 keys,
    # so one UPDATE per key with an IN list is 24 statements rather than 336
    # single-value ones on every boot. Identity rows (an en.ts label that is
    # spelled the same as its own key) are dropped -- they would match and
    # rewrite themselves to the value they already hold.
    by_key: dict[str, list[str]] = defaultdict(list)
    for label, key in _LEGACY_FAILURE_REASON_LABELS.items():
        if label != key:
            by_key[key].append(label)

    all_labels = [label for labels in by_key.values() for label in labels]

    total = 0
    async with conn.begin_nested():
        # nosec B608 — the only interpolated fragment is `table`, which the loop
        # below draws from a literal tuple; no caller value reaches the string.
        # Both the key and the label list are bound parameters. A table name
        # cannot be expressed as one, which is why it is interpolated at all.
        for table in ("print_archives", "print_log_entries"):
            # A database older than #1378 has no print_log_entries.failure_reason
            # yet (a later ALTER in run_migrations adds it). Such a table cannot
            # hold a legacy label, and querying it crashed startup with "no such
            # column: failure_reason".
            if not await _table_has_column(conn, table, "failure_reason"):
                continue
            has_work = (
                await conn.execute(
                    text(
                        f"SELECT 1 FROM {table} WHERE failure_reason IN :labels LIMIT 1"  # noqa: S608  # nosec B608
                    ).bindparams(bindparam("labels", expanding=True)),
                    {"labels": all_labels},
                )
            ).first() is not None
            if not has_work:
                continue
            if table == "print_archives" and is_sqlite() and await _sqlite_table_exists(conn, "archive_fts"):
                # Same trap as the plate_id backfill further down: archives
                # created before the external-content FTS index existed were
                # never indexed, and the AFTER UPDATE trigger's FTS 'delete' on
                # such a row fails with "database disk image is malformed".
                # Rebuild first so every row is present. Only when there is
                # work, since a rebuild re-reads every archive.
                await conn.execute(text("INSERT INTO archive_fts(archive_fts) VALUES('rebuild')"))
            for key, labels in by_key.items():
                result = await conn.execute(
                    text(
                        f"UPDATE {table} SET failure_reason = :key "  # noqa: S608  # nosec B608
                        "WHERE failure_reason IN :labels"
                    ).bindparams(bindparam("key"), bindparam("labels", expanding=True)),
                    {"key": key, "labels": labels},
                )
                total += result.rowcount or 0

    if total:
        logger.info("[#2974] converted %d failure_reason value(s) to the canonical vocabulary", total)


async def _migrate_confirm_prompt_body_template(conn) -> None:
    """Replace the one-tap verdict URLs in the outcome prompt's body (#1898).

    The first shape of this template put ``{good_url}`` and ``{reject_url}``
    into the message body, where a link unfurler, a mail gateway or a proxy
    reaches them and spends the single-use token before the operator has read
    the question. The body now carries ``{confirm_url}``, which only opens the
    archive in PrintLab; the capability links travel in the ntfy action buttons
    and the Telegram inline keyboard instead.

    Rewrites only a body that is still the old default verbatim — an admin who
    edited the template keeps their own text. Same shape as the two template
    renames below.
    """
    from sqlalchemy import text

    await conn.execute(
        text("UPDATE notification_templates SET body_template = :new WHERE event_type = :et AND body_template = :old"),
        {
            "new": "{printer}: {filename}\nConfirm: {confirm_url}",
            "et": "print_confirm_request",
            "old": "{printer}: {filename}\nGood: {good_url}\nReject: {reject_url}",
        },
    )


async def _migrate_create_supplier_tables(conn) -> None:
    """Create the supplier tables on databases that predate #2988.

    ``Base.metadata.create_all()`` covers fresh installs; upgrades get the
    tables here, following the ``_migrate_create_finance_tables`` shape.
    ``spool_suppliers`` deliberately has NO ON DELETE CASCADE on the supplier
    side — the API refuses to delete a referenced supplier (409) so
    assignments can never silently orphan.
    """
    if is_sqlite():
        statements = [
            """
            CREATE TABLE IF NOT EXISTS suppliers (
                id INTEGER PRIMARY KEY,
                name VARCHAR(200) NOT NULL,
                name_key VARCHAR(200) NOT NULL,
                website VARCHAR(500),
                customer_number VARCHAR(100),
                note VARCHAR(500),
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS spool_suppliers (
                id INTEGER PRIMARY KEY,
                spool_id INTEGER NOT NULL REFERENCES spool(id) ON DELETE CASCADE,
                supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
                supplier_article_number VARCHAR(100),
                quoted_price_per_kg FLOAT,
                is_purchase_source BOOLEAN NOT NULL DEFAULT 0,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CONSTRAINT uq_spool_suppliers_spool_supplier UNIQUE (spool_id, supplier_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS spoolman_spool_suppliers (
                id INTEGER PRIMARY KEY,
                spoolman_spool_id INTEGER NOT NULL,
                supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
                supplier_article_number VARCHAR(100),
                quoted_price_per_kg FLOAT,
                is_purchase_source BOOLEAN NOT NULL DEFAULT 0,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CONSTRAINT uq_spoolman_spool_suppliers_pair UNIQUE (spoolman_spool_id, supplier_id)
            )
            """,
        ]
    else:
        statements = [
            """
            CREATE TABLE IF NOT EXISTS suppliers (
                id SERIAL PRIMARY KEY,
                name VARCHAR(200) NOT NULL,
                name_key VARCHAR(200) NOT NULL,
                website VARCHAR(500),
                customer_number VARCHAR(100),
                note VARCHAR(500),
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS spool_suppliers (
                id SERIAL PRIMARY KEY,
                spool_id INTEGER NOT NULL REFERENCES spool(id) ON DELETE CASCADE,
                supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
                supplier_article_number VARCHAR(100),
                quoted_price_per_kg FLOAT,
                is_purchase_source BOOLEAN NOT NULL DEFAULT FALSE,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CONSTRAINT uq_spool_suppliers_spool_supplier UNIQUE (spool_id, supplier_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS spoolman_spool_suppliers (
                id SERIAL PRIMARY KEY,
                spoolman_spool_id INTEGER NOT NULL,
                supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
                supplier_article_number VARCHAR(100),
                quoted_price_per_kg FLOAT,
                is_purchase_source BOOLEAN NOT NULL DEFAULT FALSE,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CONSTRAINT uq_spoolman_spool_suppliers_pair UNIQUE (spoolman_spool_id, supplier_id)
            )
            """,
        ]
    for statement in statements:
        await _safe_execute(conn, statement)
    # The model declares index=True on these; fresh installs get them from
    # create_all(), migrated databases need them spelled out.
    await _safe_execute(conn, "CREATE INDEX IF NOT EXISTS ix_suppliers_name ON suppliers (name)")
    await _migrate_supplier_name_key(conn)
    await _safe_execute(conn, "CREATE INDEX IF NOT EXISTS ix_spool_suppliers_spool_id ON spool_suppliers (spool_id)")
    await _safe_execute(
        conn, "CREATE INDEX IF NOT EXISTS ix_spool_suppliers_supplier_id ON spool_suppliers (supplier_id)"
    )
    await _safe_execute(
        conn,
        "CREATE INDEX IF NOT EXISTS ix_spoolman_spool_suppliers_spoolman_spool_id"
        " ON spoolman_spool_suppliers (spoolman_spool_id)",
    )
    await _safe_execute(
        conn,
        "CREATE INDEX IF NOT EXISTS ix_spoolman_spool_suppliers_supplier_id ON spoolman_spool_suppliers (supplier_id)",
    )


async def _migrate_supplier_name_key(conn) -> None:
    """Backfill ``suppliers.name_key`` and collapse case-insensitive duplicates (#2988).

    The unique index cannot simply be created: a database written by an
    earlier build of this branch is allowed to hold two suppliers whose names
    differ only in case, and ``CREATE UNIQUE INDEX`` refuses to build over
    them. ``_safe_execute`` re-raises that IntegrityError, which would abort
    startup with no route to recovery from the UI — the same trap
    ``_migrate_location_ha_sensor_unique_binding`` clears first.

    Colliding rows are merged rather than deleted, because a supplier is
    referenced: the oldest row wins (it is the one assignments and the CSV
    import already resolved to), its empty fields are filled from the
    duplicate, every assignment is re-pointed to it, and only then is the
    duplicate dropped. An assignment the surviving row already holds for the
    same spool is dropped instead of re-pointed — the (spool, supplier) pair
    is unique.
    """
    from sqlalchemy import text

    from backend.app.models.supplier import supplier_name_key

    # Only a table written by an earlier build of this branch lacks the column
    # (the CREATE TABLE above declares it NOT NULL). ADD COLUMN cannot carry
    # NOT NULL without a default, so it is added nullable, backfilled below and
    # tightened afterwards where the database can do that in place.
    await _safe_execute(conn, "ALTER TABLE suppliers ADD COLUMN name_key VARCHAR(200)")

    async with conn.begin_nested():
        rows = (
            await conn.execute(
                text("SELECT id, name, name_key, website, customer_number, note FROM suppliers ORDER BY id")
            )
        ).fetchall()
        kept: dict[str, int] = {}
        for row in rows:
            key = supplier_name_key(row.name or "")
            winner_id = kept.get(key)
            if winner_id is None:
                kept[key] = row.id
                if row.name_key != key:
                    await conn.execute(
                        text("UPDATE suppliers SET name_key = :key WHERE id = :id"),
                        {"key": key, "id": row.id},
                    )
                continue
            params = {"keep": winner_id, "drop": row.id}
            await conn.execute(
                text(
                    "DELETE FROM spool_suppliers WHERE supplier_id = :drop AND spool_id IN "
                    "(SELECT spool_id FROM spool_suppliers WHERE supplier_id = :keep)"
                ),
                params,
            )
            await conn.execute(text("UPDATE spool_suppliers SET supplier_id = :keep WHERE supplier_id = :drop"), params)
            await conn.execute(
                text(
                    "DELETE FROM spoolman_spool_suppliers WHERE supplier_id = :drop AND spoolman_spool_id IN "
                    "(SELECT spoolman_spool_id FROM spoolman_spool_suppliers WHERE supplier_id = :keep)"
                ),
                params,
            )
            await conn.execute(
                text("UPDATE spoolman_spool_suppliers SET supplier_id = :keep WHERE supplier_id = :drop"), params
            )
            await conn.execute(
                text(
                    "UPDATE suppliers SET website = COALESCE(website, :website), "
                    "customer_number = COALESCE(customer_number, :customer_number), "
                    "note = COALESCE(note, :note) WHERE id = :keep"
                ),
                {
                    "website": row.website,
                    "customer_number": row.customer_number,
                    "note": row.note,
                    "keep": winner_id,
                },
            )
            await conn.execute(text("DELETE FROM suppliers WHERE id = :drop"), {"drop": row.id})
            logger.info("Merged duplicate supplier %r (id=%s) into id=%s", row.name, row.id, winner_id)

    # Superseded by ix_suppliers_name_key: lower(name) folds ASCII only, so it
    # never enforced the rule for non-ASCII names in the first place.
    await _safe_execute(conn, "DROP INDEX IF EXISTS uq_suppliers_name_lower")
    await _safe_execute(conn, "CREATE UNIQUE INDEX IF NOT EXISTS ix_suppliers_name_key ON suppliers (name_key)")
    # NULLs never collide in a unique index, so the guarantee belongs in the
    # schema, as create_all() declares it on fresh installs. Every row has a
    # key by now. SQLite cannot alter a column in place; there the ORM hook on
    # Supplier.name is what writes it.
    if not is_sqlite():
        await _safe_execute(conn, "ALTER TABLE suppliers ALTER COLUMN name_key SET NOT NULL")


async def _migrate_rename_ha_sensor_alert_template(conn) -> None:
    """Rename the ha_sensor_alert template to "Printer Sensor Alert" (#2824).

    Renames only if ``name`` is still the old default — an admin who renamed
    the template themselves keeps their custom name.
    """
    from sqlalchemy import text

    await conn.execute(
        text("UPDATE notification_templates SET name = :new WHERE event_type = :et AND name = :old"),
        {"new": "Printer Sensor Alert", "et": "ha_sensor_alert", "old": "Home Assistant Sensor Alert"},
    )


_STOCK_ALERT_TEMPLATE_BODIES = {
    "stock_reorder_alert": (
        "{material} ({brand}) has reached the reorder point.\nStock: {stock_g}g | Rate: {rate_g_day}g/day | Days left: {days_left}d\nReorder now to avoid a stock break.",
        "{material} {subtype} {color} ({brand}) has reached the reorder point.\nStock: {stock_g}g | Rate: {rate_g_day}g/day | Days left: {days_left}d\nReorder now to avoid a stock break.",
    ),
    "stock_break_alert": (
        "{material} ({brand}) will run out before replenishment arrives.\nStock: {stock_g}g | Rate: {rate_g_day}g/day | Lead time: {lead_time_days}d\nOnly {days_left}d of stock remaining — order immediately.",
        "{material} {subtype} {color} ({brand}) will run out before replenishment arrives.\nStock: {stock_g}g | Rate: {rate_g_day}g/day | Lead time: {lead_time_days}d\nOnly {days_left}d of stock remaining — order immediately.",
    ),
}


async def _migrate_stock_alert_template_sku_variables(conn) -> None:
    """Give the stock alert templates {subtype} and {color} (#2955).

    Updates a body only while it is still the shipped default, so an admin's own
    wording is kept.
    """
    from sqlalchemy import text

    for event_type, (old, new) in _STOCK_ALERT_TEMPLATE_BODIES.items():
        await conn.execute(
            text(
                "UPDATE notification_templates SET body_template = :new WHERE event_type = :et AND body_template = :old"
            ),
            {"new": new, "et": event_type, "old": old},
        )


async def _migrate_location_ha_sensor_unique_binding(conn) -> None:
    """Unique index on location_ha_sensors (location_id, entity_id) (#2824).

    Same name and shape as the Index in the model, so fresh installs (which
    get it from create_all) and upgraded ones end up identical.

    Rows that already violate it — duplicates slipped in through the pre-index
    race — are collapsed to the oldest row first, because CREATE UNIQUE INDEX
    refuses to build over duplicates and _safe_execute would re-raise that,
    aborting startup. The oldest row wins: it is the one the card and the
    poller cache were already keyed on.
    """
    from sqlalchemy import text

    async with conn.begin_nested():
        await conn.execute(
            text(
                "DELETE FROM location_ha_sensors WHERE id NOT IN ("
                "SELECT MIN(id) FROM location_ha_sensors GROUP BY location_id, entity_id)"
            )
        )
    await _safe_execute(
        conn,
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_location_ha_sensors_location_entity "
        "ON location_ha_sensors (location_id, entity_id)",
    )


async def _migrate_drop_ams_slot_locations(conn) -> None:
    """Remove imported AMS slot markers from the storage-location catalogue.

    PrintLab used to record which slot a spool was loaded into by writing
    "<printer> - AMS A1" into Spoolman's ``location`` field. That writer went
    away when Storage Location became something the user picks (#1114), but the
    strings stayed on people's Spoolman spools, and
    ``sync_locations_from_spoolman`` imported every distinct one -- so a printer
    slot turned up in the Storage Location dropdown as somewhere to put a spool
    away. Worse, they could not be cleared by hand: the delete route refuses a
    location that has spools, and in Spoolman mode it counts them by matching
    that same string, so every marker still on a loaded spool answered 409.

    The import now skips them (``is_ams_slot_location``); this clears the ones
    already in the catalogue. A row is only deleted when no spool in this
    database points at it -- neither by ``location_id`` nor by a legacy
    free-text ``storage_location`` -- so an internal-mode user who has
    deliberately filed spools under such a name keeps it, dropdown entry and
    all.

    Spools in Spoolman are not consulted and not touched: their ``location``
    strings are the user's data on the user's server, and one that still reads
    "H2D-1 - AMS A1" in the inventory list is telling the truth about what
    Spoolman holds. It simply stops being offered as a destination, which is
    the whole point -- those are exactly the markers this cleans up.
    """
    from sqlalchemy import text

    from backend.app.services.location_service import is_ams_slot_location, location_name_key

    flag = "_cleanup_ams_slot_locations_done"

    async with conn.begin_nested():
        already = (
            await conn.execute(text('SELECT value FROM settings WHERE "key" = :k'), {"k": flag})
        ).scalar_one_or_none()
        if already:
            return

        rows = (await conn.execute(text("SELECT id, name FROM locations"))).fetchall()
        removed = []
        for row in rows:
            if not is_ams_slot_location(row.name):
                continue
            in_use = (
                await conn.execute(
                    text(
                        "SELECT COUNT(*) FROM spool WHERE location_id = :id "
                        "OR LOWER(TRIM(COALESCE(storage_location, ''))) = :key"
                    ),
                    {"id": row.id, "key": location_name_key(row.name)},
                )
            ).scalar_one()
            if in_use:
                continue
            await conn.execute(text("DELETE FROM locations WHERE id = :id"), {"id": row.id})
            removed.append(row.name)

        if removed:
            logger.info(
                "Removed %d AMS slot marker(s) from the storage-location catalogue: %s",
                len(removed),
                ", ".join(sorted(removed)),
            )

        await conn.execute(
            text('INSERT INTO settings ("key", value) VALUES (:k, :v)'),
            {"k": flag, "v": "true"},
        )


async def _migrate_repair_rfid_core_weight(conn) -> None:
    """Correct the tare of RFID-added spools that took the wrong catalogue row (#2909).

    A Bambu roll arrives on the 250 g Low Temp spool, but the lookup that gave
    an auto-added spool its ``core_weight`` asked for the first row whose name
    starts "Bambu Lab" and took whatever came back. There are three, and which
    one is first is up to the database: SQLite returns insertion order in
    practice, Postgres promises nothing once the table has seen an update. So
    the same roll could be recorded with a 216 g High Temp tare on one install
    and correctly on another, and the reporting instance here got 216.

    The tare is not cosmetic. A spool weighed on SpoolBuddy has its remaining
    filament worked out as ``scale reading - core_weight``, so a 34 g low tare
    credits the roll with 34 g of filament that is not there and writes a
    ``weight_used`` 34 g short. That error is a constant: every later print
    adds to ``weight_used`` on top of it, so adding the difference back is an
    exact repair however much has been printed since. Only rows that have
    actually been weighed carry it -- a spool that was never on the scale has
    a ``weight_used`` derived from the AMS remaining percentage, which the tare
    never touched.

    Which rows: ``data_origin = 'rfid_auto'`` narrows it to spools this code
    path created, and a ``core_weight`` matching one of the *other* Bambu
    catalogue rows is the signature of the broken lookup. Reading the weights
    out of the catalogue rather than hardcoding 216 and 253 keeps it correct on
    an install whose catalogue has been edited.

    One case cannot be told apart and is stated rather than hidden: a user who
    moved an RFID roll onto a genuine High Temp spool and set its tare to 216
    by hand looks identical to a row the lookup got wrong, and is normalised
    with them. Keying on ``core_weight_catalog_id IS NULL`` instead would not
    have rescued them -- the spool form's weight picker auto-selects the only
    catalogue row matching the weight and writes its id on the next save, so
    that column says only whether the form was ever opened.

    Gated to run exactly once via a settings flag, so a user who deliberately
    sets one of these tares afterwards keeps it.
    """
    from sqlalchemy import bindparam, text

    # The same two values the creating path uses, imported rather than repeated:
    # a repair that looked for a different row than the code writes would leave
    # the tare it was built to correct in place. Imported inside the function to
    # keep this module free of a service-layer dependency at import time.
    from backend.app.services.spool_tag_matcher import (
        BAMBU_PLASTIC_SPOOL_CATALOG_NAME,
        BAMBU_PLASTIC_SPOOL_CORE_WEIGHT,
    )

    flag = "_backfill_2909_rfid_core_weight_done"

    async with conn.begin_nested():
        already = (
            await conn.execute(text('SELECT value FROM settings WHERE "key" = :k'), {"k": flag})
        ).scalar_one_or_none()
        if already:
            return

        # The row that names the spool an RFID roll actually arrives on. Its
        # absence is not an error -- a catalogue the user has pruned still gets
        # the documented default.
        correct = (
            await conn.execute(
                text("SELECT id, weight FROM spool_catalog WHERE UPPER(name) = :name ORDER BY id LIMIT 1"),
                {"name": BAMBU_PLASTIC_SPOOL_CATALOG_NAME.upper()},
            )
        ).fetchone()
        correct_id = correct[0] if correct else None
        correct_weight = correct[1] if correct else BAMBU_PLASTIC_SPOOL_CORE_WEIGHT

        bambu_weights = {
            row[0]
            for row in (
                await conn.execute(
                    text("SELECT weight FROM spool_catalog WHERE UPPER(name) LIKE :prefix"),
                    {"prefix": "BAMBU LAB%"},
                )
            ).fetchall()
        }
        wrong_weights = sorted(bambu_weights - {correct_weight})

        repaired = 0
        reweighed = 0
        if wrong_weights:
            rows = (
                await conn.execute(
                    text(
                        "SELECT id, core_weight, label_weight, weight_used, last_weighed_at FROM spool "
                        "WHERE data_origin = 'rfid_auto' AND core_weight IN :wrong"
                    ).bindparams(bindparam("wrong", expanding=True)),
                    {"wrong": wrong_weights},
                )
            ).fetchall()

            for row in rows:
                delta = correct_weight - row.core_weight
                weight_used = row.weight_used or 0.0
                if row.last_weighed_at is not None:
                    weight_used = min(max(0.0, weight_used + delta), float(row.label_weight or 0))
                    reweighed += 1
                await conn.execute(
                    text(
                        "UPDATE spool SET core_weight = :cw, core_weight_catalog_id = :cid, "
                        "weight_used = :wu WHERE id = :id"
                    ),
                    {"cw": correct_weight, "cid": correct_id, "wu": weight_used, "id": row.id},
                )
                repaired += 1

        if repaired:
            logger.info(
                "[#2909] Corrected the spool tare on %d RFID-added spool(s) to %d g; "
                "%d of them had been weighed and had their used weight adjusted with it",
                repaired,
                correct_weight,
                reweighed,
            )

        # Marked done even when nothing matched, so the one-shot never reopens
        # a tare the user has since set for themselves.
        await conn.execute(
            text('INSERT INTO settings ("key", value) VALUES (:k, :v)'),
            {"k": flag, "v": "true"},
        )


async def _migrate_backfill_variant_groups(conn) -> None:
    """Build variant groups from the slice provenance already on disk (#671 / #2570).

    ``sliced_from_library_file_id`` has been stamped into ``file_metadata`` by the
    Slice button (routes/library.py) and the pipeline runner (routes/pipeline_runs.py)
    since those features shipped, and until now nothing ever read it back — the
    link existed but was inert. This promotes it to real group membership so an
    existing library arrives with its slice sets already grouped instead of
    requiring the user to re-declare by hand what PrintLab itself recorded.

    Only sources with **two or more** sliced children carrying **distinct**
    ``sliced_for_model`` values produce a group:

    - Fewer than two candidates is not a choice, and a one-member group would
      change nothing at print time while creating a row per sliced file in every
      library on earth.
    - Two children sliced for the same printer are not alternatives — the
      resolver has no basis to prefer one, so grouping them would turn a
      harmless duplicate into an arbitrary pick. Those sources are skipped
      whole; the user can still group them by hand and choose an order.

    The unsliced source file is deliberately not a member. It has no
    ``sliced_for_model``, so it can never be a dispatch candidate; showing it
    alongside its variants is a File Manager listing concern, which is out of
    scope.

    Idempotent: only files with no group yet are considered, so a re-run after a
    partial apply resumes rather than duplicating, and a user who has since
    ungrouped files by hand does not get them silently regrouped.
    """
    from sqlalchemy import text

    from backend.app.models.library import FileVariantGroup

    if is_sqlite():
        source_expr = "json_extract(file_metadata, '$.sliced_from_library_file_id')"
        model_expr = "json_extract(file_metadata, '$.sliced_for_model')"
    else:
        # file_metadata is JSON, not JSONB — cast before using the -> operators,
        # matching _migrate_drop_library_print_name above.
        source_expr = "file_metadata::jsonb->>'sliced_from_library_file_id'"
        model_expr = "file_metadata::jsonb->>'sliced_for_model'"

    async with conn.begin_nested():
        # nosec B608 — the only interpolated fragments are the two dialect
        # literals assigned directly above; both branches are constants and no
        # caller value reaches this string. They are JSON *expressions*, not
        # values, so a bind parameter cannot express them.
        rows = (
            await conn.execute(
                text(
                    f"SELECT id, {source_expr} AS source_id, {model_expr} AS model "  # nosec B608
                    "FROM library_files "
                    f"WHERE {source_expr} IS NOT NULL AND {model_expr} IS NOT NULL "
                    "AND variant_group_id IS NULL AND deleted_at IS NULL "
                    "ORDER BY id"
                )
            )
        ).fetchall()

        by_source: dict[str, list[tuple[int, str]]] = {}
        for file_id, source_id, model in rows:
            by_source.setdefault(str(source_id), []).append((file_id, str(model)))

        for source_id, members in by_source.items():
            if len(members) < 2:
                continue
            models = [m for _, m in members]
            if len(set(models)) != len(models):
                # Same printer sliced twice — ambiguous, leave it to the user.
                continue

            # Name the group after the source file when it is still around; its
            # filename is what the user recognises. A deleted source leaves the
            # variants perfectly usable, so fall back rather than skip.
            name_row = (
                await conn.execute(
                    text("SELECT filename FROM library_files WHERE id = :sid"),
                    {"sid": int(source_id)},
                )
            ).fetchone()
            group_name = name_row[0] if name_row else f"{members[0][1]} + {len(members) - 1} more"

            result = await conn.execute(FileVariantGroup.__table__.insert().values(name=group_name))
            group_id = result.inserted_primary_key[0]

            for position, (file_id, _model) in enumerate(members):
                await conn.execute(
                    text("UPDATE library_files SET variant_group_id = :gid, variant_position = :pos WHERE id = :fid"),
                    {"gid": group_id, "pos": position, "fid": file_id},
                )


_USER_PRINT_TEMPLATE_RENAMES: tuple[tuple[str, str, str], ...] = (
    ("user_print_start", "User Print Started", "User Print Started Email"),
    ("user_print_complete", "User Print Completed", "User Print Completed Email"),
    ("user_print_failed", "User Print Failed", "User Print Failed Email"),
    ("user_print_stopped", "User Print Stopped", "User Print Stopped Email"),
)


async def _migrate_rename_user_print_template_names(conn) -> None:
    """Append " Email" to the four ``user_print_*`` notification template names (#1792).

    The provider-level "Print Completed" and the per-user "User Print Completed"
    rows were visually indistinguishable in the Message Templates list because
    the seed name lacked the suffix that the EVENT_NAMES display map in
    routes/notification_templates.py already uses ("User Print Completed Email").

    Renames only rows where ``name`` is still the old default — admins who
    renamed the template themselves keep their custom name. Standard SQL
    UPDATE works on both SQLite and Postgres.
    """
    from sqlalchemy import text

    async with conn.begin_nested():
        for event_type, old_name, new_name in _USER_PRINT_TEMPLATE_RENAMES:
            await conn.execute(
                text("UPDATE notification_templates SET name = :new WHERE event_type = :et AND name = :old"),
                {"new": new_name, "et": event_type, "old": old_name},
            )
