"""Instant-Quote auf echtem Slicing: Kernel-Klient + Verfeinerung der reinen Funktion.

Der Headless-Kern (werkzeuge/slicer_kernel/server.mjs) liefert echte
Schichtfolge-Zahlen; die Tests mocken den HTTP-Weg (MockTransport, asyncio_mode
auto) und beweisen beide Wege: erreichbar -> verfeinerte Kalkulation mit
estimate_source \"sliced\", nicht erreichbar -> None + Volumen-Schätzung
(Fail-open, niemals ein Bruch des Portal-Flusses). Portal-Route-Tests liegen
in tests/integration/test_customer_portal_v2_api.py.
"""

import io
import struct

import httpx

from backend.app.services import slicer_kernel_client
from backend.app.services.customer_portal import calculate_instant_quote


def _mini_stl() -> bytes:
    """Ein 10x10x10-Wuerfel als Binaer-STL."""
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


async def test_reachable_kernel_returns_stats():
    import pytest

    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json={
                "ok": True,
                "time_seconds": 1741,
                "filament_mm": 1246.1,
                "filament_grams": 3.7,
                "layers": 200,
                "warnings": [],
            },
        )
    )
    client = httpx.AsyncClient(transport=transport)
    slicer_kernel_client.set_shared_http_client(client)
    try:
        result = await slicer_kernel_client.estimate_stl(_mini_stl(), filament_type="PLA")
    finally:
        slicer_kernel_client.set_shared_http_client(None)
    assert result is not None
    assert result["time_seconds"] == 1741
    assert result["filament_grams"] == 3.7


async def test_unreachable_kernel_returns_none():
    with httpx.MockTransport(lambda request: (_ for _ in ()).throw(httpx.ConnectError("kernel down"))) as _:
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(lambda request: (_ for _ in ()).throw(httpx.ConnectError("kernel down")))
        )
        slicer_kernel_client.set_shared_http_client(client)
        try:
            result = await slicer_kernel_client.estimate_stl(_mini_stl(), filament_type="PLA")
        finally:
            slicer_kernel_client.set_shared_http_client(None)
    assert result is None


def test_measured_values_take_over_pricing_and_mark_source():
    quote = calculate_instant_quote(
        volume_cm3=27.0,
        quantity=2,
        measured_print_hours=3.0,
        measured_weight_grams=40.0,
    )
    assert quote["estimate_source"] == "sliced"
    # Material: 40 g/Stueck x 2; Maschine: 3.0 h x 2 x Stundensatz
    assert quote["total_weight_grams"] == 80.0
    assert quote["total_print_hours"] == 6.0


def test_volume_fallback_marks_mesh_source():
    quote = calculate_instant_quote(volume_cm3=27.0, quantity=2)
    assert quote["estimate_source"] == "mesh-volumes"
