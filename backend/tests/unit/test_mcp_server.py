"""PrintLab MCP-Server: JSON-RPC-Routing + Werkzeuge über den Mock-REST.

Beweisen hier: initialize-capability, tools/list-Vollständigkeit,
tools/call-Ausführung über die REST-API (MockTransport), notifications ohne
Antwort, unbekannte Methode als -32601.
"""

import httpx
import pytest

from werkzeuge import mcp_server


@pytest.fixture(autouse=True)
def mock_rest(monkeypatch):
    """Der REST-Weg der MCP-Werkzeuge läuft über einen MockTransport."""
    transport = httpx.MockTransport(
        lambda request: (
            httpx.Response(
                200,
                json=[
                    {"id": 1, "name": "P1S Werkstatt", "model": "P1S", "location": None, "status": {"state": "idle"}},
                ],
            )
            if request.url.path.endswith("/printers/")
            else httpx.Response(
                200,
                json=[
                    {
                        "id": 7,
                        "position": 2,
                        "status": "pending",
                        "print_time_seconds": 1800,
                        "archive_name": "Benchy",
                        "library_file_name": None,
                        "printer_name": "P1S Werkstatt",
                        "target_model": None,
                    }
                ]
                if request.url.path.endswith("/queue/")
                else httpx.Response(
                    200,
                    json={
                        "printers": [
                            {
                                "printer_id": 1,
                                "name": "P1S",
                                "queue_depth": 1,
                                "bars": [{"label": "Benchy", "kind": "queued", "duration_minutes": 30}],
                                "blockers": [],
                            },
                        ],
                    },
                ),
            )
        )
    )

    async def _fake_rest(path: str):
        async with httpx.AsyncClient(transport=transport) as client:
            response = await client.get(f"http://test/api/v1{path}")
            if response.status_code in (401, 403):
                return {"error": mcp_server._auth_hint()}
            response.raise_for_status()
            return response.json()

    monkeypatch.setattr(mcp_server, "_rest", _fake_rest)


async def test_initialize_returns_capability():
    response = await mcp_server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "claude"}},
        }
    )
    assert response is not None
    assert response["id"] == 1
    assert response["result"]["serverInfo"]["name"] == "printlab"
    assert "tools" in response["result"]["capabilities"]


async def test_tools_list_names_all_four():
    response = await mcp_server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    names = {tool["name"] for tool in response["result"]["tools"]}
    assert names == {"list_printers", "get_queue", "get_farm_timeline", "get_print_history"}


async def test_tool_call_runs_the_rest_request():
    response = await mcp_server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "list_printers", "arguments": {}},
        }
    )
    assert response["result"]["content"][0]["type"] == "text"
    assert "P1S Werkstatt" in response["result"]["content"][0]["text"]


async def test_queue_tool_lists_pending_with_estimate():
    response = await mcp_server.handle_message(
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "get_queue"}}
    )
    text = response["result"]["content"][0]["text"]
    assert "Benchy" in text
    assert "~30 min" in text


async def test_notification_gets_no_reply():
    response = await mcp_server.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert response is None


async def test_unknown_method_reports_32601():
    response = await mcp_server.handle_message({"jsonrpc": "2.0", "id": 9, "method": "sampling/createMessage"})
    assert response["error"]["code"] == -32601


async def test_unknown_tool_reports_invalid_params():
    response = await mcp_server.handle_message(
        {"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": {"name": "cancel_everything"}}
    )
    assert response["error"]["code"] == -32602
    assert "Unknown tool" in response["error"]["message"]
