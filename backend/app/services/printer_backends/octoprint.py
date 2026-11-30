"""OctoPrint REST-API-Adapter (Marlin, ältere Creality/Anycubic/Sovol-Drucker)."""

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
    "pausing": "PAUSE",
    "finishing": "RUNNING",
    "operational": "IDLE",
    "ready": "IDLE",
    "error": "FAILED",
    "offline": "OFFLINE",
    "closed": "OFFLINE",
}


class OctoPrintBackend(PrinterBackend):
    """Spricht mit OctoPrint über die ``/api/printer``-, ``/api/job``- und ``/api/files``-Endpunkte."""

    backend_type = "octoprint"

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
        assert_safe_lan_service_url(clean, label="OctoPrint URL")
        self.base_url = clean
        self.api_key = str(api_key or "").strip()
        self.printer_id = printer_id or clean
        self.name = name or "OctoPrint"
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
        try:
            async with self._client() as client:
                job_resp = await client.get(f"{self.base_url}/api/job")
                job_resp.raise_for_status()
                job_data = job_resp.json()

                printer_data: dict[str, Any] = {}
                try:
                    printer_resp = await client.get(f"{self.base_url}/api/printer")
                    if 200 <= printer_resp.status_code < 300:
                        printer_data = printer_resp.json()
                except (httpx.HTTPError, ValueError):
                    printer_data = {}
        except (httpx.HTTPError, ValueError) as exc:
            logger.debug("OctoPrint status fehlgeschlagen (%s): %s", self.base_url, exc)
            return BackendPrinterStatus(
                printer_id=self.printer_id,
                name=self.name,
                backend_type=self.backend_type,
                connected=False,
                state="OFFLINE",
                error=str(exc)[:200],
            )

        raw_state = str(job_data.get("state") or (printer_data.get("state") or {}).get("text") or "Operational").lower()
        mapped_state = "IDLE"
        for key, value in _STATE_MAP.items():
            if key in raw_state:
                mapped_state = value
                break

        temps = printer_data.get("temperature") or {}
        bed = temps.get("bed") or {}
        tool0 = temps.get("tool0") or {}
        progress = job_data.get("progress") or {}
        job_info = job_data.get("job") or {}
        file_info = job_info.get("file") or {}

        completion = progress.get("completion")
        progress_pct = round(float(completion), 1) if isinstance(completion, (int, float)) else 0.0
        rem = progress.get("printTimeLeft")

        return BackendPrinterStatus(
            printer_id=self.printer_id,
            name=self.name,
            backend_type=self.backend_type,
            connected=mapped_state != "OFFLINE",
            state=mapped_state,
            progress=progress_pct,
            bed_temp=bed.get("actual"),
            nozzle_temp=tool0.get("actual"),
            current_file=file_info.get("display") or file_info.get("name"),
            remaining_seconds=int(rem) if isinstance(rem, (int, float)) else None,
        )

    async def _post_job(self, body: dict[str, Any]) -> bool:
        try:
            async with self._client() as client:
                resp = await client.post(f"{self.base_url}/api/job", json=body)
                return 200 <= resp.status_code < 300
        except httpx.HTTPError as exc:
            logger.warning("OctoPrint Job-Befehl %s fehlgeschlagen: %s", body, exc)
            return False

    async def pause(self) -> bool:
        return await self._post_job({"command": "pause", "action": "pause"})

    async def resume(self) -> bool:
        return await self._post_job({"command": "pause", "action": "resume"})

    async def stop(self) -> bool:
        return await self._post_job({"command": "cancel"})

    async def list_files(self) -> list[dict[str, Any]]:
        try:
            async with self._client() as client:
                resp = await client.get(f"{self.base_url}/api/files/local")
                resp.raise_for_status()
                files = resp.json().get("files") or []
                return [
                    {
                        "name": item.get("display") or item.get("name"),
                        "size": item.get("size"),
                        "modified": item.get("date"),
                    }
                    for item in files
                    if isinstance(item, dict)
                ]
        except (httpx.HTTPError, ValueError) as exc:
            logger.debug("OctoPrint Dateiliste fehlgeschlagen: %s", exc)
            return []

    def camera_snapshot_url(self) -> str | None:
        return f"{self.base_url}/webcam/?action=snapshot"

    async def upload_and_start(self, filename: str, content: bytes) -> bool:
        from pathlib import Path

        safe_name = Path(filename or "job.gcode").name
        try:
            async with self._client() as client:
                resp = await client.post(
                    f"{self.base_url}/api/files/local",
                    files={"file": (safe_name, content, "application/octet-stream")},
                    data={"select": "true", "print": "true"},
                )
                return 200 <= resp.status_code < 300
        except httpx.HTTPError as exc:
            logger.warning("OctoPrint Upload+Start fehlgeschlagen: %s", exc)
            return False
