"""API-Endpunkte für die schnelle zweistufige Edge-Vision-Prüfung (P1)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.permissions import Permission
from backend.app.services import edge_vision_history, edge_vision_pipeline, local_ai_watch
from backend.app.utils.upload_limits import MAX_IMAGE_UPLOAD_BYTES, read_upload_limited

router = APIRouter(prefix="/error-help/edge", tags=["edge-vision"])


class EdgeModelInstallRequest(BaseModel):
    url: str = Field(..., min_length=8, max_length=600)
    expected_sha256: str | None = Field(default=None, max_length=64)


class EdgeAlertFeedbackRequest(BaseModel):
    feedback: Literal["true_positive", "false_positive"] | None = None
    note: str = Field(default="", max_length=200)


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
    result = await edge_vision_pipeline.screen_and_classify(
        frame,
        threshold=threshold,
        escalate_to_vlm=escalate,
        include_debug_image=True,
    )
    stage1 = result.get("stage1") or {}
    score = float(stage1.get("chaos_score") or stage1.get("confidence") or 0.0)
    alert_entry = await edge_vision_history.record_edge_alert_async(
        printer_id,
        confidence=score,
        threshold=threshold,
        is_failure=bool(result.get("is_failure")),
        engine=str(stage1.get("stage1_engine") or "opencv"),
        pattern_id=(result.get("vlm") or {}).get("pattern_id") if isinstance(result.get("vlm"), dict) else None,
        message=str(stage1.get("message") or ""),
        source="live_test",
        thumbnail_b64=stage1.get("debug_image_b64"),
        image_bytes=frame,
        duration_ms=result.get("duration_ms"),
    )
    return {**result, "event_id": alert_entry["event_id"]}


@router.get("/alerts")
async def edge_vision_alerts(
    limit: int = Query(12, ge=1, le=20),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
):
    """Liefert gespeicherte Edge-Vision-Schnappschüsse inkl. Feedback-Schwellenempfehlung."""
    current_threshold = float(local_ai_watch.load_config().get("edge_threshold", 0.65))
    return await edge_vision_history.list_edge_alerts_async(
        limit=limit,
        current_threshold=current_threshold,
    )


@router.post("/alerts/{event_id}/feedback")
async def edge_vision_alert_feedback(
    event_id: str,
    req: EdgeAlertFeedbackRequest,
    _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
):
    """Speichert Feedback (Echter Fehler / Fehlalarm) zu einem Edge-Vision-Schnappschuss."""
    updated = await edge_vision_history.set_edge_alert_feedback_async(
        event_id,
        req.feedback,
        req.note,
    )
    if updated is None:
        raise HTTPException(404, f"Edge-Vision-Eintrag '{event_id}' nicht gefunden.")
    current_threshold = float(local_ai_watch.load_config().get("edge_threshold", 0.65))
    snapshot = await edge_vision_history.list_edge_alerts_async(current_threshold=current_threshold)
    return {"alert": updated, "stats": snapshot["stats"]}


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


@router.get("/models/catalog")
async def list_edge_onnx_catalog(
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
):
    """Liefert den kuratierten ONNX-Modellkatalog für die Ein-Klick- oder URL-Installation."""
    return {"models": edge_vision_pipeline.get_onnx_model_catalog()}


@router.post("/model/install")
async def install_edge_onnx_model(
    req: EdgeModelInstallRequest,
    _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
):
    """Lädt ein ONNX-Spaghetti-Modell sicher über HTTPS (+ optional SHA-256) herunter und aktiviert es."""
    try:
        return await edge_vision_pipeline.install_onnx_model_from_url(
            req.url,
            expected_sha256=req.expected_sha256,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
