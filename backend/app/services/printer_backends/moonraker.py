"""Klipper / Moonraker Adapter über HTTP-JSON-API (E2)."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from backend.app.api.routes._url_safety import assert_safe_lan_service_url
from backend.app.services.printer_backends.base import BackendPrinterStatus, PrinterBackend

logger = logging.getLogger(__name__)

_STATE_MAP = {
    "printing": "RUNNING",
    "paused": "PAUSE",
    "complete": "FINISH",
    "standby": "IDLE",
    "ready": "IDLE",
    "cancelled": "IDLE",
    "error": "FAILED",
}


class MoonrakerBackend(PrinterBackend):
    """Spricht mit Klipper/Moonraker-Druckern (Voron, RatRig, Creality Klipper …)."""

    backend_type = "moonraker"

    def __init__(
        self,
        base_url: str,
        api_key: str = "",
        *,
        printer_id: str = "",
        name: str = "",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        clean = str(base_url or "").strip().rstrip("/")
        assert_safe_lan_service_url(clean, label="Moonraker URL")
        self.base_url = clean
        self.api_key = str(api_key or "").strip()
        self.printer_id = printer_id or clean
        self.name = name or "Moonraker"
        self._transport = transport

    def _headers(self) -> dict[str, str]:
        return {"X-Api-Key": self.api_key} if self.api_key else {}

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=httpx.Timeout(6.0, connect=2.0),
            headers=self._headers(),
            transport=self._transport,
            follow_redirects=False,
        )

    async def get_status(self) -> BackendPrinterStatus:
        url = f"{self.base_url}/printer/objects/query?print_stats&heater_bed&extruder&display_status"
        try:
            async with self._client() as client:
                resp = await client.get(url)
                resp.raise_for_status()
                status_data = (resp.json().get("result") or {}).get("status") or {}
        except (httpx.HTTPError, ValueError) as exc:
            logger.debug("Moonraker status fehlgeschlagen (%s): %s", self.base_url, exc)
            return BackendPrinterStatus(
                printer_id=self.printer_id,
                name=self.name,
                backend_type=self.backend_type,
                connected=False,
                state="OFFLINE",
                error=str(exc)[:200],
            )

        print_stats = status_data.get("print_stats") or {}
        heater_bed = status_data.get("heater_bed") or {}
        extruder = status_data.get("extruder") or {}
        display_status = status_data.get("display_status") or {}

        raw_state = str(print_stats.get("state") or "standby").lower()
        mapped_state = _STATE_MAP.get(raw_state, raw_state.upper())
        progress_raw = display_status.get("progress")
        progress_pct = round(float(progress_raw) * 100.0, 1) if isinstance(progress_raw, (int, float)) else 0.0

        return BackendPrinterStatus(
            printer_id=self.printer_id,
            name=self.name,
            backend_type=self.backend_type,
            connected=True,
            state=mapped_state,
            progress=progress_pct,
            bed_temp=heater_bed.get("temperature"),
            nozzle_temp=extruder.get("temperature"),
            current_file=print_stats.get("filename") or None,
        )

    async def _post_action(self, path: str) -> bool:
        try:
            async with self._client() as client:
                resp = await client.post(f"{self.base_url}{path}")
                return 200 <= resp.status_code < 300
        except httpx.HTTPError as exc:
            logger.warning("Moonraker Aktion %s fehlgeschlagen: %s", path, exc)
            return False

    async def pause(self) -> bool:
        return await self._post_action("/printer/print/pause")

    async def resume(self) -> bool:
        return await self._post_action("/printer/print/resume")

    async def stop(self) -> bool:
        return await self._post_action("/printer/print/cancel")

    async def list_files(self) -> list[dict[str, Any]]:
        try:
            async with self._client() as client:
                resp = await client.get(f"{self.base_url}/server/files/list?root=gcodes")
                resp.raise_for_status()
                items = resp.json().get("result") or []
                return [
                    {"name": item.get("path"), "size": item.get("size"), "modified": item.get("modified")}
                    for item in items
                    if isinstance(item, dict)
                ]
        except (httpx.HTTPError, ValueError) as exc:
            logger.debug("Moonraker Dateiliste fehlgeschlagen: %s", exc)
            return []

    def camera_snapshot_url(self) -> str | None:
        return f"{self.base_url}/webcam/?action=snapshot"

    async def upload_and_start(self, filename: str, content: bytes) -> bool:
        from pathlib import Path

        safe_name = Path(filename or "job.gcode").name
        try:
            async with self._client() as client:
                resp = await client.post(
                    f"{self.base_url}/server/files/upload",
                    files={"file": (safe_name, content, "application/octet-stream")},
                    data={"print": "true"},
                )
                return 200 <= resp.status_code < 300
        except httpx.HTTPError as exc:
            logger.warning("Moonraker Upload+Start fehlgeschlagen: %s", exc)
            return False
