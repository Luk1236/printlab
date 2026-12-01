"""Fertigwaren-Lager & „Order-to-Print“-Abgleich (E1).

Verwaltet gedruckte Endprodukte/SKUs mit Ist-Bestand, Mindestbestand und
Lagerfach in ``data/finished_goods.json`` (atomar über tmp + replace) und
berechnet bei Bestellungen automatisch, wie viel aus dem Lager gepackt und
wie viel neu gedruckt werden muss.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.app.core.config import settings

logger = logging.getLogger(__name__)

_STORAGE_FILE: Path = settings.base_dir / "finished_goods.json"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_sku(sku: str) -> str:
    clean = str(sku or "").strip().upper()
    if not clean or len(clean) > 80:
        raise ValueError("SKU muss zwischen 1 und 80 Zeichen lang sein.")
    return clean


def _load_store() -> dict[str, dict[str, Any]]:
    try:
        raw = json.loads(_STORAGE_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        logger.warning("Fertigwaren-Lager %s nicht lesbar, starte leer: %s", _STORAGE_FILE.name, exc)
        return {}
    if not isinstance(raw, dict):
        return {}
    return {str(k): v for k, v in raw.items() if isinstance(v, dict)}


def _save_store(store: dict[str, dict[str, Any]]) -> None:
    _STORAGE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = _STORAGE_FILE.with_name(_STORAGE_FILE.name + ".tmp")
    tmp.write_text(json.dumps(store, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    tmp.replace(_STORAGE_FILE)


def list_items() -> list[dict[str, Any]]:
    """Alle Fertigwaren-SKUs sortiert nach SKU."""
    store = _load_store()
    return [store[k] for k in sorted(store.keys())]


def get_item(sku: str) -> dict[str, Any] | None:
    """Einzelne SKU lesen oder ``None``."""
    return _load_store().get(_normalize_sku(sku))


def upsert_item(data: dict[str, Any]) -> dict[str, Any]:
    """SKU anlegen oder aktualisieren."""
    sku = _normalize_sku(str(data.get("sku") or ""))
    qty = int(data.get("quantity_on_hand", 0))
    min_stock = int(data.get("min_stock", 0))
    unit_price = float(data.get("unit_price_eur", 0.0))
    if qty < 0 or min_stock < 0:
        raise ValueError("Bestand und Mindestbestand dürfen nicht negativ sein.")
    if unit_price < 0:
        raise ValueError("Stückpreis darf nicht negativ sein.")

    store = _load_store()
    existing = store.get(sku, {})
    item = {
        "sku": sku,
        "name": str(data.get("name") or existing.get("name") or sku).strip()[:120],
        "quantity_on_hand": qty,
        "min_stock": min_stock,
        "bin_location": str(
            data.get("bin_location") if "bin_location" in data else existing.get("bin_location", "")
        ).strip()[:60],
        "library_file_id": data.get("library_file_id", existing.get("library_file_id")),
        "archive_id": data.get("archive_id", existing.get("archive_id")),
        "filament_material": str(data.get("filament_material") or existing.get("filament_material") or "PLA").strip()[
            :40
        ],
        "unit_price_eur": round(unit_price, 2),
        "notes": str(data.get("notes") if "notes" in data else existing.get("notes", "")).strip()[:500],
        "updated_at": _now_iso(),
    }
    store[sku] = item
    _save_store(store)
    return item


def delete_item(sku: str) -> bool:
    """SKU aus dem Fertigwaren-Lager entfernen."""
    key = _normalize_sku(sku)
    store = _load_store()
    if key not in store:
        return False
    del store[key]
    _save_store(store)
    return True


def _is_low(qty: int, min_stock: int) -> bool:
    return min_stock > 0 and qty <= min_stock


def _emit_low_stock(item: dict[str, Any], previous_qty: int) -> None:
    """``on_low_stock`` nur beim Unterschreiten, nicht bei jeder weiteren Entnahme."""
    min_stock = int(item.get("min_stock", 0))
    qty = int(item.get("quantity_on_hand", 0))
    if not _is_low(qty, min_stock) or _is_low(previous_qty, min_stock):
        return
    from backend.app.services import plugin_hooks

    plugin_hooks.emit(
        "on_low_stock",
        {
            "sku": item.get("sku"),
            "name": item.get("name"),
            "quantity_on_hand": qty,
            "min_stock": min_stock,
            "bin_location": item.get("bin_location", ""),
        },
    )


def adjust_stock(sku: str, delta: int, reason: str = "") -> dict[str, Any]:
    """Bestand um ``delta`` ändern; verhindert negative Bestände."""
    key = _normalize_sku(sku)
    store = _load_store()
    item = store.get(key)
    if item is None:
        raise KeyError(f"SKU {key} nicht im Fertigwaren-Lager vorhanden.")
    previous_qty = int(item.get("quantity_on_hand", 0))
    new_qty = previous_qty + int(delta)
    if new_qty < 0:
        raise ValueError(f"Negativer Bestand für {key} nicht erlaubt ({item.get('quantity_on_hand', 0)} + {delta}).")
    item["quantity_on_hand"] = new_qty
    item["updated_at"] = _now_iso()
    if reason:
        item["last_adjustment_reason"] = str(reason).strip()[:200]
    store[key] = item
    _save_store(store)
    _emit_low_stock(item, previous_qty)
    return item


def low_stock_items() -> list[dict[str, Any]]:
    """SKUs, deren Bestand den Mindestbestand erreicht oder unterschritten hat (``min_stock > 0``)."""
    return [
        item
        for item in list_items()
        if int(item.get("min_stock", 0)) > 0 and int(item.get("quantity_on_hand", 0)) <= int(item.get("min_stock", 0))
    ]


def plan_order_fulfillment(order_items: list[dict[str, Any]], *, reserve: bool = False) -> dict[str, Any]:
    """Gleicht Bestellpositionen gegen das Fertigwaren-Lager ab (Packliste vs. Nachproduktion)."""
    store = _load_store()
    # Arbeitskopie für atomare Mehrfach-Positionen derselben SKU innerhalb einer Bestellung
    remaining_stock: dict[str, int] = {k: int(v.get("quantity_on_hand", 0)) for k, v in store.items()}

    pack_list: list[dict[str, Any]] = []
    production_needed: list[dict[str, Any]] = []
    total_from_stock = 0
    total_to_print = 0

    for entry in order_items:
        raw_sku = str(entry.get("sku") or "").strip()
        if not raw_sku:
            continue
        sku = _normalize_sku(raw_sku)
        qty = max(1, int(entry.get("quantity", 1)))
        available = max(0, remaining_stock.get(sku, 0))
        from_stock = min(available, qty)
        to_print = qty - from_stock
        remaining_stock[sku] = available - from_stock

        total_from_stock += from_stock
        total_to_print += to_print

        meta = store.get(sku, {})
        if from_stock > 0:
            pack_list.append(
                {
                    "sku": sku,
                    "name": meta.get("name", sku),
                    "quantity": from_stock,
                    "bin_location": meta.get("bin_location", ""),
                }
            )
        if to_print > 0:
            production_needed.append(
                {
                    "sku": sku,
                    "name": meta.get("name", entry.get("title") or sku),
                    "quantity": to_print,
                    "library_file_id": meta.get("library_file_id"),
                    "archive_id": meta.get("archive_id"),
                    "filament_material": meta.get("filament_material") or entry.get("filament_material") or "PLA",
                }
            )

    if reserve and total_from_stock > 0:
        now = _now_iso()
        reserved: list[tuple[dict[str, Any], int]] = []
        for sku, item in store.items():
            previous_qty = int(item.get("quantity_on_hand", 0))
            new_qty = remaining_stock.get(sku, previous_qty)
            if new_qty != previous_qty:
                item["quantity_on_hand"] = new_qty
                item["updated_at"] = now
                reserved.append((item, previous_qty))
        _save_store(store)
        for item, previous_qty in reserved:
            _emit_low_stock(item, previous_qty)

    return {
        "pack_list": pack_list,
        "production_needed": production_needed,
        "fully_in_stock": total_to_print == 0,
        "total_from_stock": total_from_stock,
        "total_to_print": total_to_print,
        "reserved": bool(reserve and total_from_stock > 0),
    }
