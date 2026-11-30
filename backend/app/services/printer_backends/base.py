"""Abstrakte Druckerschnittstelle & Statusmodell für gemischte Farmen (E2)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from typing import Any


@dataclass
class BackendPrinterStatus:
    """Einheitlicher Live-Status über verschiedene Drucker-Protokolle hinweg."""

    printer_id: str
    name: str
    backend_type: str
    connected: bool
    state: str = "OFFLINE"
    progress: float = 0.0
    bed_temp: float | None = None
    nozzle_temp: float | None = None
    current_file: str | None = None
    remaining_seconds: int | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class PrinterBackend(ABC):
    """Gemeinsames Interface für Bambu, Moonraker/Klipper und PrusaLink."""

    backend_type: str = "generic"

    @abstractmethod
    async def get_status(self) -> BackendPrinterStatus:
        """Aktuellen Druckerzustand und Temperaturen abrufen."""

    @abstractmethod
    async def pause(self) -> bool:
        """Laufenden Druck pausieren."""

    @abstractmethod
    async def resume(self) -> bool:
        """Pausierten Druck fortsetzen."""

    @abstractmethod
    async def stop(self) -> bool:
        """Laufenden Druck abbrechen."""

    @abstractmethod
    async def list_files(self) -> list[dict[str, Any]]:
        """Auf dem Gerät verfügbare Druckdateien auflisten."""

    @abstractmethod
    def camera_snapshot_url(self) -> str | None:
        """Optionale URL eines Kamera-Standbildes liefern."""

    async def upload_and_start(self, filename: str, content: bytes) -> bool:
        """Lädt eine G-Code-/Druckdatei hoch und startet den Druck auf dem Gerät."""
        return False
