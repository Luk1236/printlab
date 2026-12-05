"""PrintLab v2.0.70 schema baseline (replaces monolithic ALTER TABLE bootstrap).

Revision ID: 20261205_001
Revises:
Create Date: 2026-12-05

All pre-v2.0.70 columns, indexes, constraints, and one-shot backfills are
already applied by ``backend.app.core.db_migrations_legacy`` /
``db_migrations_legacy_b`` on existing databases and stamped by
``Base.metadata.create_all`` on fresh databases. Future schema changes branch
cleanly from this baseline revision.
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
