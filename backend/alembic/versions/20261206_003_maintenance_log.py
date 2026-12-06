"""Wartungsprotokoll, das Drucker, Aufgabe und Benutzer überlebt (#3557).

Legt ``maintenance_log_entries`` an und übernimmt die bisherigen Wartungen aus ``maintenance_history``. Wer sie
durchgeführt hat, wurde nie gespeichert und bleibt leer. Eine Revision läuft einmal; später gelöschte Einträge kommen
nicht zurück.

Revision ID: 20261206_003
Revises: 20261206_002
Create Date: 2026-12-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from backend.app.core.migration_ops import create_index_if_missing, create_table_if_missing

revision: str = "20261206_003"
down_revision: str | None = "20261206_002"
branch_labels: tuple[str, ...] | None = None
depends_on: tuple[str, ...] | None = None

TABLE = "maintenance_log_entries"
INDEXED = ("printer_id", "maintenance_type_id", "performed_at", "history_id")


def upgrade() -> None:
    create_table_if_missing(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("printer_id", sa.Integer(), sa.ForeignKey("printers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("printer_name", sa.String(255), nullable=False),
        sa.Column(
            "maintenance_type_id",
            sa.Integer(),
            sa.ForeignKey("maintenance_types.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("maintenance_type_name", sa.String(100), nullable=False),
        sa.Column("hours_at_maintenance", sa.Float(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("performed_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("performed_by_username", sa.String(100), nullable=True),
        sa.Column("performed_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column(
            "history_id",
            sa.Integer(),
            sa.ForeignKey("maintenance_history.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    for column in INDEXED:
        create_index_if_missing(f"ix_{TABLE}_{column}", TABLE, [column])

    op.execute(
        f"INSERT INTO {TABLE} (printer_id, printer_name, maintenance_type_id, maintenance_type_name,"
        " hours_at_maintenance, notes, performed_at, history_id)"
        " SELECT pm.printer_id, p.name, pm.maintenance_type_id, t.name, COALESCE(h.hours_at_maintenance, 0),"
        " h.notes, COALESCE(h.performed_at, CURRENT_TIMESTAMP), h.id"
        " FROM maintenance_history h"
        " JOIN printer_maintenance pm ON pm.id = h.printer_maintenance_id"
        " JOIN printers p ON p.id = pm.printer_id"
        " JOIN maintenance_types t ON t.id = pm.maintenance_type_id"
        f" WHERE NOT EXISTS (SELECT 1 FROM {TABLE} l WHERE l.history_id = h.id)"
    )


def downgrade() -> None:
    op.drop_table(TABLE)
