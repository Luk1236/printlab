"""T7d-16: plausibility and stability guards on ``POST /spoolbuddy/scale/update-spool-weight``.

An unstable or impossible measurement used to write straight into
``spool.weight_used`` (or Spoolman's ``remaining_weight``) and fed the reorder
forecast directly. Now: unstable → 409, implausible gross (beyond
initial gross × 1.2) → 409, a jump of more than 50 % since the previous
measurement only with an explicit tare confirmation. A weigh-in that names a
device must also present that device's secret (T7d-03).
"""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models.spool import Spool

API = "/api/v1/spoolbuddy"


@pytest.fixture
def spool_factory(db_session: AsyncSession):
    _counter = [0]

    async def _create(**kwargs):
        _counter[0] += 1
        defaults = {
            "material": "PLA",
            "subtype": "Basic",
            "brand": "Polymaker",
            "color_name": "Red",
            "rgba": "FF0000FF",
            "label_weight": 1000,
            "core_weight": 250,
            "weight_used": 0,
        }
        defaults.update(kwargs)
        spool = Spool(**defaults)
        db_session.add(spool)
        await db_session.commit()
        await db_session.refresh(spool)
        return spool

    return _create


@pytest.mark.asyncio
async def test_unstable_measurement_is_rejected(async_client: AsyncClient, spool_factory):
    spool = await spool_factory(label_weight=1000, core_weight=250)

    resp = await async_client.post(
        f"{API}/scale/update-spool-weight",
        json={"spool_id": spool.id, "weight_grams": 750.0, "stable": False},
    )
    assert resp.status_code == 409
    assert "stable" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_implausible_gross_is_rejected(async_client: AsyncClient, spool_factory):
    spool = await spool_factory(label_weight=1000, core_weight=250)  # initial gross 1250 g

    # Above initial gross × 1.2 → 409, the spool row is untouched.
    resp = await async_client.post(
        f"{API}/scale/update-spool-weight",
        json={"spool_id": spool.id, "weight_grams": 2000.0, "stable": True},
    )
    assert resp.status_code == 409
    assert "initial gross weight" in resp.json()["detail"]

    # Within the tolerance the write passes (1400 g gross → 0 g used).
    ok = await async_client.post(
        f"{API}/scale/update-spool-weight",
        json={"spool_id": spool.id, "weight_grams": 1400.0, "stable": True},
    )
    assert ok.status_code == 200
    assert ok.json()["weight_used"] == pytest.approx(0.0)


@pytest.mark.asyncio
async def test_big_jump_needs_tare_confirmation(async_client: AsyncClient, spool_factory):
    spool = await spool_factory(label_weight=1000, core_weight=250)

    first = await async_client.post(
        f"{API}/scale/update-spool-weight",
        json={"spool_id": spool.id, "weight_grams": 750.0, "stable": True},
    )
    assert first.status_code == 200

    # +87 % since the last reading, without the confirmation → 409.
    jump = await async_client.post(
        f"{API}/scale/update-spool-weight",
        json={"spool_id": spool.id, "weight_grams": 1400.0, "stable": True},
    )
    assert jump.status_code == 409
    assert "confirm_tare" in jump.json()["detail"]

    # With the confirmation the operator explains the tare — writes through.
    confirmed = await async_client.post(
        f"{API}/scale/update-spool-weight",
        json={"spool_id": spool.id, "weight_grams": 1400.0, "stable": True, "confirm_tare": True},
    )
    assert confirmed.status_code == 200


@pytest.mark.asyncio
async def test_small_jump_needs_no_confirmation(async_client: AsyncClient, spool_factory):
    spool = await spool_factory(label_weight=1000, core_weight=250)

    first = await async_client.post(
        f"{API}/scale/update-spool-weight",
        json={"spool_id": spool.id, "weight_grams": 750.0, "stable": True},
    )
    assert first.status_code == 200

    small = await async_client.post(
        f"{API}/scale/update-spool-weight",
        json={"spool_id": spool.id, "weight_grams": 800.0, "stable": True},
    )
    assert small.status_code == 200


@pytest.mark.asyncio
async def test_spoolman_mode_plausibility_guard(async_client: AsyncClient, db_session: AsyncSession):
    from backend.app.models.settings import Settings

    db_session.add(Settings(key="spoolman_enabled", value="true"))
    db_session.add(Settings(key="spoolman_url", value="http://127.0.0.1:7912"))
    await db_session.commit()

    sm_spool = {
        "id": 42,
        "spool_weight": 250.0,
        "filament": {"id": 7, "material": "PLA", "name": "PLA Basic", "color_hex": "FF0000", "weight": 1000.0},
        "used_weight": 0.0,
    }
    mock_client = MagicMock()
    mock_client.get_spool = AsyncMock(return_value=sm_spool)
    mock_client.update_spool = AsyncMock(return_value=sm_spool)

    with patch(
        "backend.app.api.routes.spoolbuddy._get_spoolman_client_or_none",
        AsyncMock(return_value=mock_client),
    ):
        implausible = await async_client.post(
            f"{API}/scale/update-spool-weight",
            json={"spool_id": 42, "weight_grams": 3000.0, "stable": True},
        )
        assert implausible.status_code == 409

        ok = await async_client.post(
            f"{API}/scale/update-spool-weight",
            json={"spool_id": 42, "weight_grams": 750.0, "stable": True},
        )
        assert ok.status_code == 200
        mock_client.update_spool.assert_called_once_with(spool_id=42, remaining_weight=pytest.approx(500.0))


@pytest.mark.asyncio
async def test_device_reported_weigh_in_requires_device_secret(
    async_client: AsyncClient, spool_factory, db_session: AsyncSession
):
    """T7d-03: an update that names a device must present that device's secret."""
    import hashlib

    from backend.app.models.spoolbuddy_device import SpoolBuddyDevice

    spool = await spool_factory(label_weight=1000, core_weight=250)
    device = SpoolBuddyDevice(
        device_id="sb-weigh",
        hostname="kiosk",
        ip_address="10.0.0.5",
        device_secret_hash=hashlib.sha256(b"good-secret").hexdigest(),
        last_seen=datetime.now(timezone.utc),
    )
    db_session.add(device)
    await db_session.commit()

    resp = await async_client.post(
        f"{API}/scale/update-spool-weight",
        json={"device_id": "sb-weigh", "spool_id": spool.id, "weight_grams": 750.0},
    )
    # No header on a device-reported update → 401.
    assert resp.status_code == 401

    ok = await async_client.post(
        f"{API}/scale/update-spool-weight",
        json={"device_id": "sb-weigh", "spool_id": spool.id, "weight_grams": 750.0},
        headers={"X-Device-Secret": "good-secret"},
    )
    assert ok.status_code == 200
    assert ok.json()["weight_used"] == pytest.approx(500.0)
