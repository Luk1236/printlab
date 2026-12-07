"""Alembic als einziger Migrationsweg (docs/MIGRATIONEN-ALEMBIC.md).

Jede Datenbank, frisch, uralt oder auf der Baseline gestempelt, endet im exakt selben Schema und auf dem Alembic-Head.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from alembic.script import ScriptDirectory
from sqlalchemy.ext.asyncio import create_async_engine

from backend.app.core import database as db_mod
from backend.app.core.config import settings
from backend.app.core.schema_upgrade import BASELINE_REVISION, alembic_config, migrate_schema, migration_status

SCHEMA_FIXTURES = Path(__file__).resolve().parents[1] / "_fixtures" / "schema"
HEAD = ScriptDirectory.from_config(alembic_config()).get_current_head()


def _schema(path: Path) -> dict:
    con = sqlite3.connect(path)
    try:
        tables = {}
        for (name,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"):
            columns = {r[1]: (r[2].upper(), r[3], r[4], r[5]) for r in con.execute(f'PRAGMA table_info("{name}")')}
            indexes = {}
            for r in con.execute(f'PRAGMA index_list("{name}")'):
                cols = tuple(c[2] for c in con.execute(f'PRAGMA index_info("{r[1]}")'))
                key = "auto:" + ",".join(map(str, cols)) if r[1].startswith("sqlite_autoindex") else r[1]
                indexes[key] = (r[2], cols)
            fks = sorted(r[2:7] for r in con.execute(f'PRAGMA foreign_key_list("{name}")'))
            tables[name] = (columns, indexes, fks)
        triggers = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'")}
        return {"tables": tables, "triggers": triggers}
    finally:
        con.close()


def _differences(fresh: dict, other: dict) -> list[str]:
    out = []
    if fresh["triggers"] != other["triggers"]:
        out.append(f"Trigger: {sorted(fresh['triggers'] ^ other['triggers'])}")
    for name in sorted(set(fresh["tables"]) | set(other["tables"])):
        if fresh["tables"].get(name) != other["tables"].get(name):
            out.append(f"{name}: frisch={fresh['tables'].get(name)} migriert={other['tables'].get(name)}")
    return out


def _load(path: Path, fixture: str, statements: tuple[str, ...] = ()) -> None:
    con = sqlite3.connect(path)
    try:
        con.executescript((SCHEMA_FIXTURES / fixture).read_text(encoding="utf-8"))
        for sql in statements:
            con.execute(sql)
        con.commit()
    finally:
        con.close()


@pytest.fixture
def migrate(monkeypatch):
    async def run(path: Path) -> dict:
        url = f"sqlite+aiosqlite:///{path}"
        monkeypatch.setattr(settings, "database_url", url)
        db_mod.import_all_models()
        engine = create_async_engine(url)
        try:
            async with engine.begin() as conn:
                await migrate_schema(conn)
            async with engine.connect() as conn:
                return await conn.run_sync(migration_status)
        finally:
            await engine.dispose()

    return run


@pytest.fixture
async def fresh_schema(tmp_path, migrate) -> dict:
    path = tmp_path / "fresh.db"
    status = await migrate(path)
    assert status["current_version"] == HEAD
    assert status["pending_count"] == 0
    return _schema(path)


OLD_ROWS = (
    "INSERT INTO printers (id, name, serial_number, ip_address, access_code, nozzle_count, is_active, auto_archive,"
    " print_hours_offset, runtime_seconds, external_camera_enabled, camera_rotation, plate_detection_enabled,"
    " awaiting_plate_clear) VALUES (1, 'X1', 'SN1', '10.0.0.5', '12345678', 1, 1, 1, 0, 0, 0, 0, 0, 0)",
    "INSERT INTO print_archives (id, printer_id, filename, file_path, file_size, status, is_favorite, quantity)"
    " VALUES (1, 1, 'a.3mf', 'archive/a.3mf', 10, 'completed', 0, 1)",
    "INSERT INTO print_queue (id, printer_id, archive_id, position, manual_start, require_previous_success,"
    " auto_off_after, been_jumped, gcode_injection, bed_levelling, flow_cali, vibration_cali, layer_inspect,"
    " timelapse, use_ams, nozzle_offset_cali, status, filament_short, skip_filament_check)"
    " VALUES (1, 1, 1, 1, 0, 0, 0, 0, 0, 1, 0, 1, 0, 0, 1, 1, 'pending', 0, 0)",
    "INSERT INTO active_print_spoolman (printer_id, archive_id, filament_usage, ams_trays) VALUES (1, 1, '[]', '{}')",
)


async def test_old_v0_2_4_7_database_ends_in_the_fresh_schema(tmp_path, migrate, fresh_schema):
    path = tmp_path / "old.db"
    _load(path, "v0_2_4_7.sql", OLD_ROWS)

    status = await migrate(path)

    assert status["current_version"] == HEAD
    assert _differences(fresh_schema, _schema(path)) == []
    con = sqlite3.connect(path)
    try:
        assert con.execute("SELECT name FROM printers").fetchall() == [("X1",)]
        assert con.execute("SELECT filename FROM print_archives").fetchall() == [("a.3mf",)]
        assert con.execute("SELECT bed_levelling, flow_cali FROM print_queue").fetchall() == [("on", "off")]
        con.execute(
            "INSERT INTO active_print_spoolman (printer_id, archive_id, ams_trays, report_state, report_attempts)"
            " VALUES (1, 2, '{}', 'recording', 0)"
        )
    finally:
        con.close()


async def test_database_on_the_baseline_reaches_the_fresh_schema_through_revisions_alone(
    tmp_path, migrate, fresh_schema
):
    path = tmp_path / "baseline.db"
    _load(
        path,
        "baseline_20261205_001.sql",
        (
            "CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)",
            f"INSERT INTO alembic_version VALUES ('{BASELINE_REVISION}')",
        ),
    )

    status = await migrate(path)

    assert status["current_version"] == HEAD
    assert _differences(fresh_schema, _schema(path)) == []


async def test_second_start_changes_nothing(tmp_path, migrate):
    path = tmp_path / "twice.db"
    await migrate(path)
    before = _schema(path)

    status = await migrate(path)

    assert status["current_version"] == HEAD
    assert _schema(path) == before


async def test_schema_migrations_table_of_the_old_runner_is_gone(tmp_path, migrate):
    path = tmp_path / "v210.db"
    _load(path, "v0_2_4_7.sql", ("CREATE TABLE schema_migrations (version VARCHAR(64) PRIMARY KEY)",))

    await migrate(path)

    con = sqlite3.connect(path)
    try:
        assert con.execute("SELECT name FROM sqlite_master WHERE name = 'schema_migrations'").fetchall() == []
    finally:
        con.close()


def test_revision_chain_has_one_head_rooted_in_the_baseline():
    script = ScriptDirectory.from_config(alembic_config())
    assert len(script.get_heads()) == 1
    assert [rev.revision for rev in script.walk_revisions()][-1] == BASELINE_REVISION


async def test_revision_002_gives_existing_printers_no_dispatch_priority(tmp_path, migrate):
    path = tmp_path / "prio.db"
    _load(
        path,
        "baseline_20261205_001.sql",
        (
            "CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)",
            f"INSERT INTO alembic_version VALUES ('{BASELINE_REVISION}')",
            "INSERT INTO printers (id, name, serial_number, ip_address, access_code, nozzle_count, is_active,"
            " auto_archive, print_hours_offset, runtime_seconds, external_camera_enabled, camera_rotation,"
            " plate_detection_enabled, awaiting_plate_clear) VALUES (1, 'P', 'S', '1.2.3.4', 'x', 1, 1, 1, 0, 0, 0,"
            " 0, 0, 0)",
        ),
    )

    await migrate(path)

    con = sqlite3.connect(path)
    try:
        assert con.execute("SELECT dispatch_priority FROM printers").fetchall() == [(None,)]
    finally:
        con.close()


ON_THE_BASELINE = (
    "CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)",
    f"INSERT INTO alembic_version VALUES ('{BASELINE_REVISION}')",
)
MAINTENANCE_ROWS = (
    "INSERT INTO printers (id, name, serial_number, ip_address, access_code, nozzle_count, is_active, auto_archive,"
    " print_hours_offset, runtime_seconds, external_camera_enabled, camera_rotation, plate_detection_enabled,"
    " awaiting_plate_clear) VALUES (1, 'X1C', 'S', '1.2.3.4', 'x', 1, 1, 1, 0, 0, 0, 0, 0, 0)",
    "INSERT INTO maintenance_types (id, name, default_interval_hours, interval_type, is_system, is_deleted)"
    " VALUES (7, 'Clean Nozzle', 100, 'hours', 0, 0)",
    "INSERT INTO printer_maintenance (id, printer_id, maintenance_type_id, enabled, last_performed_hours)"
    " VALUES (3, 1, 7, 1, 0)",
    "INSERT INTO maintenance_history (id, printer_maintenance_id, performed_at, hours_at_maintenance, notes)"
    " VALUES (10, 3, '2026-01-02 03:04:00', 12.5, 'old note')",
    "INSERT INTO maintenance_history (id, printer_maintenance_id, performed_at, hours_at_maintenance, notes)"
    " VALUES (11, 3, '2026-02-01 00:00:00', 40.0, NULL)",
)


async def test_revision_003_copies_old_resets_into_the_maintenance_log(tmp_path, migrate):
    path = tmp_path / "maint.db"
    _load(path, "baseline_20261205_001.sql", ON_THE_BASELINE + MAINTENANCE_ROWS)

    await migrate(path)

    con = sqlite3.connect(path)
    try:
        rows = con.execute(
            "SELECT history_id, printer_id, printer_name, maintenance_type_id, maintenance_type_name,"
            " hours_at_maintenance, notes, performed_by_id, performed_by_username, performed_at"
            " FROM maintenance_log_entries ORDER BY history_id"
        ).fetchall()
    finally:
        con.close()
    assert rows == [
        (10, 1, "X1C", 7, "Clean Nozzle", 12.5, "old note", None, None, "2026-01-02 03:04:00"),
        (11, 1, "X1C", 7, "Clean Nozzle", 40.0, None, None, None, "2026-02-01 00:00:00"),
    ]


async def test_an_old_database_gets_its_resets_into_the_maintenance_log_too(tmp_path, migrate):
    path = tmp_path / "old_maint.db"
    _load(path, "baseline_20261205_001.sql", MAINTENANCE_ROWS)

    await migrate(path)

    con = sqlite3.connect(path)
    try:
        assert con.execute("SELECT history_id FROM maintenance_log_entries ORDER BY history_id").fetchall() == [
            (10,),
            (11,),
        ]
    finally:
        con.close()


async def test_entries_deleted_from_the_log_stay_deleted_on_the_next_start(tmp_path, migrate):
    path = tmp_path / "maint_twice.db"
    _load(path, "baseline_20261205_001.sql", ON_THE_BASELINE + MAINTENANCE_ROWS)
    await migrate(path)
    con = sqlite3.connect(path)
    try:
        con.execute("DELETE FROM maintenance_log_entries WHERE history_id = 10")
        con.commit()
    finally:
        con.close()

    await migrate(path)

    con = sqlite3.connect(path)
    try:
        assert con.execute("SELECT history_id FROM maintenance_log_entries").fetchall() == [(11,)]
    finally:
        con.close()


async def test_revision_004_gives_existing_printers_no_wled_config(tmp_path, migrate):
    path = tmp_path / "wled.db"
    _load(path, "baseline_20261205_001.sql", ON_THE_BASELINE + MAINTENANCE_ROWS[:1])

    await migrate(path)

    con = sqlite3.connect(path)
    try:
        assert con.execute("SELECT wled_config FROM printers").fetchall() == [(None,)]
    finally:
        con.close()
