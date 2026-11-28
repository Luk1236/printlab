"""T7d-09: concurrent wallet withdrawals cannot overdraw a wallet.

The balance check used to run against an unsynchronized read (TOCTOU): two
simultaneous withdrawals with sufficient combined coverage both passed the
check from the same read balance and both inserted, leaving a negative
wallet after the ledger sync. The write cycle now runs under a per-wallet
lock with ``with_for_update`` (SQLite ignores the row lock; the asyncio lock
covers this deployment, PostgreSQL gets the real row lock in addition).
"""

import asyncio

import pytest
from httpx import AsyncClient

from backend.app.core.auth import get_password_hash
from backend.app.models.settings import Settings
from backend.app.models.user import User

API = "/api/v1/finance"


@pytest.fixture
async def admin_user(db_session):
    user = User(
        username="wallet-admin",
        email="wallet-admin@example.com",
        password_hash=get_password_hash("AdminPass1!"),
        role="admin",
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest.fixture
async def auth_headers(async_client: AsyncClient, db_session, admin_user):
    db_session.add(Settings(key="auth_enabled", value="true"))
    db_session.add(Settings(key="advanced_auth_enabled", value="false"))
    await db_session.commit()
    response = await async_client.post(
        "/api/v1/auth/login",
        json={"username": admin_user.username, "password": "AdminPass1!"},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.mark.asyncio
async def test_parallel_withdrawals_never_go_negative(
    async_client: AsyncClient, auth_headers: dict, db_session
):
    created = await async_client.post(
        "/api/v1/users",
        json={
            "username": "overdraw-target",
            "password": "Regularpass1!",
            "email": "overdraw-target@example.com",
            "role": "user",
        },
        headers=auth_headers,
    )
    assert created.status_code == 201
    user_id = created.json()["id"]

    # 100 guthaben, two 80 g withdrawals racing on the same wallet.
    deposit = await async_client.post(
        f"{API}/users/{user_id}/deposit",
        json={"amount": 100.0, "transaction_type": "deposit"},
        headers=auth_headers,
    )
    assert deposit.status_code == 200
    assert deposit.json()["balance"]["balance"] == pytest.approx(100.0)

    # Two withdrawals of 80 each — together 160, more than the balance.
    # Serialized by the wallet lock, exactly one of them may pass.
    results = await asyncio.gather(
        async_client.post(
            f"{API}/users/{user_id}/withdraw",
            json={"amount": 80.0, "transaction_type": "withdraw"},
            headers=auth_headers,
        ),
        async_client.post(
            f"{API}/users/{user_id}/withdraw",
            json={"amount": 80.0, "transaction_type": "withdraw"},
            headers=auth_headers,
        ),
    )
    statuses = sorted(r.status_code for r in results)
    assert statuses == [200, 400], f"expected exactly one success and one rejection: {statuses}"

    balance = await async_client.get(f"{API}/users/{user_id}/balance", headers=auth_headers)
    assert balance.status_code == 200
    assert balance.json()["balance"] == pytest.approx(20.0)


@pytest.mark.asyncio
async def test_parallel_withdrawal_with_enough_coverage_succeeds(
    async_client: AsyncClient, auth_headers: dict
):
    """Two withdrawals WITH combined coverage both pass (no false rejections)."""
    created = await async_client.post(
        "/api/v1/users",
        json={
            "username": "overdraw-ok",
            "password": "Regularpass1!",
            "email": "overdraw-ok@example.com",
            "role": "user",
        },
        headers=auth_headers,
    )
    user_id = created.json()["id"]

    deposit = await async_client.post(
        f"{API}/users/{user_id}/deposit",
        json={"amount": 80.0, "transaction_type": "deposit"},
        headers=auth_headers,
    )
    assert deposit.status_code == 200

    results = await asyncio.gather(
        async_client.post(
            f"{API}/users/{user_id}/withdraw",
            json={"amount": 40.0, "transaction_type": "withdraw"},
            headers=auth_headers,
        ),
        async_client.post(
            f"{API}/users/{user_id}/withdraw",
            json={"amount": 40.0, "transaction_type": "withdraw"},
            headers=auth_headers,
        ),
    )
    assert all(r.status_code == 200 for r in results)

    balance = await async_client.get(f"{API}/users/{user_id}/balance", headers=auth_headers)
    assert balance.json()["balance"] == pytest.approx(0.0)
