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
