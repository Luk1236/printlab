"""PrusaLink HTTP-API-Adapter (MK4, Core One, XL, Mini) (E2)."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from backend.app.api.routes._url_safety import assert_safe_lan_service_url
from backend.app.services.printer_backends.base import BackendPrinterStatus, PrinterBackend

logger = logging.getLogger(__name__)

_STATE_MAP = {
    "PRINTING": "RUNNING",
    "PAUSED": "PAUSE",
    "FINISHED": "FINISH",
    "IDLE": "IDLE",
    "READY": "IDLE",
    "ERROR": "FAILED",
    "ATTENTION": "PAUSE",
}


class PrusaLinkBackend(PrinterBackend):
    """Spricht mit PrusaLink v1 (REST-API)."""

    backend_type = "prusalink"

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
        assert_safe_lan_service_url(clean, label="PrusaLink URL")
        self.base_url = clean
        self.api_key = str(api_key or "").strip()
        self.printer_id = printer_id or clean
        self.name = name or "PrusaLink"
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
                resp = await client.get(f"{self.base_url}/api/v1/status")
                resp.raise_for_status()
                payload = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.debug("PrusaLink status fehlgeschlagen (%s): %s", self.base_url, exc)
            return BackendPrinterStatus(
                printer_id=self.printer_id,
                name=self.name,
                backend_type=self.backend_type,
                connected=False,
                state="OFFLINE",
                error=str(exc)[:200],
            )

        printer = payload.get("printer") or {}
        job = payload.get("job") or {}
        raw_state = str(printer.get("state") or "IDLE").upper()
        mapped_state = _STATE_MAP.get(raw_state, raw_state)
        file_obj = job.get("file") or {}
        return BackendPrinterStatus(
            printer_id=self.printer_id,
            name=self.name,
            backend_type=self.backend_type,
            connected=True,
            state=mapped_state,
            progress=float(job.get("progress") or 0.0),
            bed_temp=printer.get("temp_bed"),
            nozzle_temp=printer.get("temp_nozzle"),
            current_file=file_obj.get("display_name") or file_obj.get("name"),
            remaining_seconds=job.get("time_remaining"),
        )

    async def _current_job_id(self, client: httpx.AsyncClient) -> int | None:
        resp = await client.get(f"{self.base_url}/api/v1/job")
        if resp.status_code != 200:
            return None
        data = resp.json()
        job_id = data.get("id")
        return int(job_id) if isinstance(job_id, int) else None

    async def pause(self) -> bool:
        try:
            async with self._client() as client:
                job_id = await self._current_job_id(client)
                if job_id is None:
                    return False
                resp = await client.put(f"{self.base_url}/api/v1/job/{job_id}/pause")
                return 200 <= resp.status_code < 300
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("PrusaLink Pause fehlgeschlagen: %s", exc)
            return False

    async def resume(self) -> bool:
        try:
            async with self._client() as client:
                job_id = await self._current_job_id(client)
                if job_id is None:
                    return False
                resp = await client.put(f"{self.base_url}/api/v1/job/{job_id}/resume")
                return 200 <= resp.status_code < 300
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("PrusaLink Resume fehlgeschlagen: %s", exc)
            return False

    async def stop(self) -> bool:
        try:
            async with self._client() as client:
                job_id = await self._current_job_id(client)
                if job_id is None:
                    return False
                resp = await client.delete(f"{self.base_url}/api/v1/job/{job_id}")
                return 200 <= resp.status_code < 300
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("PrusaLink Stop fehlgeschlagen: %s", exc)
            return False

    async def list_files(self) -> list[dict[str, Any]]:
        try:
            async with self._client() as client:
                resp = await client.get(f"{self.base_url}/api/v1/files/local")
                resp.raise_for_status()
                data = resp.json()
                children = data.get("children") if isinstance(data, dict) else []
                return [
                    {"name": item.get("name"), "size": item.get("size"), "modified": item.get("m_timestamp")}
                    for item in (children or [])
                    if isinstance(item, dict)
                ]
        except (httpx.HTTPError, ValueError) as exc:
            logger.debug("PrusaLink Dateiliste fehlgeschlagen: %s", exc)
            return []

    def camera_snapshot_url(self) -> str | None:
        return f"{self.base_url}/api/v1/cameras/snap"

    async def upload_and_start(self, filename: str, content: bytes) -> bool:
        from pathlib import Path
        from urllib.parse import quote

        safe_name = Path(filename or "job.bgcode").name
        try:
            async with self._client() as client:
                resp = await client.put(
                    f"{self.base_url}/api/v1/files/local/{quote(safe_name)}",
                    content=content,
                    headers={"Content-Type": "application/octet-stream", "Print-After-Upload": "?1"},
                )
                return 200 <= resp.status_code < 300
        except httpx.HTTPError as exc:
            logger.warning("PrusaLink Upload+Start fehlgeschlagen: %s", exc)
            return False
