"""Hardening tests for the T8h findings (Teil H — Energie-Steuerung und Support).

Covers:
- T8h-02: SmartPlugResponse no longer echoes plug secrets (password / username /
  rest_headers), and the update route treats an empty string as "unchanged".
- T8h-03: MQTT TLS defaults to CERT_REQUIRED; mqtt_tls_insecure is an explicit
  opt-in downgrade (both plug and relay clients).
- T8h-04: snapshot retention deletes old rows.
- T8h-05: scheduler minute-window logic, incl. the 23:59 → 00:00 wrap and
  skipped-minutes catch-up.
- T8h-07/T8h-15: the off-executors load the plug fresh (no frozen credentials)
  and clear the pending flag when the off fails.
- T8h-01: the bundle sanitizer masks credential query params and
  Authorization header values.
- T8h-08: the REST toggle verifies and pulls toward the target state.
- T8h-09: wildcard topics and oversized payloads are rejected.
"""

import json
import ssl
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.app.schemas.smart_plug import SmartPlugResponse
from backend.app.services.mqtt_relay import MQTTRelayService
from backend.app.services.mqtt_smart_plug import (
    MAX_PAYLOAD_BYTES,
    MQTTSmartPlugService,
    SmartPlugMQTTData,
    has_wildcard_topic,
)
from backend.app.services.rest_smart_plug import mask_url
from backend.app.services.smart_plug_manager import SNAPSHOT_RETENTION_DAYS, SmartPlugManager

# ======================================================================
# T8h-02 — the response never carries secrets (incl. model_dump, which
# is what FastAPI does behind a response_model)
# ======================================================================


class TestSmartPlugResponseHidesSecrets:
    def _orm_plug(self):
        return SmartPlugResponse.model_construct(
            id=1,
            name="Stairway Plug",
            plug_type="tasmota",
            ip_address="192.168.1.42",
            username="admin",
            password="treppe1234",
            rest_headers='{"Authorization": "Bearer token-123"}',
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )

    def test_model_dump_omits_password_username_and_rest_headers(self):
        response = SmartPlugResponse.model_validate(
            {
                "id": 1,
                "name": "Plug",
                "plug_type": "rest",
                "rest_on_url": "http://192.168.1.5/on",
                "rest_off_url": "http://192.168.1.5/off",
                "username": "admin",
                "password": "hunter2",
                "rest_headers": '{"Authorization": "Bearer secret"}',
                "created_at": "2026-01-01T00:00:00Z",
                "updated_at": "2026-01-01T00:00:00Z",
            }
        )
        dumped = response.model_dump()
        assert "password" not in dumped
        assert "username" not in dumped
        assert "rest_headers" not in dumped
        assert dumped["name"] == "Plug"

    def test_non_secret_fields_still_serialise(self):
        response = self._orm_plug()
        dumped = response.model_dump()
        assert dumped["ip_address"] == "192.168.1.42"
        assert dumped["name"] == "Stairway Plug"

    def test_json_payload_contains_no_secret_fragment(self):
        response = self._orm_plug()
        payload = response.model_dump_json()
        assert "treppe1234" not in payload
        assert "Bearer token-123" not in payload
        assert '"username"' not in json.loads(payload)

    def test_exclude_survives_including_extras_like_show_credentials(self):
        """Any route built on SmartPlugResponse shares the exclusion — there is
        no per-route opt-in that could leak the secrets again."""
        assert SmartPlugResponse.model_fields["password"].exclude is True
        assert SmartPlugResponse.model_fields["username"].exclude is True
        assert SmartPlugResponse.model_fields["rest_headers"].exclude is True


# ======================================================================
# T8h-03 — MQTT TLS: CERT_REQUIRED default, insecure as explicit opt-in
# ======================================================================


class TestMQTTTlsProfile:
    @pytest.mark.parametrize("service_factory", ["plug", "relay"])
    def test_tls_default_verifies_certificates(self, service_factory):
        client = MagicMock()
        if service_factory == "plug":
            MQTTSmartPlugService._configure_tls(client, insecure=False, ca_file=None)
        else:
            MQTTRelayService._configure_tls(client, insecure=False, ca_file=None)

        client.tls_set.assert_called_once_with(ca_certs=None, cert_reqs=ssl.CERT_REQUIRED)
        client.tls_insecure_set.assert_called_once_with(False)

    def test_tls_default_pins_a_private_ca_when_configured(self):
        client = MagicMock()
        MQTTSmartPlugService._configure_tls(client, insecure=False, ca_file="/etc/mqtt/ca.crt")
        client.tls_set.assert_called_once_with(ca_certs="/etc/mqtt/ca.crt", cert_reqs=ssl.CERT_REQUIRED)

    @pytest.mark.parametrize("service_factory", ["plug", "relay"])
    def test_tls_insecure_is_explicit_opt_in(self, service_factory):
        client = MagicMock()
        if service_factory == "plug":
            MQTTSmartPlugService._configure_tls(client, insecure=True, ca_file=None)
        else:
            MQTTRelayService._configure_tls(client, insecure=True, ca_file=None)

        client.tls_set.assert_called_once_with(cert_reqs=ssl.CERT_NONE)
        client.tls_insecure_set.assert_called_once_with(True)

    def test_plug_service_defaults_insecure_off(self):
        """Without a settings key the service must not silently downgrade."""
        service = MQTTSmartPlugService()
        assert service._tls_insecure is False

    @pytest.mark.asyncio
    async def test_plug_service_configure_records_switch_and_ca(self):
        """The switches ride alongside mqtt_use_tls and survive a restart."""
        service = MQTTSmartPlugService()
        with patch.object(MQTTSmartPlugService, "_connect", new_callable=AsyncMock, return_value=True):
            await service.configure({"mqtt_enabled": True, "mqtt_broker": "b", "mqtt_tls_insecure": True})
        assert service._tls_insecure is True

        service2 = MQTTSmartPlugService()
        with patch.object(MQTTSmartPlugService, "_connect", new_callable=AsyncMock, return_value=True):
            await service2.configure({"mqtt_enabled": True, "mqtt_broker": "b", "mqtt_tls_ca_file": "/etc/mqtt/ca.crt"})
        assert service2._tls_insecure is False
        assert service2._tls_ca_file == "/etc/mqtt/ca.crt"


# ======================================================================
# T8h-04 — snapshot retention
# ======================================================================


@pytest.mark.asyncio
async def test_snapshot_retention_deletes_old_rows(db_session):
    from sqlalchemy import select

    from backend.app.models.smart_plug import SmartPlug
    from backend.app.models.smart_plug_energy_snapshot import SmartPlugEnergySnapshot

    plug = SmartPlug(name="Metered", plug_type="tasmota", ip_address="192.168.1.44")
    db_session.add(plug)
    await db_session.commit()

    cutoff = datetime.now(timezone.utc).replace(tzinfo=None)
    old = SmartPlugEnergySnapshot(
        plug_id=plug.id,
        recorded_at=cutoff - timedelta(days=SNAPSHOT_RETENTION_DAYS + 5),
        lifetime_kwh=1.0,
    )
    fresh = SmartPlugEnergySnapshot(
        plug_id=plug.id,
        recorded_at=cutoff - timedelta(days=1),
        lifetime_kwh=2.0,
    )
    db_session.add_all([old, fresh])
    await db_session.commit()

    pruned = await SmartPlugManager()._prune_old_snapshots(db_session)

    assert pruned == 1
    remaining = (await db_session.execute(select(SmartPlugEnergySnapshot))).scalars().all()
    assert [s.id for s in remaining] == [fresh.id]


# ======================================================================
# T8h-05 — scheduler minute windows
# ======================================================================


class TestSchedulerMinuteWindows:
    def _manager(self):
        return SmartPlugManager()

    def test_first_tick_fires_only_the_current_minute(self):
        assert SmartPlugManager._minutes_in_tick_window(None, 8 * 60) == [8 * 60]

    def test_normal_tick_covered_by_the_target_minute(self):
        # 60 s sleep → window [9:41]
        assert SmartPlugManager._minutes_in_tick_window(580, 581) == [581]

    def test_midnight_wrap_23_59_to_00_00(self):
        assert SmartPlugManager._minutes_in_tick_window(1439, 0) == [0]

    def test_wrap_fires_the_scheduled_midnight_minute(self):
        # A plug scheduled at 00:00 with ticks at 23:59 → 00:00.
        manager = self._manager()
        minutes = SmartPlugManager._minutes_in_tick_window(1439, 0)
        assert manager._parse_schedule_minute("00:00") in minutes

    def test_skipped_minute_is_caught_up(self):
        # Tick body ran long (10 s timeouts on dead plugs): 08:40 tick,
        # next tick lands at 08:42 — minute 08:41 must still fire.
        assert SmartPlugManager._minutes_in_tick_window(8 * 60 + 40, 8 * 60 + 42) == [8 * 60 + 41, 8 * 60 + 42]

    def test_catch_up_is_capped(self):
        # A stalled loop must not fire hours-old schedules.
        assert SmartPlugManager._minutes_in_tick_window(100, 200) == []

    def test_same_minute_repeat_tick_does_not_loop(self):
        assert SmartPlugManager._minutes_in_tick_window(480, 480) == [480]

    def test_parse_schedule_minute(self):
        manager = self._manager()
        assert manager._parse_schedule_minute("00:00") == 0
        assert manager._parse_schedule_minute("23:59") == 1439
        assert manager._parse_schedule_minute("22:00") == 1320
        # malformed values (schema pattern should have prevented these) decline
        assert manager._parse_schedule_minute("hh:mm") is None
        assert manager._parse_schedule_minute(None) is None
        assert manager._parse_schedule_minute("25:00") is None

    @pytest.mark.asyncio
    async def test_check_schedules_fires_on_caught_up_minute(self):
        """A skipped minute still switches: last tick at 07:59, this tick at
        08:01 (the 08:00 body ran long) → the 08:00 on-time executes now."""
        manager = SmartPlugManager()
        manager._last_schedule_tick_minute = 7 * 60 + 59

        plug = MagicMock()
        plug.id = 1
        plug.name = "Catch-up"
        plug.enabled = True
        plug.schedule_enabled = True
        plug.schedule_on_time = "08:00"
        plug.schedule_off_time = None
        plug.printer_id = None

        with (
            patch("backend.app.services.smart_plug_manager.datetime") as mock_datetime,
            patch("backend.app.core.database.async_session") as mock_session_ctx,
            patch("backend.app.services.smart_plug_manager.tasmota_service") as mock_tasmota,
        ):
            mock_now = MagicMock()
            mock_now.hour = 8
            mock_now.minute = 1
            mock_now.strftime.return_value = "2099-01-01"
            mock_datetime.now.return_value = mock_now

            mock_db = AsyncMock()
            mock_result = MagicMock()
            mock_result.scalars.return_value.all.return_value = [plug]
            mock_db.execute = AsyncMock(return_value=mock_result)
            mock_db.commit = AsyncMock()
            mock_session_ctx.return_value.__aenter__ = AsyncMock(return_value=mock_db)
            mock_session_ctx.return_value.__aexit__ = AsyncMock()

            mock_tasmota.turn_on = AsyncMock(return_value=True)

            await manager._check_schedules()

            mock_tasmota.turn_on.assert_awaited_once_with(plug)
            # the daily dedup key is date-scoped, so tomorrow's 08:00 fires again
            assert manager._last_schedule_check[1].startswith("on:2099-01-01:480")

    @pytest.mark.asyncio
    async def test_check_schedules_does_not_refire_the_same_day(self):
        manager = SmartPlugManager()
        manager._last_schedule_tick_minute = None
        manager._last_schedule_check[1] = "on:2099-01-01:480"

        plug = MagicMock()
        plug.id = 1
        plug.enabled = True
        plug.schedule_enabled = True
        plug.schedule_on_time = "08:00"
        plug.schedule_off_time = None
        plug.printer_id = None

        with (
            patch("backend.app.services.smart_plug_manager.datetime") as mock_datetime,
            patch("backend.app.core.database.async_session") as mock_session_ctx,
            patch("backend.app.services.smart_plug_manager.tasmota_service") as mock_tasmota,
        ):
            mock_now = MagicMock()
            mock_now.hour = 8
            mock_now.minute = 0
            mock_now.strftime.return_value = "2099-01-01"
            mock_datetime.now.return_value = mock_now

            mock_db = AsyncMock()
            mock_result = MagicMock()
            mock_result.scalars.return_value.all.return_value = [plug]
            mock_db.execute = AsyncMock(return_value=mock_result)
            mock_db.commit = AsyncMock()
            mock_session_ctx.return_value.__aenter__ = AsyncMock(return_value=mock_db)
            mock_session_ctx.return_value.__aexit__ = AsyncMock()

            await manager._check_schedules()

            mock_tasmota.turn_on.assert_not_called()


# ======================================================================
# T8h-01 — bundle sanitizer masks query credentials and headers
# ======================================================================


class TestBundleCredentialMasking:
    def _sanitize(self, text):
        from backend.app.api.routes.support import _sanitize_bundle_log_text

        return _sanitize_bundle_log_text(text, {})

    def test_query_token_is_masked(self):
        out = self._sanitize("GET http://192.168.1.5/rpc?auth=supersecret&channel=1")
        assert "supersecret" not in out
        assert "auth=***" in out

    def test_token_key_and_secret_key_in_urls_are_masked(self):
        # query-shaped secrets inside URLs
        assert "abc123" not in self._sanitize("http://x/?token=abc123")
        assert "zzz9" not in self._sanitize("http://x/?secret=zzz9")

    def test_authorization_header_value_is_masked(self):
        out = self._sanitize("turn_on: Authorization: Bearer eyJhbGciOi...")
        assert "eyJhbGciOi" not in out
        assert "Authorization: ***" in out

    def test_json_header_object_is_masked(self):
        out = self._sanitize('{"Authorization": "Bearer secret-token"}')
        assert "secret-token" not in out
        assert '"Authorization": "***"' in out

    def test_userinfo_credential_is_masked_by_the_shared_pass(self):
        out = self._sanitize("rtsp://bblp:12345678@192.168.1.3/stream")
        assert "12345678" not in out
        assert "[CREDENTIALS]@" in out

    def test_mask_url_helper_in_the_live_log_path(self):
        assert mask_url("http://user:pass@192.168.1.9/rpc?auth=tok123") == (
            "http://[CREDENTIALS]@192.168.1.9/rpc?auth=***"
        )


# ======================================================================
# T8h-08 — REST toggle is idempotent toward the target state
# ======================================================================


class TestRestToggleIdempotent:
    def _service(self):
        from backend.app.services.rest_smart_plug import RESTSmartPlugService

        return RESTSmartPlugService()

    @pytest.mark.asyncio
    async def test_toggle_reads_then_acts_and_verifies(self):
        service = self._service()
        plug = MagicMock()
        plug.name = "p"
        with (
            patch.object(service, "get_status", new_callable=AsyncMock) as mock_status,
            patch.object(service, "turn_off", new_callable=AsyncMock, return_value=True) as mock_off,
        ):
            mock_status.side_effect = [{"state": "ON", "reachable": True}, {"state": "OFF", "reachable": True}]

            assert await service.toggle(plug) is True
            mock_off.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_toggle_pulls_toward_target_when_state_did_not_take(self):
        """Race with another writer: the explicit state-set is re-issued, not
        a flip — the outcome is anchored on the target state."""
        service = self._service()
        plug = MagicMock()
        plug.name = "p"
        with (
            patch.object(service, "get_status", new_callable=AsyncMock) as mock_status,
            patch.object(service, "turn_off", new_callable=AsyncMock, return_value=True) as mock_off,
        ):
            mock_status.side_effect = [
                {"state": "ON", "reachable": True},  # read: currently ON
                {"state": "ON", "reachable": True},  # verify: still ON (race)
                {"state": "OFF", "reachable": True},  # retry read (unused)
            ]

            assert await service.toggle(plug) is True
            # exactly one action direction (off), issued twice
            assert mock_off.await_count == 2

    @pytest.mark.asyncio
    async def test_toggle_fails_when_the_action_fails(self):
        service = self._service()
        plug = MagicMock()
        with (
            patch.object(service, "get_status", new_callable=AsyncMock, return_value={"state": "ON"}),
            patch.object(service, "turn_off", new_callable=AsyncMock, return_value=False),
        ):
            assert await service.toggle(plug) is False


# ======================================================================
# T8h-09 — wildcard topics and payload caps
# ======================================================================


class TestWildcardTopicsAndPayloadCap:
    def test_wildcard_detection(self):
        assert has_wildcard_topic("#") is True
        assert has_wildcard_topic("shellies/+/power") is True
        assert has_wildcard_topic("shellies/shelly1/relay/0/power") is False
        assert has_wildcard_topic("") is False
        assert has_wildcard_topic(None) is False

    def test_subscribe_plug_to_mqtt_refuses_wildcards(self):
        from backend.app.services.mqtt_smart_plug import subscribe_plug_to_mqtt

        service = MQTTSmartPlugService()
        plug = MagicMock()
        plug.id = 7
        plug.mqtt_power_topic = None
        plug.mqtt_energy_topic = None
        plug.mqtt_state_topic = None
        plug.mqtt_topic = "shellies/#"
        plug.mqtt_power_path = None
        plug.mqtt_energy_path = None
        plug.mqtt_state_path = None
        plug.mqtt_power_multiplier = None
        plug.mqtt_energy_multiplier = None
        plug.mqtt_state_on_value = None
        plug.mqtt_multiplier = 1.0

        assert subscribe_plug_to_mqtt(service, plug) == []
        assert service.subscriptions == {}

    def test_oversized_payload_is_dropped_before_parsing(self):
        service = MQTTSmartPlugService()
        with patch.object(service, "client", MagicMock()):
            service.subscribe(1, power_topic="plug/power", power_path="")
            msg = MagicMock()
            msg.topic = "plug/power"
            msg.payload = b"x" * (MAX_PAYLOAD_BYTES + 1)

            service._on_message(MagicMock(), None, msg)

            # nothing was parsed or stored (no state written)
            assert service.plug_data.get(1) is None or service.plug_data[1].power is None

    def test_small_payload_still_parses_and_writes_state(self):
        service = MQTTSmartPlugService()
        service.subscribe(1, power_topic="plug/power", power_path="power")
        msg = MagicMock()
        msg.topic = "plug/power"
        msg.payload = b'{"power": 42}'

        service._on_message(MagicMock(), None, msg)

        data = service.get_plug_data(1)
        assert data.power == 42.0

    def test_last_seen_default_is_utc_aware(self):
        data = SmartPlugMQTTData(plug_id=1)
        assert data.last_seen.tzinfo is not None


# ======================================================================
# T8h-07 / T8h-15 — off-executors: fresh plug, cleared pending state
# ======================================================================


class TestOffExecutorFreshPlugAndFailure:
    @pytest.mark.asyncio
    async def test_executor_loads_fresh_row_not_frozen_fields(self):
        """The schedule only carries the plug id; a password change during the
        delay is picked up at fire time (T8h-15)."""
        manager = SmartPlugManager()
        fresh_plug = MagicMock(id=1, enabled=True, printer_id=1, controls_printer_power=True, ha_entity_id=None)
        fresh_plug.plug_type = "tasmota"
        mock_service = AsyncMock()
        mock_service.turn_off = AsyncMock(return_value=True)

        with (
            patch.object(manager, "_load_plug", new_callable=AsyncMock, return_value=fresh_plug) as mock_load,
            patch.object(manager, "get_service_for_plug", new_callable=AsyncMock, return_value=mock_service),
            patch("backend.app.services.smart_plug_manager.printer_manager") as mock_pm,
            patch.object(manager, "_mark_auto_off_executed", new_callable=AsyncMock),
        ):
            mock_pm.is_print_active.return_value = False

            await manager._fire_off_after_delay(1, printer_id=1, delay_seconds=0)

            mock_load.assert_awaited_once_with(1)
            mock_service.turn_off.assert_awaited_once_with(fresh_plug)

    @pytest.mark.asyncio
    async def test_deleted_plug_cancels_the_off(self):
        manager = SmartPlugManager()
        with (
            patch.object(manager, "_load_plug", new_callable=AsyncMock, return_value=None),
            patch.object(manager, "get_service_for_plug", new_callable=AsyncMock) as mock_get_svc,
            patch("backend.app.services.smart_plug_manager.printer_manager") as mock_pm,
        ):
            mock_pm.is_print_active.return_value = False

            await manager._fire_off_after_delay(1, printer_id=1, delay_seconds=0)

            mock_get_svc.assert_not_called()

    @pytest.mark.asyncio
    async def test_failed_off_clears_pending_flag_t8h07(self):
        """A device that stayed unreachable must not leave auto_off_pending
        behind — the next restart would otherwise execute the hours-old off."""
        manager = SmartPlugManager()
        fresh_plug = MagicMock(id=1, enabled=True, printer_id=1, controls_printer_power=True, ha_entity_id=None)
        fresh_plug.plug_type = "tasmota"
        mock_service = AsyncMock()
        mock_service.turn_off = AsyncMock(return_value=False)

        with (
            patch.object(manager, "_load_plug", new_callable=AsyncMock, return_value=fresh_plug),
            patch.object(manager, "get_service_for_plug", new_callable=AsyncMock, return_value=mock_service),
            patch("backend.app.services.smart_plug_manager.printer_manager") as mock_pm,
            patch.object(manager, "_mark_auto_off_pending", new_callable=AsyncMock) as mock_pending,
            patch.object(manager, "_mark_auto_off_executed", new_callable=AsyncMock) as mock_exec,
        ):
            mock_pm.is_print_active.return_value = False

            await manager._fire_off_after_delay(1, printer_id=1, delay_seconds=0)

            mock_pending.assert_awaited_once_with(1, False)
            mock_exec.assert_not_called()

    @pytest.mark.asyncio
    async def test_timed_out_temp_cooldown_clears_pending_flag_t8h07(self):
        manager = SmartPlugManager()
        # printer reports nothing at all (no status object) → loop runs dry
        with (
            patch("backend.app.services.smart_plug_manager.printer_manager") as mock_pm,
            patch("backend.app.services.smart_plug_manager.asyncio.sleep", new_callable=AsyncMock),
            patch.object(manager, "_mark_auto_off_pending", new_callable=AsyncMock) as mock_pending,
        ):
            mock_pm.get_status.return_value = None

            await manager._temp_off_after_cooldown(1, printer_id=1, temp_threshold=50)

            mock_pending.assert_awaited_once_with(1, False)
