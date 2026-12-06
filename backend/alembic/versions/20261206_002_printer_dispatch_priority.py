"""Platz eines Druckers in der Reihenfolge der Any-model-Aufträge (#2915).

Revision ID: 20261206_002
Revises: 20261205_001
Create Date: 2026-12-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from backend.app.core.migration_ops import add_column_if_missing

revision: str = "20261206_002"
down_revision: str | None = "20261205_001"
branch_labels: tuple[str, ...] | None = None
depends_on: tuple[str, ...] | None = None


def upgrade() -> None:
    add_column_if_missing("printers", sa.Column("dispatch_priority", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("printers") as batch:
        batch.drop_column("dispatch_priority")
