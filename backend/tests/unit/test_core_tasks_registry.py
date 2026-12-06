"""Zentrale Hintergrund-Tasks: Fehler werden sichtbar, Herunterfahren bricht laufende Tasks ab."""

import asyncio
import logging

import pytest

from backend.app.core import tasks


@pytest.mark.asyncio
async def test_failed_task_is_logged_and_released(caplog):
    async def boom():
        raise RuntimeError("kaputt")

    with caplog.at_level(logging.WARNING, logger="backend.app.core.tasks"):
        task = tasks.spawn_background_task(boom(), name="boom")
        await asyncio.gather(task, return_exceptions=True)
        await asyncio.sleep(0)

    assert "boom" in caplog.text
    assert task not in tasks._background_tasks


@pytest.mark.asyncio
async def test_cancel_background_tasks_stops_running_tasks():
    started = asyncio.Event()

    async def forever():
        started.set()
        await asyncio.sleep(3600)

    task = tasks.spawn_background_task(forever(), name="forever")
    await started.wait()

    cancelled = await tasks.cancel_background_tasks(timeout=1)

    assert cancelled >= 1
    assert task.cancelled()
    assert task not in tasks._background_tasks
