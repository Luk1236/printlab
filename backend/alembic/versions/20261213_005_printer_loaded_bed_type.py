"""Zuletzt eingelegte Druckplatte je Drucker.

Revision ID: 20261213_005
Revises: 20261206_004
Create Date: 2026-12-13
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from backend.app.core.migration_ops import add_column_if_missing

revision: str = "20261213_005"
down_revision: str | None = "20261206_004"
branch_labels: tuple[str, ...] | None = None
depends_on: tuple[str, ...] | None = None


def upgrade() -> None:
    add_column_if_missing("printers", sa.Column("loaded_bed_type", sa.String(64), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("printers") as batch:
        batch.drop_column("loaded_bed_type")
