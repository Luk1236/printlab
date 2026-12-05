"""Tests fuer den verteilten Slicer-Worker-Pool (Latenz-Ranking & Failover)."""

from __future__ import annotations

import pytest

from backend.app.services.slicer_worker_pool import SlicerWorkerPool

pytestmark = pytest.mark.unit


def test_worker_pool_prefers_fastest_and_opens_circuit_breaker(monkeypatch):
    monkeypatch.setenv("SLICER_WORKER_URLS", "http://192.168.1.50:3001, http://127.0.0.1:3001")
    pool = SlicerWorkerPool(failure_threshold=2, cooldown_seconds=60.0)

    # Ausgangszustand ohne Messungen: dedupliziert in Reihenfolge (primary zuerst)
    initial = pool.ordered_candidates("http://127.0.0.1:3001", now=100.0)
    assert initial == ["http://127.0.0.1:3001", "http://192.168.1.50:3001"]

    # LAN-PC deutlich schneller als Pi -> wird bevorzugt
    pool.record_success("http://127.0.0.1:3001", latency_ms=950.0)
    pool.record_success("http://192.168.1.50:3001", latency_ms=80.0)
    ranked = pool.ordered_candidates("http://127.0.0.1:3001", now=101.0)
    assert ranked[0] == "http://192.168.1.50:3001"

    # Zweimaliger Ausfall oeffnet Circuit Breaker -> Faellt auf Pi zurueck
    pool.record_failure("http://192.168.1.50:3001", "timeout", now=102.0)
    pool.record_failure("http://192.168.1.50:3001", "timeout", now=103.0)
    after_fail = pool.ordered_candidates("http://127.0.0.1:3001", now=110.0)
    assert after_fail[0] == "http://127.0.0.1:3001"

    snap = pool.snapshot("http://127.0.0.1:3001", now=110.0)
    lan_entry = next(item for item in snap if item["url"] == "http://192.168.1.50:3001")
    assert lan_entry["in_cooldown"] is True

    # Nach Ablauf des Cooldowns wird der schnellere LAN-Worker wieder freigegeben
    after_cooldown = pool.ordered_candidates("http://127.0.0.1:3001", now=170.0)
    assert after_cooldown[0] == "http://192.168.1.50:3001"
