"""„Erneut einreihen“ stellt einen Auftrag aus dem Verlauf mit allen Einstellungen in die Warteschlange (#4018)."""

import pytest
from sqlalchemy import select

from backend.app.models.print_queue import PrintQueueItem

pytestmark = [pytest.mark.asyncio, pytest.mark.integration]

HISTORY = ["completed", "failed", "cancelled", "skipped"]


async def _item(db, **values) -> PrintQueueItem:
    item = PrintQueueItem(**{"position": 1, "status": "completed", **values})
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return item


async def _requeue(client, item_id: int) -> dict:
    response = await client.post(f"/api/v1/queue/{item_id}/requeue")
    assert response.status_code == 200, response.text
    return response.json()


async def _load(db, item_id: int) -> PrintQueueItem:
    found = await db.execute(
        select(PrintQueueItem).where(PrintQueueItem.id == item_id).execution_options(populate_existing=True)
    )
    return found.scalar_one()


async def _order(client, archive_id: int, quantity: int) -> int:
    response = await client.post(
        "/api/v1/queue/batches",
        json={"name": "Order", "archive_id": archive_id, "plates": [{"plate_id": 1, "quantity_target": quantity}]},
    )
    assert response.status_code in (200, 201), response.text
    return response.json()["id"]


@pytest.mark.parametrize("status", HISTORY)
async def test_the_copy_keeps_the_settings(async_client, db_session, printer_factory, archive_factory, status):
    printer = await printer_factory()
    archive = await archive_factory(printer.id)
    overrides = '[{"slot_id": 1, "type": "PLA", "color": "#C0392B"}]'
    original = await _item(
        db_session,
        printer_id=printer.id,
        archive_id=archive.id,
        plate_id=2,
        ams_mapping="[3]",
        filament_overrides=overrides,
        require_previous_success=True,
        manual_start=True,
        timelapse=True,
        bed_levelling="off",
        priority=2,
        status=status,
        error_message="Upload refused",
    )

    body = await _requeue(async_client, original.id)

    assert body["id"] != original.id
    copy = await _load(db_session, body["id"])
    assert (copy.status, copy.printer_id, copy.archive_id, copy.plate_id) == ("pending", printer.id, archive.id, 2)
    assert (copy.ams_mapping, copy.filament_overrides) == ("[3]", overrides)
    assert (copy.require_previous_success, copy.manual_start, copy.timelapse) == (True, True, True)
    assert (copy.bed_levelling, copy.priority, copy.error_message) == ("off", 2, None)
    assert (await _load(db_session, original.id)).status == status


async def test_an_any_model_job_waits_for_any_printer_again(async_client, db_session, printer_factory, archive_factory):
    printer = await printer_factory(model="X1C")
    archive = await archive_factory(printer.id)
    original = await _item(
        db_session, printer_id=printer.id, target_model="X1C", archive_id=archive.id, ams_mapping="[3]", status="failed"
    )

    copy = await _load(db_session, (await _requeue(async_client, original.id))["id"])

    assert (copy.printer_id, copy.target_model, copy.ams_mapping) == (None, "X1C", None)


async def test_a_stop_set_for_too_little_filament_is_not_copied(
    async_client, db_session, printer_factory, archive_factory
):
    printer = await printer_factory()
    archive = await archive_factory(printer.id)
    original = await _item(
        db_session,
        printer_id=printer.id,
        archive_id=archive.id,
        manual_start=True,
        filament_short=True,
        status="cancelled",
    )

    copy = await _load(db_session, (await _requeue(async_client, original.id))["id"])

    assert (copy.manual_start, copy.filament_short) == (False, False)


async def test_a_run_the_order_still_owes_stays_in_the_order(
    async_client, db_session, printer_factory, archive_factory
):
    printer = await printer_factory()
    archive = await archive_factory(printer.id)
    order = await _order(async_client, archive.id, quantity=1)
    failed = await _item(
        db_session, printer_id=printer.id, archive_id=archive.id, plate_id=1, batch_id=order, status="failed"
    )

    first = await _load(db_session, (await _requeue(async_client, failed.id))["id"])
    second = await _load(db_session, (await _requeue(async_client, failed.id))["id"])

    assert first.batch_id == order, "der fehlgeschlagene Druck ist noch offen, die Kopie holt ihn nach"
    assert second.batch_id is None, "der offene Druck ist schon eingereiht, das hier ist ein Extra"


async def test_a_waiting_job_and_an_unknown_one_are_refused(async_client, db_session, printer_factory, archive_factory):
    printer = await printer_factory()
    archive = await archive_factory(printer.id)
    waiting = await _item(db_session, printer_id=printer.id, archive_id=archive.id, status="pending")

    assert (await async_client.post(f"/api/v1/queue/{waiting.id}/requeue")).status_code == 400
    assert (await async_client.post("/api/v1/queue/999999/requeue")).status_code == 404


async def test_a_printer_card_upload_is_gone_after_printing(async_client, db_session, printer_factory):
    printer = await printer_factory()
    original = await _item(db_session, printer_id=printer.id, cleanup_library_after_dispatch=True)

    response = await async_client.post(f"/api/v1/queue/{original.id}/requeue")

    assert response.status_code == 409
