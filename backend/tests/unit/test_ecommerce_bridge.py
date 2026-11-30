"""Unit-Tests für E-Commerce & ERP Webhook-Brücke (Phase 24)."""

import base64
import hashlib
import hmac
import json

import pytest
from httpx import AsyncClient

from backend.app.services import ecommerce_bridge, ecommerce_fulfillment
from backend.app.services.ecommerce_bridge import (
    format_fulfillment_payload,
    get_bridge_config,
    process_sap_erp_order,
    process_shopify_order,
    process_woocommerce_order,
    verify_sap_erp_token,
    verify_shopify_signature,
    verify_woocommerce_signature,
)

TEST_SHOPIFY_SECRET = "test-shopify-secret-0123456789"
TEST_WOOCOMMERCE_SECRET = "test-woocommerce-secret-0123456789"
TEST_SAP_TOKEN = "test-sap-token-0123456789"


@pytest.fixture
def configured_secrets(monkeypatch):
    """Die Empfänger haben keine Standard-Geheimnisse; die Tests setzen eigene."""
    monkeypatch.setitem(ecommerce_bridge._config, "shopify_webhook_secret", TEST_SHOPIFY_SECRET)
    monkeypatch.setitem(ecommerce_bridge._config, "woocommerce_webhook_secret", TEST_WOOCOMMERCE_SECRET)
    monkeypatch.setitem(ecommerce_bridge._config, "sap_erp_api_token", TEST_SAP_TOKEN)


@pytest.fixture
def no_secrets(monkeypatch):
    for key in ("shopify_webhook_secret", "woocommerce_webhook_secret", "sap_erp_api_token"):
        monkeypatch.setitem(ecommerce_bridge._config, key, "")


def _sign(body: bytes, secret: str) -> str:
    return base64.b64encode(hmac.new(secret.encode("utf-8"), body, hashlib.sha256).digest()).decode("utf-8")


SAMPLE_SHOPIFY_ORDER = {
    "id": 892173891,
    "order_number": 1042,
    "total_price": "89.50",
    "currency": "EUR",
    "customer": {
        "first_name": "Anna",
        "last_name": "Schmidt",
        "email": "anna.schmidt@example.com",
    },
    "line_items": [
        {"id": 11, "title": "Bambu Spool Holder", "sku": "SPOOL-HLD-01", "quantity": 2, "price": "24.50"},
        {"id": 12, "title": "Toolbox Insert", "sku": "TB-INS-02", "quantity": 1, "price": "40.50"},
    ],
}

SAMPLE_WOOCOMMERCE_ORDER = {
    "id": 5519,
    "total": "45.00",
    "currency": "EUR",
    "billing": {
        "first_name": "Maximilian",
        "last_name": "Mustermann",
        "email": "max@muster.de",
    },
    "line_items": [
        {"id": 201, "name": "Cable Clip Set", "sku": "CLIP-SET-10", "quantity": 3, "price": "15.00"},
    ],
}


def test_signature_verifications(configured_secrets) -> None:
    secret = "my_super_secret_test_key"
    payload_bytes = b'{"hello": "world"}'

    # 1. Shopify HMAC
    sig_digest = hmac.new(secret.encode("utf-8"), payload_bytes, hashlib.sha256).digest()
    valid_sig = base64.b64encode(sig_digest).decode("utf-8")

    assert verify_shopify_signature(payload_bytes, valid_sig, secret=secret) is True
    assert verify_shopify_signature(payload_bytes, "invalid_sig", secret=secret) is False

    # 2. WooCommerce HMAC
    assert verify_woocommerce_signature(payload_bytes, valid_sig, secret=secret) is True
    assert verify_woocommerce_signature(payload_bytes, "wrong", secret=secret) is False

    # 3. SAP Bearer
    assert verify_sap_erp_token(TEST_SAP_TOKEN) is True
    assert verify_sap_erp_token(f"Bearer {TEST_SAP_TOKEN}") is True
    assert verify_sap_erp_token("Bearer wrong_token") is False


def test_without_a_configured_secret_everything_is_refused(no_secrets) -> None:
    """Kein Standard-Geheimnis: Ein leeres Geheimnis darf nie eine Signatur 'bestätigen'."""
    body = b"{}"
    assert verify_shopify_signature(body, _sign(body, "")) is False
    assert verify_woocommerce_signature(body, _sign(body, "")) is False
    assert verify_sap_erp_token("") is False
    assert verify_sap_erp_token("Bearer ") is False


def test_process_shopify_order() -> None:
    res = process_shopify_order(SAMPLE_SHOPIFY_ORDER)
    assert res["source"] == "shopify"
    assert res["external_order_id"] == "892173891"
    assert res["order_reference"] == "Shopify #1042"
    assert res["customer"]["name"] == "Anna Schmidt"
    assert res["total_parts_quantity"] == 3
    assert len(res["items"]) == 2
    assert res["items"][0]["sku"] == "SPOOL-HLD-01"


def test_process_woocommerce_order() -> None:
    res = process_woocommerce_order(SAMPLE_WOOCOMMERCE_ORDER)
    assert res["source"] == "woocommerce"
    assert res["order_reference"] == "WC #5519"
    assert res["total_parts_quantity"] == 3
    assert res["items"][0]["sku"] == "CLIP-SET-10"


def test_process_sap_erp_order() -> None:
    sap_payload = {
        "sap_sales_order_id": "450091823",
        "plant_id": "DE-01",
        "company_code": "1000",
        "delivery_date": "2026-11-20",
        "materials": [
            {
                "material_id": "MAT-PA-CF-01",
                "description": "Lagerbock",
                "quantity": 10,
                "filament_type": "PA-CF",
                "priority": "HIGH",
            },
        ],
    }
    res = process_sap_erp_order(sap_payload)
    assert res["source"] == "sap_erp"
    assert res["total_parts_quantity"] == 10
    assert res["items"][0]["filament_material"] == "PA-CF"


def test_format_fulfillment_payload() -> None:
    ful = format_fulfillment_payload("ORDER-99", tracking_number="00340434234234", carrier="DHL")
    assert ful["fulfillment"]["carrier"] == "DHL"
    assert ful["fulfillment"]["tracking_number"] == "00340434234234"
    assert "dhl.de" in ful["fulfillment"]["tracking_url"]


@pytest.mark.asyncio
async def test_ecommerce_api_endpoints(async_client: AsyncClient, configured_secrets) -> None:
    # 1. Config GET: Geheimnisse nie im Klartext
    cfg = await async_client.get("/api/v1/integrations/ecommerce/config")
    assert cfg.status_code == 200
    assert cfg.json()["enabled"] is True
    assert TEST_SHOPIFY_SECRET not in json.dumps(cfg.json())

    # 2. Shopify Webhook mit gültiger Signatur
    s_body = json.dumps(SAMPLE_SHOPIFY_ORDER).encode("utf-8")
    s_resp = await async_client.post(
        "/api/v1/integrations/ecommerce/shopify/webhook",
        content=s_body,
        headers={"Content-Type": "application/json", "X-Shopify-Hmac-Sha256": _sign(s_body, TEST_SHOPIFY_SECRET)},
    )
    assert s_resp.status_code == 200
    assert s_resp.json()["source"] == "shopify"

    # 3. WooCommerce Webhook mit gültiger Signatur
    w_body = json.dumps(SAMPLE_WOOCOMMERCE_ORDER).encode("utf-8")
    w_resp = await async_client.post(
        "/api/v1/integrations/ecommerce/woocommerce/webhook",
        content=w_body,
        headers={"Content-Type": "application/json", "X-WC-Webhook-Signature": _sign(w_body, TEST_WOOCOMMERCE_SECRET)},
    )
    assert w_resp.status_code == 200
    assert w_resp.json()["source"] == "woocommerce"

    # 4. SAP Order POST mit Bearer-Token
    sap_resp = await async_client.post(
        "/api/v1/integrations/ecommerce/sap-erp/order",
        json={
            "sap_sales_order_id": "450091823",
            "plant_id": "DE-01",
            "company_code": "1000",
            "delivery_date": "2026-11-20",
            "materials": [
                {"material_id": "MAT-01", "description": "Halter", "quantity": 5},
            ],
        },
        headers={"Authorization": f"Bearer {TEST_SAP_TOKEN}"},
    )
    assert sap_resp.status_code == 200
    assert sap_resp.json()["source"] == "sap_erp"


_SAP_BODY = {
    "sap_sales_order_id": "1",
    "materials": [{"material_id": "M", "description": "x", "quantity": 1}],
}


@pytest.mark.asyncio
async def test_webhooks_without_a_signature_are_refused(async_client: AsyncClient, configured_secrets) -> None:
    """Früher wurde die Signatur nur geprüft, wenn der Header da war: ohne Header kam jede Bestellung durch."""
    body = json.dumps(SAMPLE_SHOPIFY_ORDER)
    for url in ("shopify/webhook", "woocommerce/webhook"):
        resp = await async_client.post(
            f"/api/v1/integrations/ecommerce/{url}", content=body, headers={"Content-Type": "application/json"}
        )
        assert resp.status_code == 401, url
    resp = await async_client.post("/api/v1/integrations/ecommerce/sap-erp/order", json=_SAP_BODY)
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_webhooks_with_a_wrong_signature_are_refused(async_client: AsyncClient, configured_secrets) -> None:
    body = json.dumps(SAMPLE_SHOPIFY_ORDER).encode("utf-8")
    resp = await async_client.post(
        "/api/v1/integrations/ecommerce/shopify/webhook",
        content=body,
        headers={"Content-Type": "application/json", "X-Shopify-Hmac-Sha256": _sign(body, "falsches-geheimnis")},
    )
    assert resp.status_code == 401
    resp = await async_client.post(
        "/api/v1/integrations/ecommerce/sap-erp/order", json=_SAP_BODY, headers={"Authorization": "Bearer falsch"}
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_webhooks_are_closed_until_a_secret_is_configured(async_client: AsyncClient, no_secrets) -> None:
    body = json.dumps(SAMPLE_SHOPIFY_ORDER).encode("utf-8")
    # Auch die "Signatur" mit leerem Geheimnis darf nichts öffnen
    resp = await async_client.post(
        "/api/v1/integrations/ecommerce/shopify/webhook",
        content=body,
        headers={"Content-Type": "application/json", "X-Shopify-Hmac-Sha256": _sign(body, "")},
    )
    assert resp.status_code == 401
    resp = await async_client.post(
        "/api/v1/integrations/ecommerce/sap-erp/order", json=_SAP_BODY, headers={"Authorization": "Bearer "}
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_etsy_webhook_finished_goods_coupling_and_dhl_csv(
    async_client: AsyncClient, tmp_path, monkeypatch
) -> None:
    from backend.app.services import finished_goods

    monkeypatch.setattr(finished_goods, "_STORAGE_FILE", tmp_path / "finished_goods.json")
    finished_goods.upsert_item({"sku": "ETSY-CLIP", "name": "Etsy Clip", "quantity_on_hand": 1, "bin_location": "F2"})
    monkeypatch.setitem(ecommerce_bridge._config, "etsy_webhook_secret", "etsy-secret-123456")

    etsy_payload = {
        "receipt_id": 778899,
        "name": "Max Mustermann",
        "buyer_email": "max@example.com",
        "currency_code": "EUR",
        "grandtotal": 19.90,
        "transactions": [
            {
                "transaction_id": 11,
                "sku": "ETSY-CLIP",
                "title": "Kabelclip",
                "quantity": 3,
                "price": {"amount": 650, "divisor": 100},
            }
        ],
    }
    raw = json.dumps(etsy_payload).encode("utf-8")
    sig_hex = hmac.new(b"etsy-secret-123456", raw, hashlib.sha256).hexdigest()

    bad = await async_client.post(
        "/api/v1/integrations/ecommerce/etsy/webhook",
        content=raw,
        headers={"Content-Type": "application/json", "X-Etsy-Signature": "wrong"},
    )
    assert bad.status_code == 401

    ok = await async_client.post(
        "/api/v1/integrations/ecommerce/etsy/webhook",
        content=raw,
        headers={"Content-Type": "application/json", "X-Etsy-Signature": sig_hex},
    )
    assert ok.status_code == 200
    data = ok.json()
    assert data["source"] == "etsy"
    assert data["fulfillment_plan"]["total_from_stock"] == 1
    assert data["fulfillment_plan"]["total_to_print"] == 2

    csv_resp = await async_client.post(
        "/api/v1/integrations/ecommerce/shipping-labels/csv",
        json=[
            {
                "recipient": "=SUM(A1:A2)",
                "street": "Musterweg",
                "house_number": "4",
                "postal_code": "10115",
                "city": "Berlin",
                "reference": "Etsy #778899",
                "weight_kg": 0.4,
            }
        ],
    )
    assert csv_resp.status_code == 200
    assert csv_resp.text.startswith("\ufeffEmpfaenger;Strasse;")
    assert "'=SUM(A1:A2)" in csv_resp.text


@pytest.mark.asyncio
async def test_printago_end_to_end_stock_reservation_queue_and_shipping(
    async_client: AsyncClient, db_session, tmp_path, monkeypatch, configured_secrets
) -> None:
    from sqlalchemy import select

    from backend.app.models.library import LibraryFile
    from backend.app.models.print_queue import PrintQueueItem
    from backend.app.services import finished_goods

    monkeypatch.setattr(finished_goods, "_STORAGE_FILE", tmp_path / "finished_goods.json")
    monkeypatch.setattr(ecommerce_fulfillment, "_ORDERS_FILE", tmp_path / "ecommerce_orders.json")

    lib = LibraryFile(
        filename="bracket.3mf",
        file_path=str(tmp_path / "bracket.3mf"),
        file_type="3mf",
        file_size=1024,
    )
    db_session.add(lib)
    await db_session.commit()
    await db_session.refresh(lib)

    finished_goods.upsert_item(
        {
            "sku": "BRACKET-PRO",
            "name": "Pro Halterung",
            "quantity_on_hand": 1,
            "min_stock": 1,
            "library_file_id": lib.id,
            "filament_material": "PETG",
        }
    )

    payload = {
        "id": 991122,
        "order_number": 2048,
        "total_price": "59.70",
        "currency": "EUR",
        "customer": {"first_name": "Erika", "last_name": "Muster", "email": "erika@example.de"},
        "shipping_address": {
            "name": "Erika Muster",
            "address1": "Druckerstraße",
            "address2": "12",
            "zip": "80331",
            "city": "München",
            "country_code": "DE",
        },
        "line_items": [{"id": 1, "sku": "BRACKET-PRO", "title": "Pro Halterung", "quantity": 3, "price": "19.90"}],
    }
    raw = json.dumps(payload).encode("utf-8")
    resp = await async_client.post(
        "/api/v1/integrations/ecommerce/shopify/webhook",
        content=raw,
        headers={"Content-Type": "application/json", "X-Shopify-Hmac-Sha256": _sign(raw, TEST_SHOPIFY_SECRET)},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["simulated"] is False
    assert body["order_status"] == "printing"
    assert body["fulfillment_plan"]["total_from_stock"] == 1
    assert body["fulfillment_plan"]["total_to_print"] == 2
    assert len(body["queued_item_ids"]) == 2
    assert finished_goods.get_item("BRACKET-PRO")["quantity_on_hand"] == 0

    rows = (
        (await db_session.execute(select(PrintQueueItem).where(PrintQueueItem.library_file_id == lib.id)))
        .scalars()
        .all()
    )
    assert len(rows) == 2

    orders_resp = await async_client.get("/api/v1/integrations/ecommerce/orders")
    assert orders_resp.status_code == 200
    assert orders_resp.json()["count"] == 1
    oid = body["order_id"]

    csv_resp = await async_client.post(
        "/api/v1/integrations/ecommerce/orders/shipping-labels/csv",
        json={"order_ids": [oid]},
    )
    assert csv_resp.status_code == 200
    assert "Erika Muster;Druckerstraße;12;80331;München;DE;Shopify #2048" in csv_resp.text

    ship_resp = await async_client.post(
        f"/api/v1/integrations/ecommerce/orders/{oid}/ship",
        json={"tracking_number": "0034043400001122", "carrier": "DHL"},
    )
    assert ship_resp.status_code == 200
    assert ship_resp.json()["order"]["order_status"] == "shipped"
    assert ship_resp.json()["order"]["tracking"]["tracking_number"] == "0034043400001122"


@pytest.mark.asyncio
async def test_closed_loop_completion_and_tracking_sync(async_client, db_session, monkeypatch, tmp_path):
    import httpx

    from backend.app.models.library import LibraryFile
    from backend.app.services import ecommerce_fulfillment, finished_goods

    monkeypatch.setattr(finished_goods, "_STORAGE_FILE", tmp_path / "finished_goods.json")
    monkeypatch.setattr(ecommerce_fulfillment, "_ORDERS_FILE", tmp_path / "ecommerce_orders.json")

    lib = LibraryFile(
        filename="clip.3mf",
        file_path=str(tmp_path / "clip.3mf"),
        file_type="3mf",
        file_size=512,
    )
    db_session.add(lib)
    await db_session.commit()
    await db_session.refresh(lib)

    finished_goods.upsert_item(
        {
            "sku": "CLIP-X",
            "name": "Clip",
            "quantity_on_hand": 0,
            "min_stock": 1,
            "library_file_id": lib.id,
            "filament_material": "PETG",
        }
    )

    order = await ecommerce_fulfillment.fulfill_order_end_to_end(
        {
            "source": "shopify",
            "external_order_id": "9001",
            "order_id": "shopify-9001",
            "items": [{"sku": "CLIP-X", "name": "Clip", "quantity": 1}],
        },
        db=db_session,
        shipping={"recipient": "Max Mustermann", "city": "Berlin", "postal_code": "10115", "country": "DE"},
    )
    oid = order["order_id"]
    qid = order["queued_item_ids"][0]
    assert order["order_status"] == "printing"

    ready_orders = await ecommerce_fulfillment.on_queue_item_completed(qid)
    assert any(o.get("order_id") == oid for o in ready_orders)
    updated = ecommerce_fulfillment.get_order(oid)
    assert updated is not None
    assert updated["order_status"] == "ready_to_ship"
    assert updated["completed_item_ids"] == [qid]

    await ecommerce_fulfillment.mark_order_shipped(oid, tracking_number="DHL-998877", carrier="DHL")

    captured: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(
            {
                "url": str(request.url),
                "headers": dict(request.headers),
                "body": json.loads(request.content.decode("utf-8")),
            }
        )
        return httpx.Response(201, json={"fulfillment": {"id": 555, "status": "success"}})

    orig_validator = ecommerce_fulfillment.assert_safe_public_https_url
    monkeypatch.setattr(ecommerce_fulfillment, "assert_safe_public_https_url", lambda url, **_kw: url)
    res = await ecommerce_fulfillment.push_tracking_to_shop(
        oid,
        shop_url="https://demo-shop.myshopify.com/webhook",
        api_token="shpat_secret_123",
        transport=httpx.MockTransport(handler),
    )
    assert res["synced"] is True
    assert res["status_code"] == 201
    assert captured[0]["headers"]["authorization"] == "Bearer shpat_secret_123"
    assert captured[0]["body"]["fulfillment"]["tracking_number"] == "DHL-998877"

    # SSRF-Schutz greift bei lokalem/privatem Ziel über die API-Route
    monkeypatch.setattr(ecommerce_fulfillment, "assert_safe_public_https_url", orig_validator)
    bad_sync = await async_client.post(
        f"/api/v1/integrations/ecommerce/orders/{oid}/sync-tracking",
        json={"shop_url": "http://127.0.0.1:8080", "api_token": "tok"},
    )
    assert bad_sync.status_code == 400

    # Gespeicherte Shop-URL + Token (SSRF-geprüft & maskiert gespeichert)
    from backend.app.services import ecommerce_bridge

    monkeypatch.setattr(ecommerce_bridge, "_CONFIG_FILE", tmp_path / "ecommerce_bridge.json")
    cfg_resp = await async_client.put(
        "/api/v1/integrations/ecommerce/config",
        json={"shop_tracking_url": "https://shop.example.org/fulfillments", "shop_tracking_token": "stored_tok_xyz"},
    )
    assert cfg_resp.status_code == 200
    assert cfg_resp.json()["shop_tracking_token_set"] is True
    assert cfg_resp.json()["shop_tracking_token"].startswith("***")

    monkeypatch.setattr(ecommerce_fulfillment, "assert_safe_public_https_url", lambda url, **_kw: url)
    import httpx as _httpx

    called: list[str] = []

    def stored_handler(request: _httpx.Request) -> _httpx.Response:
        called.append(f"{request.url}|{request.headers.get('authorization')}")
        return _httpx.Response(200, json={"ok": True})

    orig_push = ecommerce_fulfillment.push_tracking_to_shop

    async def patched_push(order_id_arg: str, *, shop_url: str, api_token: str = "", transport=None):
        return await orig_push(
            order_id_arg,
            shop_url=shop_url,
            api_token=api_token,
            transport=_httpx.MockTransport(stored_handler),
        )

    monkeypatch.setattr(ecommerce_fulfillment, "push_tracking_to_shop", patched_push)
    sync_stored = await async_client.post(f"/api/v1/integrations/ecommerce/orders/{oid}/sync-tracking")
    assert sync_stored.status_code == 200
    assert sync_stored.json()["synced"] is True
    assert called == ["https://shop.example.org/fulfillments|Bearer stored_tok_xyz"]
