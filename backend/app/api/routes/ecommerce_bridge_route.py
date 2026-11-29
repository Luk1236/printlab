"""API-Router für E-Commerce & ERP Webhook-Integrationen (Phase 24)."""

from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator

from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.permissions import Permission
from backend.app.services.ecommerce_bridge import (
    export_shipping_labels_csv,
    format_fulfillment_payload,
    get_bridge_config,
    process_etsy_order,
    process_sap_erp_order,
    process_shopify_order,
    process_woocommerce_order,
    update_bridge_config,
    verify_etsy_signature,
    verify_sap_erp_token,
    verify_shopify_signature,
    verify_woocommerce_signature,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/integrations/ecommerce", tags=["ecommerce-integrations"])

# T8g-17: Die Auftrags-Endpunkte sind ein Echo-Stub — sie prüfen die Signatur
# und geben den umgeformten Auftrag als Antwort zurück; es entsteht kein
# Warteschlangeneintrag und der Fulfillment-Abgleich (format_fulfillment_payload)
# wird nie versendet. Die Antworten sind deshalb mit ``simulated: true``
# gekennzeichnet.


class BridgeConfigUpdate(BaseModel):
    shopify_webhook_secret: str | None = None
    woocommerce_webhook_secret: str | None = None
    etsy_webhook_secret: str | None = None
    sap_erp_api_token: str | None = None
    auto_queue_incoming_orders: bool | None = None
    default_material: str | None = None


class SapOrderRequest(BaseModel):
    sap_sales_order_id: str = Field(..., description="SAP Belegnummer")
    plant_id: str = Field("1000", description="Werkskennung")
    company_code: str = Field("1000")
    delivery_date: str = Field("", description="Wunschlieferdatum (ISO)")
    materials: list[dict[str, Any]] = Field(..., min_length=1)


class FulfillmentEventRequest(BaseModel):
    order_id: str
    tracking_number: str
    carrier: str = "DHL"
    tracking_url: str = ""

    @field_validator("tracking_url")
    @classmethod
    def _http_only(cls, value: str) -> str:
        # Der Link landet im Rückmelde-Event für den Web-Shop und wird dort angezeigt: nur http(s), kein javascript:
        if value and not value.lower().startswith(("http://", "https://")):
            raise ValueError("tracking_url muss mit http:// oder https:// beginnen")
        return value


@router.get("/config", response_model=dict[str, Any])
async def get_config(
    _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
) -> dict[str, Any]:
    """Liefert die Konfiguration der E-Commerce-Brücke."""
    return get_bridge_config()


@router.put("/config", response_model=dict[str, Any])
async def update_config(
    req: BridgeConfigUpdate,
    _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
) -> dict[str, Any]:
    """Aktualisiert Webhook-Secrets und Standardparameter; schreibt durch (T8g-05).

    Die Konfiguration wird sofort persistiert (Geheimnisse verschlüsselt);
    die Antwort kennzeichnet das mit ``persisted: true``. Ein Neustart verliest
    die Konfiguration wieder — bisher waren UI-gesetzte Secrets nach einem
    Neustart still weg.
    """
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    config, persisted = update_bridge_config(updates)
    if not persisted:
        logger.error("E-Commerce-Brücke: PUT-Konfiguration konnte nicht persistiert werden.")
    return {**config, "persisted": persisted}


@router.post("/shopify/webhook", response_model=dict[str, Any])
async def handle_shopify_webhook(
    request: Request,
    x_shopify_hmac_sha256: str | None = Header(None),
) -> dict[str, Any]:
    """Empfängt Bestellungen aus Shopify ('orders/create') mit Signaturprüfung.

    Echo-Stub (T8g-17): der umgeformte Auftrag wird als Antwort zurückgegeben,
    es entsteht keine Warteschlangeneintrag — daher ``simulated: true``.
    """
    body_bytes = await request.body()
    # Die Signatur ist Pflicht: ohne sie (oder ohne gesetztes Geheimnis) kann jeder Bestellungen einspeisen.
    if not x_shopify_hmac_sha256 or not verify_shopify_signature(body_bytes, x_shopify_hmac_sha256):
        raise HTTPException(401, "Ungültige oder fehlende Shopify Webhook HMAC-SHA256 Signatur.")

    try:
        payload = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
    except Exception:
        raise HTTPException(400, "Ungültiges JSON-Format im Webhook-Body.")

    return process_shopify_order(payload)


@router.post("/woocommerce/webhook", response_model=dict[str, Any])
async def handle_woocommerce_webhook(
    request: Request,
    x_wc_webhook_signature: str | None = Header(None),
) -> dict[str, Any]:
    """Empfängt Bestellungen aus WooCommerce ('order.created') mit Signaturprüfung.

    Echo-Stub (T8g-17), siehe den Shopify-Empfänger — ``simulated: true``.
    """
    body_bytes = await request.body()
    # Die Signatur ist Pflicht (siehe Shopify-Empfänger).
    if not x_wc_webhook_signature or not verify_woocommerce_signature(body_bytes, x_wc_webhook_signature):
        raise HTTPException(401, "Ungültige oder fehlende WooCommerce Webhook Signatur.")

    try:
        payload = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
    except Exception:
        raise HTTPException(400, "Ungültiges JSON-Format im Webhook-Body.")

    return process_woocommerce_order(payload)


@router.post("/sap-erp/order", response_model=dict[str, Any])
async def handle_sap_order(
    req: SapOrderRequest,
    authorization: str | None = Header(None),
) -> dict[str, Any]:
    """Empfängt Fertigungsaufträge aus SAP ERP Systemen über Bearer-Token.

    Echo-Stub (T8g-17), siehe den Shopify-Empfänger — ``simulated: true``.
    """
    # Das Token ist Pflicht (siehe Shopify-Empfänger).
    if not authorization or not verify_sap_erp_token(authorization):
        raise HTTPException(401, "Ungültiges oder fehlendes SAP ERP API Bearer-Token.")

    return process_sap_erp_order(req.model_dump())


class ShippingLabelRow(BaseModel):
    recipient: str = Field(..., min_length=1, max_length=120)
    street: str = Field("", max_length=120)
    house_number: str = Field("", max_length=20)
    postal_code: str = Field("", max_length=20)
    city: str = Field("", max_length=80)
    country: str = Field("DE", max_length=10)
    reference: str = Field("", max_length=80)
    weight_kg: float = Field(0.5, ge=0.01, le=100.0)
    tracking_number: str = Field("", max_length=80)


@router.post("/etsy/webhook", response_model=dict[str, Any])
async def handle_etsy_webhook(
    request: Request,
    x_etsy_signature: str | None = Header(None),
) -> dict[str, Any]:
    """Empfängt Bestellungen aus Etsy mit HMAC-SHA256 Signaturprüfung (E4)."""
    body_bytes = await request.body()
    if not x_etsy_signature or not verify_etsy_signature(body_bytes, x_etsy_signature):
        raise HTTPException(401, "Ungültige oder fehlende Etsy Webhook Signatur.")

    try:
        payload = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
    except Exception:
        raise HTTPException(400, "Ungültiges JSON-Format im Webhook-Body.")

    return process_etsy_order(payload)


@router.post("/shipping-labels/csv")
async def export_dhl_shipping_labels_csv(
    shipments: list[ShippingLabelRow],
    _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
) -> Response:
    """Exportiert DHL-Geschäftskunden-Versandetiketten als UTF-8-BOM-CSV (E4)."""
    csv_text = export_shipping_labels_csv([s.model_dump() for s in shipments])
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="dhl_versandlabels.csv"'},
    )


@router.post("/fulfillment/preview", response_model=dict[str, Any])
async def preview_fulfillment_payload(
    req: FulfillmentEventRequest,
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
) -> dict[str, Any]:
    """Erzeugt das Rückmelde-Event für den Web-Shop mit Sendungsverfolgung (Vorschau, T8g-17: nie versendet)."""
    return format_fulfillment_payload(
        order_id=req.order_id,
        tracking_number=req.tracking_number,
        carrier=req.carrier,
        tracking_url=req.tracking_url,
    )
