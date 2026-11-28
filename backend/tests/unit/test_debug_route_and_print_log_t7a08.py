"""Debug route guard + print-log UTC normalisation (T7a-08, T7a-09).

- ``POST /{printer_id}/debug/simulate-print-complete`` is additionally gated
  behind ``settings.debug`` (env ``DEBUG=true``) and marks the completion
  ``simulated`` for the tracker (T7a-01/T7a-09).
- The print-log date filters normalise client timestamps against the UTC
  column store (T7a-08).
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from backend.app.api.routes import print_log
from backend.app.api.routes.printers import debug_simulate_print_complete

pytestmark = pytest.mark.unit


class TestTheDebugRouteGuard:
    @pytest.mark.asyncio
    async def test_without_the_debug_flag_the_route_is_not_there(self, monkeypatch):
        from backend.app.core.config import settings

        monkeypatch.setattr(settings, "debug", False)
        with pytest.raises(HTTPException) as exc:
            await debug_simulate_print_complete(printer_id=1, db=AsyncMock())
        assert exc.value.status_code == 404
        assert "DEBUG" in exc.value.detail

    def test_the_simulated_marker_reaches_the_tracker_data(self, monkeypatch):
        """The route's data dict carries the tracker-only ``simulated`` flag."""
        import inspect

        source = inspect.getsource(debug_simulate_print_complete)
        assert '"simulated": True' in source

    @pytest.mark.asyncio
    async def test_with_the_debug_flag_the_route_runs_the_completion(self, monkeypatch):
        from backend.app.core.config import settings

        monkeypatch.setattr(settings, "debug", True)

        db = AsyncMock()
        archive = MagicMock()
        archive.id = 42
        archive.file_path = "archives/x/model.3mf"
        archive.print_name = "Model"
        result = MagicMock()
        result.scalar_one_or_none.return_value = archive
        db.execute = AsyncMock(return_value=result)

        with (
            patch("backend.app.main.on_print_complete", new_callable=AsyncMock) as complete,
            patch("backend.app.main._active_prints", {}),
        ):
            response = await debug_simulate_print_complete(printer_id=1, db=db)

        assert response["archive_id"] == 42
        data = complete.call_args[0][1]
        assert data["simulated"] is True
        assert data["status"] == "completed"


class TestThePrintLogDateFilterNormalisation:
    def test_naive_timestamps_are_taken_as_utc(self):
        naive = datetime(2026, 11, 27, 8, 0, 0)
        assert print_log._as_utc_naive(naive) == naive

    def test_aware_timestamps_are_folded_to_utc_and_stripped(self):
        local = datetime(2026, 11, 27, 10, 0, 0, tzinfo=timezone(timedelta(hours=2)))
        assert print_log._as_utc_naive(local) == datetime(2026, 11, 27, 8, 0, 0)

    def test_none_stays_none(self):
        assert print_log._as_utc_naive(None) is None


class TestTheThumbnailRouteHasNoWriteSideEffect:
    def test_the_get_does_not_write_to_the_db_anymore(self):
        """T7a-08: a GET must not NULL thumbnail_path as a side effect."""
        import inspect

        source = inspect.getsource(print_log.get_print_log_thumbnail)
        assert "db.commit" not in source
        assert "thumbnail_path = None" not in source

    def test_the_thumbnail_path_is_bounded_before_disk_access(self):
        import inspect

        source = inspect.getsource(print_log.get_print_log_thumbnail)
        assert "assert_under" in source
