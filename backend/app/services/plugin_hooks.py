"""Leichtgewichtiges Plugin- & Lifecycle-Hook-System plus sichere Entwurfsablage (E6/E5).

Ermöglicht benutzerdefinierte Automations-Reaktionen auf definierte PrintLab-Events
(HTTP-Webhooks mit SSRF-Prüfung, In-Process-Callbacks und opt-in lokale
``plugins/*.py``-Module via ``PRINTLAB_ENABLE_LOCAL_PLUGINS=1``), ohne den Kern
mit Sonderwünschen aufzublähen.

Zusätzlich speichert ``mcp_proposals.json`` Entwürfe aus KI-Werkzeugen
(z. B. ``create_draft_proposal``), die erst nach Bestätigung im UI wirksam werden.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import logging
import os
import threading
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from backend.app.api.routes._url_safety import assert_safe_lan_service_url
from backend.app.core.config import settings
from backend.app.services.secret_codec import decrypt_secret, encrypt_secret

logger = logging.getLogger(__name__)

LIFECYCLE_EVENTS = (
    "on_print_finished",
    "on_plate_swapped",
    "on_quote_accepted",
    "on_low_stock",
    "on_order_received",
    "on_order_ready_to_ship",
    "on_order_shipped",
    "on_edge_failure_detected",
    "on_portal_inquiry",
    "on_external_print_started",
)

_HOOKS_FILE: Path = settings.base_dir / "plugin_hooks.json"
_PROPOSALS_FILE: Path = settings.base_dir / "mcp_proposals.json"
_PLUGINS_DIR: Path = settings.base_dir / "plugins"

CallbackFn = Callable[[str, dict[str, Any]], Any | Awaitable[Any]]
_CALLBACKS: dict[str, list[CallbackFn]] = {}
_LOADED_PLUGIN_PATHS: set[str] = set()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_json_list(path: Path) -> list[dict[str, Any]]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        logger.warning("Hook-/Vorschlagsdatei %s nicht lesbar: %s", path.name, exc)
        return []
    if not isinstance(raw, list):
        return []
    return [row for row in raw if isinstance(row, dict)]


def _save_json_list(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _public_hook_view(row: dict[str, Any]) -> dict[str, Any]:
    has_secret = bool(row.get("secret_header"))
    return {
        "id": row["id"],
        "name": row["name"],
        "event": row["event"],
        "url": row["url"],
        "enabled": bool(row.get("enabled", True)),
        "secret_header_set": has_secret,
        "secret_header": "***" if has_secret else "",
        "created_at": row.get("created_at"),
    }


def list_hooks() -> list[dict[str, Any]]:
    return [_public_hook_view(r) for r in _load_json_list(_HOOKS_FILE)]


def add_hook(
    *,
    name: str,
    event: str,
    url: str,
    enabled: bool = True,
    secret_header: str = "",
) -> dict[str, Any]:
    if event not in LIFECYCLE_EVENTS:
        raise ValueError(f"Unbekanntes Lifecycle-Event: {event}")
    clean_url = str(url or "").strip()
    assert_safe_lan_service_url(clean_url, label="Hook-URL")
    clean_name = str(name or "").strip()[:100]
    if not clean_name:
        raise ValueError("Hook-Name darf nicht leer sein.")
    clean_secret = str(secret_header or "").strip()
    row = {
        "id": uuid.uuid4().hex[:12],
        "name": clean_name,
        "event": event,
        "url": clean_url,
        "enabled": bool(enabled),
        "secret_header": encrypt_secret(clean_secret) if clean_secret else "",
        "created_at": _now_iso(),
    }
    rows = _load_json_list(_HOOKS_FILE)
    rows.append(row)
    _save_json_list(_HOOKS_FILE, rows)
    return _public_hook_view(row)


def delete_hook(hook_id: str) -> bool:
    rows = _load_json_list(_HOOKS_FILE)
    remaining = [r for r in rows if r.get("id") != hook_id]
    if len(remaining) == len(rows):
        return False
    _save_json_list(_HOOKS_FILE, remaining)
    return True


def register_callback(event: str, fn: CallbackFn) -> None:
    """Registriert einen In-Process-Callback für ein Lifecycle-Event."""
    if event not in LIFECYCLE_EVENTS:
        raise ValueError(f"Unbekanntes Lifecycle-Event: {event}")
    _CALLBACKS.setdefault(event, []).append(fn)


def clear_callbacks() -> None:
    """Entfernt alle registrierten In-Process-Callbacks (z. B. für Tests)."""
    _CALLBACKS.clear()


def load_local_plugins() -> list[str]:
    """Lädt ``plugins/*.py`` nur bei ``PRINTLAB_ENABLE_LOCAL_PLUGINS=1`` (fail-closed)."""
    if os.environ.get("PRINTLAB_ENABLE_LOCAL_PLUGINS", "").strip().lower() not in ("1", "true", "yes"):
        return []
    if not _PLUGINS_DIR.is_dir():
        return []
    loaded: list[str] = []
    for path in sorted(_PLUGINS_DIR.glob("*.py")):
        if path.name.startswith("_") or str(path) in _LOADED_PLUGIN_PATHS:
            continue
        spec = importlib.util.spec_from_file_location(f"printlab_plugin_{path.stem}", path)
        if spec and spec.loader:
            # Als geladen merken, bevor er läuft: ein kaputtes Plugin wird nicht bei jedem Ereignis neu ausgeführt.
            _LOADED_PLUGIN_PATHS.add(str(path))
            try:
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                register = getattr(module, "register", None)
                if callable(register):
                    register(register_callback)
            except Exception as exc:  # noqa: BLE001 — ein fehlerhaftes Plugin darf PrintLab nicht stören
                logger.warning("Lokales Plugin %s konnte nicht geladen werden: %s", path.name, exc, exc_info=True)
                continue
            loaded.append(path.name)
    return loaded


async def dispatch_event(
    event: str,
    payload: dict[str, Any],
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Löst Callbacks und aktive HTTP-Hooks isoliert für ``event`` aus."""
    if event not in LIFECYCLE_EVENTS:
        raise ValueError(f"Unbekanntes Lifecycle-Event: {event}")

    load_local_plugins()
    delivered = 0
    failed = 0
    errors: list[str] = []

    for fn in list(_CALLBACKS.get(event, [])):
        try:
            res = fn(event, dict(payload))
            if asyncio.iscoroutine(res):
                await res
            delivered += 1
        except Exception as exc:  # noqa: BLE001 — fehlerhafte Plugins dürfen nie abbrechen
            failed += 1
            errors.append(f"callback: {exc}")
            logger.warning("Plugin-Callback für %s fehlgeschlagen: %s", event, exc, exc_info=True)

    hooks = [h for h in _load_json_list(_HOOKS_FILE) if h.get("event") == event and h.get("enabled", True)]
    if hooks:
        body = {"event": event, "timestamp": _now_iso(), "payload": payload}
        async with httpx.AsyncClient(timeout=5.0, transport=transport, follow_redirects=False) as client:
            for hook in hooks:
                url = str(hook.get("url") or "")
                try:
                    assert_safe_lan_service_url(url, label="Hook-URL")
                    headers = {"Content-Type": "application/json", "X-PrintLab-Event": event}
                    raw_sec = str(hook.get("secret_header") or "")
                    if raw_sec:
                        headers["X-PrintLab-Hook-Secret"] = decrypt_secret(raw_sec)
                    resp = await client.post(url, json=body, headers=headers)
                    if 200 <= resp.status_code < 300:
                        delivered += 1
                    else:
                        failed += 1
                        errors.append(f"{hook.get('name')}: HTTP {resp.status_code}")
                except Exception as exc:  # noqa: BLE001 — Hook-Fehler isolieren
                    failed += 1
                    errors.append(f"{hook.get('name')}: {exc}")
                    logger.warning("HTTP-Hook %s (%s) fehlgeschlagen: %s", hook.get("name"), event, exc)

    return {"event": event, "delivered": delivered, "failed": failed, "errors": errors}


_EMIT_TASKS: set[asyncio.Task] = set()


async def _dispatch_quietly(event: str, payload: dict[str, Any]) -> None:
    try:
        await dispatch_event(event, payload)
    except Exception as exc:  # noqa: BLE001 — Hooks sind Zusatznutzen
        logger.warning("Plugin-Ereignis %s nicht zugestellt: %s", event, exc)


def emit(event: str, payload: dict[str, Any]) -> None:
    """Ereignis im Hintergrund zustellen, ohne den Aufrufer aufzuhalten oder je eine Ausnahme zu werfen.

    Aus dem Event-Loop heraus wird eine Aufgabe angelegt (mit gehaltener Referenz), aus einem
    Arbeits-Thread ohne Loop ein eigener kurzer Thread. Für Aufrufer, die ohnehin ``await`` können
    und das Ergebnis brauchen, bleibt :func:`dispatch_event`.
    """
    if event not in LIFECYCLE_EVENTS:
        logger.warning("Unbekanntes Plugin-Ereignis %s nicht gesendet.", event)
        return
    data = dict(payload)
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    try:
        if loop is not None:
            task = loop.create_task(_dispatch_quietly(event, data))
            _EMIT_TASKS.add(task)
            task.add_done_callback(_EMIT_TASKS.discard)
        else:
            threading.Thread(
                target=lambda: asyncio.run(_dispatch_quietly(event, data)),
                name=f"plugin-{event}",
                daemon=True,
            ).start()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Plugin-Ereignis %s konnte nicht gestartet werden: %s", event, exc)


# ---------------------------------------------------------------------------
# Sichere Entwurfs- & Vorschlags-Ablage für KI/MCP (E5)
# ---------------------------------------------------------------------------


def list_proposals(status: str | None = None) -> list[dict[str, Any]]:
    rows = _load_json_list(_PROPOSALS_FILE)
    if status:
        rows = [r for r in rows if r.get("status") == status]
    return rows


def create_proposal(
    *,
    kind: str,
    title: str,
    details: dict[str, Any] | None = None,
    source: str = "mcp",
) -> dict[str, Any]:
    clean_title = str(title or "").strip()[:160]
    if not clean_title:
        raise ValueError("Titel des Entwurfs darf nicht leer sein.")
    clean_kind = str(kind or "").strip()[:60] or "general"
    entry = {
        "id": uuid.uuid4().hex[:12],
        "kind": clean_kind,
        "title": clean_title,
        "details": details or {},
        "source": str(source or "mcp").strip()[:40],
        "status": "pending",
        "created_at": _now_iso(),
        "resolved_at": None,
    }
    rows = _load_json_list(_PROPOSALS_FILE)
    rows.append(entry)
    _save_json_list(_PROPOSALS_FILE, rows)
    return entry


def resolve_proposal(proposal_id: str, status: str) -> dict[str, Any] | None:
    if status not in ("approved", "dismissed"):
        raise ValueError("Ungültiger Status: erlaubt sind nur 'approved' oder 'dismissed'.")
    rows = _load_json_list(_PROPOSALS_FILE)
    for row in rows:
        if row.get("id") == proposal_id:
            row["status"] = status
            row["resolved_at"] = _now_iso()
            _save_json_list(_PROPOSALS_FILE, rows)
            return row
    return None
