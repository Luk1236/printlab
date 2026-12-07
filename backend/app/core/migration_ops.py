"""Idempotente Bausteine für Alembic-Revisionen.

Die Brücke (``schema_upgrade``) legt eine Datenbank ohne ``alembic_version`` mit ``create_all`` nach dem aktuellen
Modell an und läuft danach alle Revisionen ab der Baseline. Was eine Revision anlegt, kann es dann schon geben; diese
Helfer überspringen es.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


def _inspector() -> sa.Inspector:
    return sa.inspect(op.get_bind())


def has_table(name: str) -> bool:
    return _inspector().has_table(name)


def has_column(table: str, column: str) -> bool:
    return any(col["name"] == column for col in _inspector().get_columns(table))


def add_column_if_missing(table: str, column: sa.Column) -> bool:
    if has_column(table, column.name):
        return False
    op.add_column(table, column)
    return True


def create_table_if_missing(name: str, *elements, **kwargs) -> bool:
    if has_table(name):
        return False
    op.create_table(name, *elements, **kwargs)
    return True


def create_index_if_missing(name: str, table: str, columns: list[str], *, unique: bool = False) -> bool:
    if any(index["name"] == name for index in _inspector().get_indexes(table)):
        return False
    op.create_index(name, table, columns, unique=unique)
    return True
