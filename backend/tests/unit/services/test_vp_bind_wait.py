"""Virtueller Drucker startet nach dem Booten neu, sobald seine feste bind_ip am Gerät anliegt."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.app.services.virtual_printer import bind_wait, manager as manager_mod
from backend.app.services.virtual_printer.bind_wait import bind_ip_available, wait_for_bind_ips
from backend.app.services.virtual_printer.manager import VirtualPrinterManager


def test_loopback_and_wildcard_available():
    assert bind_ip_available("127.0.0.1")
    assert bind_ip_available("0.0.0.0")  # nosec B104
    assert bind_ip_available("")


def test_foreign_address_not_available():
    # TEST-NET-3 (RFC 5737) liegt nie an einer lokalen Schnittstelle
    assert not bind_ip_available("203.0.113.77")


@pytest.mark.asyncio
async def test_wait_returns_ip_once_it_appears(monkeypatch):
    calls = {"n": 0}

    def fake(ip: str) -> bool:
        calls["n"] += 1
        return calls["n"] >= 3

    monkeypatch.setattr(bind_wait, "bind_ip_available", fake)
    ready = await wait_for_bind_ips({"192.168.178.67"}, timeout=1.0, interval=0.01)
    assert ready == {"192.168.178.67"}


@pytest.mark.asyncio
async def test_wait_gives_up_after_timeout(monkeypatch):
    monkeypatch.setattr(bind_wait, "bind_ip_available", lambda ip: False)
    ready = await wait_for_bind_ips({"192.168.178.67"}, timeout=0.05, interval=0.01)
    assert ready == set()


def _manager_with_instance(bind_ip: str) -> VirtualPrinterManager:
    mgr = VirtualPrinterManager()
    inst = MagicMock()
    inst.bind_ip = bind_ip
    mgr._instances[1] = inst
    mgr.remove_instance = AsyncMock(side_effect=lambda vp_id: mgr._instances.pop(vp_id, None))
    mgr._sync_from_db_locked = AsyncMock()
    return mgr


@pytest.mark.asyncio
async def test_restart_when_bind_ip_appears(monkeypatch):
    mgr = _manager_with_instance("192.168.178.67")
    state = {"up": False}
    monkeypatch.setattr(manager_mod, "bind_ip_available", lambda ip: state["up"])

    async def fake_wait(ips, timeout, interval):
        state["up"] = True
        return set(ips)

    monkeypatch.setattr(manager_mod, "wait_for_bind_ips", fake_wait)
    restarted = await mgr.restart_when_bind_ips_ready(timeout=1.0, interval=0.01)
    assert restarted == [1]
    mgr.remove_instance.assert_awaited_once_with(1)
    mgr._sync_from_db_locked.assert_awaited_once()


@pytest.mark.asyncio
async def test_no_restart_when_bind_ip_already_up(monkeypatch):
    mgr = _manager_with_instance("192.168.178.67")
    monkeypatch.setattr(manager_mod, "bind_ip_available", lambda ip: True)
    assert await mgr.restart_when_bind_ips_ready(timeout=1.0, interval=0.01) == []
    mgr.remove_instance.assert_not_awaited()
    mgr._sync_from_db_locked.assert_not_awaited()


@pytest.mark.asyncio
async def test_no_restart_when_bind_ip_never_appears(monkeypatch):
    mgr = _manager_with_instance("192.168.178.67")
    monkeypatch.setattr(manager_mod, "bind_ip_available", lambda ip: False)

    async def fake_wait(ips, timeout, interval):
        await asyncio.sleep(0)
        return set()

    monkeypatch.setattr(manager_mod, "wait_for_bind_ips", fake_wait)
    assert await mgr.restart_when_bind_ips_ready(timeout=1.0, interval=0.01) == []
    mgr.remove_instance.assert_not_awaited()
