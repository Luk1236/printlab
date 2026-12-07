"""WLED-Presets je Drucker (#3124).

Revision ID: 20261206_004
Revises: 20261206_003
Create Date: 2026-12-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from backend.app.core.migration_ops import add_column_if_missing

revision: str = "20261206_004"
down_revision: str | None = "20261206_003"
branch_labels: tuple[str, ...] | None = None
depends_on: tuple[str, ...] | None = None


def upgrade() -> None:
    add_column_if_missing("printers", sa.Column("wled_config", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("printers") as batch:
        batch.drop_column("wled_config")
