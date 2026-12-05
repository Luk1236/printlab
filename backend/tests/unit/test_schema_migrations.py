"""Tests fuer versionierte Schema-Migrationen (SQLite & PostgreSQL-kompatibel)."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from backend.app.core.schema_migrations import (
    MIGRATIONS,
    SchemaMigration,
    apply_pending_migrations,
    get_applied_migrations,
    get_migration_status,
    rollback_migration,
)

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_apply_baseline_and_idempotency(tmp_path):
    db_file = tmp_path / "mig.db"
    eng = create_async_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        async with eng.begin() as conn:
            applied_first = await apply_pending_migrations(conn)
            assert applied_first == ["20261205_001_baseline_v2_0_70"]

            applied_second = await apply_pending_migrations(conn)
            assert applied_second == []

            rows = await get_applied_migrations(conn)
            assert len(rows) == 1
            assert rows[0]["version"] == "20261205_001_baseline_v2_0_70"

            status = await get_migration_status(conn)
            assert status["applied_count"] == 1
            assert status["pending_count"] == 0
            assert status["current_version"] == "20261205_001_baseline_v2_0_70"
    finally:
        await eng.dispose()


@pytest.mark.asyncio
async def test_forward_migration_and_rollback(tmp_path):
    async def up_add_note_table(conn):
        await conn.execute(text("CREATE TABLE test_mig_notes (id INTEGER PRIMARY KEY, label TEXT)"))

    async def down_drop_note_table(conn):
        await conn.execute(text("DROP TABLE IF EXISTS test_mig_notes"))

    custom_migs = (
        *MIGRATIONS,
        SchemaMigration(
            version="20261205_002_test_notes",
            name="Add test notes table",
            up=up_add_note_table,
            down=down_drop_note_table,
            description="Test forward & rollback",
        ),
    )

    db_file = tmp_path / "mig_rb.db"
    eng = create_async_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        async with eng.begin() as conn:
            applied = await apply_pending_migrations(conn, migrations=custom_migs)
            assert "20261205_002_test_notes" in applied

            res = await conn.execute(
                text("SELECT name FROM sqlite_master WHERE type='table' AND name='test_mig_notes'")
            )
            assert res.scalar() == "test_mig_notes"

            rolled_back = await rollback_migration(conn, "20261205_002_test_notes", migrations=custom_migs)
            assert rolled_back is True

            res_after = await conn.execute(
                text("SELECT name FROM sqlite_master WHERE type='table' AND name='test_mig_notes'")
            )
            assert res_after.scalar() is None

            status = await get_migration_status(conn, migrations=custom_migs)
            assert status["applied_count"] == 1
            assert status["pending_count"] == 1
            assert status["pending"][0]["version"] == "20261205_002_test_notes"
    finally:
        await eng.dispose()
