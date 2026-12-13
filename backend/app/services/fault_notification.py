"""Titel und Text einer Störungsmeldung in der eingestellten Meldungssprache."""

from __future__ import annotations

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.services import plate_type
from backend.app.services.hms_errors import translate_fault

logger = logging.getLogger(__name__)

# Wovon die Störung handelt, je Modul-Byte; dieselben Module wie ``mqtt_status_flow._HMS_MODULE_NAMES``. AMS-Namen sind
# in allen Sprachen gleich und fehlen hier.
_MODULES: dict[str, dict[int, str]] = {
    "de": {
        0x03: "Druck/Auftrag",
        0x05: "System",
        0x07: "AMS/Filament",
        0x08: "Werkzeugkopf",
        0x0C: "Kamera",
        0x1A: "Werkzeugwechsler",
        0x29: "Luftfilter",
    },
    "es": {
        0x03: "Impresión/Tarea",
        0x05: "Sistema",
        0x07: "AMS/Filamento",
        0x08: "Cabezal",
        0x0C: "Cámara",
        0x1A: "Cambiador de herramientas",
        0x29: "Filtro de aire",
    },
    "fr": {
        0x03: "Impression/Tâche",
        0x05: "Système",
        0x07: "AMS/Filament",
        0x08: "Tête d'outil",
        0x0C: "Caméra",
        0x1A: "Changeur d'outils",
        0x29: "Filtre à air",
    },
    "it": {
        0x03: "Stampa/Attività",
        0x05: "Sistema",
        0x07: "AMS/Filamento",
        0x08: "Testa di stampa",
        0x0C: "Camera",
        0x1A: "Cambio utensile",
        0x29: "Filtro dell'aria",
    },
    "ja": {
        0x03: "印刷/タスク",
        0x05: "システム",
        0x07: "AMS/フィラメント",
        0x08: "ツールヘッド",
        0x0C: "カメラ",
        0x1A: "ツールチェンジャー",
        0x29: "エアフィルター",
    },
    "zh-CN": {
        0x03: "打印/任务",
        0x05: "系统",
        0x07: "AMS/耗材",
        0x08: "工具头",
        0x0C: "摄像头",
        0x1A: "换刀器",
        0x29: "空气过滤器",
    },
}
_UNIVERSAL = {0x12: "AMS Lite", 0x18: "AMS-HT", 0x2A: "AMS 3H"}


def localized_title(module: int, language: str | None, english: str) -> str:
    names = _MODULES.get(language or "en")
    if names is None:
        return english
    return names.get(module) or _UNIVERSAL.get(module) or english


async def fault_texts(
    db: AsyncSession, printer_id: int, serial_number: str | None, state, error, english_title: str
) -> tuple[str, str]:
    """``(error_type, error_detail)`` für ``on_printer_error``. Bei falscher Druckplatte kommt dazu, was zu tun ist."""
    from backend.app.api.routes.settings import get_setting

    language = await get_setting(db, "notification_language") or "en"
    detail = translate_fault(error.full_code, (serial_number or "")[:3], language) or error.description
    if plate_type.is_plate_mismatch(error.full_code):
        try:
            detail = f"{detail}\n{await plate_type.note_mismatch(db, printer_id, state, language)}"
        except Exception as exc:  # der Zusatz darf die Störungsmeldung selbst nie verhindern
            logger.warning("Could not add the build plate hint for printer %s: %s", printer_id, exc)
    return localized_title(error.module, language, english_title), detail
