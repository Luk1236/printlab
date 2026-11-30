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


@router.post("/screen-printer/{printer_id}")
async def edge_vision_screen_printer(
    printer_id: int,
    threshold: float = Query(edge_vision_pipeline.DEFAULT_THRESHOLD, ge=0.0, le=1.0),
    escalate: bool = Query(False),
    _=RequirePermissionIfAuthEnabled(Permission.CAMERA_VIEW),
):
    """Holt ein Live-Kamerabild des Druckers und prüft es in < 1s inkl. Annotierungs-Vorschau."""
    from backend.app.services.obico_detection import capture_frame_for_printer

    frame = await capture_frame_for_printer(printer_id)
    if not frame:
        raise HTTPException(503, f"Kein Kamerabild für Drucker #{printer_id} verfügbar.")
    return await edge_vision_pipeline.screen_and_classify(
        frame,
        threshold=threshold,
        escalate_to_vlm=escalate,
        include_debug_image=True,
    )


@router.post("/model")
async def upload_edge_onnx_model(
    file: UploadFile = File(...),
    _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
):
    """Lädt ein leichtgewichtiges ONNX-Modell (z. B. YOLOv8-Spaghetti) für < 1s Erkennung hoch."""
    filename = str(file.filename or "").lower()
    if filename and not filename.endswith(".onnx"):
        raise HTTPException(400, "Bitte eine .onnx-Modelldatei hochladen.")
    model_bytes = await read_upload_limited(file, edge_vision_pipeline.MAX_ONNX_MODEL_BYTES)
    try:
        return edge_vision_pipeline.save_onnx_model(model_bytes)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.delete("/model")
async def delete_edge_onnx_model(
    _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
):
    """Entfernt das hochgeladene ONNX-Modell und fällt zurück auf OpenCV."""
    deleted = edge_vision_pipeline.delete_onnx_model()
    return {"deleted": deleted, **edge_vision_pipeline.get_edge_status()}
