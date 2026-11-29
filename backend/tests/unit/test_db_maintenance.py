"""Datenbank-Wartung: prüfen und komprimieren.

Die Tests benutzen eine eigene SQLite-Datei im Temp-Ordner — nie die Datenbank des Testlaufs.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from backend.app.services import db_maintenance


def _engine(tmp_path):
    return create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'wartung.db'}")


@pytest.mark.asyncio
async def test_status_reports_path_and_size(tmp_path):
    engine = _engine(tmp_path)
    async with engine.begin() as conn:
        await conn.execute(text("CREATE TABLE demo (id INTEGER PRIMARY KEY, value TEXT)"))
    try:
        result = await db_maintenance.status(engine)
        assert result["supported"] is True
        assert result["dialect"] == "sqlite"
        assert result["path"].endswith("wartung.db")
        assert result["size_bytes"] > 0
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_check_reports_ok_for_a_healthy_database(tmp_path):
    engine = _engine(tmp_path)
    async with engine.begin() as conn:
        await conn.execute(text("CREATE TABLE demo (id INTEGER PRIMARY KEY, value TEXT)"))
        await conn.execute(text("INSERT INTO demo (value) VALUES ('x')"))
    try:
        result = await db_maintenance.run("check", engine)
        assert result["ok"] is True
        assert result["action"] == "check"
        assert result["detail"] == ["ok"]
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_vacuum_frees_space_after_deletes(tmp_path):
    engine = _engine(tmp_path)
    async with engine.begin() as conn:
        await conn.execute(text("CREATE TABLE demo (id INTEGER PRIMARY KEY, value TEXT)"))
        await conn.execute(
            text("INSERT INTO demo (value) VALUES (:value)"),
            [{"value": "x" * 400} for _ in range(2000)],
        )
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM demo"))
    try:
        result = await db_maintenance.run("vacuum", engine)
        assert result["ok"] is True
        assert result["action"] == "vacuum"
        assert result["saved_bytes"] > 0
        assert result["size_bytes"] < 800_000
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_unknown_action_is_refused(tmp_path):
    engine = _engine(tmp_path)
    try:
        with pytest.raises(db_maintenance.DatabaseMaintenanceError):
            await db_maintenance.run("drop", engine)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_memory_database_is_not_offered():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        assert (await db_maintenance.status(engine))["supported"] is False
        with pytest.raises(db_maintenance.DatabaseMaintenanceError):
            await db_maintenance.run("check", engine)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_a_second_parallel_maintenance_is_refused(tmp_path):
    """T8f-12: während eine Wartung läuft, kommt der zweite Aufruf mit klarer Meldung."""
    engine = _engine(tmp_path)
    async with engine.begin() as conn:
        await conn.execute(text("CREATE TABLE demo (id INTEGER PRIMARY KEY, value TEXT)"))
    try:
        async with db_maintenance._run_lock:
            with pytest.raises(db_maintenance.DatabaseMaintenanceError) as excinfo:
                await db_maintenance.run("check", engine)
        assert "läuft bereits" in str(excinfo.value)
        # Nach der freigegebenen Sperre läuft die nächste Runde normal.
        result = await db_maintenance.run("check", engine)
        assert result["ok"] is True
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_a_locked_database_comes_back_as_a_clear_message(tmp_path):
    """Sperrfehler aus SQLite werden als DatabaseMaintenanceError mit Hinweis gemeldet (T8f-12),
    nicht als roher 500 über einen OperationalError."""
    from sqlalchemy.exc import OperationalError

    engine = _engine(tmp_path)
    async with engine.begin() as conn:
        await conn.execute(text("CREATE TABLE demo (id INTEGER PRIMARY KEY, value TEXT)"))

    class LockedContext:
        async def __aenter__(self):
            raise OperationalError("VACUUM", {}, Exception("database is locked"), None)

        async def __aexit__(self, *_):
            return None

    class LockedEngine:
        url = engine.url

        def connect(self):
            return LockedContext()

    try:
        with pytest.raises(db_maintenance.DatabaseMaintenanceError) as excinfo:
            await db_maintenance.run("vacuum", LockedEngine())
    finally:
        await engine.dispose()
    assert "database is locked" in str(excinfo.value)
    assert "erneut" in str(excinfo.value)
