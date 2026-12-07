"""SQLite-Tabellen aus alten Installationen auf das Modell bringen (Teil der einmaligen Brücke).

``ALTER TABLE`` kann unter SQLite weder Typen noch NOT NULL ändern, keine Fremdschlüssel nachrüsten und alte Spalten nur
begrenzt entfernen. Eine Datenbank, die über viele Versionen per Legacy-Migration gewachsen ist, weicht deshalb von einer
frischen ab (gemessen an Upstream v0.2.4.7: 54 Abweichungen, darunter ein NOT NULL, an dem Inserts scheitern).

Hier wird jede Tabelle, deren Spalten oder Fremdschlüssel nicht exakt dem Modell entsprechen, nach dem Modell neu
aufgebaut und ihre Daten kopiert. Indizes und Trigger, die nur die Legacy-Migrationen kennen, werden wieder angelegt.
Scheitert der Neuaufbau einer Tabelle (etwa NULL in einer Spalte, die das Modell ohne Default als NOT NULL führt),
bleibt sie wie sie war: der Start darf daran nicht scheitern und keine Daten verlieren.
"""

from __future__ import annotations

import logging

import sqlalchemy as sa
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from sqlalchemy.schema import CreateIndex, CreateTable

logger = logging.getLogger(__name__)


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def table_shape(conn: Connection, name: str) -> tuple[dict, list]:
    columns = {
        row[1]: (row[2].upper(), row[3], row[4], row[5])
        for row in conn.exec_driver_sql(f"PRAGMA table_info({_quote(name)})")
    }
    foreign_keys = sorted(
        (row[2], row[3], row[4], row[5], row[6])
        for row in conn.exec_driver_sql(f"PRAGMA foreign_key_list({_quote(name)})")
    )
    return columns, foreign_keys


def _fill_value(column: sa.Column):
    if column.server_default is not None and isinstance(column.server_default, sa.DefaultClause):
        arg = column.server_default.arg
        return sa.literal(arg) if isinstance(arg, str) else arg
    if column.default is not None and column.default.is_scalar:
        return sa.literal(column.default.arg)
    return None


def _rebuild(conn: Connection, table: sa.Table) -> None:
    name = table.name
    existing = {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({_quote(name)})")}
    model_indexes = {index.name for index in table.indexes}
    extras = [
        sql
        for _type, obj_name, sql in conn.exec_driver_sql(
            "SELECT type, name, sql FROM sqlite_master WHERE tbl_name = ? AND type IN ('index', 'trigger') "
            "AND sql IS NOT NULL ORDER BY CASE type WHEN 'index' THEN 0 ELSE 1 END, name",
            (name,),
        )
        if obj_name not in model_indexes
    ]

    tmp_name = f"_align_{name}"
    ddl = str(CreateTable(table).compile(dialect=conn.dialect)).strip()
    head = f"CREATE TABLE {conn.dialect.identifier_preparer.format_table(table)} ("
    if not ddl.startswith(head):
        raise RuntimeError(f"Unerwartetes DDL für {name}: {ddl[:80]}")
    conn.exec_driver_sql(f"CREATE TABLE {_quote(tmp_name)} (" + ddl[len(head) :])

    copied = [column for column in table.columns if column.name in existing]
    source = sa.table(name, *(sa.column(column.name) for column in copied))
    tmp_table = sa.table(tmp_name, *(sa.column(column.name) for column in copied))
    select_list = []
    for column in copied:
        value = source.c[column.name]
        fill = _fill_value(column) if not column.nullable else None
        select_list.append(sa.func.coalesce(value, fill) if fill is not None else value)
    conn.execute(
        sa.insert(tmp_table).from_select(
            [column.name for column in copied], sa.select(*select_list).select_from(source)
        )
    )
    conn.exec_driver_sql(f"DROP TABLE {_quote(name)}")
    conn.exec_driver_sql(f"ALTER TABLE {_quote(tmp_name)} RENAME TO {_quote(name)}")
    for index in table.indexes:
        conn.execute(CreateIndex(index))
    for sql in extras:
        try:
            with conn.begin_nested():
                conn.exec_driver_sql(sql)
        except DBAPIError as exc:
            logger.warning("Legacy-Objekt auf %s nicht wiederhergestellt: %s", name, exc.orig)


def align_sqlite_tables(conn: Connection, metadata: sa.MetaData) -> list[str]:
    reference = sa.create_engine("sqlite://")
    try:
        metadata.create_all(reference)
        with reference.connect() as ref:
            wanted = {table.name: table_shape(ref, table.name) for table in metadata.sorted_tables}
    finally:
        reference.dispose()

    inspector = sa.inspect(conn)
    rebuilt: list[str] = []
    for table in metadata.sorted_tables:
        if not inspector.has_table(table.name) or table_shape(conn, table.name) == wanted[table.name]:
            continue
        try:
            with conn.begin_nested():
                _rebuild(conn, table)
        except (DBAPIError, RuntimeError) as exc:
            logger.warning(
                "Tabelle %s bleibt im Legacy-Zustand (Neuaufbau gescheitert): %s", table.name, getattr(exc, "orig", exc)
            )
            continue
        rebuilt.append(table.name)
    if rebuilt:
        logger.info("SQLite-Tabellen nach dem Modell neu aufgebaut: %s", ", ".join(rebuilt))
    return rebuilt
