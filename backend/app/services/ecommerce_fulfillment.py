"""Echtes E-Commerce End-to-End Fulfillment (Printago-Muster).

Ablauf bei Bestelleingang (Shopify, WooCommerce, Etsy):
1. Bestandsabgleich & Reservierung im Fertigwarenlager (``finished_goods``).
2. Fehlende Mengen für verknüpfte SKUs (``library_file_id`` oder ``archive_id``)
   automatisch als echte ``PrintQueueItem``-Zeilen in die Warteschlange einreihen.
3. Auftrag inkl. Lieferadresse, Queue-Verknüpfung und Versandstatus atomar
   in ``data/ecommerce_orders.json`` persistieren.
4. DHL-CSV-Export aus offenen Aufträgen & Versand-Rückmeldung mit Tracking-Code.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.api.routes._oidc_helpers import assert_safe_public_https_url
from backend.app.core.config import settings
from backend.app.models.print_queue import PrintQueueItem
from backend.app.services import ecommerce_bridge, finished_goods

logger = logging.getLogger(__name__)

_ORDERS_FILE: Path = settings.base_dir / "ecommerce_orders.json"

# Shops wiederholen einen Webhook, wenn die Antwort ausbleibt, auch während der erste noch läuft. Prüfen,
# Einreihen und Speichern gehören deshalb unter eine Sperre.
_fulfill_lock = asyncio.Lock()


def resolve_order_id(order: dict[str, Any]) -> str:
    """Stabile Auftrags-ID: dieselbe Bestellung ergibt immer dieselbe ID.

    Ohne Bestellnummer im Payload (``...-UNKNOWN``) dient ein Hash des Inhalts, damit verschiedene Bestellungen
    ohne Nummer nicht als Wiederholung voneinander gelten.
    """
    if order.get("order_id"):
        return str(order["order_id"])
    source = str(order.get("source") or "shop")
    external = str(order.get("external_order_id") or "")
    if not external or external.endswith("-UNKNOWN"):
        relevant = {k: order.get(k) for k in ("order_reference", "customer", "items", "total_amount_eur")}
        digest = hashlib.sha256(json.dumps(relevant, sort_keys=True, default=str).encode("utf-8")).hexdigest()
        external = digest[:16]
    return f"{source}-{external}"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_orders() -> list[dict[str, Any]]:
    try:
        data = json.loads(_ORDERS_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        logger.warning("E-Commerce-Auftragsdatei %s nicht lesbar: %s", _ORDERS_FILE.name, exc)
        return []
    if not isinstance(data, list):
        return []
    return [row for row in data if isinstance(row, dict)]


def _save_orders(orders: list[dict[str, Any]]) -> None:
    _ORDERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = _ORDERS_FILE.with_name(_ORDERS_FILE.name + ".tmp")
    tmp.write_text(json.dumps(orders, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(_ORDERS_FILE)


def extract_shipping_address(source: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Extrahiert eine einheitliche Lieferadresse aus Shopify-, WooCommerce- oder Etsy-Payloads."""
    if source == "shopify":
        addr = payload.get("shipping_address") or {}
        customer = payload.get("customer") or {}
        recipient = (
            str(addr.get("name") or "").strip()
            or f"{customer.get('first_name', '')} {customer.get('last_name', '')}".strip()
            or "Shopify Kunde"
        )
        return {
            "recipient": recipient,
            "street": str(addr.get("address1") or ""),
            "house_number": str(addr.get("address2") or ""),
            "postal_code": str(addr.get("zip") or ""),
            "city": str(addr.get("city") or ""),
            "country": str(addr.get("country_code") or "DE"),
        }
    if source == "woocommerce":
        addr = payload.get("shipping") or payload.get("billing") or {}
        recipient = f"{addr.get('first_name', '')} {addr.get('last_name', '')}".strip() or "WooCommerce Kunde"
        return {
            "recipient": recipient,
            "street": str(addr.get("address_1") or ""),
            "house_number": str(addr.get("address_2") or ""),
            "postal_code": str(addr.get("postcode") or ""),
            "city": str(addr.get("city") or ""),
            "country": str(addr.get("country") or "DE"),
        }
    if source == "etsy":
        return {
            "recipient": str(payload.get("name") or "").strip() or "Etsy Kunde",
            "street": str(payload.get("first_line") or ""),
            "house_number": str(payload.get("second_line") or ""),
            "postal_code": str(payload.get("zip") or ""),
            "city": str(payload.get("city") or ""),
            "country": str(payload.get("country_iso") or "DE"),
        }
    return {
        "recipient": str((payload.get("customer") or {}).get("name") or "Kunde"),
        "street": "",
        "house_number": "",
        "postal_code": "",
        "city": "",
        "country": "DE",
    }


def list_orders(status: str | None = None) -> list[dict[str, Any]]:
    """Liefert alle gespeicherten Shop-Aufträge (neueste zuerst), optional nach Status gefiltert."""
    orders = _load_orders()
    if status:
        clean = status.strip().lower()
        orders = [o for o in orders if str(o.get("order_status") or "").lower() == clean]
    return list(reversed(orders))


def get_order(order_id: str) -> dict[str, Any] | None:
    """Liefert einen einzelnen Shop-Auftrag anhand seiner ``order_id``."""
    for row in _load_orders():
        if row.get("order_id") == order_id:
            return row
    return None


async def fulfill_order_end_to_end(
    order: dict[str, Any],
    *,
    db: AsyncSession | None = None,
    shipping: dict[str, Any] | None = None,
    reserve_stock: bool = True,
    enqueue_missing: bool = True,
) -> dict[str, Any]:
    """Prüft & reserviert Fertigwaren, reiht fehlende Teile in die DB-Queue ein und speichert den Auftrag.

    Wiederholt der Shop dieselbe Bestellung, kommt der gespeicherte Auftrag mit ``duplicate: True`` zurück:
    kein zweiter Druck, keine zweite Lagerentnahme.
    """
    async with _fulfill_lock:
        existing = get_order(resolve_order_id(order))
        if existing is not None:
            logger.info("Shop-Auftrag %s erneut empfangen, bereits erfasst.", existing.get("order_id"))
            return {**existing, "duplicate": True}
        return await _fulfill_new_order(
            order, db=db, shipping=shipping, reserve_stock=reserve_stock, enqueue_missing=enqueue_missing
        )


async def _fulfill_new_order(
    order: dict[str, Any],
    *,
    db: AsyncSession | None,
    shipping: dict[str, Any] | None,
    reserve_stock: bool,
    enqueue_missing: bool,
) -> dict[str, Any]:
    items = list(order.get("items") or [])
    from backend.app.services import plugin_hooks

    plugin_hooks.emit(
        "on_order_received",
        {
            "order_id": order.get("order_id"),
            "order_reference": order.get("order_reference"),
            "source": order.get("source"),
            "item_count": len(items),
        },
    )
    plan = finished_goods.plan_order_fulfillment(items, reserve=reserve_stock)

    queued_item_ids: list[int] = []
    unmapped_skus: list[dict[str, Any]] = []

    production_needed = list(plan.get("production_needed") or [])
    if production_needed:
        next_pos = 0
        if db is not None and enqueue_missing:
            max_pos = (await db.execute(select(func.max(PrintQueueItem.position)))).scalar_one_or_none()
            next_pos = (int(max_pos) + 1) if max_pos is not None else 0

        created_rows: list[PrintQueueItem] = []
        for entry in production_needed:
            lib_id = entry.get("library_file_id")
            arch_id = entry.get("archive_id")
            qty = max(1, int(entry.get("quantity", 1)))
            mat = str(entry.get("filament_material") or "PLA")
            if db is not None and enqueue_missing and (lib_id is not None or arch_id is not None):
                for _ in range(qty):
                    row = PrintQueueItem(
                        library_file_id=int(lib_id) if lib_id is not None else None,
                        archive_id=int(arch_id) if arch_id is not None else None,
                        position=next_pos,
                        priority=1,
                        status="pending",
                        required_filament_types=json.dumps([mat]),
                    )
                    db.add(row)
                    created_rows.append(row)
                    next_pos += 1
            else:
                unmapped_skus.append(
                    {
                        "sku": entry.get("sku"),
                        "name": entry.get("name"),
                        "quantity": qty,
                    }
                )

        if created_rows and db is not None:
            await db.commit()
            for row in created_rows:
                await db.refresh(row)
                queued_item_ids.append(int(row.id))

    if plan.get("fully_in_stock"):
        order_status = "ready_to_ship"
    elif unmapped_skus:
        order_status = "needs_mapping"
    else:
        order_status = "printing"

    now = _now_iso()
    order_id = resolve_order_id(order)
    record: dict[str, Any] = {
        **order,
        "simulated": False,
        "order_id": order_id,
        "order_status": order_status,
        "shipping_address": shipping or extract_shipping_address(str(order.get("source") or ""), {}),
        "fulfillment_plan": plan,
        "queued_item_ids": queued_item_ids,
        "completed_item_ids": [],
        "unmapped_skus": unmapped_skus,
        "tracking": None,
        "shop_sync_status": None,
        "created_at": order.get("created_at") or now,
        "updated_at": now,
    }

    orders = _load_orders()
    orders.append(record)
    _save_orders(orders)
    return record


async def on_queue_item_completed(queue_item_id: int) -> list[dict[str, Any]]:
    """Markiert erledigte Queue-Positionen im Auftrag; schaltet bei 100% auf ``ready_to_ship``."""
    orders = _load_orders()
    updated_orders: list[dict[str, Any]] = []
    newly_ready: list[dict[str, Any]] = []

    for row in orders:
        queued = [int(x) for x in (row.get("queued_item_ids") or [])]
        if int(queue_item_id) not in queued:
            continue
        completed = [int(x) for x in (row.get("completed_item_ids") or [])]
        if int(queue_item_id) not in completed:
            completed.append(int(queue_item_id))
        row["completed_item_ids"] = completed
        row["updated_at"] = _now_iso()
        if (
            row.get("order_status") == "printing"
            and queued
            and set(queued).issubset(set(completed))
            and not (row.get("unmapped_skus") or [])
        ):
            row["order_status"] = "ready_to_ship"
            newly_ready.append(row)
        updated_orders.append(row)

    if updated_orders:
        _save_orders(orders)

    for ready_order in newly_ready:
        try:
            from backend.app.services import plugin_hooks

            await plugin_hooks.dispatch_event(
                "on_order_ready_to_ship",
                {
                    "order_id": ready_order.get("order_id"),
                    "order_reference": ready_order.get("order_reference"),
                    "source": ready_order.get("source"),
                },
            )
        except Exception as exc:  # noqa: BLE001 — Hook-Fehler darf Druckabschluss nicht brechen
            logger.debug("Plugin-Hook on_order_ready_to_ship übersprungen: %s", exc, exc_info=True)

    return updated_orders


async def push_tracking_to_shop(
    order_id: str,
    *,
    shop_url: str,
    api_token: str = "",
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Sendet gespeicherte Sendungsverfolgung aktiv per HTTPS an den externen Shop-Endpunkt."""
    clean_url = str(shop_url or "").strip()
    assert_safe_public_https_url(clean_url)

    orders = _load_orders()
    target: dict[str, Any] | None = None
    for row in orders:
        if row.get("order_id") == order_id:
            target = row
            break
    if target is None:
        raise KeyError(f"Auftrag {order_id} nicht gefunden.")

    tracking = target.get("tracking")
    if not isinstance(tracking, dict) or not tracking.get("tracking_number"):
        raise ValueError("Auftrag besitzt noch keine Sendungsnummer (zuerst /ship ausführen).")

    headers = {"Content-Type": "application/json"}
    if api_token.strip():
        headers["Authorization"] = f"Bearer {api_token.strip()}"

    synced = False
    status_code = 0
    error_detail = ""
    try:
        async with httpx.AsyncClient(timeout=8.0, follow_redirects=False, transport=transport) as client:
            resp = await client.post(clean_url, json={"fulfillment": tracking}, headers=headers)
            status_code = resp.status_code
            synced = 200 <= resp.status_code < 300
            if not synced:
                error_detail = f"HTTP {resp.status_code}"
    except httpx.HTTPError as exc:
        error_detail = str(exc)[:200]

    # Während der Anfrage kann ein neuer Auftrag eingegangen sein: frisch lesen, sonst ginge er beim Speichern verloren.
    orders = _load_orders()
    target = next((row for row in orders if row.get("order_id") == order_id), None)
    if target is None:
        raise KeyError(f"Auftrag {order_id} nicht gefunden.")
    target["shop_sync_status"] = "synced" if synced else "failed"
    target["shop_synced_at"] = _now_iso()
    if error_detail:
        target["shop_sync_error"] = error_detail
    else:
        target.pop("shop_sync_error", None)
    target["updated_at"] = _now_iso()
    _save_orders(orders)
    return {
        "synced": synced,
        "status_code": status_code,
        "error": error_detail or None,
        "order": target,
    }


async def mark_order_shipped(
    order_id: str,
    tracking_number: str,
    carrier: str = "DHL",
    tracking_url: str = "",
) -> dict[str, Any]:
    """Markiert einen gespeicherten Auftrag als versendet und erzeugt die Shop-Rückmeldung."""
    orders = _load_orders()
    target: dict[str, Any] | None = None
    for row in orders:
        if row.get("order_id") == order_id:
            target = row
            break
    if target is None:
        raise KeyError(f"Auftrag {order_id} nicht gefunden.")

    fulfillment = ecommerce_bridge.format_fulfillment_payload(
        order_id=str(target.get("external_order_id") or order_id),
        tracking_number=tracking_number,
        carrier=carrier,
        tracking_url=tracking_url,
    )
    target["order_status"] = "shipped"
    target["tracking"] = fulfillment["fulfillment"]
    target["updated_at"] = _now_iso()
    _save_orders(orders)

    try:
        from backend.app.services import plugin_hooks

        await plugin_hooks.dispatch_event(
            "on_order_shipped",
            {
                "order_id": order_id,
                "source": target.get("source"),
                "carrier": carrier,
                "tracking_number": tracking_number,
            },
        )
    except Exception as exc:  # noqa: BLE001 — Hook-Fehler darf Versandbestätigung nicht abbrechen
        logger.debug("Plugin-Hook on_order_shipped übersprungen: %s", exc, exc_info=True)

    return target


def build_dhl_csv_for_orders(order_ids: list[str] | None = None) -> str:
    """Erzeugt eine DHL-Geschäftskunden-CSV aus gespeicherten Shop-Aufträgen."""
    orders = _load_orders()
    if order_ids:
        wanted = set(order_ids)
        selected = [o for o in orders if o.get("order_id") in wanted]
    else:
        selected = [o for o in orders if o.get("order_status") == "ready_to_ship"]

    rows: list[dict[str, Any]] = []
    for order in selected:
        addr = order.get("shipping_address") or {}
        tracking = (order.get("tracking") or {}).get("tracking_number", "")
        rows.append(
            {
                "recipient": addr.get("recipient") or (order.get("customer") or {}).get("name") or "Kunde",
                "street": addr.get("street", ""),
                "house_number": addr.get("house_number", ""),
                "postal_code": addr.get("postal_code", ""),
                "city": addr.get("city", ""),
                "country": addr.get("country", "DE"),
                "reference": order.get("order_reference", order.get("order_id", "")),
                "weight_kg": 0.5,
                "tracking_number": tracking,
            }
        )
    return ecommerce_bridge.export_shipping_labels_csv(rows)
