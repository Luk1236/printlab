"""Zuletzt getrocknet je Spule: Zeitpunkt, Temperatur und Dauer.

Revision ID: 20261224_006
Revises: 20261213_005
Create Date: 2026-12-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from backend.app.core.migration_ops import add_column_if_missing

revision: str = "20261224_006"
down_revision: str | None = "20261213_005"
branch_labels: tuple[str, ...] | None = None
depends_on: tuple[str, ...] | None = None


def upgrade() -> None:
    add_column_if_missing("spool", sa.Column("last_dried_at", sa.DateTime(), nullable=True))
    add_column_if_missing("spool", sa.Column("last_dried_temp", sa.Integer(), nullable=True))
    add_column_if_missing("spool", sa.Column("last_dried_hours", sa.Float(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("spool") as batch:
        batch.drop_column("last_dried_hours")
        batch.drop_column("last_dried_temp")
        batch.drop_column("last_dried_at")
