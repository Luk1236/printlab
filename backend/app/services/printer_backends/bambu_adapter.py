"""Dünner Adapter für bestehende Bambu-Lab-Clients auf ``PrinterBackend`` (E2)."""

from __future__ import annotations

from typing import Any

from backend.app.services.printer_backends.base import BackendPrinterStatus, PrinterBackend


class BambuPrinterBackend(PrinterBackend):
    """Bildet einen PrintLab-Bambu-Client auf das einheitliche Backend-Protokoll ab."""

    backend_type = "bambu"

    def __init__(self, printer_id: int, name: str, manager: Any) -> None:
        self.printer_id = printer_id
        self.name = name
        self._manager = manager

    async def get_status(self) -> BackendPrinterStatus:
        client = self._manager.get_client(self.printer_id)
        if client is None or not getattr(client, "state", None):
            return BackendPrinterStatus(
                printer_id=str(self.printer_id),
                name=self.name,
                backend_type=self.backend_type,
                connected=False,
                state="OFFLINE",
            )
        st = client.state
        temps = getattr(st, "temperatures", {}) or {}
        remaining_min = getattr(st, "remaining_time", None)
        return BackendPrinterStatus(
            printer_id=str(self.printer_id),
            name=self.name,
            backend_type=self.backend_type,
            connected=bool(getattr(st, "connected", False)),
            state=str(getattr(st, "state", "IDLE") or "IDLE"),
            progress=float(getattr(st, "progress", 0.0) or 0.0),
            bed_temp=temps.get("bed"),
            nozzle_temp=temps.get("nozzle"),
            current_file=getattr(st, "subtask_name", None),
            remaining_seconds=int(remaining_min) * 60 if isinstance(remaining_min, (int, float)) else None,
        )

    async def pause(self) -> bool:
        return bool(self._manager.pause_print(self.printer_id))

    async def resume(self) -> bool:
        return bool(self._manager.resume_print(self.printer_id))

    async def stop(self) -> bool:
        return bool(self._manager.stop_print(self.printer_id))

    async def list_files(self) -> list[dict[str, Any]]:
        return []

    def camera_snapshot_url(self) -> str | None:
        return f"/api/v1/printers/{self.printer_id}/camera/snapshot"
