"""Ein Drucker mit leerem Kartenfach bekommt keine Aufträge (#3993).

Ohne Karte lehnt der Drucker jede Übertragung ab. Vorher schickte die Warteschlange trotzdem Auftrag um Auftrag los,
jeder verbrauchte seine Versuche und schlug fehl.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from backend.app.services.bambu_ftp import FtpFailure, FtpFailureKind
from backend.app.services.print_scheduler import PrintScheduler
from backend.app.services.print_storage import no_card_upload_message, reports_no_card
from backend.tests.unit.test_scheduler_upload_requeue_3210 import _item, _scheduler, farm  # noqa: F401

pytestmark = pytest.mark.unit


def _state(*, sdcard: bool, reported: bool) -> SimpleNamespace:
    return SimpleNamespace(sdcard=sdcard, sdcard_reported=reported)


NO_CARD = _state(sdcard=False, reported=True)
CARD = _state(sdcard=True, reported=True)
NEVER_SAID = _state(sdcard=False, reported=False)


class TestReportsNoCard:
    @pytest.mark.parametrize("model", ["P1S", "X1C", "H2D", "P2S", None])
    def test_an_empty_slot_on_a_printer_with_one(self, model):
        assert reports_no_card(NO_CARD, model) is True

    @pytest.mark.parametrize("model", ["A1", "A1 Mini"])
    def test_a_printer_without_a_slot_never_counts(self, model):
        assert reports_no_card(NO_CARD, model) is False

    @pytest.mark.parametrize("state", [CARD, NEVER_SAID, None])
    def test_a_card_or_nothing_said_is_not_empty(self, state):
        assert reports_no_card(state, "P2S") is False


class TestUploadMessage:
    @pytest.mark.parametrize(("kind", "code"), [(FtpFailureKind.NOT_FOUND, "550"), (FtpFailureKind.STORAGE, "553")])
    def test_a_refused_upload_without_a_card_names_the_card(self, kind, code):
        failure = FtpFailure(kind, "refused", code)
        assert "reports no SD card" in no_card_upload_message(failure, NO_CARD, "P2S")
        assert no_card_upload_message(failure, CARD, "P2S") is None

    def test_a_timeout_or_no_failure_is_not_blamed_on_the_card(self):
        assert no_card_upload_message(FtpFailure(FtpFailureKind.TIMEOUT, "timeout"), NO_CARD, "P2S") is None
        assert no_card_upload_message(None, NO_CARD, "P2S") is None


async def _pass(ctx, scheduler, *, no_card: set[int]) -> AsyncMock:
    """Ein Durchlauf, in dem die genannten Drucker keine Karte melden; liefert die Übertragungs-Attrappe."""
    upload = AsyncMock(return_value=True)
    with patch.object(PrintScheduler, "_has_no_card", staticmethod(lambda pid, model: pid in no_card)):
        async with _scheduler(ctx, upload, scheduler=scheduler):
            await scheduler.check_queue()
    return upload


@pytest.mark.asyncio
async def test_a_pinned_job_waits_and_says_why(farm):  # noqa: F811
    printer_id = farm.ids.healthy
    item_id = await farm.add_item(printer_id=printer_id)
    scheduler = PrintScheduler()

    upload = await _pass(farm, scheduler, no_card={printer_id})

    upload.assert_not_awaited()
    item = await _item(farm, item_id)
    assert item.status == "pending"
    assert item.waiting_reason.startswith("No SD card: ")

    await _pass(farm, scheduler, no_card=set())

    item = await _item(farm, item_id)
    assert (item.status, item.waiting_reason) == ("printing", None)


@pytest.mark.asyncio
async def test_a_model_job_goes_to_a_printer_with_a_card_or_says_so(farm):  # noqa: F811
    async with farm.session_maker() as db:
        from sqlalchemy import select

        from backend.app.models.printer import Printer

        rows = (await db.execute(select(Printer.id, Printer.model))).all()
    model = dict(rows)[farm.ids.healthy]
    same_model = {pid for pid, m in rows if m == model}
    item_id = await farm.add_item(target_model=model)

    upload = await _pass(farm, PrintScheduler(), no_card=same_model)

    upload.assert_not_awaited()
    reason = (await _item(farm, item_id)).waiting_reason
    assert "No SD card: " in reason
    assert "Busy" not in reason

    await _pass(farm, PrintScheduler(), no_card=same_model - {farm.ids.healthy})

    assert (await _item(farm, item_id)).printer_id == farm.ids.healthy
