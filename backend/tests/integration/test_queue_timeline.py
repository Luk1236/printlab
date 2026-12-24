"""Integrationstests: GET /queue/timeline — die Gantt-Lane pro Drucker.

Erfasst den Log-Rückblick (done/failed), die laufende Zeile mit geschätztem
Ende, die gestapelte Pending-Queue und die Blocker-Lane (waiting_reason an
gebundenen Warteschlangen-Zeilen zählt als Blocker, nicht als Balken).
"""

import pytest
from httpx import AsyncClient

from backend.app.models.print_log import PrintLogEntry
from backend.app.models.print_queue import PrintQueueItem


@pytest.mark.asyncio
@pytest.mark.integration
async def test_timeline_rolls_log_active_and_queue_into_lanes(async_client: AsyncClient, db_session, printer_factory):
    printer = await printer_factory()

    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    started = now - timedelta(hours=2)
    completed = started + timedelta(minutes=45)
    db_session.add(
        PrintLogEntry(
            archive_id=None,
            print_name="Kratztest",
            printer_name=printer.name,
            printer_id=printer.id,
            status="completed",
            started_at=started,
            completed_at=completed,
            duration_seconds=2700,
        )
    )
    # Der laufende Auftrag: 2 h in Arbeit, geschätzte 3 h gesamt.
    db_session.add(
        PrintQueueItem(
            printer_id=printer.id,
            status="printing",
            started_at=now - timedelta(hours=1),
            print_time_seconds=3 * 3600,
            position=1,
        )
    )
    # Der nächste in der Warteschlange: 1 h geschätzt.
    db_session.add(
        PrintQueueItem(
            printer_id=printer.id,
            status="pending",
            print_time_seconds=3600,
            position=2,
        )
    )
    await db_session.commit()

    response = await async_client.get("/api/v1/queue/timeline?window_hours=6")
    assert response.status_code == 200, response.text
    body = response.json()
    lane = next((r for r in body["printers"] if r["printer_id"] == printer.id), None)
    assert lane is not None

    kinds = [b["kind"] for b in lane["bars"]]
    assert kinds == ["done", "active", "queued"]
    assert lane["bars"][0]["label"] == "Kratztest"
    assert lane["bars"][0]["duration_minutes"] == 45
    assert lane["bars"][1]["duration_minutes"] == 180
    assert lane["bars"][2]["duration_minutes"] == 60
    assert lane["queue_depth"] == 1


@pytest.mark.asyncio
@pytest.mark.integration
async def test_timeline_reports_blockers_not_bars(async_client: AsyncClient, db_session, printer_factory):
    printer = await printer_factory()
    db_session.add(
        PrintQueueItem(
            printer_id=printer.id,
            status="pending",
            waiting_reason="Kein passendes AMS-Slot-Set (Test)",
            position=1,
        )
    )
    await db_session.commit()

    response = await async_client.get("/api/v1/queue/timeline?window_hours=6")
    assert response.status_code == 200
    lane = next(r for r in response.json()["printers"] if r["printer_id"] == printer.id)
    assert lane["bars"] == []
    assert lane["blockers"] == ["Kein passendes AMS-Slot-Set (Test)"]


def _live(**values):
    from types import SimpleNamespace

    return lambda _printer_id: SimpleNamespace(**{"state": "RUNNING", "remaining_time": 0, "progress": 0, **values})


async def _lane(db, printer, **kwargs):
    from backend.app.services.queue_timeline import build_timeline

    body = await build_timeline(db, 24, **kwargs)
    return next(r for r in body["printers"] if r["printer_id"] == printer.id)


def _span(bar):
    from datetime import datetime

    return datetime.fromisoformat(bar["start"]), datetime.fromisoformat(bar["end"])


@pytest.mark.asyncio
@pytest.mark.integration
class TestTimelineAccuracy:
    async def test_running_end_uses_the_printers_remaining_time(self, db_session, printer_factory):
        """Der nächste Auftrag beginnt, wenn der Drucker wirklich fertig ist, nicht nach der alten Schätzung."""
        from datetime import datetime, timedelta, timezone

        now = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
        printer = await printer_factory()
        db_session.add_all(
            [
                PrintQueueItem(
                    printer_id=printer.id,
                    status="printing",
                    started_at=now - timedelta(hours=1),
                    print_time_seconds=3 * 3600,
                    position=1,
                ),
                PrintQueueItem(printer_id=printer.id, status="pending", print_time_seconds=3600, position=2),
            ]
        )
        await db_session.commit()

        lane = await _lane(db_session, printer, status_of=_live(remaining_time=30, progress=70.0), now=now)
        active, queued = lane["bars"]
        assert _span(active) == (now - timedelta(hours=1), now + timedelta(minutes=30))
        assert active["progress"] == 70.0
        assert _span(queued) == (now + timedelta(minutes=30), now + timedelta(minutes=90))

    async def test_plan_follows_priority_and_scheduled_time(self, db_session, printer_factory):
        from datetime import datetime, timedelta, timezone

        now = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
        printer = await printer_factory()
        normal = PrintQueueItem(printer_id=printer.id, status="pending", print_time_seconds=3600, position=1)
        urgent = PrintQueueItem(
            printer_id=printer.id, status="pending", print_time_seconds=3600, position=2, priority=2
        )
        later = PrintQueueItem(
            printer_id=printer.id,
            status="pending",
            print_time_seconds=3600,
            position=3,
            scheduled_time=now + timedelta(hours=5),
        )
        db_session.add_all([normal, urgent, later])
        await db_session.commit()

        lane = await _lane(db_session, printer, status_of=lambda _id: None, now=now)
        assert [b["item_id"] for b in lane["bars"]] == [urgent.id, normal.id, later.id]
        assert [_span(b)[0] - now for b in lane["bars"]] == [timedelta(), timedelta(hours=1), timedelta(hours=5)]

    async def test_items_that_do_not_start_alone_get_no_bar(self, db_session, printer_factory):
        printer = await printer_factory()
        db_session.add_all(
            [
                PrintQueueItem(
                    printer_id=printer.id, status="pending", print_time_seconds=60, manual_start=True, position=1
                ),
                PrintQueueItem(printer_id=printer.id, status="pending", position=2),
                PrintQueueItem(
                    printer_id=printer.id,
                    status="pending",
                    print_time_seconds=600,
                    waiting_reason="Busy: Drucker",
                    position=3,
                ),
            ]
        )
        await db_session.commit()
        lane = await _lane(db_session, printer, status_of=lambda _id: None)
        assert [u["reason"] for u in lane["unplanned"]] == ["manual", "no_duration"]
        # Wer nur auf den laufenden Druck wartet, startet von allein und gehört in die Vorschau.
        assert [b["kind"] for b in lane["bars"]] == ["queued"]
        assert lane["blockers"] == []
        assert lane["queue_depth"] == 3

    async def test_history_kinds_and_prints_reaching_into_the_window(self, db_session, printer_factory):
        from datetime import datetime, timedelta, timezone

        now = datetime.now(timezone.utc)
        printer = await printer_factory()

        def entry(status, begin, end):
            return PrintLogEntry(
                print_name=status,
                printer_id=printer.id,
                status=status,
                started_at=now - timedelta(hours=begin),
                completed_at=now - timedelta(hours=end),
                created_at=now - timedelta(hours=end),
                duration_seconds=int((begin - end) * 3600),
            )

        db_session.add_all(
            [
                entry("completed", 30, 20),
                entry("cancelled", 10, 9),
                entry("failed", 8, 7),
                entry("skipped", 6, 5),
                entry("completed", 60, 50),
            ]
        )
        await db_session.commit()
        lane = await _lane(db_session, printer, status_of=lambda _id: None)
        assert [b["kind"] for b in lane["bars"]] == ["done", "cancelled", "failed"]

    async def test_print_started_at_the_printer_is_shown_only_while_it_runs(
        self, db_session, printer_factory, archive_factory
    ):
        from datetime import datetime, timedelta, timezone

        now = datetime.now(timezone.utc)
        printer = await printer_factory()
        await archive_factory(
            printer.id, print_name="Direktdruck", status="printing", started_at=now - timedelta(hours=1)
        )
        running = await _lane(db_session, printer, status_of=_live(remaining_time=20), now=now)
        assert [(b["kind"], b["label"]) for b in running["bars"]] == [("active", "Direktdruck")]
        idle = await _lane(db_session, printer, status_of=_live(state="IDLE"), now=now)
        assert idle["bars"] == []

    async def test_foreign_prints_are_only_occupied_time(self, db_session, printer_factory):
        """Wer nur eigene Aufträge lesen darf, sieht fremde als belegte Zeit ohne Namen."""
        printer = await printer_factory()
        db_session.add(PrintQueueItem(printer_id=printer.id, status="pending", print_time_seconds=3600, position=1))
        await db_session.commit()
        lane = await _lane(db_session, printer, status_of=lambda _id: None, only_user_id=4711)
        (bar,) = lane["bars"]
        assert bar["private"] is True and bar["label"] == ""
        assert "item_id" not in bar and "archive_id" not in bar


class TestQueueBulkStagger:
    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_stagger_follows_queue_order(self, async_client: AsyncClient, db_session, printer_factory):
        """Staffelung nach Queue-Reihenfolge: base + Index × Schritt; eine
        nicht-pending Zeile ist übersprungen (skipped)."""
        printer = await printer_factory()
        from datetime import datetime, timedelta, timezone

        now = datetime.now(timezone.utc)
        rows = []
        for index in range(4):
            item = PrintQueueItem(
                printer_id=printer.id,
                status="cancelled" if index == 2 else "pending",
                position=index,
            )
            db_session.add(item)
            rows.append(item)
        await db_session.commit()
        for row in rows:
            await db_session.refresh(row)

        response = await async_client.post(
            "/api/v1/queue/bulk-stagger",
            json={"item_ids": [r.id for r in rows], "stagger_seconds": 300},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["scheduled_count"] == 3
        assert body["skipped"] == 1

        # Staffelung folgt der Warteschlangenposition, nicht der ID-Reihenfolge.
        for expected_index, row in enumerate([rows[0], rows[1], rows[3]]):
            await db_session.refresh(row)
            sched = row.scheduled_time
            if sched.tzinfo is None:
                sched = sched.replace(tzinfo=timezone.utc)
            assert sched == pytest.approx(
                now + timedelta(seconds=300 * expected_index),
                abs=timedelta(seconds=25),
            )

    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_stagger_without_valid_items_is_empty(self, async_client: AsyncClient, db_session):
        response = await async_client.post(
            "/api/v1/queue/bulk-stagger",
            json={"item_ids": [999999], "stagger_seconds": 60},
        )
        assert response.status_code == 200
        assert response.json()["scheduled_count"] == 0
