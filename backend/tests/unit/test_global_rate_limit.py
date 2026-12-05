"""Tests fuer GlobalRateLimitMiddleware."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.core.rate_limit_middleware import GlobalRateLimitMiddleware

pytestmark = pytest.mark.unit


def _build_app(requests_per_minute: int = 3, include_loopback: bool = True) -> FastAPI:
    app = FastAPI()
    app.add_middleware(
        GlobalRateLimitMiddleware,
        requests_per_minute=requests_per_minute,
        include_loopback=include_loopback,
    )

    @app.get("/api/v1/items")
    async def items():
        return {"ok": True}

    @app.get("/api/v1/health")
    async def health():
        return {"status": "ok"}

    return app


def test_global_rate_limit_blocks_over_threshold_and_sets_headers():
    client = TestClient(_build_app(requests_per_minute=2, include_loopback=True))

    r1 = client.get("/api/v1/items")
    assert r1.status_code == 200
    assert r1.headers["X-RateLimit-Limit"] == "2"
    assert r1.headers["X-RateLimit-Remaining"] == "1"

    r2 = client.get("/api/v1/items")
    assert r2.status_code == 200
    assert r2.headers["X-RateLimit-Remaining"] == "0"

    r3 = client.get("/api/v1/items")
    assert r3.status_code == 429
    assert int(r3.headers["Retry-After"]) >= 1
    assert r3.headers["X-RateLimit-Remaining"] == "0"

    # Health bleibt immer ausgenommen
    for _ in range(5):
        assert client.get("/api/v1/health").status_code == 200


def test_global_rate_limit_exempts_loopback_by_default():
    client = TestClient(_build_app(requests_per_minute=1, include_loopback=False))
    for _ in range(5):
        assert client.get("/api/v1/items").status_code == 200
