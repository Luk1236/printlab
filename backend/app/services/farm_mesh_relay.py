"""Multi-Location Farm Mesh & P2P-Relay für dezentrale Druckfarmen (Phase 25).

Ermöglicht die standortübergreifende Vernetzung mehrerer Druckwerkstätten
(z.B. München, Stuttgart, Berlin) in einem gemeinsamen Leitstand inklusive
dynamischem Cross-Location Job-Routing bei lokaler Farm-Überlastung.

Hinweis (T8g-16): dieser Dienst ist eine Simulation mit hart kodierten Werten
(fixierter Lokalknoten, fabrizierte Latenzen, „Routing" als Empfehlungstext).
Gesendet wird nichts; die Endpunkte markieren ihre Antworten deshalb mit
``simulated: true`` (siehe farm_mesh_route.py), bis eine echte Mesh-Pflege
dahinter steht.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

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
    "location": "München HQ",
    "api_url": "http://localhost:8000",
    "role": "LEADER",
    "active": True,
}

# Verbundene Peer-Knoten im Mesh
_mesh_nodes: dict[str, dict[str, Any]] = {}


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
    printers_count: int = 4,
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
        "printers_count": max(1, int(printers_count)),
        "status": "ONLINE",
        "last_heartbeat": now_iso,
        "latency_ms": 15.0,
        "queue_depth": 0,
        "registered_at": now_iso,
    }
    _mesh_nodes[clean_id] = record
    logger.info("[FarmMesh] Neuer Standortknoten registriert: %s (%s, %s)", clean_id, name, location)
    return {
        "simulated": True,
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
        return {"simulated": True, "success": False, "node_id": clean_id, "reason": "unbekannter Knoten"}
    node["last_heartbeat"] = datetime.now(timezone.utc).isoformat()
    node["status"] = "ONLINE"
    node["printers_count"] = max(0, int(active_printers))
    node["queue_depth"] = max(0, int(queue_depth))
    node["latency_ms"] = round(float(latency_ms), 1)

    return {
        "simulated": True,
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


def get_mesh_aggregated_overview() -> dict[str, Any]:
    """Berechnet die aggregierten Telemetriedaten des gesamten Standort-Clusters.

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

    all_nodes = [dict(LOCAL_NODE, status="ONLINE")] + remote_views
    total_printers = sum(n.get("printers_count", 2) for n in all_nodes)
    total_queue_jobs = sum(n.get("queue_depth", 0) for n in all_nodes)
    online_count = sum(1 for n in all_nodes if n.get("status", "ONLINE") == "ONLINE")

    return {
        "simulated": True,
        "mesh_health": "HEALTHY" if online_count == len(all_nodes) else "DEGRADED",
        "total_locations_count": len(all_nodes),
        "online_nodes_count": online_count,
        "stale_nodes_count": stale_count,
        "total_cluster_printers": total_printers,
        "total_cluster_queue_jobs": total_queue_jobs,
        "local_node": dict(LOCAL_NODE),
        "remote_nodes": remote_views,
        "timestamp": now.isoformat(),
    }


def route_job_across_mesh(
    job_name: str,
    material: str = "PLA",
    required_grams: float = 50.0,
    local_farm_busy: bool = True,
) -> dict[str, Any]:
    """Wählt den optimalen Standort im Mesh zur Fertigung des Druckauftrags aus (Simulation, T8g-16)."""
    if not local_farm_busy or not _mesh_nodes:
        return {
            "simulated": True,
            "routed_target": "LOCAL",
            "target_node_id": LOCAL_NODE["node_id"],
            "target_node_name": LOCAL_NODE["name"],
            "reason": "Lokale Druckerfarm verfügt über ausreichende Kapazität.",
            "job_name": job_name,
            "material": material,
        }

    # Besten Remote-Knoten nach geringster Warteschlangentiefe auswählen
    best_peer = min(_mesh_nodes.values(), key=lambda n: n.get("queue_depth", 999))
    logger.info(
        "[FarmMesh] Auftrag '%s' (%s, %.1fg) an Remote-Standort '%s' geroutet (Queue=%d).",
        job_name,
        material,
        required_grams,
        best_peer["name"],
        best_peer["queue_depth"],
    )

    return {
        "simulated": True,
        "routed_target": "REMOTE",
        "target_node_id": best_peer["node_id"],
        "target_node_name": best_peer["name"],
        "target_location": best_peer["location"],
        "target_api_url": best_peer["api_url"],
        "reason": f"Lokale Farm ausgelastet. Automatische Weiterleitung an Partner-Standort mit geringster Warteschlange ({best_peer['queue_depth']} Jobs).",
        "job_name": job_name,
        "material": material,
        "required_grams": required_grams,
    }
