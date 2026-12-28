"""Auto-Slice: ein Modell auf einen Drucker legen, PrintLab slict es und reiht den Druck ein.

Vorbild ist „Gwaith auto-slice“ aus Mirdain Forward, hier aber ganz lokal: Die Profile kommen vom letzten Slicen für
dasselbe Druckermodell, eine optionale Notiz („trägt 3 kg“) passt sie über den Slice-Berater an, und der fertige
Druck landet mit „Start per Klick“ in der Warteschlange. Gedruckt wird nie von allein.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models.library import LibraryFile
from backend.app.services import assistant_llm, slice_advisor
from backend.app.services.build_plates import build_plates
from backend.app.services.plate_type import SLICE_REQUEST_KEY

logger = logging.getLogger(__name__)

AUTO_SLICE_KEY = "auto_slice"
# So weit zurück wird nach dem letzten Slicen für ein Druckermodell gesucht.
SEARCH_LIMIT = 300
# Diese Teile der gespeicherten Anfrage gehören zur alten Datei und gelten für ein neues Modell nicht.
_FILE_SPECIFIC = ("plate", "design_overrides", "use_embedded_settings")
# Vorlieben, die nur aus den Worten der Notiz kommen dürfen. Beim Slice-Berater klickt man jeden Vorschlag selbst an,
# hier wird ohne Klick geslict; LFM3 riet im Test „schnell“ zu einem Akkuschrauber-Halter (→ 0,28-mm-Schichten).
_ONLY_FROM_WORDS = ("fast", "visible", "precise")


def _reusable(metadata: dict) -> dict | None:
    """Die Profile, mit denen diese Datei gesliced wurde, oder ``None``.

    Bei einem Auto-Slice zählt die Ausgangsanfrage, nicht die vom Berater angepasste: Sonst erbte das nächste Teil
    z. B. die fünf Wände des vorigen Wandhalters.
    """
    earlier = metadata.get(AUTO_SLICE_KEY)
    if isinstance(earlier, dict) and isinstance(earlier.get("base_request"), dict):
        return earlier["base_request"]
    saved = metadata.get(SLICE_REQUEST_KEY)
    if not isinstance(saved, dict) or saved.get("use_embedded_settings") or metadata.get("used_embedded_settings"):
        return None
    if not (saved.get("printer_preset") or saved.get("printer_preset_id")):
        return None
    return saved


def clean_base(saved: dict) -> dict:
    """Gespeicherte Anfrage ohne dateibezogene Teile; die Platte als Profiländerung bleibt (sie liegt ja noch)."""
    base = {key: value for key, value in saved.items() if key not in _FILE_SPECIFIC}
    # Eine inzwischen gelöschte eigene Platte ließe das Slicen scheitern; ihr Grundtyp steht weiter in bed_type.
    if build_plates.get(base.get("build_plate_id")) is None:
        base.pop("build_plate_id", None)
    return base


async def find_base_request(db: AsyncSession, model: str | None, *, owner_id: int | None = None) -> dict | None:
    """Die Profile vom letzten Slicen für dieses Druckermodell (neueste Datei zuerst).

    ``owner_id`` beschränkt die Suche auf Dateien dieses Benutzers (wer nicht alle Bibliotheksdateien sehen darf).
    """
    from backend.app.api.routes.library_variants import normalize_model_name

    wanted = normalize_model_name(model)
    if not wanted:
        return None
    query = LibraryFile.active().where(LibraryFile.file_metadata.is_not(None))
    if owner_id is not None:
        query = query.where(LibraryFile.created_by_id == owner_id)
    query = query.order_by(LibraryFile.created_at.desc(), LibraryFile.id.desc()).limit(SEARCH_LIMIT)
    for row in (await db.execute(query)).scalars():
        metadata = row.file_metadata if isinstance(row.file_metadata, dict) else {}
        if normalize_model_name(metadata.get("sliced_for_model")) != wanted:
            continue
        saved = _reusable(metadata)
        if saved:
            return clean_base(saved)
    return None


async def classify(notes: str, config: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """Anforderungen aus der Notiz: Stichwörter, dazu das Sprachmodell, wenn es eingeschaltet und frei ist.

    Gibt die Anforderungen und den Stand des Modells zurück (``none``, ``off``, ``busy``, ``failed``, ``used``).
    """
    if not notes.strip():
        return {}, "none"
    keywords = slice_advisor.detect_traits(notes)
    if not config.get("enabled"):
        return slice_advisor.resolve_traits(keywords, None), "off"
    if assistant_llm.LOCK.locked():
        return slice_advisor.resolve_traits(keywords, None), "busy"
    short = {**config, "max_tokens": 200, "timeout_seconds": min(int(config.get("timeout_seconds") or 60), 60)}
    model = None
    async with assistant_llm.LOCK:
        try:
            model = slice_advisor.parse_model_traits(
                await assistant_llm.chat(short, slice_advisor.model_messages(notes))
            )
        except assistant_llm.AssistantError as exc:
            logger.info("Auto-Slice ohne Modell: %s", exc)
    if model is not None:
        model = {key: value for key, value in model.items() if key not in _ONLY_FROM_WORDS}
        if keywords.get("load_guessed") and "load" in model:
            # „Halter“ allein lässt die Stichwörter auf „leicht“ raten; der Berater fragt dann nach. Hier gibt es keine
            # Rückfrage, also gilt die Einschätzung des Modells.
            keywords = {key: value for key, value in keywords.items() if key not in ("load", "load_guessed")}
    return slice_advisor.resolve_traits(keywords, model), "failed" if model is None else "used"


def advised_request(
    base: dict,
    traits: dict[str, Any],
    preset_values: dict[str, Any] | None,
    *,
    nozzle: float = slice_advisor.DEFAULT_NOZZLE,
    lang: str = "de",
) -> tuple[dict, dict[str, Any]]:
    """Slice-Anfrage mit den Vorschlägen des Beraters und die Vorschläge selbst.

    ``preset_values`` sind die aufgelösten Werte des Prozessprofils. Fehlen sie, gelten nur Vorschläge zu Werten, die
    die gespeicherten Änderungen kennen: Sonst könnte „mindestens 3 Wände“ ein Profil mit 4 Wänden verschlechtern.
    """
    overrides = dict(base.get("process_overrides") or {})
    current = {**(preset_values or {}), **overrides}
    advice = slice_advisor.build_advice(traits, current, nozzle=nozzle, lang=lang) if traits else None
    applied = []
    for item in (advice or {}).get("settings", []):
        if preset_values is None and item["key"] not in overrides:
            continue
        overrides[item["key"]] = item["serialized"]
        applied.append(item)
    request = {**base}
    if overrides:
        request["process_overrides"] = overrides
    summary = {
        "traits": (advice or {}).get("traits", []),
        "settings": [{k: item[k] for k in ("key", "label", "current", "serialized")} for item in applied],
    }
    return request, summary


def nozzle_of(printer_values: dict[str, Any] | None) -> float:
    """Düsendurchmesser aus dem Druckerprofil, sonst 0,4 mm."""
    raw = (printer_values or {}).get("nozzle_diameter")
    if isinstance(raw, list):
        raw = raw[0] if raw else None
    try:
        value = float(str(raw))
    except (TypeError, ValueError):
        return slice_advisor.DEFAULT_NOZZLE
    return value if 0.1 <= value <= 2.0 else slice_advisor.DEFAULT_NOZZLE


async def printer_by_id(db: AsyncSession, printer_id: int):
    from backend.app.models.printer import Printer

    return (await db.execute(select(Printer).where(Printer.id == printer_id))).scalar_one_or_none()
