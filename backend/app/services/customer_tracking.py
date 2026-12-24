"""Live Customer Tracking & Volume Tier Pricing Service (Phase 15).

Bietet Live-Statusverfolgung für Kundenaufträge per sicherem Tracking-Token,
dynamische Mengenstaffelberechnung (Volume Tier Pricing) sowie Aufpreis-
Kalkulation für Nachbearbeitung (Support, Gewindeeinsätze, Tempern, Finish)
und 24h-Expressfertigung.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

_tracking_secret: str | None = None


def _get_tracking_secret() -> str:
    """HMAC-Schlüssel für Tracking-Tokens: ENV, sonst DATA_DIR/.tracking_secret, sonst neu erzeugt.

    Ein fester Schlüssel im Quelltext würde Tokens für beliebige Auftragsnummern berechenbar machen.
    """
    global _tracking_secret
    if _tracking_secret:
        return _tracking_secret
    env_secret = os.getenv("PRINTLAB_TRACKING_SECRET")
    if env_secret:
        _tracking_secret = env_secret
        return env_secret

    from backend.app.core.paths import resolve_data_dir

    secret_file = resolve_data_dir() / ".tracking_secret"
    try:
        stored = secret_file.read_text(encoding="utf-8").strip()
        if len(stored) >= 32:
            _tracking_secret = stored
            return stored
    except OSError:
        pass

    new_secret = secrets.token_urlsafe(48)
    try:
        secret_file.parent.mkdir(parents=True, exist_ok=True)
        secret_file.write_text(new_secret, encoding="utf-8")  # nosec B105
        if os.name == "posix":
            secret_file.chmod(0o600)
    except OSError as exc:
        logger.warning("Tracking-Schlüssel konnte nicht gespeichert werden (%s); Links gelten bis zum Neustart.", exc)
    _tracking_secret = new_secret
    return new_secret


# Mengenstaffeln mit Rabatten
VOLUME_TIERS: list[dict[str, Any]] = [
    {"min_qty": 1, "max_qty": 9, "discount_percent": 0.0, "tier_name": "Einzelstück / Prototyp"},
    {"min_qty": 10, "max_qty": 49, "discount_percent": 10.0, "tier_name": "Kleinserie (10+)"},
    {"min_qty": 50, "max_qty": 99, "discount_percent": 18.0, "tier_name": "Mittlere Serie (50+)"},
    {"min_qty": 100, "max_qty": 249, "discount_percent": 25.0, "tier_name": "Großserie (100+)"},
    {"min_qty": 250, "max_qty": 999999, "discount_percent": 32.0, "tier_name": "Industrieserie (250+)"},
]

# Verfügbare Nachbearbeitungs-Optionen
POST_PROCESSING_CATALOG: dict[str, dict[str, Any]] = {
    "support_removal": {
        "id": "support_removal",
        "name": "Stützstruktur-Entfernung",
        "description": "Manuelle rückstandsfreie Entfernung aller Support-Strukturen",
        "cost_cents_per_part": 150,  # 1.50 €
        "setup_fee_cents": 0,
    },
    "heat_set_inserts": {
        "id": "heat_set_inserts",
        "name": "Gewindeeinsätze einpressen",
        "description": "Thermische Einpressung von Messing-Gewindebuchsen (M2–M6)",
        "cost_cents_per_part": 80,  # 0.80 € pro Buchse
        "setup_fee_cents": 250,
    },
    "surface_sanding": {
        "id": "surface_sanding",
        "name": "Oberflächen-Finish / Schleifen",
        "description": "Feinschliff sichtbarer Oberflächen zur Reduzierung von Schichtlinien",
        "cost_cents_per_part": 300,  # 3.00 €
        "setup_fee_cents": 500,
    },
    "annealing": {
        "id": "annealing",
        "name": "Tempern / Wärmebehandlung",
        "description": "Kontrolliertes Ofen-Tempern zur Erhöhung der Temperaturbeständigkeit",
        "cost_cents_per_part": 100,
        "setup_fee_cents": 1500,  # 15.00 € Ofencharge
    },
    "express_24h": {
        "id": "express_24h",
        "name": "24h Express-Fertigung",
        "description": "Priorisierte Einreihung an der Spitze der Farm-Warteschlange & Expressversand",
        "cost_cents_per_part": 0,
        "setup_fee_cents": 2500,  # 25.00 € Express-Pauschale
        "surcharge_percent": 20.0,  # +20% auf den Bauteilgrundpreis
    },
}

# Tracking-Stadien
TRACKING_STAGES: list[dict[str, str]] = [
    {"stage": "RECEIVED", "title": "Auftrag erhalten", "desc": "Auftrag geprüft und freigegeben."},
    {"stage": "QUEUED", "title": "In Warteschlange", "desc": "Platte aufbereitet, wartet auf freien 3D-Drucker."},
    {"stage": "PRINTING", "title": "In Fertigung", "desc": "Die Teile werden gedruckt."},
    {"stage": "POST_PROCESSING", "title": "Nachbearbeitung", "desc": "Supportentfernung, Schleifen oder Finish."},
    {
        "stage": "QUALITY_CHECK",
        "title": "Qualitätsprüfung",
        "desc": "Alle Teile sind fertig, Endkontrolle und Verpackung.",
    },
    {"stage": "DISPATCHED", "title": "Versendet / Abholbereit", "desc": "Sendung übergeben an Versanddienstleister."},
]


def generate_tracking_token(order_id: str, salt: str = "") -> str:
    """Erzeugt einen deterministischen, fälschungssicheren URL-sicheren Tracking-Token."""
    msg = f"{order_id}:{salt}".encode()
    sig = hmac.new(_get_tracking_secret().encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return f"tr_{sig[:24]}"


def get_tier_for_quantity(quantity: int) -> dict[str, Any]:
    """Findet die passende Mengenstaffel für eine gewünschte Stückzahl."""
    q = max(1, quantity)
    for tier in VOLUME_TIERS:
        if tier["min_qty"] <= q <= tier["max_qty"]:
            return tier
    return VOLUME_TIERS[-1]


def calculate_volume_tier_pricing(base_unit_price_cents: int, quantity: int) -> dict[str, Any]:
    """Berechnet Stückpreise, Rabatte und Staffelübersicht für ein Bauteil."""
    q = max(1, quantity)
    active_tier = get_tier_for_quantity(q)
    discount_pct = float(active_tier["discount_percent"])
    discount_factor = 1.0 - (discount_pct / 100.0)

    unit_price_cents = int(round(base_unit_price_cents * discount_factor))
    total_parts_cents = unit_price_cents * q
    savings_cents = (base_unit_price_cents * q) - total_parts_cents

    # Übersicht über alle Staffeln zur Anzeige für den Kunden
    tiers_overview = []
    for t in VOLUME_TIERS:
        tfactor = 1.0 - (t["discount_percent"] / 100.0)
        t_unit_cents = int(round(base_unit_price_cents * tfactor))
        tiers_overview.append(
            {
                "tier_name": t["tier_name"],
                "min_qty": t["min_qty"],
                "max_qty": t["max_qty"],
                "discount_percent": t["discount_percent"],
                "unit_price_cents": t_unit_cents,
                "unit_price_eur": round(t_unit_cents / 100.0, 2),
                "is_active": (t["min_qty"] <= q <= t["max_qty"]),
            }
        )

    return {
        "base_unit_price_cents": base_unit_price_cents,
        "quantity": q,
        "discount_percent": discount_pct,
        "active_tier_name": active_tier["tier_name"],
        "unit_price_cents": unit_price_cents,
        "unit_price_eur": round(unit_price_cents / 100.0, 2),
        "total_parts_cents": total_parts_cents,
        "total_parts_eur": round(total_parts_cents / 100.0, 2),
        "savings_cents": savings_cents,
        "savings_eur": round(savings_cents / 100.0, 2),
        "tiers_overview": tiers_overview,
    }


def calculate_order_total(
    base_unit_price_cents: int,
    quantity: int,
    selected_options: list[str] | None = None,
    option_quantities: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Berechnet den Gesamtpreis inklusive Mengenstaffel und Nachbearbeitungs-Optionen."""
    tier_info = calculate_volume_tier_pricing(base_unit_price_cents, quantity)
    selected = selected_options or []
    opt_qty = option_quantities or {}

    post_processing_breakdown = []
    total_options_cents = 0
    is_express = "express_24h" in selected

    for opt_id in selected:
        if opt_id not in POST_PROCESSING_CATALOG:
            continue
        cfg = POST_PROCESSING_CATALOG[opt_id]
        count = opt_qty.get(opt_id, quantity)
        cost_parts = cfg["cost_cents_per_part"] * count
        setup_fee = cfg.get("setup_fee_cents", 0)

        # Prozentualer Aufschlag (z. B. Express)
        surcharge = 0
        if "surcharge_percent" in cfg:
            surcharge = int(round(tier_info["total_parts_cents"] * (cfg["surcharge_percent"] / 100.0)))

        item_total_cents = cost_parts + setup_fee + surcharge
        total_options_cents += item_total_cents

        post_processing_breakdown.append(
            {
                "id": opt_id,
                "name": cfg["name"],
                "count": count,
                "cost_cents": item_total_cents,
                "cost_eur": round(item_total_cents / 100.0, 2),
            }
        )

    net_total_cents = tier_info["total_parts_cents"] + total_options_cents
    vat_19_cents = int(round(net_total_cents * 0.19))
    gross_total_cents = net_total_cents + vat_19_cents

    return {
        "pricing_tier": tier_info,
        "post_processing": post_processing_breakdown,
        "options_total_cents": total_options_cents,
        "options_total_eur": round(total_options_cents / 100.0, 2),
        "is_express": is_express,
        "net_total_cents": net_total_cents,
        "net_total_eur": round(net_total_cents / 100.0, 2),
        "vat_19_cents": vat_19_cents,
        "vat_19_eur": round(vat_19_cents / 100.0, 2),
        "gross_total_cents": gross_total_cents,
        "gross_total_eur": round(gross_total_cents / 100.0, 2),
    }


def _stage(name: str) -> dict[str, str]:
    return next(s for s in TRACKING_STAGES if s["stage"] == name)


def find_order_by_token(token: str) -> dict[str, Any] | None:
    """Sucht den gespeicherten Shop-Auftrag, zu dessen ID der Token gehört."""
    from backend.app.services import ecommerce_fulfillment

    for order in ecommerce_fulfillment.list_orders():
        order_id = str(order.get("order_id") or "")
        if order_id and hmac.compare_digest(generate_tracking_token(order_id).encode(), token.encode()):
            return order
    return None


async def resolve_tracking(token: str, db: AsyncSession) -> dict[str, Any] | None:
    """Status eines echten Auftrags zu einem Tracking-Token; ``None``, wenn der Token zu keinem Auftrag gehört.

    Der Endpunkt ist öffentlich: Name, Anschrift, E-Mail und Preise des Auftrags bleiben draußen. Was nicht bekannt
    ist (etwa die Restzeit ohne laufenden Druck), ist ``None`` und wird nicht geschätzt.
    """
    order = find_order_by_token(token)
    if order is None:
        return None

    from backend.app.models.print_queue import PrintQueueItem
    from backend.app.services.printer_manager import printer_manager

    items = order.get("items") or []
    queued = [int(x) for x in (order.get("queued_item_ids") or [])]
    completed = {int(x) for x in (order.get("completed_item_ids") or [])} & set(queued)
    status = str(order.get("order_status") or "")

    printing = None
    if queued and status not in ("shipped", "ready_to_ship"):
        rows = (
            await db.execute(
                select(PrintQueueItem)
                .where(PrintQueueItem.id.in_(queued), PrintQueueItem.status == "printing")
                .order_by(PrintQueueItem.id)
            )
        ).scalars()
        printing = rows.first()

    if status == "shipped":
        stage = "DISPATCHED"
    elif status == "ready_to_ship":
        stage = "QUALITY_CHECK"
    elif printing is not None or completed:
        stage = "PRINTING"
    elif queued:
        stage = "QUEUED"
    else:
        stage = "RECEIVED"

    printer_name = layer = total_layers = remaining = eta = None
    current_part = 0.0
    if printing is not None and printing.printer_id is not None:
        info = printer_manager.get_printer(printing.printer_id)
        printer_name = info.name if info else None
        state = printer_manager.get_status(printing.printer_id)
        if state is not None and getattr(state, "connected", False):
            current_part = min(100.0, max(0.0, float(getattr(state, "progress", 0) or 0)))
            layer = getattr(state, "layer_num", None)
            total_layers = getattr(state, "total_layers", None)
            remaining = getattr(state, "remaining_time", None)
            # Die Restzeit gilt nur für die laufende Platte; ein Fertigtermin steht erst bei der letzten fest.
            if remaining and len(queued) - len(completed) == 1:
                eta = (datetime.now(timezone.utc) + timedelta(minutes=int(remaining))).isoformat()

    if stage in ("DISPATCHED", "QUALITY_CHECK"):
        progress = 100.0
    elif queued:
        progress = round((len(completed) * 100.0 + current_part) / len(queued), 1)
    else:
        progress = 0.0

    shipment = order.get("tracking") or {}
    return {
        "token": token,
        "order_number": order.get("order_reference") or order.get("order_id"),
        "order_status": stage,
        "current_stage": _stage(stage),
        "stages": TRACKING_STAGES,
        "part_name": ", ".join(str(i.get("title") or i.get("sku") or "") for i in items[:3]),
        "quantity": int(order.get("total_parts_quantity") or 0),
        "material": ", ".join(sorted({str(i["filament_material"]) for i in items if i.get("filament_material")})),
        "printer_name": printer_name,
        "progress_percent": progress,
        "current_layer": layer,
        "total_layers": total_layers,
        "remaining_minutes": remaining,
        "estimated_completion": eta,
        "carrier": shipment.get("carrier"),
        "tracking_number": shipment.get("tracking_number"),
        "tracking_url": shipment.get("tracking_url"),
        "is_express": bool(order.get("is_express", False)),
    }
