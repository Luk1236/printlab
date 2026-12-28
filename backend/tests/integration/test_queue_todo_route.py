"""GET /queue/todo: der Pfad darf nicht als Auftragsnummer gelesen werden, und die Antwort nennt Drucker und Auftrag."""

from datetime import datetime, timedelta, timezone

import pytest

from backend.app.models.print_queue import PrintQueueItem

pytestmark = [pytest.mark.asyncio, pytest.mark.integration]


async def test_an_empty_queue_has_nothing_to_do(async_client):
    response = await async_client.get("/api/v1/queue/todo")
    assert (response.status_code, response.json()) == (200, [])


async def test_a_staged_job_is_listed_and_a_planned_one_is_not(
    async_client, db_session, printer_factory, archive_factory
):
    printer = await printer_factory(name="P2S")
    archive = await archive_factory(printer.id)
    staged = PrintQueueItem(
        printer_id=printer.id, archive_id=archive.id, position=1, status="pending", manual_start=True
    )
    later = PrintQueueItem(
        printer_id=printer.id,
        archive_id=archive.id,
        position=2,
        status="pending",
        manual_start=True,
        scheduled_time=datetime.now(timezone.utc) + timedelta(hours=5),
    )
    db_session.add_all([staged, later])
    await db_session.commit()

    response = await async_client.get("/api/v1/queue/todo")

    assert response.status_code == 200
    (entry,) = response.json()
    assert (entry["kind"], entry["printer_name"], [j["id"] for j in entry["jobs"]]) == ("start", "P2S", [staged.id])
