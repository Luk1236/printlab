"""API-Router für E-Commerce & ERP Webhook-Integrationen (Phase 24)."""

from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.database import get_db
from backend.app.core.permissions import Permission
from backend.app.services import ecommerce_fulfillment
from backend.app.services.ecommerce_bridge import (
    export_shipping_labels_csv,
    format_fulfillment_payload,
    get_bridge_config,
    get_stored_shop_sync_credentials,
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

# Alle Auftrags-Endpunkte prüfen Signatur bzw. Token und übergeben an ecommerce_fulfillment: Lagerabgleich,
# Warteschlange, gespeicherter Auftrag. Wiederholte Zustellungen derselben Bestellung ändern nichts
# (``duplicate: true`` in der Antwort).


class BridgeConfigUpdate(BaseModel):
    shopify_webhook_secret: str | None = None
    woocommerce_webhook_secret: str | None = None
    etsy_webhook_secret: str | None = None
    sap_erp_api_token: str | None = None
    shop_tracking_url: str | None = Field(default=None, max_length=500)
    shop_tracking_token: str | None = Field(default=None, max_length=300)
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
    try:
        config, persisted = update_bridge_config(updates)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not persisted:
        logger.error("E-Commerce-Brücke: PUT-Konfiguration konnte nicht persistiert werden.")
    return {**config, "persisted": persisted}


@router.post("/shopify/webhook", response_model=dict[str, Any])
async def handle_shopify_webhook(
    request: Request,
    x_shopify_hmac_sha256: str | None = Header(None),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Empfängt Shopify-Bestellungen, reserviert Fertigwaren und reiht fehlende Teile ein."""
    body_bytes = await request.body()
    # Die Signatur ist Pflicht: ohne sie (oder ohne gesetztes Geheimnis) kann jeder Bestellungen einspeisen.
    if not x_shopify_hmac_sha256 or not verify_shopify_signature(body_bytes, x_shopify_hmac_sha256):
        raise HTTPException(401, "Ungültige oder fehlende Shopify Webhook HMAC-SHA256 Signatur.")

    try:
        payload = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
    except Exception:
        raise HTTPException(400, "Ungültiges JSON-Format im Webhook-Body.")

    order = process_shopify_order(payload)
    cfg = get_bridge_config()
    return await ecommerce_fulfillment.fulfill_order_end_to_end(
        order,
        db=db,
        shipping=ecommerce_fulfillment.extract_shipping_address("shopify", payload),
        reserve_stock=True,
        enqueue_missing=bool(cfg.get("auto_queue_incoming_orders", True)),
    )


@router.post("/woocommerce/webhook", response_model=dict[str, Any])
async def handle_woocommerce_webhook(
    request: Request,
    x_wc_webhook_signature: str | None = Header(None),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Empfängt WooCommerce-Bestellungen, reserviert Fertigwaren und reiht fehlende Teile ein."""
    body_bytes = await request.body()
    # Die Signatur ist Pflicht (siehe Shopify-Empfänger).
    if not x_wc_webhook_signature or not verify_woocommerce_signature(body_bytes, x_wc_webhook_signature):
        raise HTTPException(401, "Ungültige oder fehlende WooCommerce Webhook Signatur.")

    try:
        payload = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
    except Exception:
        raise HTTPException(400, "Ungültiges JSON-Format im Webhook-Body.")

    order = process_woocommerce_order(payload)
    cfg = get_bridge_config()
    return await ecommerce_fulfillment.fulfill_order_end_to_end(
        order,
        db=db,
        shipping=ecommerce_fulfillment.extract_shipping_address("woocommerce", payload),
        reserve_stock=True,
        enqueue_missing=bool(cfg.get("auto_queue_incoming_orders", True)),
    )


@router.post("/sap-erp/order", response_model=dict[str, Any])
async def handle_sap_order(
    req: SapOrderRequest,
    authorization: str | None = Header(None),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Empfängt Fertigungsaufträge aus SAP ERP über Bearer-Token und reiht sie wie Shop-Bestellungen ein."""
    # Das Token ist Pflicht (siehe Shopify-Empfänger).
    if not authorization or not verify_sap_erp_token(authorization):
        raise HTTPException(401, "Ungültiges oder fehlendes SAP ERP API Bearer-Token.")

    cfg = get_bridge_config()
    return await ecommerce_fulfillment.fulfill_order_end_to_end(
        process_sap_erp_order(req.model_dump()),
        db=db,
        reserve_stock=True,
        enqueue_missing=bool(cfg.get("auto_queue_incoming_orders", True)),
    )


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


class OrderShipRequest(BaseModel):
    tracking_number: str = Field(..., min_length=1, max_length=120)
    carrier: str = Field("DHL", max_length=40)
    tracking_url: str = Field("", max_length=400)

    @field_validator("tracking_url")
    @classmethod
    def _http_only(cls, value: str) -> str:
        if value and not value.lower().startswith(("http://", "https://")):
            raise ValueError("tracking_url muss mit http:// oder https:// beginnen")
        return value


class OrdersCsvRequest(BaseModel):
    order_ids: list[str] | None = None


@router.post("/etsy/webhook", response_model=dict[str, Any])
async def handle_etsy_webhook(
    request: Request,
    x_etsy_signature: str | None = Header(None),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Empfängt Bestellungen aus Etsy mit HMAC-SHA256 Signaturprüfung & End-to-End Fulfillment (E4)."""
    body_bytes = await request.body()
    if not x_etsy_signature or not verify_etsy_signature(body_bytes, x_etsy_signature):
        raise HTTPException(401, "Ungültige oder fehlende Etsy Webhook Signatur.")

    try:
        payload = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
    except Exception:
        raise HTTPException(400, "Ungültiges JSON-Format im Webhook-Body.")

    order = process_etsy_order(payload)
    cfg = get_bridge_config()
    return await ecommerce_fulfillment.fulfill_order_end_to_end(
        order,
        db=db,
        shipping=ecommerce_fulfillment.extract_shipping_address("etsy", payload),
        reserve_stock=True,
        enqueue_missing=bool(cfg.get("auto_queue_incoming_orders", True)),
    )


@router.get("/orders", response_model=dict[str, Any])
async def list_ecommerce_orders(
    status: str | None = Query(None, max_length=32),
    _=RequirePermissionIfAuthEnabled(Permission.PRINTERS_READ),
) -> dict[str, Any]:
    """Listet alle eingegangenen E-Commerce-Aufträge inkl. Lager-/Queue-/Versandstatus."""
    orders = ecommerce_fulfillment.list_orders(status=status)
    return {"orders": orders, "count": len(orders)}


@router.post("/orders/{order_id}/ship", response_model=dict[str, Any])
async def ship_ecommerce_order(
    order_id: str,
    req: OrderShipRequest,
    _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
) -> dict[str, Any]:
    """Markiert einen Auftrag als versendet und erzeugt die Tracking-Rückmeldung."""
    try:
        order = await ecommerce_fulfillment.mark_order_shipped(
            order_id=order_id,
            tracking_number=req.tracking_number,
            carrier=req.carrier,
            tracking_url=req.tracking_url,
        )
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    return {"order": order}


class OrderSyncTrackingRequest(BaseModel):
    shop_url: str | None = Field(default=None, max_length=500)
    api_token: str | None = Field(default=None, max_length=300)


@router.post("/orders/{order_id}/sync-tracking", response_model=dict[str, Any])
async def sync_order_tracking_to_shop(
    order_id: str,
    req: OrderSyncTrackingRequest = Body(default_factory=OrderSyncTrackingRequest),
    _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
) -> dict[str, Any]:
    """Sendet gespeicherte Sendungsverfolgung aktiv per HTTPS-Webhook/API an den Shop."""
    stored_url, stored_token = get_stored_shop_sync_credentials()
    eff_url = (req.shop_url.strip() if req and req.shop_url else "") or stored_url
    eff_token = (req.api_token.strip() if req and req.api_token is not None else "") or stored_token
    if not eff_url:
        raise HTTPException(400, "Bitte zuerst eine HTTPS Shop-Tracking-URL konfigurieren oder mitgeben.")
    try:
        return await ecommerce_fulfillment.push_tracking_to_shop(
            order_id,
            shop_url=eff_url,
            api_token=eff_token,
        )
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/orders/shipping-labels/csv")
async def export_orders_shipping_labels_csv(
    req: OrdersCsvRequest,
    _=RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
) -> Response:
    """Exportiert DHL-CSV direkt aus gespeicherten Shop-Aufträgen (Standard: versandbereite Aufträge)."""
    csv_text = ecommerce_fulfillment.build_dhl_csv_for_orders(req.order_ids)
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="dhl_versandlabels_offen.csv"'},
    )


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
