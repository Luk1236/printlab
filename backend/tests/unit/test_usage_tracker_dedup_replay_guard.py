"""Dedup of completion bookings (T7a-01).

Running the completion path twice for the same archive — the debug
``simulate-print-complete`` route, a replayed MQTT end message, a
restart-recovery completion — used to debit ``weight_used`` and write a
``SpoolUsageHistory`` row a second time. The tracker now suppresses a repeat
within a short window and any completion explicitly marked ``simulated``
(which is what the debug route sets).

The guard is deliberately in-process, not a unique index on
``(spool_id, archive_id)``: reprints share the archive with their original run
(#1378) and every run legitimately books its own consumption.
"""

import time
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.app.services import usage_tracker
from backend.app.services.usage_tracker import PrintSession, _active_sessions, on_print_complete

pytestmark = pytest.mark.unit


def _make_db(*responses):
    db = AsyncMock()
    calls = [0]

    async def mock_execute(*args, **kwargs):
        result = MagicMock()
        idx = calls[0]
        calls[0] += 1
        result.scalar_one_or_none.return_value = responses[idx] if idx < len(responses) else None
        result.scalars.return_value.first.return_value = None
        result.scalar.return_value = None
        return result

    db.execute = mock_execute
    return db


@pytest.fixture(autouse=True)
def _reset_tracker_state():
    _active_sessions.clear()
    usage_tracker._recent_bookings.clear()
    yield
    _active_sessions.clear()
    usage_tracker._recent_bookings.clear()


async def _complete(db, data, archive_id=10):
    """Run on_print_complete with Path 1 stubbed to one 20 g booking."""
    with (
        patch("backend.app.services.usage_tracker._track_from_3mf", new_callable=AsyncMock) as track,
        patch("backend.app.api.routes.settings.get_setting", new_callable=AsyncMock) as get_setting,
        patch("backend.app.services.usage_tracker.restore_session", new_callable=AsyncMock) as restore,
    ):
        track.return_value = [
            {
                "spool_id": 1,
                "weight_used": 20.0,
                "percent_used": 2.0,
                "ams_id": 0,
                "tray_id": 0,
                "material": "PLA",
                "cost": 0.5,
                "slot_id": 1,
                "color": "#616777",
            }
        ]
        get_setting.return_value = "15.0"
        restore.return_value = None

        printer_manager = MagicMock()
        printer_manager.get_status.return_value = None

        results = await on_print_complete(
            printer_id=1,
            data=data,
            printer_manager=printer_manager,
            db=db,
            archive_id=archive_id,
        )
        return results, track


class TestTheReplayGuard:
    @pytest.mark.asyncio
    async def test_two_completions_of_the_same_archive_book_once(self):
        """The second completion for an archive already booked is a no-op."""
        db = _make_db()
        first, first_track = await _complete(db, {"status": "completed"}, archive_id=10)
        assert len(first) == 1
        assert first_track.await_count == 1

        second, second_track = await _complete(db, {"status": "completed"}, archive_id=10)
        assert second == []
        assert second_track.await_count == 0, "a replayed completion must not run the booking path again"

    @pytest.mark.asyncio
    async def test_simulated_completion_never_books(self):
        """The debug route's marker suppresses booking without any prior booking."""
        db = _make_db()
        results, track = await _complete(db, {"status": "completed", "simulated": True}, archive_id=10)
        assert results == []
        assert track.await_count == 0

    @pytest.mark.asyncio
    async def test_the_window_ends_and_booking_resumes(self):
        """After the window, a genuinely new run for the same archive books again."""
        db = _make_db()
        first, _ = await _complete(db, {"status": "completed"}, archive_id=10)
        assert len(first) == 1
        # Age the entry beyond the window, as a legit reprint would be.
        usage_tracker._recent_bookings[10] = (
            time.monotonic() - (usage_tracker._RECENT_BOOKING_WINDOW_SECONDS + 1),
            "completed",
        )
        second, track = await _complete(db, {"status": "completed"}, archive_id=10)
        assert len(second) == 1
        assert track.await_count == 1

    @pytest.mark.asyncio
    async def test_a_different_status_books_again_within_the_window(self):
        """A retry run with another outcome is a new consumption, not a replay.

        A failed run booked its partial grams; when the operator re-dispatches
        and the print completes within minutes, that booking must go through.
        """
        db = _make_db()
        first, _ = await _complete(db, {"status": "failed"}, archive_id=10)
        assert len(first) == 1
        second, track = await _complete(db, {"status": "completed"}, archive_id=10)
        assert len(second) == 1
        assert track.await_count == 1

    @pytest.mark.asyncio
    async def test_other_archives_are_not_suppressed(self):
        """The guard is per archive, not global."""
        db = _make_db()
        await _complete(db, {"status": "completed"}, archive_id=10)
        results, track = await _complete(db, {"status": "completed"}, archive_id=11)
        assert len(results) == 1
        assert track.await_count == 1

    @pytest.mark.asyncio
    async def test_the_session_context_is_not_lost_on_a_suppressed_replay(self):
        """A suppressed replay pops the (stale) session and returns cleanly."""
        db = _make_db()
        _active_sessions[1] = PrintSession(
            printer_id=1,
            print_name="Test",
            started_at=datetime.now(timezone.utc),
            tray_remain_start={(0, 0): 90},
            tray_now_at_start=0,
        )
        await _complete(db, {"status": "completed"}, archive_id=10)
        second, _ = await _complete(db, {"status": "completed"}, archive_id=10)
        assert second == []
        assert 1 not in _active_sessions
