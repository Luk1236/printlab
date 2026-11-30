"""Creality HTTP/Moonraker Adapter (K1, K1C, K1 Max, K2 Plus, Ender-3 V3 KE)."""

from __future__ import annotations

from backend.app.services.printer_backends.moonraker import MoonrakerBackend


class CrealityBackend(MoonrakerBackend):
    """Spricht mit Creality-OS / Klipper-Druckern (Port 4408/7125, Moonraker-kompatibel)."""

    backend_type = "creality"

    def __init__(
        self,
        base_url: str,
        api_key: str = "",
        *,
        printer_id: str = "",
        name: str = "",
        transport=None,
    ) -> None:
        super().__init__(
            base_url,
            api_key,
            printer_id=printer_id,
            name=name or "Creality",
            transport=transport,
        )
