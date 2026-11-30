"""Persistierte Registry externer Nicht-Bambu-Drucker (Moonraker, PrusaLink) (E2)."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from backend.app.api.routes._url_safety import assert_safe_lan_service_url
from backend.app.core.config import settings
from backend.app.services.printer_backends.base import PrinterBackend
from backend.app.services.printer_backends.creality import CrealityBackend
from backend.app.services.printer_backends.moonraker import MoonrakerBackend
from backend.app.services.printer_backends.octoprint import OctoPrintBackend
from backend.app.services.printer_backends.prusalink import PrusaLinkBackend
from backend.app.services.secret_codec import decrypt_secret, encrypt_secret

logger = logging.getLogger(__name__)

_REGISTRY_FILE: Path = settings.base_dir / "external_printers.json"
SUPPORTED_BACKENDS = ("moonraker", "prusalink", "creality", "octoprint")


def _load_raw() -> list[dict[str, Any]]:
    try:
        data = json.loads(_REGISTRY_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        logger.warning("Externe Druckerliste %s nicht lesbar: %s", _REGISTRY_FILE.name, exc)
        return []
    if not isinstance(data, list):
        return []
    return [row for row in data if isinstance(row, dict)]


def _save_raw(rows: list[dict[str, Any]]) -> None:
    _REGISTRY_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = _REGISTRY_FILE.with_name(_REGISTRY_FILE.name + ".tmp")
    tmp.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(_REGISTRY_FILE)


def _public_view(row: dict[str, Any]) -> dict[str, Any]:
    stored_key = str(row.get("api_key") or "")
    has_key = bool(stored_key)
    return {
        "id": row["id"],
        "name": row["name"],
        "backend_type": row["backend_type"],
        "base_url": row["base_url"],
        "api_key_set": has_key,
        "api_key": "***" if has_key else "",
        "created_at": row.get("created_at"),
    }


def list_external_printers() -> list[dict[str, Any]]:
    """Liefert alle registrierten externen Drucker (API-Schlüssel maskiert)."""
    return [_public_view(r) for r in _load_raw()]


def get_external_printer_raw(printer_id: str) -> dict[str, Any] | None:
    """Liefert den internen Eintrag inkl. entschlüsseltem ``api_key``."""
    for row in _load_raw():
        if row.get("id") == printer_id:
            copy = dict(row)
            stored = str(copy.get("api_key") or "")
            if stored:
                try:
                    copy["api_key"] = decrypt_secret(stored)
                except ValueError as exc:
                    logger.warning("Externer Drucker %s: API-Schlüssel nicht entschlüsselbar: %s", printer_id, exc)
                    copy["api_key"] = ""
            return copy
    return None


def add_external_printer(
    *,
    name: str,
    backend_type: str,
    base_url: str,
    api_key: str = "",
) -> dict[str, Any]:
    """Registriert einen neuen Klipper/Moonraker- oder PrusaLink-Drucker."""
    kind = str(backend_type or "").strip().lower()
    if kind not in SUPPORTED_BACKENDS:
        raise ValueError(f"Unbekannter Backend-Typ: {backend_type}. Erlaubt: {', '.join(SUPPORTED_BACKENDS)}")
    clean_url = str(base_url or "").strip().rstrip("/")
    assert_safe_lan_service_url(clean_url, label="Drucker-URL")
    clean_name = str(name or "").strip()[:100]
    if not clean_name:
        raise ValueError("Druckername darf nicht leer sein.")

    clean_key = str(api_key or "").strip()
    encrypted_key = encrypt_secret(clean_key) if clean_key else ""
    entry = {
        "id": uuid.uuid4().hex[:12],
        "name": clean_name,
        "backend_type": kind,
        "base_url": clean_url,
        "api_key": encrypted_key,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    rows = _load_raw()
    rows.append(entry)
    _save_raw(rows)
    return _public_view(entry)


def delete_external_printer(printer_id: str) -> bool:
    """Entfernt einen registrierten externen Drucker."""
    rows = _load_raw()
    filtered = [r for r in rows if r.get("id") != printer_id]
    if len(filtered) == len(rows):
        return False
    _save_raw(filtered)
    return True


def build_backend(
    entry: dict[str, Any],
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> PrinterBackend:
    """Erstellt die passende ``PrinterBackend``-Instanz zu einem Registry-Eintrag."""
    kind = str(entry.get("backend_type") or "").lower()
    if kind == "moonraker":
        return MoonrakerBackend(
            entry["base_url"],
            entry.get("api_key", ""),
            printer_id=entry["id"],
            name=entry["name"],
            transport=transport,
        )
    if kind == "prusalink":
        return PrusaLinkBackend(
            entry["base_url"],
            entry.get("api_key", ""),
            printer_id=entry["id"],
            name=entry["name"],
            transport=transport,
        )
    if kind == "creality":
        return CrealityBackend(
            entry["base_url"],
            entry.get("api_key", ""),
            printer_id=entry["id"],
            name=entry["name"],
            transport=transport,
        )
    if kind == "octoprint":
        return OctoPrintBackend(
            entry["base_url"],
            entry.get("api_key", ""),
            printer_id=entry["id"],
            name=entry["name"],
            transport=transport,
        )
    raise ValueError(f"Nicht unterstütztes Drucker-Backend: {kind}")


async def _fetch_one_status(
    row: dict[str, Any],
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    raw = get_external_printer_raw(str(row.get("id") or "")) or row
    meta = _public_view(row)
    try:
        backend = build_backend(raw, transport=transport)
        status = await backend.get_status()
        return {
            **meta,
            **status.to_dict(),
            "camera_snapshot_url": backend.camera_snapshot_url(),
        }
    except Exception as exc:  # noqa: BLE001 — Ausfall eines Druckers darf nie die ganze Flotte blockieren
        logger.debug("Flottenstatus für %s fehlgeschlagen: %s", row.get("name"), exc)
        return {
            **meta,
            "connected": False,
            "state": "OFFLINE",
            "progress": 0.0,
            "bed_temp": None,
            "nozzle_temp": None,
            "current_file": None,
            "remaining_seconds": None,
            "error": str(exc)[:200],
            "camera_snapshot_url": None,
        }


async def fetch_fleet_statuses(
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[dict[str, Any]]:
    """Fragt alle registrierten externen Drucker parallel ab (isoliert pro Drucker)."""
    rows = _load_raw()
    if not rows:
        return []
    return list(await asyncio.gather(*(_fetch_one_status(row, transport=transport) for row in rows)))
