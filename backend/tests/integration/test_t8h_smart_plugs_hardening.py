"""Integration tests for the T8h smart-plugs route hardening.

Covers:
- T8h-09: MQTT wildcard topics are rejected with 400 (create + update).
- T8h-02: the API never echoes plug secrets; an empty password on PATCH
  means "leave unchanged".
- T8h-08: the control route honours the per-plug rate limit.
- T8h-11: the Tasmota scan honours a validated request range.
"""

from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient


class TestMQTTWildcardTopicRejectedT8h09:
    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_create_mqtt_plug_with_hash_topic_rejected(self, async_client: AsyncClient):
        """`#` hangs the whole broker into PrintLab — 400 before anything is
        configured or subscribed."""
        data = {
            "name": "Broker Wide",
            "plug_type": "mqtt",
            "mqtt_topic": "shellies/#",
        }
        response = await async_client.post("/api/v1/smart-plugs/", json=data)

        assert response.status_code == 400
        assert "wildcard" in response.json()["detail"].lower()

    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_create_mqtt_plug_with_plus_topic_rejected(self, async_client: AsyncClient):
        data = {
            "name": "Plus Topic",
            "plug_type": "mqtt",
            "mqtt_power_topic": "shellies/+/power",
        }
        response = await async_client.post("/api/v1/smart-plugs/", json=data)

        assert response.status_code == 400

    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_update_mqtt_plug_wildcard_topic_rejected(self, async_client: AsyncClient, smart_plug_factory):
        plug = await smart_plug_factory(plug_type="mqtt")
        response = await async_client.patch(f"/api/v1/smart-plugs/{plug.id}", json={"mqtt_power_topic": "foo/#"})

        assert response.status_code == 400


class TestSecretsNeverEchoT8h02:
    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_create_response_has_no_secrets(self, async_client: AsyncClient):
        data = {
            "name": "Secret Tasmota",
            "ip_address": "192.168.1.77",
            "username": "admin",
            "password": "hunter2",
        }
        response = await async_client.post("/api/v1/smart-plugs/", json=data)

        assert response.status_code == 200
        result = response.json()
        assert "password" not in result
        assert "username" not in result
        assert "hunter2" not in response.text

    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_get_response_has_no_secrets(self, async_client: AsyncClient, smart_plug_factory):
        plug = await smart_plug_factory(password="treppe1234", rest_headers='{"Authorization": "Bearer t"}')

        response = await async_client.get(f"/api/v1/smart-plugs/{plug.id}")

        assert response.status_code == 200
        assert "treppe1234" not in response.text
        assert "Bearer t" not in response.text

    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_empty_password_patch_means_unchanged(
        self, async_client: AsyncClient, smart_plug_factory, db_session
    ):
        """The plug form round-trips a blank password; an edit must not wipe
        the stored credential."""
        plug = await smart_plug_factory(password="keepme")

        response = await async_client.patch(f"/api/v1/smart-plugs/{plug.id}", json={"password": "", "name": "renamed"})

        assert response.status_code == 200
        assert response.json()["name"] == "renamed"

        await db_session.refresh(plug)
        assert plug.password == "keepme"


class TestControlRateLimitT8h08:
    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_switches_beyond_the_limit_are_throttled(self, async_client: AsyncClient, smart_plug_factory):
        from backend.app.api.routes import smart_plugs

        smart_plugs._control_rate_window.clear()
        plug = await smart_plug_factory(plug_type="tasmota")

        # Device communication fails fast and quiet; only the throttle's
        # counting behaviour is under test here.
        with (
            patch("backend.app.services.smart_plug_manager.tasmota_service") as mock_tasmota,
            patch("backend.app.services.smart_plug_manager.homeassistant_service"),
        ):
            mock_tasmota.turn_on = AsyncMock(return_value=False)
            mock_tasmota.turn_off = AsyncMock(return_value=False)

            within_budget = [
                await async_client.post(f"/api/v1/smart-plugs/{plug.id}/control", json={"action": "on"})
                for _ in range(smart_plugs.CONTROL_RATE_LIMIT_PER_MINUTE)
            ]
            # every request inside the budget reached the device path (503)
            assert all(r.status_code == 503 for r in within_budget)

            throttled = await async_client.post(f"/api/v1/smart-plugs/{plug.id}/control", json={"action": "off"})
            assert throttled.status_code == 429

            # a different plug is throttled independently
            other = await smart_plug_factory(plug_type="tasmota", name="Other Plug")
            other_response = await async_client.post(f"/api/v1/smart-plugs/{other.id}/control", json={"action": "on"})
            assert other_response.status_code == 503


class TestTasmotaScanRangeT8h11:
    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_explicit_range_is_used(self, async_client: AsyncClient):
        from backend.app.services.discovery import tasmota_scanner

        with patch.object(tasmota_scanner, "scan_range", new_callable=AsyncMock, return_value=[]):
            response = await async_client.post(
                "/api/v1/smart-plugs/discover/scan",
                json={"from_ip": "192.168.40.10", "to_ip": "192.168.40.20", "timeout": 0.2},
            )
            from_ip, to_ip = tasmota_scanner.scan_range.call_args.args[:2]

        assert response.status_code == 200
        assert (from_ip, to_ip) == ("192.168.40.10", "192.168.40.20")

    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_cross_subnet_range_is_rejected(self, async_client: AsyncClient):
        from backend.app.services.discovery import tasmota_scanner

        with patch.object(tasmota_scanner, "scan_range", new_callable=AsyncMock, return_value=[]):
            response = await async_client.post(
                "/api/v1/smart-plugs/discover/scan",
                json={"from_ip": "192.168.40.10", "to_ip": "192.168.41.20"},
            )

        assert response.status_code == 400

    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_reversed_range_is_rejected(self, async_client: AsyncClient):
        response = await async_client.post(
            "/api/v1/smart-plugs/discover/scan",
            json={"from_ip": "10.0.0.10", "to_ip": "10.0.0.1"},
        )

        assert response.status_code == 400
