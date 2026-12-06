"""A read cancelled by a leaving viewer must not hang its connection (#3515).

A camera viewer leaving cancels its stream with AnyIO's level cancellation. A
read cancelled halfway makes SQLAlchemy discard the connection; when that close
is cancelled too, it calls aiosqlite's ``stop()`` while the close still runs.
aiosqlite 0.22.1 then never finished the close (omnilib/aiosqlite#403), the
session's exit waited on it forever, and the cancelled wait spun a CPU core.
"""

import asyncio
import threading

import aiosqlite
import pytest

from backend.app.core import database  # noqa: F401 - database applies the aiosqlite fix

pytestmark = pytest.mark.unit


class TestAiosqliteStop:
    async def test_a_stop_during_a_close_lets_the_close_finish(self):
        # omnilib/aiosqlite#403's reproduction: the worker exits at the stop
        # requested from outside, before the close's own stop is served.
        gate = threading.Event()
        conn = await aiosqlite.connect(":memory:")
        await conn.create_function("hold", 0, lambda: gate.wait() and 1)
        busy = asyncio.create_task(conn.execute("SELECT hold()"))
        await asyncio.sleep(0.05)

        closing = asyncio.create_task(conn.close())
        await asyncio.sleep(0.05)
        conn.stop()
        gate.set()
        await busy

        await asyncio.wait_for(closing, timeout=5)

    async def test_a_second_stop_returns_the_first_ones_future(self):
        conn = await aiosqlite.connect(":memory:")
        first = conn.stop()

        assert conn.stop() is first
        await asyncio.wait_for(first, timeout=5)


class TestOlderAiosqlite:
    def test_a_version_without_stop_is_left_alone(self, monkeypatch):
        # Before 0.22.1 aiosqlite has no stop(), and SQLAlchemy calls none. The
        # in-app update keeps such a version, so it must not fail the import.
        class Connection:
            pass

        monkeypatch.setattr("aiosqlite.core.Connection", Connection)

        database._make_aiosqlite_stop_idempotent()

        assert not hasattr(Connection, "stop")
