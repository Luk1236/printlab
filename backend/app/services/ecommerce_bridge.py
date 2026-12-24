"""E-Commerce & ERP Webhook-Integrationsbrücke für Shopify, WooCommerce und SAP (Phase 24).

Verarbeitet eingehende Bestell-Webhooks mit kryptographischer HMAC-Signaturprüfung,
extrahiert Bauteil-Positionen (SKUs, Stückzahlen, Farben) und wandelt sie in das
gemeinsame Auftragsformat um. Die ``process_*``-Funktionen formen nur um und markieren
ihr Ergebnis deshalb mit ``simulated: true``; Lagerabgleich, Warteschlange und
Speichern übernimmt ``ecommerce_fulfillment`` (dort ``simulated: false``).

Konfiguration (T8g-05): Die Brücken-Konfiguration inklusive der drei Geheimnisse
wird verschlüsselt (``secret_codec``) in einer JSON-Datei mit atomarem Schreibzugriff
persistiert. Bis dahin lebte das Modul-Dict nur im Prozessspeicher: UI-gesetzte
Secrets waren nach einem Neustart still weg, während ``enabled: True`` wiederkam —
für den Betreiber ein stiller Konfigurationsverlust mit Fehlerbild „plötzlich 401
am Shop".
"""

from __future__ import annotations

import base64
import csv
import hashlib
import hmac
import io
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.app.core.config import settings

try:
    from backend.app.services.secret_codec import decrypt_secret, encrypt_secret
except ImportError:  # secret_codec nicht verfügbar — Klartext-Fallback mit Protokoll, kein Block
    encrypt_secret = None  # type: ignore[assignment]

    def decrypt_secret(stored: str) -> str:  # type: ignore[misc]
        import logging as _logging

        _logging.getLogger(__name__).warning(
            "secret_codec nicht verfügbar — E-Commerce-Geheimnisse werden im Klartext persistiert"
        )
        return stored


logger = logging.getLogger(__name__)

# Es gibt bewusst keine Standard-Geheimnisse: Ein im Quelltext stehender Schlüssel ist öffentlich bekannt und
# erlaubt jedem, Bestellungen einzuspeisen. Ohne gesetztes Geheimnis lehnen die Empfänger alles ab.
_config: dict[str, Any] = {
    "enabled": True,
    "shopify_webhook_secret": os.environ.get("PRINTLAB_SHOPIFY_WEBHOOK_SECRET", ""),
    "woocommerce_webhook_secret": os.environ.get("PRINTLAB_WOOCOMMERCE_WEBHOOK_SECRET", ""),
    "etsy_webhook_secret": os.environ.get("PRINTLAB_ETSY_WEBHOOK_SECRET", ""),
    "sap_erp_api_token": os.environ.get("PRINTLAB_SAP_ERP_API_TOKEN", ""),
    "shop_tracking_url": os.environ.get("PRINTLAB_SHOP_TRACKING_URL", ""),
    "shop_tracking_token": os.environ.get("PRINTLAB_SHOP_TRACKING_TOKEN", ""),
    "auto_queue_incoming_orders": True,
    "default_material": "PLA",
    "default_infill_percent": 15,
}

# Persistenz (T8g-05): JSON-Datei, atomar (tmp + replace), Geheimnisse verschlüsselt.
_CONFIG_FILE: Path = settings.base_dir / "ecommerce_bridge.json"

UPDATE_KEYS = (
    "shopify_webhook_secret",
    "woocommerce_webhook_secret",
    "etsy_webhook_secret",
    "sap_erp_api_token",
    "shop_tracking_url",
    "shop_tracking_token",
    "auto_queue_incoming_orders",
    "default_material",
)

_SECRET_KEYS = (
    "shopify_webhook_secret",
    "woocommerce_webhook_secret",
    "etsy_webhook_secret",
    "sap_erp_api_token",
    "shop_tracking_token",
)


def _decrypt_stored(value: str) -> str:
    """Klartext-Geheimnis eines persistierten Werts (``enc:``-Präfix oder Bestands-Klartext)."""
    if encrypt_secret is None or not value.startswith("enc:"):
        return value
    try:
        return decrypt_secret(value)
    except ValueError as exc:
        logger.error(
            "E-Commerce-Brücke: verschlüsseltes Geheimnis ist nicht lesbar (%s) — Feld bleibt leer, "
            "Konfiguration neu setzen.",
            exc,
        )
        return ""


def load_persisted_config() -> dict[str, Any]:
    """Liest die persistierte Konfiguration zurück (beim Import und nach dem Neustart).

    Klartext-Bestand aus früheren Versionen wird transparent gelesen.
    """
    try:
        data = json.loads(_CONFIG_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        logger.error("E-Commerce-Brücke: Konfigurationsdatei %s nicht lesbar: %s", _CONFIG_FILE.name, exc)
        return {}
    if not isinstance(data, dict):
        return {}

    restored: dict[str, Any] = {}
    for key in UPDATE_KEYS:
        stored = data.get(key)
        if stored is None:
            continue
        if key in _SECRET_KEYS:
            restored[key] = _decrypt_stored(str(stored))
        else:
            restored[key] = stored
    return restored


def _persist_config(plain_config: dict[str, Any]) -> bool:
    """Schreibt die Konfiguration atomar (tmp + replace); Geheimnisse verschlüsselt."""
    payload: dict[str, Any] = {}
    for key in UPDATE_KEYS:
        if key not in plain_config:
            continue
        value = plain_config[key]
        if key in _SECRET_KEYS and value:
            if encrypt_secret is None:
                logger.warning("E-Commerce-Brücke: secret_codec fehlt — Geheimnis im Klartext abgelegt.")
                payload[key] = str(value)
            else:
                payload[key] = encrypt_secret(str(value))
        else:
            payload[key] = value
    try:
        _CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _CONFIG_FILE.with_name(_CONFIG_FILE.name + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(_CONFIG_FILE)
        return True
    except OSError as exc:
        logger.error(
            "E-Commerce-Brücke: Konfiguration konnte nicht nach %s geschrieben werden: %s", _CONFIG_FILE.name, exc
        )
        return False


def get_bridge_config() -> dict[str, Any]:
    """Liefert die E-Commerce- und Webhook-Einstellungen (Secrets maskiert)."""
    cfg = dict(_config)
    for key in _SECRET_KEYS:
        cfg[key + "_set"] = bool(cfg[key])
        cfg[key] = "***" + cfg[key][-4:] if len(cfg[key]) >= 12 else ("***" if cfg[key] else "")
    return cfg


def get_stored_shop_sync_credentials() -> tuple[str, str]:
    """Liefert gespeicherte Shop-Tracking-URL und Klartext-API-Token für aktive Rückmeldungen."""
    return (
        str(_config.get("shop_tracking_url") or "").strip(),
        str(_config.get("shop_tracking_token") or "").strip(),
    )


def update_bridge_config(new_config: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Aktualisiert Webhook-Tokens und Verhaltensparameter und schreibt durch (T8g-05).

    Rückgabe: (maskierte Konfiguration, persistiert) — ein PUT, dessen
    Datei-Write fehlschlägt, meldet ``persisted: False`` statt stiller Erfolg.
    """
    if "shop_tracking_url" in new_config:
        clean_url = str(new_config.get("shop_tracking_url") or "").strip()
        if clean_url:
            from backend.app.api.routes._oidc_helpers import assert_safe_public_https_url

            assert_safe_public_https_url(clean_url)
        new_config = {**new_config, "shop_tracking_url": clean_url}

    for key in UPDATE_KEYS:
        if key not in new_config:
            continue
        val = new_config[key]
        if key in _SECRET_KEYS and isinstance(val, str) and val.startswith("***"):
            continue
        _config[key] = val
    persisted = _persist_config(_config)
    return get_bridge_config(), persisted


def verify_shopify_signature(body_bytes: bytes, hmac_header: str, secret: str | None = None) -> bool:
    """Verifiziert die HMAC-SHA256 Signatur eines Shopify-Webhooks."""
    sec = secret or _config["shopify_webhook_secret"]
    if not sec:
        return False
    digest = hmac.new(sec.encode("utf-8"), body_bytes, hashlib.sha256).digest()
    expected_hmac = base64.b64encode(digest).decode("utf-8")
    return hmac.compare_digest(expected_hmac, hmac_header.strip())


def verify_woocommerce_signature(body_bytes: bytes, signature_header: str, secret: str | None = None) -> bool:
    """Verifiziert die Base64 HMAC-SHA256 Signatur von WooCommerce."""
    sec = secret or _config["woocommerce_webhook_secret"]
    if not sec:
        return False
    digest = hmac.new(sec.encode("utf-8"), body_bytes, hashlib.sha256).digest()
    expected_sig = base64.b64encode(digest).decode("utf-8")
    return hmac.compare_digest(expected_sig, signature_header.strip())


def verify_sap_erp_token(provided_token: str) -> bool:
    """Prüft das statische Bearer-Token von SAP ERP Anbindungen."""
    expected = _config["sap_erp_api_token"]
    if not expected:
        return False
    clean_token = provided_token.replace("Bearer ", "").strip()
    return hmac.compare_digest(expected, clean_token)


def verify_etsy_signature(body_bytes: bytes, signature_header: str, secret: str | None = None) -> bool:
    """Verifiziert die HMAC-SHA256 Signatur (Hex oder Base64) eines Etsy-Webhooks."""
    sec = secret or _config["etsy_webhook_secret"]
    if not sec or not signature_header:
        return False
    digest = hmac.new(sec.encode("utf-8"), body_bytes, hashlib.sha256).digest()
    expected_hex = digest.hex()
    expected_b64 = base64.b64encode(digest).decode("utf-8")
    provided = signature_header.strip()
    return hmac.compare_digest(expected_hex, provided.lower()) or hmac.compare_digest(expected_b64, provided)


def _plan_for_items(items: list[dict[str, Any]]) -> dict[str, Any]:
    from backend.app.services import finished_goods

    return finished_goods.plan_order_fulfillment(items, reserve=False)


def process_shopify_order(payload: dict[str, Any]) -> dict[str, Any]:
    """Wandelt einen Shopify-Auftrag ('orders/create') in einen PrintLab Fertigungsauftrag um."""
    order_id = str(payload.get("id", "SHOPIFY-UNKNOWN"))
    order_number = str(payload.get("order_number", payload.get("name", order_id)))
    customer = payload.get("customer") or {}
    cust_name = f"{customer.get('first_name', '')} {customer.get('last_name', '')}".strip() or "Shopify Kunde"
    cust_email = customer.get("email", "")

    items = []
    total_parts = 0
    for li in payload.get("line_items", []):
        qty = max(1, int(li.get("quantity", 1)))
        total_parts += qty
        items.append(
            {
                "line_item_id": str(li.get("id")),
                "sku": li.get("sku", "CUSTOM-3D-PART"),
                "title": li.get("title", "3D-Druck Bauteil"),
                "quantity": qty,
                "unit_price_eur": float(li.get("price", 0.0)),
                "filament_material": _config["default_material"],
                "requires_slice": True,
            }
        )

    return {
        "simulated": True,
        "source": "shopify",
        "external_order_id": order_id,
        "order_reference": f"Shopify #{order_number}",
        "customer": {
            "name": cust_name,
            "email": cust_email,
        },
        "total_items_count": len(items),
        "total_parts_quantity": total_parts,
        "status": "QUEUED" if _config["auto_queue_incoming_orders"] else "PENDING_APPROVAL",
        "currency": payload.get("currency", "EUR"),
        "total_amount_eur": float(payload.get("total_price", 0.0)),
        "items": items,
        "fulfillment_plan": _plan_for_items(items),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def process_woocommerce_order(payload: dict[str, Any]) -> dict[str, Any]:
    """Wandelt einen WooCommerce-Auftrag ('order.created') in einen PrintLab Fertigungsauftrag um."""
    order_id = str(payload.get("id", "WC-UNKNOWN"))
    billing = payload.get("billing") or {}
    cust_name = f"{billing.get('first_name', '')} {billing.get('last_name', '')}".strip() or "WooCommerce Kunde"
    cust_email = billing.get("email", "")

    items = []
    total_parts = 0
    for li in payload.get("line_items", []):
        qty = max(1, int(li.get("quantity", 1)))
        total_parts += qty
        items.append(
            {
                "line_item_id": str(li.get("id")),
                "sku": li.get("sku", "WC-PART"),
                "title": li.get("name", "WooCommerce Bauteil"),
                "quantity": qty,
                "unit_price_eur": float(li.get("price", 0.0)),
                "filament_material": _config["default_material"],
                "requires_slice": True,
            }
        )

    return {
        "simulated": True,
        "source": "woocommerce",
        "external_order_id": order_id,
        "order_reference": f"WC #{order_id}",
        "customer": {
            "name": cust_name,
            "email": cust_email,
        },
        "total_items_count": len(items),
        "total_parts_quantity": total_parts,
        "status": "QUEUED" if _config["auto_queue_incoming_orders"] else "PENDING_APPROVAL",
        "currency": payload.get("currency", "EUR"),
        "total_amount_eur": float(payload.get("total", 0.0)),
        "items": items,
        "fulfillment_plan": _plan_for_items(items),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def process_etsy_order(payload: dict[str, Any]) -> dict[str, Any]:
    """Wandelt einen Etsy-Bestell-Webhook (``receipt``) inkl. Fertigwaren-Abgleich um (E4)."""
    receipt_id = str(payload.get("receipt_id", payload.get("id", "ETSY-UNKNOWN")))
    cust_name = str(payload.get("name") or "").strip() or "Etsy Kunde"
    cust_email = str(payload.get("buyer_email") or "")

    items: list[dict[str, Any]] = []
    total_parts = 0
    for tx in payload.get("transactions", []):
        qty = max(1, int(tx.get("quantity", 1)))
        total_parts += qty
        price_raw = tx.get("price")
        if isinstance(price_raw, dict):
            divisor = max(1, int(price_raw.get("divisor") or 100))
            unit_price = float(price_raw.get("amount", 0)) / divisor
        else:
            unit_price = float(price_raw or 0.0)
        items.append(
            {
                "line_item_id": str(tx.get("transaction_id", "")),
                "sku": tx.get("sku", "ETSY-PART"),
                "title": tx.get("title", "Etsy 3D-Druck Bauteil"),
                "quantity": qty,
                "unit_price_eur": round(unit_price, 2),
                "filament_material": _config["default_material"],
                "requires_slice": True,
            }
        )

    return {
        "simulated": True,
        "source": "etsy",
        "external_order_id": receipt_id,
        "order_reference": f"Etsy #{receipt_id}",
        "customer": {
            "name": cust_name,
            "email": cust_email,
        },
        "total_items_count": len(items),
        "total_parts_quantity": total_parts,
        "status": "QUEUED" if _config["auto_queue_incoming_orders"] else "PENDING_APPROVAL",
        "currency": payload.get("currency_code", "EUR"),
        "total_amount_eur": float(payload.get("grandtotal", 0.0)),
        "items": items,
        "fulfillment_plan": _plan_for_items(items),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def process_sap_erp_order(payload: dict[str, Any]) -> dict[str, Any]:
    """Wandelt einen SAP-B2B-Werksauftrag in einen PrintLab Fertigungsauftrag um."""
    sap_doc_num = str(payload.get("sap_sales_order_id", payload.get("doc_number", "SAP-450000")))
    plant_id = str(payload.get("plant_id", "WERK-01"))
    company = str(payload.get("company_code", "1000"))

    items = []
    total_parts = 0
    for mat in payload.get("materials", []):
        qty = max(1, int(mat.get("quantity", 1)))
        total_parts += qty
        items.append(
            {
                "sku": mat.get("material_id", "MAT-001"),
                "title": mat.get("description", "Industrie-Bauteil"),
                "material_number": mat.get("material_id", "MAT-001"),
                "description": mat.get("description", "Industrie-Bauteil"),
                "quantity": qty,
                "filament_material": mat.get("filament_type", "PA-CF"),
                "priority": mat.get("priority", "HIGH"),
            }
        )

    return {
        "simulated": True,
        "source": "sap_erp",
        "external_order_id": sap_doc_num,
        "order_reference": f"SAP Doc {sap_doc_num} (Plant {plant_id})",
        "company_code": company,
        "total_items_count": len(items),
        "total_parts_quantity": total_parts,
        "status": "QUEUED",
        "required_delivery_date": payload.get("delivery_date", ""),
        "items": items,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def format_fulfillment_payload(
    order_id: str,
    tracking_number: str,
    carrier: str = "DHL",
    tracking_url: str = "",
) -> dict[str, Any]:
    """Formatiert das Rückmelde-Event für den Web-Shop oder das ERP-System."""
    return {
        "fulfillment": {
            "order_id": order_id,
            "status": "SUCCESS",
            "carrier": carrier,
            "tracking_number": tracking_number,
            "tracking_url": tracking_url
            or f"https://www.dhl.de/de/privatkunden/pakete-empfangen/verfolgen.html?piececode={tracking_number}",
            "fulfilled_at": datetime.now(timezone.utc).isoformat(),
            "notify_customer": True,
        }
    }


def _safe_csv_cell(value: Any) -> str:
    text = str(value if value is not None else "")
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def export_shipping_labels_csv(shipments: list[dict[str, Any]]) -> str:
    """Erzeugt eine UTF-8-BOM-CSV für den DHL-Geschäftskunden-Versandimport (E4)."""
    output = io.StringIO()
    output.write("\ufeff")
    writer = csv.writer(output, delimiter=";", lineterminator="\n")
    writer.writerow(
        [
            "Empfaenger",
            "Strasse",
            "Hausnummer",
            "PLZ",
            "Ort",
            "Land",
            "Referenz",
            "Gewicht_kg",
            "Sendungsnummer",
        ]
    )
    for row in shipments:
        writer.writerow(
            [
                _safe_csv_cell(row.get("recipient", "")),
                _safe_csv_cell(row.get("street", "")),
                _safe_csv_cell(row.get("house_number", "")),
                _safe_csv_cell(row.get("postal_code", "")),
                _safe_csv_cell(row.get("city", "")),
                _safe_csv_cell(row.get("country", "DE")),
                _safe_csv_cell(row.get("reference", "")),
                _safe_csv_cell(row.get("weight_kg", "0.50")),
                _safe_csv_cell(row.get("tracking_number", "")),
            ]
        )
    return output.getvalue()


# Beim Modul-Import die persistierte Konfiguration zurücklesen (Neustart überlebt
# die Konfiguration; T8g-05). Klartext-Bestand wird transparent gelesen.
try:
    _config.update(load_persisted_config())
except Exception as exc:  # noqa: BLE001 — Persistenz darf den Modul-Import nie brechen
    logger.error("E-Commerce-Brücke: Rücklesen der Konfiguration fehlgeschlagen: %s", exc)
