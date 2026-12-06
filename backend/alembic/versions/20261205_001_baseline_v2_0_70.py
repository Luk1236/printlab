"""Baseline: das Schema, wie es die eingefrorenen Legacy-Migrationen hinterlassen.

Revision ID: 20261205_001
Revises:
Create Date: 2026-12-05

Datenbanken ohne ``alembic_version`` laufen einmal über die Brücke in ``backend.app.core.schema_upgrade``
(``create_all``, Legacy-Migrationen, SQLite-Abgleich) und werden hierher gestempelt. Jede spätere Änderung ist eine
eigene Revision.
"""

from __future__ import annotations

revision: str = "20261205_001"
down_revision: str | None = None
branch_labels: tuple[str, ...] | None = None
depends_on: tuple[str, ...] | None = None


def upgrade() -> None:
    """Baseline stamp for v2.0.70; no DDL needed on already-initialized DBs."""


def downgrade() -> None:
    """Baseline cannot be downgraded below initial v2.0.70 schema."""
