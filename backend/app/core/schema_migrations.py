"""Versionierte Datenbank-Migrationen (SQLite & PostgreSQL) mit Rollback-Unterstuetzung.

Ersetzt schrittweise unversionierte Inline-``ALTER TABLE``-Aufrufe in
``backend/app/core/database.py`` durch nachvollziehbare, pruefsummengesicherte
Migrationen in der Tabelle ``schema_migrations``.
"""

from __future__ import annotations

import hashlib
import inspect
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

logger = logging.getLogger(__name__)

SCHEMA_MIGRATIONS_TABLE = "schema_migrations"


@dataclass(frozen=True)
class SchemaMigration:
    """Eine einzelne versionierte Datenbank-Migration."""

    version: str
    name: str
    up: Callable[[AsyncConnection], Awaitable[None]]
    down: Callable[[AsyncConnection], Awaitable[None]] | None = None
    description: str = ""


async def _baseline_up(conn: AsyncConnection) -> None:
    """Stempelt bestehende/initialisierte Schemata auf die Baseline v2.0.70."""
    return None


async def _baseline_down(conn: AsyncConnection) -> None:
    """Baseline-Rollback (No-Op)."""
    return None


MIGRATIONS: tuple[SchemaMigration, ...] = (
    SchemaMigration(
        version="20261205_001_baseline_v2_0_70",
        name="Baseline Schema v2.0.70",
        up=_baseline_up,
        down=_baseline_down,
        description="Initialer Migrations-Anker fuer PrintLab v2.0.70 (SQLite + PostgreSQL).",
    ),
)


def compute_migration_checksum(migration: SchemaMigration) -> str:
    """Berechnet eine deterministische SHA-256-Pruefsumme fuer eine Migration."""
    try:
        up_src = inspect.getsource(migration.up)
    except (OSError, TypeError):
        up_src = migration.up.__name__
    payload = f"{migration.version}:{migration.name}:{up_src}".encode("utf-8", errors="replace")
    return hashlib.sha256(payload).hexdigest()[:32]


async def ensure_migrations_table(conn: AsyncConnection) -> None:
    """Legt die Tabelle ``schema_migrations`` an, falls sie noch nicht existiert."""
    await conn.execute(
        text(
            f"""
            CREATE TABLE IF NOT EXISTS {SCHEMA_MIGRATIONS_TABLE} (
                version VARCHAR(64) PRIMARY KEY,
                name VARCHAR(255) NOT NULL,
                checksum VARCHAR(64) NOT NULL,
                applied_at VARCHAR(64) NOT NULL
            )
            """
        )
    )


async def get_applied_migrations(conn: AsyncConnection) -> list[dict[str, Any]]:
    """Liefert alle bereits angewendeten Migrationen in Anwendungsreihenfolge."""
    await ensure_migrations_table(conn)
    result = await conn.execute(
        text(f"SELECT version, name, checksum, applied_at FROM {SCHEMA_MIGRATIONS_TABLE} ORDER BY version ASC")
    )
    return [
        {
            "version": row[0],
            "name": row[1],
            "checksum": row[2],
            "applied_at": row[3],
        }
        for row in result.fetchall()
    ]


async def apply_pending_migrations(
    conn: AsyncConnection,
    migrations: Sequence[SchemaMigration] = MIGRATIONS,
) -> list[str]:
    """Fuehrt alle ausstehenden Migrationen transaktional und idempotent aus."""
    await ensure_migrations_table(conn)
    applied_rows = await get_applied_migrations(conn)
    applied_by_version = {row["version"]: row for row in applied_rows}

    newly_applied: list[str] = []
    for migration in migrations:
        checksum = compute_migration_checksum(migration)
        existing = applied_by_version.get(migration.version)
        if existing is not None:
            if existing.get("checksum") != checksum:
                logger.warning(
                    "Migrations-Pruefsumme weicht ab fuer %s (%s != %s)",
                    migration.version,
                    existing.get("checksum"),
                    checksum,
                )
            continue

        await migration.up(conn)
        applied_at = datetime.now(timezone.utc).isoformat()
        await conn.execute(
            text(
                f"INSERT INTO {SCHEMA_MIGRATIONS_TABLE} (version, name, checksum, applied_at) "
                "VALUES (:version, :name, :checksum, :applied_at)"
            ),
            {
                "version": migration.version,
                "name": migration.name,
                "checksum": checksum,
                "applied_at": applied_at,
            },
        )
        newly_applied.append(migration.version)
        logger.info("Schema-Migration angewendet: %s (%s)", migration.version, migration.name)

    return newly_applied


async def rollback_migration(
    conn: AsyncConnection,
    version: str,
    migrations: Sequence[SchemaMigration] = MIGRATIONS,
) -> bool:
    """Macht eine angewendete Migration rueckgaengig, sofern ein ``down``-Handler existiert."""
    await ensure_migrations_table(conn)
    applied = {row["version"] for row in await get_applied_migrations(conn)}
    if version not in applied:
        return False

    target = next((m for m in migrations if m.version == version), None)
    if target is None or target.down is None:
        raise ValueError(f"Kein Rollback-Handler (down) fuer Migration '{version}' vorhanden.")

    await target.down(conn)
    await conn.execute(
        text(f"DELETE FROM {SCHEMA_MIGRATIONS_TABLE} WHERE version = :version"),
        {"version": version},
    )
    logger.info("Schema-Migration zurueckgerollt: %s", version)
    return True


async def get_migration_status(
    conn: AsyncConnection,
    migrations: Sequence[SchemaMigration] = MIGRATIONS,
) -> dict[str, Any]:
    """Erstellt eine Statusuebersicht ueber angewendete und ausstehende Migrationen."""
    applied_rows = await get_applied_migrations(conn)
    applied_versions = {row["version"] for row in applied_rows}
    pending = [
        {
            "version": m.version,
            "name": m.name,
            "description": m.description,
        }
        for m in migrations
        if m.version not in applied_versions
    ]
    return {
        "current_version": applied_rows[-1]["version"] if applied_rows else None,
        "applied_count": len(applied_rows),
        "pending_count": len(pending),
        "applied": applied_rows,
        "pending": pending,
    }
