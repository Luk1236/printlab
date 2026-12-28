"""Abfallbilanz: gemessener Spülabfall je archivierter Druckdatei.

Revision ID: 20261227_008
Revises: 20261227_007
Create Date: 2026-12-27
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from backend.app.core.migration_ops import create_table_if_missing

revision: str = "20261227_008"
down_revision: str | None = "20261227_007"
branch_labels: tuple[str, ...] | None = None
depends_on: tuple[str, ...] | None = None


def upgrade() -> None:
    create_table_if_missing(
        "print_waste",
        sa.Column("archive_id", sa.Integer(), sa.ForeignKey("print_archives.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("file_path", sa.String(500), nullable=False),
        sa.Column("changes", sa.Integer(), nullable=False),
        sa.Column("flush_grams", sa.Float(), nullable=False),
        sa.Column("tower_grams", sa.Float(), nullable=False),
        sa.Column("order_saving_grams", sa.Float(), nullable=False),
        sa.Column("worst_change", sa.String(32), nullable=True),
        sa.Column("worst_change_grams", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("print_waste")
