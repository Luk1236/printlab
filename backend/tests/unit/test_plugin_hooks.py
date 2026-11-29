"""Unit-Tests für Plugin-/Lifecycle-Hooks und sichere Entwurfsablage (E6)."""

from __future__ import annotations

import httpx
import pytest

from backend.app.services import plugin_hooks


@pytest.fixture(autouse=True)
def isolated_hooks(tmp_path, monkeypatch):
    monkeypatch.setattr(plugin_hooks, "_HOOKS_FILE", tmp_path / "plugin_hooks.json")
    monkeypatch.setattr(plugin_hooks, "_PROPOSALS_FILE", tmp_path / "mcp_proposals.json")
    monkeypatch.setattr(plugin_hooks, "_PLUGINS_DIR", tmp_path / "plugins")
    plugin_hooks.clear_callbacks()
    yield
    plugin_hooks.clear_callbacks()


def test_hook_crud_ssrf_and_secret_masking(tmp_path):
    with pytest.raises(ValueError):
        plugin_hooks.add_hook(
            name="Bad Event",
            event="unknown_event",
            url="http://127.0.0.1:9000/hook",
        )
    with pytest.raises(ValueError):
        plugin_hooks.add_hook(
            name="Bad SSRF",
            event="on_print_finished",
            url="http://169.254.169.254/latest",
        )

    created = plugin_hooks.add_hook(
        name="ERP Notify",
        event="on_print_finished",
        url="http://192.168.178.40:8080/hook",
        secret_header="top-secret-token",
    )
    assert created["secret_header_set"] is True
    assert created["secret_header"] == "***"
    assert "top-secret-token" not in (tmp_path / "plugin_hooks.json").read_text(encoding="utf-8")
    assert len(plugin_hooks.list_hooks()) == 1
    assert plugin_hooks.delete_hook(created["id"]) is True
    assert plugin_hooks.list_hooks() == []


@pytest.mark.asyncio
async def test_dispatch_isolates_failing_callback_and_delivers_http_hook():
    seen_headers: list[dict[str, str]] = []

    def bad_cb(_event, _payload):
        raise RuntimeError("kaputt")

    async def good_cb(event, payload):
        seen_headers.append({"cb_event": event, "job": str(payload.get("job_id"))})

    plugin_hooks.register_callback("on_print_finished", bad_cb)
    plugin_hooks.register_callback("on_print_finished", good_cb)
    plugin_hooks.add_hook(
        name="Local Listener",
        event="on_print_finished",
        url="http://127.0.0.1:9999/webhook",
        secret_header="hook-sec",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(
            {
                "event": request.headers.get("X-PrintLab-Event", ""),
                "secret": request.headers.get("X-PrintLab-Hook-Secret", ""),
            }
        )
        return httpx.Response(200, json={"ok": True})

    res = await plugin_hooks.dispatch_event(
        "on_print_finished",
        {"job_id": 77},
        transport=httpx.MockTransport(handler),
    )
    assert res["delivered"] == 2
    assert res["failed"] == 1
    assert {"cb_event": "on_print_finished", "job": "77"} in seen_headers
    assert {"event": "on_print_finished", "secret": "hook-sec"} in seen_headers


def test_proposals_create_list_and_resolve():
    prop = plugin_hooks.create_proposal(
        kind="draft_quote",
        title="Angebot Halterung 10x",
        details={"qty": 10, "material": "PETG"},
    )
    assert prop["status"] == "pending"
    assert len(plugin_hooks.list_proposals(status="pending")) == 1

    approved = plugin_hooks.resolve_proposal(prop["id"], "approved")
    assert approved is not None and approved["status"] == "approved"
    assert plugin_hooks.list_proposals(status="pending") == []
