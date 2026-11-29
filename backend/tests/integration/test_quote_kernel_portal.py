# -*- coding: utf-8 -*-
"""Portal-Route-Tests: Instant-Quote auf echtem Slicing (Kernel-Klient).
Der HTTP-Weg wird per MockTransport ersetzt (wie die anderen Sidecar-Tests).
Die Kern-Logik-Tests: tests/unit/services/test_quote_kernel.py."""

from __future__ import annotations

import io
import struct

import httpx
import pytest
from httpx import AsyncClient

from backend.app.core.config import settings as app_settings
from backend.app.services.slicer_kernel_client import set_shared_http_client

PREFIX = app_settings.api_prefix


def _mini_stl() -> bytes:
    """Ein 10x10x10-Würfel als Binär-STL."""
    tris = []
    tris += [
        (0, 0, 0, 10, 0, 0, 10, 10, 0),
        (0, 0, 0, 10, 10, 0, 0, 10, 0),
        (0, 0, 10, 0, 10, 10, 10, 10, 10),
        (0, 0, 10, 10, 10, 10, 10, 0, 10),
    ]
    quads = [
        [(0, 0, 0), (10, 0, 0), (10, 0, 10), (0, 0, 10)],
        [(0, 10, 0), (0, 10, 10), (10, 10, 10), (10, 10, 0)],
        [(0, 0, 0), (0, 0, 10), (0, 10, 10), (0, 10, 0)],
        [(10, 0, 0), (10, 10, 0), (10, 10, 10), (10, 0, 10)],
    ]
    for q in quads:
        tris.append((*q[0], *q[1], *q[2]))
        tris.append((*q[0], *q[2], *q[3]))
    buf = io.BytesIO()
    buf.write(b"\0" * 80)
    buf.write(struct.pack("<I", len(tris)))
    for t in tris:
        buf.write(struct.pack("<12fH", 0, 0, 1, *[float(v) for v in t], 0))
    return buf.getvalue()


@pytest.mark.asyncio
@pytest.mark.integration
async def test_portal_quote_uses_kernel_numbers(async_client: AsyncClient, db_session):
    def handler(_request: httpx.Request):
        return httpx.Response(
            200,
            json={
                "ok": True,
                "time_seconds": 600,
                "filament_mm": 300.0,
                "filament_grams": 0.9,
                "layers": 12,
                "warnings": [],
            },
        )

    set_shared_http_client(httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    try:
        response = await async_client.post(
            f"{PREFIX}/portal/quote-from-model",
            files={"file": ("part.stl", io.BytesIO(_mini_stl()), "application/octet-stream")},
            data={"filament_type": "PLA", "infill_percent": "15", "layer_height": "0.2", "quantity": "2"},
        )
    finally:
        set_shared_http_client(None)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["estimate_source"] == "sliced"
    # Material: 0.9 g/Stück × 2 = 1.8 g; Maschine: 600 s × 2 = 0.333 h
    assert body["total_weight_grams"] == pytest.approx(1.8, rel=1e-3)
    assert body["total_print_hours"] == pytest.approx(600 * 2 / 3600.0, abs=0.005)
    assert body["kernel_layers"] == 12


@pytest.mark.asyncio
@pytest.mark.integration
async def test_portal_quote_falls_back_without_kernel(async_client: AsyncClient, db_session):
    def handler(_request: httpx.Request):
        raise httpx.ConnectError("kernel down")

    set_shared_http_client(httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    try:
        response = await async_client.post(
            f"{PREFIX}/portal/quote-from-model",
            files={"file": ("part.stl", io.BytesIO(_mini_stl()), "application/octet-stream")},
            data={"filament_type": "PLA", "quantity": "1"},
        )
    finally:
        set_shared_http_client(None)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["estimate_source"] == "mesh-volumes"
