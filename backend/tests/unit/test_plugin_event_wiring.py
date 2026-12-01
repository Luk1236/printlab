"""Plugin-Ereignisse kommen an den Stellen an, an denen sie fachlich passieren."""

from __future__ import annotations

import asyncio
import threading
from types import SimpleNamespace
from typing import Any

import pytest

from backend.app.services import (
    archive,
    ecommerce_fulfillment,
    finished_goods,
    outbound_webhooks,
    plugin_hooks,
    quote_share,
    wear_tracker,
)


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(plugin_hooks, "_HOOKS_FILE", tmp_path / "plugin_hooks.json")
    monkeypatch.setattr(plugin_hooks, "_PLUGINS_DIR", tmp_path / "plugins")
    monkeypatch.setattr(plugin_hooks, "_LOADED_PLUGIN_PATHS", set())
    monkeypatch.setattr(quote_share, "SHARES_PATH", tmp_path / "quote_shares.json")
    monkeypatch.setattr(finished_goods, "_STORAGE_FILE", tmp_path / "finished_goods.json")
    monkeypatch.setattr(ecommerce_fulfillment, "_ORDERS_FILE", tmp_path / "ecommerce_orders.json")
    plugin_hooks.clear_callbacks()
    yield
    plugin_hooks.clear_callbacks()


@pytest.fixture
def emitted(monkeypatch) -> list[tuple[str, dict[str, Any]]]:
    calls: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(plugin_hooks, "emit", lambda event, payload: calls.append((event, dict(payload))))
    return calls


def test_every_dispatched_event_is_a_known_lifecycle_event():
    assert "on_order_shipped" in plugin_hooks.LIFECYCLE_EVENTS
    assert len(set(plugin_hooks.LIFECYCLE_EVENTS)) == len(plugin_hooks.LIFECYCLE_EVENTS)


def test_print_finished_for_completed_and_failed(monkeypatch, emitted):
    monkeypatch.setattr(outbound_webhooks, "dispatch_event", lambda *_a, **_k: 0)
    monkeypatch.setattr(wear_tracker, "record_print_usage", lambda **_k: {})
    arch = SimpleNamespace(id=7, printer_id=2, print_name="Halter", print_time_seconds=3600, filament_type="PLA")

    archive._emit_lifecycle_hooks(arch, "completed", None)
    archive._emit_lifecycle_hooks(arch, "failed", "Spaghetti")

    assert [e for e, _ in emitted] == ["on_print_finished", "on_print_finished"]
    assert emitted[0][1]["status"] == "completed"
    assert emitted[0][1]["archive_id"] == 7
    assert emitted[1][1]["status"] == "failed"
    assert emitted[1][1]["reason"] == "Spaghetti"


def test_quote_accepted_once_and_without_token(emitted):
    entry = quote_share.create("Q-42", quote={"id": "Q-42"})
    quote_share.respond(entry["token"], "accepted", "Passt so")
    quote_share.respond(entry["token"], "accepted", "doppelt abgeschickt")

    assert len(emitted) == 1
    event, payload = emitted[0]
    assert event == "on_quote_accepted"
    assert payload["quote_id"] == "Q-42"
    assert entry["token"] not in str(payload)

    declined = quote_share.create("Q-43", quote={"id": "Q-43"})
    quote_share.respond(declined["token"], "declined")
    assert len(emitted) == 1


def test_low_stock_only_on_crossing(emitted):
    finished_goods.upsert_item({"sku": "HALTER", "quantity_on_hand": 5, "min_stock": 2})
    finished_goods.adjust_stock("HALTER", -2)  # 3 > 2: noch ok
    assert emitted == []
    finished_goods.adjust_stock("HALTER", -1)  # 2 <= 2: unterschritten
    finished_goods.adjust_stock("HALTER", -1)  # schon niedrig: kein zweites Ereignis
    assert [e for e, _ in emitted] == ["on_low_stock"]
    assert emitted[0][1]["sku"] == "HALTER"
    assert emitted[0][1]["quantity_on_hand"] == 2


def test_low_stock_from_order_reservation(emitted):
    finished_goods.upsert_item({"sku": "CLIP", "quantity_on_hand": 4, "min_stock": 1})
    finished_goods.plan_order_fulfillment([{"sku": "CLIP", "quantity": 3}], reserve=True)
    assert [e for e, _ in emitted] == ["on_low_stock"]


def test_order_received_when_an_order_comes_in(emitted):
    order = {"order_id": "shop-1", "order_reference": "#1001", "source": "shopify", "items": []}
    asyncio.run(ecommerce_fulfillment.fulfill_order_end_to_end(order, db=None, enqueue_missing=False))
    assert emitted[0][0] == "on_order_received"
    assert emitted[0][1]["order_id"] == "shop-1"
    assert emitted[0][1]["item_count"] == 0


def test_emit_delivers_from_a_thread_without_event_loop():
    got = threading.Event()
    plugin_hooks.register_callback("on_low_stock", lambda _e, _p: got.set())
    plugin_hooks.emit("on_low_stock", {"sku": "X"})
    assert got.wait(5)


def test_emit_delivers_inside_the_event_loop_and_ignores_unknown_events():
    seen: list[str] = []

    async def scenario():
        plugin_hooks.register_callback("on_plate_swapped", lambda e, _p: seen.append(e))
        plugin_hooks.emit("on_plate_swapped", {"printer_id": 1})
        plugin_hooks.emit("on_not_a_thing", {})  # darf nichts werfen
        for _ in range(20):
            if seen:
                break
            await asyncio.sleep(0.01)

    asyncio.run(scenario())
    assert seen == ["on_plate_swapped"]


def test_broken_local_plugin_does_not_break_dispatch(tmp_path, monkeypatch):
    monkeypatch.setenv("PRINTLAB_ENABLE_LOCAL_PLUGINS", "1")
    plugins = tmp_path / "plugins"
    plugins.mkdir()
    (plugins / "kaputt.py").write_text("raise RuntimeError('Plugin kaputt')\n", encoding="utf-8")
    (plugins / "gut.py").write_text(
        "def register(reg):\n    reg('on_low_stock', lambda e, p: None)\n",
        encoding="utf-8",
    )
    assert plugin_hooks.load_local_plugins() == ["gut.py"]
    result = asyncio.run(plugin_hooks.dispatch_event("on_low_stock", {"sku": "X"}))
    assert result["delivered"] == 1
