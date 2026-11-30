"""Intelligente Material-Vorabprüfung für die gesamte Druck-Warteschlange (Paket 3B).

Prüft vor dem Nachtdruck anhand offener/laufender ``PrintQueueItem``-Einträge und
aktiver ``Spool``-Bestände, ob pro Material (PLA, PETG, ABS, …) genug Filament
vorhanden ist oder eine rechtzeitige Nachbestellung nötig wird.
"""

from __future__ import annotations

import csv
import io
import json
import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.app.models.print_queue import PrintQueueItem
from backend.app.models.spool import Spool

logger = logging.getLogger(__name__)

_DEFAULT_UNKNOWN_JOB_GRAMS = 50.0


def _csv_safe_cell(value: Any) -> str:
    """Entschärft führende Formel-Zeichen (CWE-1236) für CSV-Tabellenkalkulation."""
    text = str(value if value is not None else "")
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def _normalize_material(raw: str | None) -> str:
    clean = str(raw or "").strip().upper()
    return clean or "PLA"


def _extract_item_requirements(item: PrintQueueItem) -> list[tuple[str, float]]:
    """Ermittelt Materialtyp(en) und geschätzte Grammzahl eines Warteschlangen-Eintrags."""
    if item.archive is not None:
        grams = float(item.archive.filament_used_grams or 0.0) or _DEFAULT_UNKNOWN_JOB_GRAMS
        mat = _normalize_material(item.archive.filament_type)
        return [(mat, grams)]

    req_mats: list[str] = []
    if item.required_filament_types:
        try:
            parsed = json.loads(item.required_filament_types)
            if isinstance(parsed, list):
                req_mats = [_normalize_material(m) for m in parsed if str(m).strip()]
        except (ValueError, TypeError) as exc:
            logger.debug("required_filament_types nicht lesbar: %s", exc)

    if item.library_file is not None and isinstance(item.library_file.file_metadata, dict):
        meta = item.library_file.file_metadata
        grams = float(meta.get("filament_used_grams") or meta.get("total_filament_grams") or 0.0)
        raw_types = meta.get("filament_types") or meta.get("filament_type")
        if isinstance(raw_types, list) and raw_types:
            req_mats = [_normalize_material(m) for m in raw_types if str(m).strip()] or req_mats
        elif isinstance(raw_types, str) and raw_types.strip():
            req_mats = [_normalize_material(raw_types)]
        if grams > 0:
            mats = req_mats or ["PLA"]
            per_mat = grams / len(mats)
            return [(m, per_mat) for m in mats]

    mats = req_mats or ["PLA"]
    per_mat = _DEFAULT_UNKNOWN_JOB_GRAMS / len(mats)
    return [(m, per_mat) for m in mats]


async def evaluate_queue_materials(db: AsyncSession) -> dict[str, Any]:
    """Berechnet benötigtes vs. verfügbares Filament für offene und laufende Queue-Jobs."""
    queue_res = await db.execute(
        select(PrintQueueItem)
        .where(PrintQueueItem.status.in_(["pending", "printing"]))
        .options(selectinload(PrintQueueItem.archive), selectinload(PrintQueueItem.library_file))
    )
    items = queue_res.scalars().all()

    required_by_mat: dict[str, float] = {}
    for item in items:
        for mat, grams in _extract_item_requirements(item):
            required_by_mat[mat] = required_by_mat.get(mat, 0.0) + max(0.0, grams)

    spools_res = await db.execute(select(Spool).where(Spool.archived_at.is_(None)))
    spools = spools_res.scalars().all()

    available_by_mat: dict[str, float] = {}
    for spool in spools:
        mat = _normalize_material(spool.material)
        rem = max(0.0, float(spool.label_weight or 0.0) - float(spool.weight_used or 0.0))
        available_by_mat[mat] = available_by_mat.get(mat, 0.0) + rem

    materials_report: list[dict[str, Any]] = []
    shortages_count = 0
    for mat in sorted(required_by_mat):
        req_g = round(required_by_mat[mat], 1)
        avail_g = round(available_by_mat.get(mat, 0.0), 1)
        deficit_g = round(max(0.0, req_g - avail_g), 1)
        if deficit_g > 0:
            status = "shortage"
            shortages_count += 1
        elif avail_g < req_g * 1.15:
            status = "low"
        else:
            status = "ok"
        materials_report.append(
            {
                "material": mat,
                "required_grams": req_g,
                "available_grams": avail_g,
                "deficit_grams": deficit_g,
                "status": status,
            }
        )

    return {
        "queued_jobs_count": len(items),
        "ready_for_overnight": shortages_count == 0,
        "shortages_count": shortages_count,
        "materials": materials_report,
    }


def build_reorder_csv(report: dict[str, Any]) -> str:
    """Erstellt eine UTF-8-BOM-CSV mit allen Engpass-Materialien für den Einkauf."""
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf, delimiter=";", lineterminator="\n")
    writer.writerow(["Material", "Benoetigt_g", "Verfuegbar_g", "Fehlmenge_g", "Status"])
    for row in report.get("materials") or []:
        if row.get("status") == "ok" and (row.get("deficit_grams") or 0) <= 0:
            continue
        writer.writerow(
            [
                _csv_safe_cell(row.get("material")),
                _csv_safe_cell(row.get("required_grams")),
                _csv_safe_cell(row.get("available_grams")),
                _csv_safe_cell(row.get("deficit_grams")),
                _csv_safe_cell(row.get("status")),
            ]
        )
    return buf.getvalue()
