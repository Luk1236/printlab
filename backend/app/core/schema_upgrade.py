"""Ein Weg für das Datenbankschema: Alembic (siehe docs/MIGRATIONEN-ALEMBIC.md).

Eine Datenbank ohne ``alembic_version`` (frisch, beliebiger Altstand, Restore eines alten Backups) läuft genau einmal
über die eingefrorenen Legacy-Migrationen und wird auf die Baseline gestempelt. Danach gilt nur noch
``alembic upgrade head``.
"""

from __future__ import annotations

import logging
from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncConnection

logger = logging.getLogger(__name__)

BASELINE_REVISION = "20261205_001"
SCRIPT_LOCATION = Path(__file__).resolve().parents[2] / "alembic"


def alembic_config(connection: Connection | None = None) -> Config:
    config = Config()
    config.set_main_option("script_location", str(SCRIPT_LOCATION))
    if connection is not None:
        config.attributes["connection"] = connection
    return config


def _has_alembic_version(conn: Connection) -> bool:
    return sa.inspect(conn).has_table("alembic_version")


def _stamp_baseline(conn: Connection) -> None:
    command.stamp(alembic_config(conn), BASELINE_REVISION)


def _upgrade_head(conn: Connection) -> None:
    command.upgrade(alembic_config(conn), "head")


async def _bridge_legacy(conn: AsyncConnection) -> None:
    from backend.app.core.database import Base, run_migrations
    from backend.app.core.db_dialect import is_sqlite
    from backend.app.core.sqlite_schema_align import align_sqlite_tables

    logger.info("Datenbank ohne alembic_version: einmalige Brücke über die Legacy-Migrationen")
    await conn.run_sync(Base.metadata.create_all)
    await run_migrations(conn)
    if is_sqlite():
        await conn.run_sync(align_sqlite_tables, Base.metadata)
    await conn.execute(sa.text("DROP TABLE IF EXISTS schema_migrations"))
    await conn.run_sync(_stamp_baseline)


async def migrate_schema(conn: AsyncConnection) -> None:
    if not await conn.run_sync(_has_alembic_version):
        await _bridge_legacy(conn)
    await conn.run_sync(_upgrade_head)


def migration_status(conn: Connection) -> dict:
    script = ScriptDirectory.from_config(alembic_config())
    order = [revision.revision for revision in reversed(list(script.walk_revisions("base", "heads")))]
    current = MigrationContext.configure(conn).get_current_revision()
    applied = order.index(current) + 1 if current in order else 0
    return {
        "current_version": current,
        "head_version": script.get_current_head(),
        "applied_count": applied,
        "pending_count": len(order) - applied,
    }
