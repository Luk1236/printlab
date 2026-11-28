"""T7d-15: ``write_config`` is lock-guarded and writes a unique temp file.

Two parallel PUTs used to race on the same fixed ``reorder_proposal.json.tmp``
name and merged from each other's half-written state — lost updates. Now the
merge-read-write cycle is serialized and the temp name is unique per writer,
so parallel writers cannot destroy each other's update or the target file.
"""

import asyncio
import json
import os
from concurrent.futures import ThreadPoolExecutor

import pytest

from backend.app.services import reorder_proposal


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    from backend.app.core import config

    monkeypatch.setattr(config.settings, "base_dir", tmp_path)
    return tmp_path


def _config_dir() -> "os.PathLike":
    from backend.app.core.config import settings

    return settings.base_dir


def _no_temp_residue() -> None:
    names = os.listdir(_config_dir())
    assert not any(".tmp" in name for name in names), names


def test_single_write_is_atomic_and_leaves_no_temp_file():
    cfg = reorder_proposal.write_config({"coverage_days": 30})
    assert cfg["coverage_days"] == 30

    _no_temp_residue()
    loaded = json.loads((_config_dir() / "reorder_proposal.json").read_text(encoding="utf-8"))
    assert loaded["coverage_days"] == 30


def test_parallel_writers_keep_the_file_valid():
    """20 concurrent writers — the file always parses, never half-written."""

    def write_once(coverage: int):
        return reorder_proposal.write_config({"coverage_days": coverage})

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(write_once, 20 + (i % 5)) for i in range(20)]
        for future in futures:
            cfg = future.result()
            assert 1 <= cfg["coverage_days"] <= 180

    _no_temp_residue()
    final = json.loads((_config_dir() / "reorder_proposal.json").read_text(encoding="utf-8"))
    assert 1 <= final["coverage_days"] <= 180


@pytest.mark.asyncio
async def test_parallel_puts_on_the_route_never_lose_a_write(async_client):
    """The route offloads to a thread (T7d-06); the lock serializes writers."""
    results = await asyncio.gather(
        async_client.put("/api/v1/reorder/config", json={"coverage_days": 21}),
        async_client.put("/api/v1/reorder/config", json={"coverage_days": 35}),
    )
    statuses = sorted(r.status_code for r in results)
    assert statuses == [200, 200], [r.text for r in results]

    _no_temp_residue()
    final = json.loads((_config_dir() / "reorder_proposal.json").read_text(encoding="utf-8"))
    assert final["coverage_days"] in (21, 35)  # one writer's value won; nothing broken


def test_failed_writer_does_not_destroy_the_previous_value():
    """A crashed writer between merge and replace leaves the target file alone."""
    from unittest.mock import patch as mock_patch

    data_dir = _config_dir()
    reorder_proposal.write_config({"coverage_days": 14})
    before = (data_dir / "reorder_proposal.json").read_text(encoding="utf-8")
    assert '"coverage_days": 14' in before

    # json.dumps raising inside write_config must not clobber the previous config.
    with mock_patch("json.dumps", side_effect=ValueError("boom")), pytest.raises(ValueError):
        reorder_proposal.write_config({"coverage_days": 30})

    _no_temp_residue()
    assert (data_dir / "reorder_proposal.json").read_text(encoding="utf-8") == before
