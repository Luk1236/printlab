"""T7b-01/T7b-02 — Usage-Report-Outbox und idempotente Buchung.

Historisches Verhalten: ``report_usage`` löschte die Tracking-Zeile, BEVOR
Spoolman überhaupt erreicht wurde — ein Netzfehler beim Druckende verlor die
Buchung physisch, kein Nachholen möglich. Die Zeile ist jetzt eine Outbox:

- Spoolman unerreichbar → Zeile bleibt mit ``report_state='pending'`` stehen
  (Versuchszähler + Backoff-Zeitstempel); der Nachtrag bucht und löscht die
  Zeile erst bei bestätigter Buchung.
- 4xx-Antworten (z. B. „negative Menge“) verwerfen die Zeile laut — Warnung,
  niemals still.
- Retries buchen nur die Ledger-Schlüssel nach, die Spoolman nicht bestätigt
  hat; der Spoolman-seitige ``bambu_last_use_note``-Extra-Eintrag schützt vor
  Dopplungen, wenn ein Prozess zwischen Debit und eigener Quittung stirbt.

Zusätzlich hier: der Druckende-Handler wartet nicht mehr auf die Buchung
(T7b-03 — Bericht läuft als Hintergrund-Task), und eine vom SSRF-Guard
abgelehnte Spoolman-URL ist ein HTTP 400 statt eines 500 (T7b-04).
"""

import asyncio
import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from backend.app.models.active_print_spoolman import (
    SPOOLMAN_REPORT_STATE_PENDING,
    ActivePrintSpoolman,
)
from backend.app.services.spoolman import (
    BAMBU_LAST_USE_NOTE_KEY,
    SpoolmanClient,
    SpoolmanClientError,
    SpoolmanUnavailableError,
)
from backend.app.services.spoolman_tracking import (
    SPOOLMAN_REPORT_MAX_ATTEMPTS,
    _report_backoff_seconds,
    report_usage,
    retry_pending_reports,
)

# ---------------------------------------------------------------------------
# Scaffolding — mirrors test_spoolman_tracking_slot_fallback.py
# ---------------------------------------------------------------------------


@pytest.fixture
def patch_async_session(test_engine):
    """Route the tracker's async_session() to the test engine."""
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    test_async_session = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    with patch("backend.app.services.spoolman_tracking.async_session", test_async_session):
        yield


@pytest.fixture
async def test_printer(db_session):
    from backend.app.models.printer import Printer

    printer = Printer(
        name="Outbox Test",
        serial_number="OUTBOXTEST123456",
        ip_address="192.168.0.87",
        access_code="12345678",
        model="P1S",
        is_active=True,
        auto_archive=True,
    )
    db_session.add(printer)
    await db_session.commit()
    await db_session.refresh(printer)
    return printer


@pytest.fixture
async def make_tracking_row(db_session, test_printer):
    """Factory for ActivePrintSpoolman rows on the shared test engine."""
    counter = {"n": 0}

    async def _make(**overrides):
        counter["n"] += 1
        row = ActivePrintSpoolman(
            printer_id=overrides.pop("printer_id", test_printer.id),
            archive_id=overrides.pop("archive_id", 7100 + counter["n"]),
            filament_usage=overrides.pop("filament_usage", [{"slot_id": 1, "used_g": 10.0}]),
            ams_trays=overrides.pop("ams_trays", {0: {"tray_uuid": "AAAA", "tag_uid": "", "tray_type": "PLA"}}),
            slot_to_tray=overrides.pop("slot_to_tray", [0]),
            tray_remain_start=overrides.pop("tray_remain_start", None),
            **overrides,
        )
        db_session.add(row)
        await db_session.commit()
        await db_session.refresh(row)
        return row

    return _make


def _row_exists(session, row):
    """True when the tracking row is still in the table."""
    return session.execute(select(ActivePrintSpoolman).where(ActivePrintSpoolman.id == row.id))


def _printer_manager_patch():
    """A printer_manager stub: completed single-slot print, no tray changes."""
    manager = MagicMock()
    manager.get_status.return_value = SimpleNamespace(
        tray_change_log=[],
        total_layers=0,
        layer_num=0,
        raw_data={},
    )
    return patch("backend.app.services.printer_manager.printer_manager", manager)


def _client_unreachable():
    """Client stub whose bookings always fail as transport/server errors."""
    client = MagicMock()
    client.find_spool_by_tag = AsyncMock(return_value=None)
    client.use_spool = AsyncMock(side_effect=SpoolmanUnavailableError("network down"))
    return client


def _client_ok(spool_id=42):
    """Client stub with a working idempotent debitor (slot-assignment-resolved)."""
    client = MagicMock()
    client.find_spool_by_tag = AsyncMock(return_value=None)
    client.use_spool = AsyncMock(return_value={"id": spool_id})
    client.use_spool_idempotent = AsyncMock(return_value=True)
    client.get_spool = AsyncMock(return_value={"id": spool_id, "extra": {}})
    client.merge_spool_extra = AsyncMock(return_value={"id": spool_id})
    return client


_BASE_PATCHES = (
    patch("backend.app.services.spoolman_tracking._get_printer_serial", AsyncMock(return_value="SER")),
    patch("backend.app.api.routes.settings.get_setting", AsyncMock(return_value="true")),
)


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.usefixtures("patch_async_session", "test_printer")
class TestUsageReportOutbox:
    """T7b-01: the row survives an unreachable Spoolman and is booked later."""

    async def test_unreachable_spoolman_keeps_row_pending(self, make_tracking_row, db_session):
        """The headline failure mode: Spoolman down at completion → the row
        stays (state "pending", attempt counted) instead of being deleted
        with its booking evidence."""
        row = await make_tracking_row()

        unreachable = _client_unreachable()
        with (
            _BASE_PATCHES[0],
            _BASE_PATCHES[1],
            patch(
                "backend.app.services.spoolman_tracking._get_spoolman_client_with_fallback",
                AsyncMock(return_value=unreachable),
            ),
            patch(
                "backend.app.services.spoolman_tracking._resolve_spool_id_via_slot_assignment",
                AsyncMock(return_value=42),
            ),
            _printer_manager_patch(),
        ):
            await report_usage(row.printer_id, row.archive_id)

        await db_session.refresh(row)
        assert row.report_state == SPOOLMAN_REPORT_STATE_PENDING
        assert row.report_attempts == 1
        assert row.report_error == "transient: slot:1"
        assert row.report_last_started_at is not None
        assert (await _row_exists(db_session, row)).scalar_one_or_none() is not None

    async def test_retry_books_and_then_deletes(self, make_tracking_row, db_session):
        """A pending row re-reports successfully and the row is deleted only
        after the booking is confirmed."""
        row = await make_tracking_row()

        unavailable = _client_unreachable()
        with (
            _BASE_PATCHES[0],
            _BASE_PATCHES[1],
            patch(
                "backend.app.services.spoolman_tracking._get_spoolman_client_with_fallback",
                AsyncMock(return_value=unavailable),
            ),
            patch(
                "backend.app.services.spoolman_tracking._resolve_spool_id_via_slot_assignment",
                AsyncMock(return_value=42),
            ),
            _printer_manager_patch(),
        ):
            await report_usage(row.printer_id, row.archive_id)

        await db_session.refresh(row)
        assert row.report_state == SPOOLMAN_REPORT_STATE_PENDING

        working = _client_ok()
        with (
            _BASE_PATCHES[0],
            _BASE_PATCHES[1],
            patch(
                "backend.app.services.spoolman_tracking._get_spoolman_client_with_fallback",
                AsyncMock(return_value=working),
            ),
            patch(
                "backend.app.services.spoolman_tracking._resolve_spool_id_via_slot_assignment",
                AsyncMock(return_value=42),
            ),
            _printer_manager_patch(),
        ):
            await report_usage(row.printer_id, row.archive_id)

        # The retry charge runs through the idempotent debitor (it is a retry).
        working.use_spool_idempotent.assert_awaited_once()
        args = working.use_spool_idempotent.await_args
        assert args.args[0:3] == (42, 10.0, f"printlab:{row.archive_id}:slot:1")
        working.use_spool.assert_not_called()

        assert (await _row_exists(db_session, row)).scalar_one_or_none() is None

    async def test_four_xx_discards_row_loudly(self, make_tracking_row, db_session, caplog):
        """A 4xx (e.g. the debit would make remaining_weight negative) is a
        terminal refusal: the row is dropped, but with a warning — not
        silently."""
        row = await make_tracking_row()

        client = MagicMock()
        client.find_spool_by_tag = AsyncMock(return_value=None)
        client.use_spool = AsyncMock(side_effect=SpoolmanClientError("negative amount", 422))

        with (
            _BASE_PATCHES[0],
            _BASE_PATCHES[1],
            patch(
                "backend.app.services.spoolman_tracking._get_spoolman_client_with_fallback",
                AsyncMock(return_value=client),
            ),
            patch(
                "backend.app.services.spoolman_tracking._resolve_spool_id_via_slot_assignment",
                AsyncMock(return_value=42),
            ),
            _printer_manager_patch(),
            caplog.at_level("WARNING", logger="backend.app.services.spoolman_tracking"),
        ):
            await report_usage(row.printer_id, row.archive_id)

        assert "rejected 1 booking(s)" in caplog.text, caplog.text
        assert (await _row_exists(db_session, row)).scalar_one_or_none() is None

    async def test_gives_up_after_max_attempts(self, make_tracking_row, db_session, caplog):
        """At the attempt ceiling a still-pending row is discarded rather than
        retried forever — and the give-up is announced, not silent."""
        row = await make_tracking_row(
            report_state="pending",
            report_attempts=SPOOLMAN_REPORT_MAX_ATTEMPTS,
            report_error="unreachable",
        )

        with (
            _BASE_PATCHES[0],
            _BASE_PATCHES[1],
            patch(
                "backend.app.services.spoolman_tracking._get_spoolman_client_with_fallback",
                AsyncMock(return_value=None),
            ),
            _printer_manager_patch(),
            caplog.at_level("WARNING", logger="backend.app.services.spoolman_tracking"),
        ):
            await report_usage(row.printer_id, row.archive_id)

        assert "gave up after" in caplog.text, caplog.text
        assert (await _row_exists(db_session, row)).scalar_one_or_none() is None


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.usefixtures("patch_async_session", "test_printer")
class TestIdempotentBookings:
    """T7b-02: retries book each slot exactly once."""

    async def test_spoolman_side_note_prevents_double_debit(self, make_tracking_row, db_session):
        """A previous attempt confirmed the debit in Spoolman (the note is in
        extra) but died before its own bookkeeping: the retry consults the
        note, skips the debit, and still concludes the outbox."""
        row = await make_tracking_row(report_state="pending", report_attempts=1)

        note = f"printlab:{row.archive_id}:slot:1"
        client = MagicMock()
        client.find_spool_by_tag = AsyncMock(return_value=None)
        client.get_spool = AsyncMock(return_value={"id": 42, "extra": {BAMBU_LAST_USE_NOTE_KEY: json.dumps(note)}})
        client.use_spool = AsyncMock()
        client.merge_spool_extra = AsyncMock(return_value={"id": 42})
        # The real idempotent debitor — the mock provides only HTTP effects.
        client.use_spool_idempotent = SpoolmanClient.use_spool_idempotent.__get__(client)

        with (
            _BASE_PATCHES[0],
            _BASE_PATCHES[1],
            patch(
                "backend.app.services.spoolman_tracking._get_spoolman_client_with_fallback",
                AsyncMock(return_value=client),
            ),
            patch(
                "backend.app.services.spoolman_tracking._resolve_spool_id_via_slot_assignment",
                AsyncMock(return_value=42),
            ),
            _printer_manager_patch(),
        ):
            await report_usage(row.printer_id, row.archive_id)

        client.use_spool.assert_not_called()
        assert (await _row_exists(db_session, row)).scalar_one_or_none() is None

    async def test_earlier_confirmed_keys_are_not_rebooked(self, make_tracking_row, db_session):
        """The local ledger (reported_keys) alone already prevents a re-debit
        of slots the earlier attempt confirmed."""
        row = await make_tracking_row(report_state="pending", report_attempts=1, reported_keys=["slot:1"])

        working = _client_ok()
        with (
            _BASE_PATCHES[0],
            _BASE_PATCHES[1],
            patch(
                "backend.app.services.spoolman_tracking._get_spoolman_client_with_fallback",
                AsyncMock(return_value=working),
            ),
            patch(
                "backend.app.services.spoolman_tracking._resolve_spool_id_via_slot_assignment",
                AsyncMock(return_value=42),
            ),
            _printer_manager_patch(),
        ):
            await report_usage(row.printer_id, row.archive_id)

        working.use_spool_idempotent.assert_not_called()
        working.use_spool.assert_not_called()
        # Still counted as handled — the report ends confirmed, row deleted.
        assert (await _row_exists(db_session, row)).scalar_one_or_none() is None


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.usefixtures("patch_async_session")
class TestRetrySweep:
    async def test_sweep_honours_backoff_and_re_reports(self, make_tracking_row, db_session, test_printer):
        """Only rows whose backoff window has elapsed are re-reported."""
        row = await make_tracking_row(
            printer_id=test_printer.id,
            report_state="pending",
            report_attempts=1,
        )

        report_usage_mock = AsyncMock()
        with (
            patch("backend.app.api.routes.settings.get_setting", AsyncMock(return_value="true")),
            patch("backend.app.services.spoolman_tracking.report_usage", report_usage_mock),
        ):
            # Fresh failure → inside the backoff window → nothing due.
            row.report_last_started_at = time.time()
            await db_session.commit()
            await db_session.refresh(row)
            assert await retry_pending_reports(printer_id=row.printer_id) == 0

            # Backoff elapsed → the sweep picks the row up.
            row.report_last_started_at = time.time() - _report_backoff_seconds(1) - 1
            await db_session.commit()
            await db_session.refresh(row)
            assert await retry_pending_reports(printer_id=row.printer_id) == 1
            report_usage_mock.assert_awaited_with(row.printer_id, row.archive_id)


# ---------------------------------------------------------------------------
# T7b-11 — the remain-delta path charges RFID-linked spools too
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.usefixtures("patch_async_session")
class TestRemainDeltaTagResolution:
    """T7b-11: an RFID-published tray (tray_uuid in the ams snapshot) is
    charged in the remain%-delta path even without a slot assignment — it
    used to be charged with 3MF prints only."""

    async def test_tag_linked_spool_is_charged_without_slot_assignment(self):
        from backend.app.services.spoolman_tracking import _report_remain_delta_for_slots

        client = MagicMock()
        client.find_spool_by_tag = AsyncMock(return_value={"id": 88})
        client.get_spool = AsyncMock(return_value={"id": 88, "filament": {"weight": 1000}, "extra": {}})
        client.use_spool = AsyncMock(return_value={"id": 88})

        with patch(
            "backend.app.services.spoolman_tracking._resolve_spool_id_via_slot_assignment",
            AsyncMock(return_value=None),
        ):
            written = await _report_remain_delta_for_slots(
                client,
                printer_id=1,
                tray_remain_start={"0-0": {"remain": 90, "tray_uuid": "UUID-AAAA"}},
                current_lookup={"0-0": {"remain": 80, "tray_uuid": "UUID-AAAA"}},
                handled_global_tray_ids=set(),
                archive_id=77,
                ams_trays={0: {"tray_uuid": "UUID-AAAA", "tag_uid": "", "tray_type": "PLA"}},
            )

        assert written == 1
        # 10% of the 1000 g reference weight, debited to the tag-resolved spool.
        client.use_spool.assert_awaited_once_with(88, 100.0)

    async def test_deterministic_fallback_tag_is_not_used(self):
        """A slot without RFID must not be credited against a spool holding
        the *deterministic* fallback tag — that lookup is exactly what the
        #1457/#1459 design forbids here."""
        from backend.app.services.spoolman_tracking import _report_remain_delta_for_slots

        client = MagicMock()
        client.find_spool_by_tag = AsyncMock(return_value={"id": 99})
        client.use_spool = AsyncMock(return_value={"id": 99})

        with patch(
            "backend.app.services.spoolman_tracking._resolve_spool_id_via_slot_assignment",
            AsyncMock(return_value=None),
        ):
            written = await _report_remain_delta_for_slots(
                client,
                printer_id=1,
                tray_remain_start={"0-0": {"remain": 90, "tray_uuid": ""}},
                current_lookup={"0-0": {"remain": 80, "tray_uuid": ""}},
                handled_global_tray_ids=set(),
                archive_id=77,
                ams_trays={0: {"tray_uuid": "", "tag_uid": "", "tray_type": "PLA"}},
            )

        assert written == 0
        client.find_spool_by_tag.assert_not_called()
        client.use_spool.assert_not_called()


# ---------------------------------------------------------------------------
# T7b-03 — the completion handler does not wait on Spoolman
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestBackgroundReport:
    async def test_report_runs_as_background_task(self, caplog):
        """The handler schedules the report and returns while it still runs."""
        from backend.app.services import mqtt_print_complete as mpc

        calls = []

        async def slow_report(printer_id, archive_id):
            calls.append((printer_id, archive_id))

        with (
            patch.object(mpc, "_report_spoolman_usage", slow_report),
            patch("backend.app.services.spoolman_tracking.retry_pending_reports", AsyncMock()),
        ):
            task = mpc._schedule_spoolman_usage_report(1, 555)
            # No awaits between schedule and the assertion: the report can
            # only have STARTED, never completed — the handler does not wait.
            assert not task.done()
            await task
            assert calls == [(1, 555)]

    async def test_report_failure_is_logged_not_raised(self, caplog):
        """A failing report must not escape the task — the outbox re-runs it."""
        from backend.app.services import mqtt_print_complete as mpc

        async def failing_report(*args):
            raise RuntimeError("boom")

        with (
            patch.object(mpc, "_report_spoolman_usage", failing_report),
            patch("backend.app.services.spoolman_tracking.retry_pending_reports", AsyncMock()),
            caplog.at_level("WARNING", logger="backend.app.main"),
        ):
            await mpc._schedule_spoolman_usage_report(1, 556)

        assert "usage reporting failed" in caplog.text, caplog.text


# ---------------------------------------------------------------------------
# T7b-04 — SSRF-guard ValueError reaches the API as HTTP 400
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ssrf_guard_value_error_is_http_400():
    """A configured URL the guard rejects must answer 400 with the guard's
    explanation, not a naked 500."""
    from backend.app.api.routes.spoolman import sync_printer_ams

    db = AsyncMock()
    db.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=None)))

    with (
        patch(
            "backend.app.api.routes.spoolman.get_spoolman_settings",
            AsyncMock(
                return_value={
                    "enabled": True,
                    "url": "http://169.254.169.254/",
                    "sync_mode": "auto",
                    "disable_weight_sync": False,
                }
            ),
        ),
        patch(
            "backend.app.api.routes.spoolman.init_spoolman_client",
            AsyncMock(side_effect=ValueError("Spoolman URL is not permitted")),
        ),
        pytest.raises(HTTPException) as excinfo,
    ):
        await sync_printer_ams(printer_id=1, db=db)

    assert excinfo.value.status_code == 400
    assert "not permitted" in str(excinfo.value.detail)
