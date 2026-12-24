"""Farm-Verbund: Auslastung mehrerer PrintLab-Standorte in einer Übersicht (Phase 25).

Jeder Standort wird mit Adresse und API-Schlüssel eingetragen und unter ``/api/v1/mesh/local-load`` abgefragt
(:func:`refresh_peers`) oder meldet sich selbst über den Herzschlag. Eigene Druckerzahl und Warteschlange kommen aus
der Datenbank. Die Zuteilung nennt den Standort mit der kürzesten Warteschlange; sie ist eine Empfehlung, die
Druckdatei wird nicht übertragen.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import settings
from backend.app.services.secret_codec import decrypt_secret, encrypt_secret

logger = logging.getLogger(__name__)

# Ein Knoten, der seit mindestens 30 Minuten keinen Herzschlag mehr geschickt
# hat, gilt als zurückliegend still (T8g-10): Er bleibt in der Übersicht
# sichtbar (mit ``last_heartbeat``), bekommt aber den Status ``STALE`` statt
# ``ONLINE`` — damit verfallen tote Standorte, statt für immer „online"
# stehen zu bleiben. Die Leichen (z. B. Auto-Registrierungen vor dem
# Herzschlag-Guard) kann der Betreiber über DELETE /mesh/nodes/{id} abräumen,
# sobald der GET-Abruf sie als ``STALE`` zeigt.
NODE_STALE_AFTER = timedelta(minutes=30)

# Lokale Knoten-Identität
LOCAL_NODE: dict[str, Any] = {
    "node_id": "NODE-LOCAL-HQ",
    "name": "PrintLab Hauptwerkstatt",
    "location": "",
    "role": "LEADER",
    "active": True,
}

# Verbundene Peer-Knoten im Mesh
_mesh_nodes: dict[str, dict[str, Any]] = {}
_NODES_FILE: Path = settings.base_dir / "farm_mesh.json"
_POLL_TIMEOUT_S = 5.0


def _save_nodes() -> None:
    rows = [{**n, "auth_token": encrypt_secret(str(n.get("auth_token") or ""))} for n in _mesh_nodes.values()]
    try:
        _NODES_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _NODES_FILE.with_name(_NODES_FILE.name + ".tmp")
        tmp.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(_NODES_FILE)
    except OSError as exc:
        logger.error("[FarmMesh] Standorte konnten nicht gespeichert werden: %s", exc)


def load_nodes() -> None:
    """Liest die gespeicherten Standorte; ein unlesbares Token bleibt leer und muss neu gesetzt werden."""
    try:
        rows = json.loads(_NODES_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return
    except (OSError, ValueError) as exc:
        logger.error("[FarmMesh] Standortdatei nicht lesbar: %s", exc)
        return
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not row.get("node_id"):
            continue
        try:
            row["auth_token"] = decrypt_secret(str(row.get("auth_token") or ""))
        except ValueError:
            logger.error("[FarmMesh] Token von %s nicht lesbar, bitte neu eintragen.", row["node_id"])
            row["auth_token"] = ""
        _mesh_nodes[str(row["node_id"])] = row


async def get_local_load(db: AsyncSession) -> dict[str, int]:
    """Aktive Drucker und wartende Aufträge dieses Standorts."""
    from backend.app.models.print_queue import PrintQueueItem
    from backend.app.models.printer import Printer

    printers = await db.scalar(select(func.count()).select_from(Printer).where(Printer.is_active.is_(True)))
    queued = await db.scalar(select(func.count()).select_from(PrintQueueItem).where(PrintQueueItem.status == "pending"))
    return {"printers_count": int(printers or 0), "queue_depth": int(queued or 0)}


async def refresh_peers(transport: httpx.AsyncBaseTransport | None = None) -> None:
    """Fragt alle Standorte gleichzeitig ab. Wer nicht antwortet, wird ``OFFLINE`` und behält seine letzten Werte."""

    async def poll(client: httpx.AsyncClient, node: dict[str, Any]) -> None:
        token = str(node.get("auth_token") or "")
        started = time.monotonic()
        try:
            resp = await client.get(
                f"{str(node['api_url']).rstrip('/')}/api/v1/mesh/local-load",
                headers={"X-API-Key": token} if token else {},
            )
            resp.raise_for_status()
            data = resp.json()
            printers, queued = int(data["printers_count"]), int(data["queue_depth"])
        except (httpx.HTTPError, httpx.InvalidURL, ValueError, KeyError, TypeError) as exc:
            node["status"] = "OFFLINE"
            node["last_error"] = (
                f"HTTP {exc.response.status_code}"
                if isinstance(exc, httpx.HTTPStatusError)
                else ("nicht erreichbar" if isinstance(exc, httpx.HTTPError) else "ungültige Antwort")
            )
            return
        node.pop("last_error", None)
        record_node_heartbeat(node["node_id"], printers, queued, (time.monotonic() - started) * 1000)

    async with httpx.AsyncClient(timeout=_POLL_TIMEOUT_S, follow_redirects=False, transport=transport) as client:
        await asyncio.gather(*(poll(client, node) for node in list(_mesh_nodes.values())))


def get_local_node_info() -> dict[str, Any]:
    """Liefert die Identität und Netzwerkkonfiguration des lokalen Knotens."""
    return dict(LOCAL_NODE)


def _public_view(record: dict[str, Any]) -> dict[str, Any]:
    """Knotendaten ohne das Token: Es darf nicht über die Leseschnittstellen wieder herauskommen."""
    view = {k: v for k, v in record.items() if k != "auth_token"}
    view["has_auth_token"] = bool(record.get("auth_token"))
    return view


def register_peer_node(
    node_id: str,
    name: str,
    location: str,
    api_url: str,
    auth_token: str = "",
    printers_count: int = 0,
) -> dict[str, Any]:
    """Registriert einen neuen Standortknoten im Multi-Location Mesh."""
    clean_id = node_id.strip().upper()
    now_iso = datetime.now(timezone.utc).isoformat()
    record = {
        "node_id": clean_id,
        "name": name.strip(),
        "location": location.strip(),
        "api_url": api_url.strip(),
        "auth_token": auth_token.strip(),
        "printers_count": max(0, int(printers_count)),
        "status": "PENDING",  # bis zur ersten Antwort oder zum ersten Herzschlag
        "last_heartbeat": None,
        "latency_ms": None,
        "queue_depth": 0,
        "registered_at": now_iso,
    }
    _mesh_nodes[clean_id] = record
    _save_nodes()
    logger.info("[FarmMesh] Neuer Standortknoten registriert: %s (%s, %s)", clean_id, name, location)
    return {
        "simulated": False,
        "success": True,
        "node": _public_view(record),
        "message": f"Standortknoten '{name}' ({clean_id}) erfolgreich in das Farm-Mesh aufgenommen.",
    }


def list_peer_nodes() -> list[dict[str, Any]]:
    """Liefert alle aktuell verbundenen Standortknoten."""
    return [_public_view(node) for node in _mesh_nodes.values()]


def remove_peer_node(node_id: str) -> bool:
    """Entfernt einen Standortknoten aus dem Mesh-Verbund."""
    clean_id = node_id.strip().upper()
    if clean_id in _mesh_nodes:
        del _mesh_nodes[clean_id]
        _save_nodes()
        logger.info("[FarmMesh] Standortknoten '%s' aus Mesh entfernt.", clean_id)
        return True
    return False


def get_node_auth_token(node_id: str) -> str | None:
    """Das beim Registrieren hinterlegte Token eines Knotens; ``None``, wenn der Knoten unbekannt ist."""
    node = _mesh_nodes.get(node_id.strip().upper())
    return None if node is None else str(node.get("auth_token") or "")


def record_node_heartbeat(
    node_id: str,
    active_printers: int = 4,
    queue_depth: int = 0,
    latency_ms: float = 12.0,
) -> dict[str, Any]:
    """Aktualisiert den Lebenspuls und die aktuelle Auslastung eines Knotens.

    Unbekannte Knoten werden NICHT automatisch angelegt: Der Routen-Guard
    (farm_mesh_route.py — Herzschlag nur mit dem Registrierungs-Token) machte
    den früheren Auto-Registrierungs-Zweig unerreichbar, deshalb ist er
    entfernt (T8g-10).
    """
    clean_id = node_id.strip().upper()
    node = _mesh_nodes.get(clean_id)
    if node is None:
        return {"simulated": False, "success": False, "node_id": clean_id, "reason": "unbekannter Knoten"}
    node["last_heartbeat"] = datetime.now(timezone.utc).isoformat()
    node["status"] = "ONLINE"
    node["printers_count"] = max(0, int(active_printers))
    node["queue_depth"] = max(0, int(queue_depth))
    node["latency_ms"] = round(float(latency_ms), 1)

    return {
        "simulated": False,
        "success": True,
        "node_id": clean_id,
        "status": "ONLINE",
        "acknowledged_at": node["last_heartbeat"],
    }


def _effective_status(node: dict[str, Any], now: datetime | None = None) -> str:
    """Liest den Status mit Verfall (T8g-10): Ohne frischen Herzschlag gilt der Knoten als ``STALE``."""
    if now is None:
        now = datetime.now(timezone.utc)
    raw = str(node.get("last_heartbeat") or "")
    try:
        last = datetime.fromisoformat(raw)
    except ValueError:
        # Kein (lesbarer) Herzschlag — vom Verfall ausgenommen; der Lokalknoten
        # führt dieses Feld gar nicht.
        return str(node.get("status", "ONLINE"))
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    if now - last >= NODE_STALE_AFTER:
        return "STALE"
    return str(node.get("status", "ONLINE"))


def get_mesh_aggregated_overview(local_load: dict[str, int] | None = None) -> dict[str, Any]:
    """Berechnet die aggregierten Telemetriedaten des gesamten Standort-Clusters.

    ``local_load`` kommt aus :func:`get_local_load`; ohne Angabe zählt der eigene Standort mit null.

    Die Antwort enthält die ``_public_view``-Fassung der Knoten: Tokens
    (``auth_token``) verlassen den Dienst über keine Leseschnittstelle
    (T8g-01) — die Übersicht sagt stattdessen per ``has_auth_token``, ob ein
    Token hinterlegt ist.
    """
    now = datetime.now(timezone.utc)
    remote_views = []
    stale_count = 0
    for node in _mesh_nodes.values():
        view = _public_view(node)
        status = _effective_status(node, now)
        view["status"] = status
        if status == "STALE":
            stale_count += 1
        remote_views.append(view)

    local_view = {**LOCAL_NODE, **(local_load or {})}
    all_nodes = [dict(local_view, status="ONLINE")] + remote_views
    total_printers = sum(n.get("printers_count", 0) for n in all_nodes)
    total_queue_jobs = sum(n.get("queue_depth", 0) for n in all_nodes)
    online_count = sum(1 for n in all_nodes if n.get("status", "ONLINE") == "ONLINE")

    return {
        "simulated": False,
        "mesh_health": "HEALTHY" if online_count == len(all_nodes) else "DEGRADED",
        "total_locations_count": len(all_nodes),
        "online_nodes_count": online_count,
        "stale_nodes_count": stale_count,
        "total_cluster_printers": total_printers,
        "total_cluster_queue_jobs": total_queue_jobs,
        "local_node": local_view,
        "remote_nodes": remote_views,
        "timestamp": now.isoformat(),
    }


def route_job_across_mesh(
    job_name: str,
    material: str = "PLA",
    required_grams: float = 50.0,
    local_farm_busy: bool = True,
) -> dict[str, Any]:
    """Empfiehlt den Standort für einen Auftrag. Übertragen wird nichts (``transferred`` ist immer ``False``)."""
    base = {
        "simulated": False,
        "transferred": False,
        "job_name": job_name,
        "material": material,
        "required_grams": required_grams,
    }
    online = [n for n in _mesh_nodes.values() if _effective_status(n) == "ONLINE" and n.get("printers_count", 0) > 0]
    if not local_farm_busy or not online:
        return {
            **base,
            "routed_target": "LOCAL",
            "target_node_id": LOCAL_NODE["node_id"],
            "target_node_name": LOCAL_NODE["name"],
            "reason": "Eigener Standort hat Kapazität."
            if not local_farm_busy
            else "Kein anderer Standort mit Drucker ist erreichbar.",
        }

    best_peer = min(online, key=lambda n: n.get("queue_depth", 0) / n["printers_count"])
    return {
        **base,
        "routed_target": "REMOTE",
        "target_node_id": best_peer["node_id"],
        "target_node_name": best_peer["name"],
        "target_location": best_peer["location"],
        "target_api_url": best_peer["api_url"],
        "reason": f"Kürzeste Wartezeit: {best_peer['queue_depth']} wartende Aufträge auf "
        f"{best_peer['printers_count']} Druckern. Die Druckdatei bitte dort einreihen.",
    }


try:
    load_nodes()
except Exception as exc:  # noqa: BLE001 — eine kaputte Datei darf den Start nicht verhindern
    logger.error("[FarmMesh] Standorte nicht geladen: %s", exc)
