"""Eigene Meldung „Druck pausiert" (#2986).

Bis 2.12 kam eine gewollte Pause als Druckerfehler. Wer Druckerfehler abonniert hat, bekommt sie deshalb weiter, nur
richtig benannt; ein neuer Kanal beginnt mit „aus".

Revision ID: 20261227_007
Revises: 20261224_006
Create Date: 2026-12-27
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from backend.app.core.migration_ops import add_column_if_missing

revision: str = "20261227_007"
down_revision: str | None = "20261224_006"
branch_labels: tuple[str, ...] | None = None
depends_on: tuple[str, ...] | None = None


def upgrade() -> None:
    add_column_if_missing("notification_providers", sa.Column("on_print_paused", sa.Boolean(), nullable=True))
    op.execute("UPDATE notification_providers SET on_print_paused = on_printer_error WHERE on_print_paused IS NULL")


def downgrade() -> None:
    with op.batch_alter_table("notification_providers") as batch:
        batch.drop_column("on_print_paused")
