"""API-Endpunkte für die schnelle zweistufige Edge-Vision-Prüfung (P1)."""

from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, Query, UploadFile

from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.permissions import Permission
from backend.app.services import edge_vision_pipeline
from backend.app.utils.upload_limits import MAX_IMAGE_UPLOAD_BYTES, read_upload_limited

router = APIRouter(prefix="/error-help/edge", tags=["edge-vision"])


@router.get("/status")
async def edge_vision_status(
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
):
    """Meldet Verfügbarkeit von OpenCV, onnxruntime und lokalem ONNX-Modell."""
    return edge_vision_pipeline.get_edge_status()


@router.post("/screen")
async def edge_vision_screen(
    file: UploadFile = File(...),
    threshold: float = Query(edge_vision_pipeline.DEFAULT_THRESHOLD, ge=0.0, le=1.0),
    escalate: bool = Query(False),
    force_vlm: bool = Query(False),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
):
    """Führt Stufe-1-Edge-Screening auf einem Bild aus und eskaliert optional ans VLM."""
    image_bytes = await read_upload_limited(file, MAX_IMAGE_UPLOAD_BYTES)
    if not image_bytes:
        raise HTTPException(400, "Das hochgeladene Bild ist leer.")
    try:
        return await edge_vision_pipeline.screen_and_classify(
            image_bytes,
            threshold=threshold,
            escalate_to_vlm=escalate,
            force_vlm=force_vlm,
        )
    except Exception as exc:  # noqa: BLE001 — verständliche Fehlermeldung für VLM/Bildfehler
        raise HTTPException(502, f"Edge-Vision-Prüfung fehlgeschlagen: {exc}") from exc
