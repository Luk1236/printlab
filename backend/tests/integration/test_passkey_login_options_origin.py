"""Passkey-Login-Optionen verlangen einen Origin-Header, der zum Host passt (E2E-Smoke Flow 12)."""

import pytest

URL = "/api/v1/auth/passkeys/login/options"


@pytest.mark.asyncio
async def test_login_options_without_origin_is_rejected(async_client):
    res = await async_client.post(URL, json={})
    assert res.status_code == 400


@pytest.mark.asyncio
async def test_login_options_with_foreign_origin_is_rejected(async_client):
    res = await async_client.post(URL, json={}, headers={"Origin": "http://evil.example"})
    assert res.status_code == 400


@pytest.mark.asyncio
async def test_login_options_with_matching_origin_returns_challenge(async_client):
    res = await async_client.post(URL, json={}, headers={"Origin": "http://test"})
    assert res.status_code == 200
    assert "challenge" in res.json()
