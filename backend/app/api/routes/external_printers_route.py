"""API-Endpunkte für externe Drucker (Moonraker/Klipper & PrusaLink) (E2)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.permissions import Permission
from backend.app.services.printer_backends import registry
from backend.app.utils.upload_limits import read_upload_limited

router = APIRouter(prefix="/external-printers", tags=["external-printers"])


class ExternalPrinterCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    backend_type: Literal["moonraker", "prusalink", "creality", "octoprint"]
    base_url: str = Field(..., min_length=1, max_length=300)
    api_key: str = Field("", max_length=300)


@router.get("")
async def list_external_printers(
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
) -> dict[str, Any]:
    printers = registry.list_external_printers()
    return {"printers": printers, "count": len(printers)}


@router.get("/fleet/statuses")
async def list_external_fleet_statuses(
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
) -> dict[str, Any]:
    """Live-Status aller externen Drucker (Klipper, Prusa, Creality, OctoPrint) in einem Abruf."""
    printers = await registry.fetch_fleet_statuses()
    return {"printers": printers, "count": len(printers)}


@router.post("/test")
async def test_external_printer_connection(
    body: ExternalPrinterCreate,
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CREATE),
) -> dict[str, Any]:
    """Testet Erreichbarkeit und Backend-Protokoll vor dem Speichern."""
    try:
        backend = registry.build_backend(
            {
                "id": "probe",
                "name": body.name,
                "backend_type": body.backend_type,
                "base_url": body.base_url,
                "api_key": body.api_key,
            }
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    status = await backend.get_status()
    return {
        "reachable": status.connected,
        "status": {
            **status.to_dict(),
            "camera_snapshot_url": backend.camera_snapshot_url(),
        },
    }


@router.post("")
async def create_external_printer(
    body: ExternalPrinterCreate,
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CREATE),
) -> dict[str, Any]:
    try:
        printer = registry.add_external_printer(
            name=body.name,
            backend_type=body.backend_type,
            base_url=body.base_url,
            api_key=body.api_key,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"printer": printer}


@router.delete("/{printer_id}")
async def delete_external_printer(
    printer_id: str,
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_DELETE),
) -> dict[str, Any]:
    if not registry.delete_external_printer(printer_id):
        raise HTTPException(404, "Externer Drucker nicht gefunden.")
    return {"deleted": True, "id": printer_id}


@router.get("/{printer_id}/status")
async def get_external_printer_status(
    printer_id: str,
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
) -> dict[str, Any]:
    entry = registry.get_external_printer_raw(printer_id)
    if entry is None:
        raise HTTPException(404, "Externer Drucker nicht gefunden.")
    backend = registry.build_backend(entry)
    status = await backend.get_status()
    return {
        **status.to_dict(),
        "camera_snapshot_url": backend.camera_snapshot_url(),
    }


_ALLOWED_PRINT_SUFFIXES = (".gcode", ".bgcode", ".gco", ".3mf")
_MAX_PRINT_UPLOAD_BYTES = 100 * 1024 * 1024


@router.post("/{printer_id}/print")
async def upload_and_start_external_print(
    printer_id: str,
    file: UploadFile = File(...),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
) -> dict[str, Any]:
    """Lädt G-Code/.bgcode auf den externen Drucker hoch und startet den Druck direkt."""
    entry = registry.get_external_printer_raw(printer_id)
    if entry is None:
        raise HTTPException(404, "Externer Drucker nicht gefunden.")
    safe_name = Path(str(file.filename or "job.gcode")).name
    if not safe_name.lower().endswith(_ALLOWED_PRINT_SUFFIXES):
        raise HTTPException(400, f"Dateiformat nicht unterstützt. Erlaubt: {', '.join(_ALLOWED_PRINT_SUFFIXES)}")
    content = await read_upload_limited(file, _MAX_PRINT_UPLOAD_BYTES)
    if not content:
        raise HTTPException(400, "Die hochgeladene Druckdatei ist leer.")
    backend = registry.build_backend(entry)
    ok = await backend.upload_and_start(safe_name, content)
    if not ok:
        raise HTTPException(502, f"Druckstart auf '{entry['name']}' fehlgeschlagen.")
    return {"success": True, "id": printer_id, "filename": safe_name}


@router.post("/{printer_id}/{action}")
async def control_external_printer(
    printer_id: str,
    action: Literal["pause", "resume", "stop"],
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_CONTROL),
) -> dict[str, Any]:
    entry = registry.get_external_printer_raw(printer_id)
    if entry is None:
        raise HTTPException(404, "Externer Drucker nicht gefunden.")
    backend = registry.build_backend(entry)
    ok = await getattr(backend, action)()
    if not ok:
        raise HTTPException(502, f"Aktion '{action}' am Drucker '{entry['name']}' fehlgeschlagen.")
    return {"success": True, "id": printer_id, "action": action}
