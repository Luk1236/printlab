"""PrintLab MCP-Server — die Farm über KI-Assistenten abfragen (Stdio).

Model Context Protocol (JSON-RPC 2.0 über stdin/stdout, wie Claude Desktop es
starten konfiguriert): die Werkzeuge sind **rein lesend** und rufen die
PrintLab-REST-API auf localhost. Alles Protokoll nach stdout, Logs **nur**
nach stderr.

Gestellte Werkzeuge
    list_printers      — Drucker mit Live-Status und Ort
    get_queue          — die offene Warteschlange (Position, Label, Schätzung)
    get_farm_timeline  — Gantt-Lane-Schnappschuss (done/active/queued/Blocker)
    get_print_history  — der Druck-Rückblick aus dem Log (Tage-Fenster)

Konfiguration (Umgebung)
    PRINTLAB_MCP_BASE_URL   — API-Basis (Standard http://127.0.0.1:8000)
    PRINTLAB_MCP_TOKEN      — Bearer-Anmeldeschlüssel ( Anmeldung aktiv )
    PRINTLAB_MCP_API_KEY    — API-Schlüssel (Alternative zum Bearer)

Claude Desktop (Beispiel, je nach Pfaden):
    {"mcpServers": {"printlab": {"command": "/home/pi/printlab/.venv/bin/python",
                                 "args": ["/home/pi/printlab/werkzeuge/mcp_server.py"],
                                 "env": {"PRINTLAB_MCP_TOKEN": "..."}}}}

Bewusst **nur lesend**: Start/Stopp/Zuweisung bleiben der Oberfläche und der
bestehenden REST-API mit ihren Grenzen (Rate-Limits, Bestätigungen) — ein
Assistent liest die Farm, er bedient sie nicht.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
from typing import Any

import httpx

BASE_URL = os.environ.get("PRINTLAB_MCP_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
TOKEN = os.environ.get("PRINTLAB_MCP_TOKEN", "").strip()
API_KEY = os.environ.get("PRINTLAB_MCP_API_KEY", "").strip()

_server = httpx.AsyncClient(
    timeout=httpx.Timeout(15.0, connect=2.0),
    headers={
        key: value
        for key, value in {
            "Authorization": f"Bearer {TOKEN}" if TOKEN else None,
            "X-API-KEY": API_KEY if API_KEY else None,
        }.items()
        if value
    },
)

SERVER_INFO = {"name": "printlab", "version": "2.0.61"}


def _stderr(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _auth_hint() -> str:
    return "Auth required: set PRINTLAB_MCP_TOKEN (bearer) or PRINTLAB_MCP_API_KEY in the MCP server config."


async def _rest(path: str) -> Any:
    response = await _server.get(f"{BASE_URL}/api/v1{path}")
    if response.status_code in (401, 403):
        return {"error": _auth_hint()}
    response.raise_for_status()
    return response.json()


async def _rest_post(path: str, payload: dict[str, Any]) -> Any:
    response = await _server.post(f"{BASE_URL}/api/v1{path}", json=payload)
    if response.status_code in (401, 403):
        return {"error": _auth_hint()}
    response.raise_for_status()
    return response.json()


def _drafts_enabled() -> bool:
    return os.environ.get("PRINTLAB_MCP_ALLOW_DRAFTS", "").strip().lower() in ("1", "true", "yes")


# ---------------------------------------------------------------------------
# Werkzeuge
# ---------------------------------------------------------------------------


async def _tool_list_printers(_: dict[str, Any]) -> str:
    rows = await _rest("/printers/")
    lines = []
    for printer in rows:
        state = (printer.get("status") or {}).get("state") or printer.get("status") or "unknown"
        lines.append(
            f"#{printer.get('id')} {printer.get('name')}"
            f" — {state}"
            f" (model: {printer.get('model') or 'n/a'}, location: {printer.get('location') or 'n/a'})"
        )
    return "\n".join(lines) if lines else "No printers configured."


async def _tool_get_queue(_: dict[str, Any]) -> str:
    items = await _rest("/queue/")
    pending = [item for item in items if item.get("status") in ("pending", "printing")]
    if not pending:
        return "Queue is empty (no pending or running prints)."
    lines = []
    for item in sorted(pending, key=lambda i: i.get("position") or 0):
        label = item.get("archive_name") or item.get("library_file_name") or f"#{item.get('id')}"
        est = item.get("print_time_seconds")
        est_text = f"~{est // 60} min" if isinstance(est, int) and est > 0 else "est unknown"
        dest = item.get("printer_name") or item.get("target_model") or "unassigned"
        lines.append(f"pos {item.get('position')}: {label} → {dest} [{item.get('status')}, {est_text}]")
    return "\n".join(lines)


async def _tool_get_farm_timeline(_: dict[str, Any]) -> str:
    snapshot = await _rest("/queue/timeline?window_hours=6")
    lines = []
    for row in snapshot.get("printers", []):
        bars = []
        for bar in row.get("bars", []):
            minutes = bar.get("duration_minutes")
            minutes_text = f"~{minutes} min" if minutes is not None else "?"
            bars.append(f"{bar.get('label')} [{bar.get('kind')}, {minutes_text}]")
        blocker_text = f" blockers: {row['blockers']}" if row.get("blockers") else ""
        lines.append(
            f"{row.get('name')} (queued: {row.get('queue_depth')}): {'; '.join(bars) if bars else 'idle'}{blocker_text}"
        )
    return "\n".join(lines) if lines else "No lanes to report."


async def _tool_get_print_history(arguments: dict[str, Any]) -> str:
    days = max(1, min(90, int(arguments.get("days") or 7)))
    limit = max(1, min(50, int(arguments.get("limit") or 10)))
    payload = await _rest(f"/print-log/?days={days}&limit={limit}")
    entries = payload.get("entries") if isinstance(payload, dict) else payload
    if not entries:
        return f"No print log entries in the last {days} days."
    lines = []
    for entry in entries[:limit]:
        name = entry.get("print_name") or "print"
        state = entry.get("status") or "?"
        duration = entry.get("duration_seconds")
        duration_text = f"{duration // 60} min" if isinstance(duration, int) and duration > 0 else "?"
        finished = entry.get("completed_at") or entry.get("started_at") or ""
        lines.append(f"{name} — {state}, {duration_text} ({str(finished)[:16]})")
    return "\n".join(lines)


TOOLS = [
    {
        "name": "list_printers",
        "description": "List PrintLab printers with live status (model, location, state).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_queue",
        "description": "List the pending/running print queue: position, label, target printer, estimate.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_farm_timeline",
        "description": "Farm snapshot as Gantt lanes: done/failed spans, the running job, queued estimates and blockers.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_print_history",
        "description": "Recent print history from the log.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "days": {"type": "integer", "description": "Look back this many days (1-90, default 7)"},
                "limit": {"type": "integer", "description": "Max entries (1-50, default 10)"},
            },
        },
    },
]
_TOOL_RUNNERS = {
    "list_printers": _tool_list_printers,
    "get_queue": _tool_get_queue,
    "get_farm_timeline": _tool_get_farm_timeline,
    "get_print_history": _tool_get_print_history,
}


async def _tool_get_finished_goods(_: dict[str, Any]) -> str:
    payload = await _rest("/finished-goods")
    items = payload.get("items") if isinstance(payload, dict) else []
    if not items:
        return "No finished goods in stock."
    return "\n".join(
        f"{item.get('sku')} ({item.get('name')}): qty={item.get('quantity_on_hand')}, "
        f"min={item.get('min_stock')}, bin={item.get('bin_location') or '-'}"
        for item in items
    )


async def _tool_get_reorder_proposal(_: dict[str, Any]) -> str:
    payload = await _rest("/reorder/proposals")
    items = payload.get("items") if isinstance(payload, dict) else payload
    if not items:
        return "No filament reorders recommended right now."
    return json.dumps(items, ensure_ascii=False)[:3000]


async def _tool_list_external_printers(_: dict[str, Any]) -> str:
    payload = await _rest("/external-printers")
    printers = payload.get("printers") if isinstance(payload, dict) else []
    if not printers:
        return "No external Moonraker/PrusaLink printers configured."
    return "\n".join(f"{p.get('id')} {p.get('name')} [{p.get('backend_type')}] {p.get('base_url')}" for p in printers)


async def _tool_create_draft_proposal(arguments: dict[str, Any]) -> str:
    body = {
        "kind": str(arguments.get("kind") or "draft_quote"),
        "title": str(arguments.get("title") or "").strip(),
        "details": arguments.get("details") if isinstance(arguments.get("details"), dict) else {},
        "source": "mcp",
    }
    if not body["title"]:
        return "Error: title is required for create_draft_proposal."
    res = await _rest_post("/plugins/proposals", body)
    proposal = res.get("proposal") if isinstance(res, dict) else res
    if isinstance(proposal, dict) and proposal.get("id"):
        return f"Draft proposal {proposal['id']} created (pending UI approval): {proposal.get('title')}"
    return json.dumps(res, ensure_ascii=False)


DRAFT_TOOLS = [
    {
        "name": "get_finished_goods",
        "description": "List finished-goods inventory SKUs, stock quantities, and bin locations.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_reorder_proposal",
        "description": "Get filament reorder proposals based on consumption forecast and lead time.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "list_external_printers",
        "description": "List connected external Moonraker/Klipper and PrusaLink printers.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "create_draft_proposal",
        "description": "Create an unconfirmed draft proposal (quote, queue reorder, maintenance reminder) for UI approval.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "description": "Proposal type, e.g. draft_quote or queue_reorder"},
                "title": {"type": "string", "description": "Short summary title"},
                "details": {"type": "object", "description": "Optional structured details"},
            },
            "required": ["kind", "title"],
        },
    },
]
_DRAFT_TOOL_RUNNERS = {
    "get_finished_goods": _tool_get_finished_goods,
    "get_reorder_proposal": _tool_get_reorder_proposal,
    "list_external_printers": _tool_list_external_printers,
    "create_draft_proposal": _tool_create_draft_proposal,
}


def _active_tools() -> list[dict[str, Any]]:
    return TOOLS + DRAFT_TOOLS if _drafts_enabled() else TOOLS


def _active_runners() -> dict[str, Any]:
    if _drafts_enabled():
        return {**_TOOL_RUNNERS, **_DRAFT_TOOL_RUNNERS}
    return _TOOL_RUNNERS


# ---------------------------------------------------------------------------
# JSON-RPC (MCP) Routing
# ---------------------------------------------------------------------------


async def _call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    runner = _active_runners().get(name)
    if runner is None:
        raise ValueError(f"Unknown tool: {name}")
    try:
        text = await runner(arguments or {})
    except httpx.HTTPStatusError as exc:
        text = f"REST API error: {exc.response.status_code}"
    except Exception as error:  # noqa: BLE001 — tool errors belong to the caller
        text = f"Tool failed: {error}"
    return {"content": [{"type": "text", "text": text}]}


async def handle_message(message: dict[str, Any]) -> dict[str, Any] | None:
    """Route one JSON-RPC message; None for notifications (no response)."""
    method = message.get("method", "")
    message_id = message.get("id")

    if message_id is None:
        # A notification (e.g. "notifications/initialized"): handled, no reply.
        if method.startswith("notifications/"):
            return None
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": message_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": message_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": message_id, "result": {"tools": _active_tools()}}
    if method == "tools/call":
        params = message.get("params") or {}
        name = params.get("name", "")
        try:
            result = await _call_tool(name, params.get("arguments") or {})
        except ValueError as error:
            return {
                "jsonrpc": "2.0",
                "id": message_id,
                "error": {"code": -32602, "message": str(error)},
            }
        return {"jsonrpc": "2.0", "id": message_id, "result": result}

    return {
        "jsonrpc": "2.0",
        "id": message_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


async def main() -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    _stderr(f"[printlab-mcp] started (read-only tools, REST basis {BASE_URL})")
    loop = asyncio.get_event_loop()
    while True:
        line = await loop.run_in_executor(None, sys.stdin.readline)
        if not line:
            break  # stdin closed — Claude/Desktop ended the session
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError as error:
            _stderr(f"[printlab-mcp] invalid JSON line: {error}")
            continue
        response = await handle_message(message)
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
