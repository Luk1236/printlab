"""Background-task helper that keeps a strong reference to fire-and-forget tasks.

asyncio holds only a weak reference to tasks returned by ``create_task`` --
when the caller discards the return value (the "fire and forget" pattern),
the task can be garbage-collected mid-execution and the event loop logs
``Task was destroyed but it is pending!`` with no traceback. A support
bundle review under #1648 surfaced 94 such warnings in 8 days of v0.2.4.5.

``spawn_background_task`` is the one place in the codebase that calls
``asyncio.create_task``. It stores the task in a module-level set, removes
it when the task completes, and surfaces any uncaught exception through
the logger so a silently-swallowed error becomes a visible WARNING with
the originating traceback instead of an opaque GC warning.

Use this for any work that should run in the background without being
awaited inline. For tasks that the service owns and needs to cancel on
shutdown, store the returned ``asyncio.Task`` on the service instance
instead (the helper still adds the strong reference, so storing it twice
is redundant but harmless).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Coroutine
from typing import Any

logger = logging.getLogger(__name__)

# Strong-reference holder. Tasks live here from creation through completion.
# Module-level so the set survives across spawn calls; the done-callback
# removes each task as it finishes so the set doesn't grow without bound
# (the event loop's GC can't reap an entry the callback still holds, but
# the discard breaks the cycle immediately).
_background_tasks: set[asyncio.Task[Any]] = set()


def spawn_background_task(
    coro: Coroutine[Any, Any, Any],
    *,
    name: str | None = None,
) -> asyncio.Task[Any]:
    """Schedule ``coro`` on the running loop without losing the task reference.

    Args:
        coro: The coroutine to run. Must not already be a Task.
        name: Optional task name surfaced in /tracebacks and the
            done-callback log line so a leaked task is traceable to its
            spawn site.

    Returns:
        The created ``asyncio.Task``. Most callers ignore it -- the helper
        keeps its own strong reference. Callers that need to ``await`` or
        cancel later can store it on a service instance.
    """
    task = asyncio.create_task(coro, name=name)
    _background_tasks.add(task)
    task.add_done_callback(_on_task_done)
    return task


def _on_task_done(task: asyncio.Task[Any]) -> None:
    """Discard the strong reference and surface any uncaught exception.

    Without this, an exception raised inside a fire-and-forget task is
    silently retrieved by ``Task.__del__`` and never reaches the logger.
    Surface it here as a WARNING with the task name so support bundles
    capture the originating error instead of an opaque GC notice.
    """
    _background_tasks.discard(task)
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        logger.warning(
            "Background task %r raised an uncaught exception",
            task.get_name(),
            exc_info=exc,
        )


async def cancel_background_tasks(timeout: float = 5.0) -> int:
    """Bricht alle noch laufenden Hintergrund-Tasks beim Herunterfahren ab.

    Ohne diesen Schritt laufen Tasks weiter, während die Datenbank schon geschlossen wird,
    und enden mit Folgefehlern statt sauber. Gibt die Zahl der abgebrochenen Tasks zurück.
    """
    # Nur die Tasks dieses Loops: auf Tasks eines anderen (etwa eines schon
    # geschlossenen) laesst sich hier weder warten noch sauber abbrechen.
    loop = asyncio.get_running_loop()
    pending = [t for t in _background_tasks if not t.done() and t.get_loop() is loop]
    for task in pending:
        task.cancel()
    if pending:
        _done, still_running = await asyncio.wait(pending, timeout=timeout)
        for task in still_running:
            logger.warning("Background task %r did not stop within %.1fs", task.get_name(), timeout)
    return len(pending)


def active_task_count() -> int:
    """Number of background tasks currently in flight. Used by tests."""
    return len(_background_tasks)
