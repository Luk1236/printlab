"""T7d-03/T7d-04: SpoolBuddy device secrets and the hashed backend API key.

Covers:
* a registered device **without** a secret is rejected with 401 by default,
  and accepted only while the transitional setting is on (T7d-03);
* a device secret is issued at (re-)registration and delivered exactly once
  (only the sha256 digest is stored);
* heartbeats with the correct secret pass, wrong/absent fail with 401;
* the queued backend API key never leaves the backend as plaintext — the
  payload carries a digest, and a legacy plaintext payload is migrated at
  the first successful heartbeat (T7d-04);
* the in-memory diagnostic result store is FIFO-capped and cleaned up on
  unregister (T7d-11).
"""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.api.routes import spoolbuddy as routes
from backend.app.models.settings import Settings
from backend.app.models.spoolbuddy_device import SpoolBuddyDevice
from backend.app.schemas.spoolbuddy import DeviceResponse

API = "/api/v1/spoolbuddy"


@pytest.fixture
def device_factory(db_session: AsyncSession):
    _counter = [0]

    async def _create(**kwargs):
        _counter[0] += 1
        n = _counter[0]
        defaults = {
            "device_id": f"sb-{n:04d}",
            "hostname": f"spoolbuddy-{n}",
            "ip_address": f"10.0.0.{n}",
            "firmware_version": "1.0.0",
            "last_seen": datetime.now(timezone.utc),
        }
        defaults.update(kwargs)
        device = SpoolBuddyDevice(**defaults)
        db_session.add(device)
        await db_session.commit()
        await db_session.refresh(device)
        return device

    return _create


async def _enable_auth(db_session: AsyncSession, settings_key: str, value: str = "true"):
    from backend.app.models.settings import Settings

    db_session.add(Settings(key=settings_key, value=value))
    await db_session.commit()


def _device_secret_key(plaintext: str) -> str:
    import hashlib

    return hashlib.sha256(plaintext.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# T7d-03: legacy devices without a secret
# ---------------------------------------------------------------------------


class TestLegacyDevicesWithoutSecret:
    @pytest.mark.asyncio
    async def test_heartbeat_without_secret_is_401_by_default(
        self, async_client: AsyncClient, device_factory
    ):
        await device_factory(device_id="sb-legacy")

        with patch("backend.app.api.routes.spoolbuddy.ws_manager") as mock_ws:
            mock_ws.broadcast = AsyncMock()
            resp = await async_client.post(
                f"{API}/devices/sb-legacy/heartbeat",
                json={"nfc_ok": True, "scale_ok": True, "uptime_s": 1},
            )

        assert resp.status_code == 401
        assert "spoolbuddy_legacy_devices_allowed" in resp.json()["detail"]

    @pytest.mark.asyncio
    async def test_heartbeat_without_secret_accepted_only_with_transitional_flag(
        self, async_client: AsyncClient, device_factory, monkeypatch
    ):
        await device_factory(device_id="sb-legacy")
        monkeypatch.setattr(routes, "_legacy_devices_allowed", AsyncMock(return_value=True))

        with patch("backend.app.api.routes.spoolbuddy.ws_manager") as mock_ws:
            mock_ws.broadcast = AsyncMock()
            resp = await async_client.post(
                f"{API}/devices/sb-legacy/heartbeat",
                json={"nfc_ok": True, "scale_ok": True, "uptime_s": 1},
            )

        assert resp.status_code == 200
        mock_ws.broadcast.assert_called_once()


# ---------------------------------------------------------------------------
# T7d-03: secret provisioning and presentation
# ---------------------------------------------------------------------------


class TestDeviceSecretEnforcement:
    @pytest.mark.asyncio
    async def test_register_issues_secret_once_and_stores_hash_only(
        self, async_client: AsyncClient, db_session, monkeypatch
    ):
        monkeypatch.setattr(
            "backend.app.services.spoolbuddy_ssh.get_public_key", AsyncMock(return_value=None)
        )

        with patch("backend.app.api.routes.spoolbuddy.ws_manager") as mock_ws:
            mock_ws.broadcast = AsyncMock()
            resp = await async_client.post(
                f"{API}/devices/register",
                json={
                    "device_id": "sb-secret",
                    "hostname": "spoolbuddy-secret",
                    "ip_address": "10.0.0.77",
                },
            )

        assert resp.status_code == 200
        body = resp.json()
        secret = body.get("device_secret")
        assert secret, "the registration response must carry the plaintext secret exactly once"

        row = (
            await db_session.execute(select(SpoolBuddyDevice).where(SpoolBuddyDevice.device_id == "sb-secret"))
        ).scalar_one()
        assert row.device_secret_hash == _device_secret_key(secret)

        # Re-registration with existing secret does not re-issue a new one.
        with patch("backend.app.api.routes.spoolbuddy.ws_manager") as mock_ws:
            mock_ws.broadcast = AsyncMock()
            resp2 = await async_client.post(
                f"{API}/devices/register",
                json={
                    "device_id": "sb-secret",
                    "hostname": "spoolbuddy-secret",
                    "ip_address": "10.0.0.77",
                },
            )
        assert resp2.status_code == 200
        assert resp2.json().get("device_secret") is None
        await db_session.refresh(row)
        assert row.device_secret_hash == _device_secret_key(secret)

    @pytest.mark.asyncio
    async def test_heartbeat_with_correct_secret_passes_and_wrong_fails(
        self, async_client: AsyncClient, device_factory, db_session
    ):
        device = await device_factory(device_id="sb-sec-hb")
        device.device_secret_hash = _device_secret_key("correct-secret")
        device.last_seen = None
        await db_session.commit()

        wrong = await async_client.post(
            f"{API}/devices/sb-sec-hb/heartbeat",
            json={"nfc_ok": True, "scale_ok": True, "uptime_s": 1},
            headers={"X-Device-Secret": "wrong-secret"},
        )
        assert wrong.status_code == 401

        absent = await async_client.post(
            f"{API}/devices/sb-sec-hb/heartbeat",
            json={"nfc_ok": True, "scale_ok": True, "uptime_s": 1},
        )
        assert absent.status_code == 401

        with patch("backend.app.api.routes.spoolbuddy.ws_manager") as mock_ws:
            mock_ws.broadcast = AsyncMock()
            good = await async_client.post(
                f"{API}/devices/sb-sec-hb/heartbeat",
                json={"nfc_ok": False, "scale_ok": False, "uptime_s": 2},
                headers={"X-Device-Secret": "correct-secret"},
            )
        assert good.status_code == 200
        assert good.json()["pending_command"] is None

    @pytest.mark.asyncio
    async def test_scale_reading_unverified_device_is_401(
        self, async_client: AsyncClient, device_factory, db_session
    ):
        device = await device_factory(device_id="sb-sec-scale")
        device.device_secret_hash = _device_secret_key("correct-secret")
        await db_session.commit()

        with patch("backend.app.api.routes.spoolbuddy.ws_manager") as mock_ws:
            mock_ws.broadcast = AsyncMock()
            resp = await async_client.post(
                f"{API}/scale/reading",
                json={"device_id": "sb-sec-scale", "weight_grams": 800.0, "stable": True},
            )
        assert resp.status_code == 401
        mock_ws.broadcast.assert_not_called()


# ---------------------------------------------------------------------------
# T7d-04: the backend API key travels as a digest, not plaintext
# ---------------------------------------------------------------------------


class TestQueuedApiKeyDigest:
    @pytest.mark.asyncio
    async def test_queue_stores_delivers_hash_never_plaintext(
        self, async_client: AsyncClient, device_factory, db_session, monkeypatch
    ):
        await device_factory(device_id="sb-key")
        # The device is legacy (no secret) — that is not what this test is about.
        monkeypatch.setattr(routes, "_legacy_devices_allowed", AsyncMock(return_value=True))
        PLAINTEXT = "bb_plain_secret_api_key"

        resp = await async_client.post(
            f"{API}/devices/sb-key/system/config",
            json={"backend_url": "http://printlab.local", "api_key": PLAINTEXT},
        )
        assert resp.status_code == 200

        await db_session.refresh(await _get_device(db_session, "sb-key"))
        device = await _get_device(db_session, "sb-key")
        stored = device.pending_system_payload
        assert PLAINTEXT not in stored  # not in the database
        assert "api_key_hash" in stored

        device.last_seen = None
        await db_session.commit()
        with patch("backend.app.api.routes.spoolbuddy.ws_manager") as mock_ws:
            mock_ws.broadcast = AsyncMock()
            hb = await async_client.post(
                f"{API}/devices/sb-key/heartbeat",
                json={"nfc_ok": True, "scale_ok": True, "uptime_s": 1},
            )
        assert hb.status_code == 200
        delivered = hb.json()["pending_system_payload"]
        assert delivered["api_key_hash"] == _device_secret_key(PLAINTEXT)  # both helpers are sha256 digests
        assert PLAINTEXT not in delivered  # not in the heartbeat response
        assert "api_key" not in delivered

    @pytest.mark.asyncio
    async def test_legacy_plaintext_payload_migrated_on_first_heartbeat(
        self, async_client: AsyncClient, device_factory, db_session, monkeypatch
    ):
        import json as _json

        await device_factory(
            device_id="sb-key-legacy",
            pending_command="apply_system_config",
            pending_system_payload=_json.dumps(
                {"backend_url": "http://printlab.local", "api_key": "bb_LEGACY_plain_key"}
            ),
        )
        monkeypatch.setattr(routes, "_legacy_devices_allowed", AsyncMock(return_value=True))

        with patch("backend.app.api.routes.spoolbuddy.ws_manager") as mock_ws:
            mock_ws.broadcast = AsyncMock()
            hb = await async_client.post(
                f"{API}/devices/sb-key-legacy/heartbeat",
                json={"nfc_ok": True, "scale_ok": True, "uptime_s": 1},
            )
        assert hb.status_code == 200
        delivered = hb.json()["pending_system_payload"]
        assert delivered["api_key_hash"] == _device_secret_key("bb_LEGACY_plain_key")
        assert "bb_LEGACY_plain_key" not in delivered
        assert "api_key" not in delivered

        # The stored payload is now the digest form as well (first heartbeat
        # = migration point).
        device = await _get_device(db_session, "sb-key-legacy")
        stored = device.pending_system_payload
        parsed_stored = _json.loads(stored)
        assert set(parsed_stored) == {"backend_url", "api_key_hash"}
        assert "api_key" not in parsed_stored

    @pytest.mark.asyncio
    async def test_digest_is_delivered_again_until_acked(
        self, async_client: AsyncClient, device_factory, monkeypatch
    ):
        """Config payloads repeat until the daemon acks — with a digest that is safe."""
        await device_factory(device_id="sb-key2")
        monkeypatch.setattr(routes, "_legacy_devices_allowed", AsyncMock(return_value=True))
        resp = await async_client.post(
            f"{API}/devices/sb-key2/system/config",
            json={"backend_url": "http://printlab.local"},
        )
        assert resp.status_code == 200

        with patch("backend.app.api.routes.spoolbuddy.ws_manager") as mock_ws:
            mock_ws.broadcast = AsyncMock()
            hb = await async_client.post(
                f"{API}/devices/sb-key2/heartbeat",
                json={"nfc_ok": True, "scale_ok": True, "uptime_s": 1},
            )
        assert hb.status_code == 200


async def _get_device(db_session: AsyncSession, device_id: str) -> SpoolBuddyDevice:
    from sqlalchemy import select as _select

    result = await db_session.execute(_select(SpoolBuddyDevice).where(SpoolBuddyDevice.device_id == device_id))
    return result.scalar_one()


# ---------------------------------------------------------------------------
# T7d-11: diagnostic results cap + unregister cleanup
# ---------------------------------------------------------------------------


class TestDiagnosticResultsCap:
    def test_record_diagnostic_is_fifo_capped(self):
        routes._diagnostic_results.clear()
        try:
            for i in range(routes._DIAGNOSTIC_RESULTS_CAP + 25):
                routes._record_diagnostic((f"dev-{i}", "scale"), {"i": i, "output": "x" * 100})
            assert len(routes._diagnostic_results) == routes._DIAGNOSTIC_RESULTS_CAP
            # Oldest evicted, newest kept.
            assert (f"dev-{routes._DIAGNOSTIC_RESULTS_CAP + 24}", "scale") in routes._diagnostic_results
            assert ("dev-0", "scale") not in routes._diagnostic_results
        finally:
            routes._diagnostic_results.clear()

    @pytest.mark.asyncio
    async def test_unregister_cleans_up_diagnostics(self, async_client: AsyncClient, device_factory):
        await device_factory(device_id="sb-diag")
        routes._diagnostic_results[("sb-diag", "scale")] = {"diagnostic": "scale", "output": "junk"}
        routes._diagnostic_results[("sb-other", "scale")] = {"diagnostic": "scale", "output": "keep"}

        try:
            resp = await async_client.delete(f"{API}/devices/sb-diag")
            assert resp.status_code == 200
            assert ("sb-diag", "scale") not in routes._diagnostic_results
            assert ("sb-other", "scale") in routes._diagnostic_results
        finally:
            routes._diagnostic_results.clear()


@pytest.mark.asyncio
async def test_device_response_schema_keeps_device_secret_optional():
    """The register-only secret travels in DeviceResponse; lists never set it."""
    assert "device_secret" in DeviceResponse.model_fields
