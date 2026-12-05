"""Tests fuer Pre-Update-Snapshots und Rollback in update_runner.py."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from backend.app.services.update_runner import create_pre_update_snapshot, restore_pre_update_snapshot

pytestmark = pytest.mark.unit


def _make_sqlite_db(db_path: Path, row_value: str) -> None:
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS sample (id INTEGER PRIMARY KEY, val TEXT)")
        conn.execute("DELETE FROM sample")
        conn.execute("INSERT INTO sample (id, val) VALUES (1, ?)", (row_value,))
        conn.commit()
    finally:
        conn.close()


def _read_sqlite_val(db_path: Path) -> str:
    conn = sqlite3.connect(str(db_path))
    try:
        return str(conn.execute("SELECT val FROM sample WHERE id = 1").fetchone()[0])
    finally:
        conn.close()


def test_snapshot_backup_restore_and_retention(tmp_path: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    assert create_pre_update_snapshot(data_dir) is None

    db_path = data_dir / "bambuddy.db"
    _make_sqlite_db(db_path, "before_update")

    snap = create_pre_update_snapshot(data_dir, keep_last=2)
    assert snap is not None and snap.is_file()
    assert _read_sqlite_val(snap) == "before_update"

    # Zwei weitere Snapshots erzeugen -> nur 2 bleiben erhalten
    create_pre_update_snapshot(data_dir, keep_last=2)
    latest_snap = create_pre_update_snapshot(data_dir, keep_last=2)
    assert latest_snap is not None and latest_snap.is_file()
    remaining = list((data_dir / "pre_update_backups").glob("bambuddy_*.db"))
    assert len(remaining) == 2

    # Datenbank nach Update veraendern + WAL-Dummy anlegen -> Rollback stellt "before_update" wieder her
    _make_sqlite_db(db_path, "broken_after_update")
    (data_dir / "bambuddy.db-wal").write_bytes(b"stale")
    assert restore_pre_update_snapshot(latest_snap, data_dir) is True
    assert _read_sqlite_val(db_path) == "before_update"
    assert not (data_dir / "bambuddy.db-wal").exists()


@pytest.mark.asyncio
async def test_perform_update_creates_pre_update_snapshot_before_git_steps(tmp_path: Path, monkeypatch):
    from backend.app.api.routes import updates
    from backend.app.services import update_runner

    calls: list[str] = []
    fake_db = tmp_path / "bambuddy.db"
    _make_sqlite_db(fake_db, "live")

    monkeypatch.setattr(updates.settings, "base_dir", tmp_path)
    monkeypatch.setattr(updates.settings, "app_dir", tmp_path)
    monkeypatch.setattr(updates, "_find_executable", lambda name: "git" if name == "git" else None)

    orig_snap = update_runner.create_pre_update_snapshot

    def wrapped_snap(data_dir: Path, keep_last: int = 5):
        calls.append("snapshot")
        return orig_snap(data_dir, keep_last=keep_last)

    monkeypatch.setattr(update_runner, "create_pre_update_snapshot", wrapped_snap)

    async def fake_origin(*_a, **_kw):
        calls.append("git_origin")
        return True

    async def fake_run_step(*_a, **_kw):
        calls.append("git_step")
        raise update_runner.UpdateStepError("stop_test", detail="stop")

    monkeypatch.setattr(updates, "_origin_points_at_repo", fake_origin)
    monkeypatch.setattr(update_runner, "run_step", fake_run_step)

    await updates._perform_update("main")
    assert calls[0] == "snapshot"
    assert list((tmp_path / "pre_update_backups").glob("bambuddy_*.db"))
