"""Umsetzungstests für die T8g-Befunde (docs/analyse/T8-integrationen-betrieb.md, Teil G).

Deckt die Pflichttests der Umsetzung ab:
(1) Mesh-Overview ohne Token, (2) format_labels-Maskierung, (3) LAN-Guard gegen
Oktal-/Kurzform-IPv4, (4) E-Commerce-Put überlebt Neustart, (5) rtsps-Userinfo
mit ``@``/``:`` unversehrt, (6) /remote-access/disable hinter dem
Authentifizierungs-Standard, (7) Discovery-``duration``-Deckel — plus
Ergänzungen (Orca-/Obico-Token-Verschlüsselung, Frame-Cache-Cap, Stale-Verfall,
HA-Sensor-Backstop, Scan-Lokalität).
"""

import json
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from backend.app.api.routes._url_safety import assert_safe_lan_service_url
from backend.app.api.routes.metrics import format_labels
from backend.app.services import farm_mesh_relay

# ---------------------------------------------------------------------------
# (1) T8g-01 / T8g-10 / T8g-16 — Mesh
# ---------------------------------------------------------------------------


def test_mesh_overview_never_publishes_a_token():
    from backend.app.services.farm_mesh_relay import (
        get_mesh_aggregated_overview,
        register_peer_node,
        remove_peer_node,
    )

    register_peer_node(
        node_id="NODE-T8G-LEAK",
        name="Leak-Test",
        location="Ort",
        api_url="http://leak:8000",
        auth_token="sehr-geheimes-knoten-token-0815",
    )
    try:
        overview = get_mesh_aggregated_overview()
        dumped = json.dumps(overview)
        assert "sehr-geheimes-knoten-token-0815" not in dumped
        node = next(n for n in overview["remote_nodes"] if n["node_id"] == "NODE-T8G-LEAK")
        assert "auth_token" not in node
        assert node["has_auth_token"] is True
    finally:
        remove_peer_node("NODE-T8G-LEAK")


def test_mesh_nodes_decay_to_stale_and_stay_cleanable():
    from backend.app.services.farm_mesh_relay import (
        NODE_STALE_AFTER,
        get_mesh_aggregated_overview,
        record_node_heartbeat,
        register_peer_node,
        remove_peer_node,
    )

    assert timedelta(minutes=30) == NODE_STALE_AFTER
    register_peer_node("NODE-T8G-STALE", "Verfall", "Ort", "http://stale:8000")
    node = farm_mesh_relay._mesh_nodes["NODE-T8G-STALE"]
    stale_after = datetime.now(timezone.utc) - NODE_STALE_AFTER - timedelta(minutes=5)
    node["last_heartbeat"] = stale_after.isoformat()

    try:
        overview = get_mesh_aggregated_overview()
        view = next(n for n in overview["remote_nodes"] if n["node_id"] == "NODE-T8G-STALE")
        assert view["status"] == "STALE"
        assert view["last_heartbeat"]  # sichtbar im GET-Ergebnis
        assert overview["stale_nodes_count"] >= 1
        assert overview["mesh_health"] == "DEGRADED"
        # Die Leiche ist per GET-Daten löschbar (DELETE /mesh/nodes/{id}).
        node_id = view["node_id"]
        farm_mesh_relay.remove_peer_node(node_id)
        overview2 = get_mesh_aggregated_overview()
        assert not any(n["node_id"] == "NODE-T8G-STALE" for n in overview2["remote_nodes"])
    finally:
        remove_peer_node("NODE-T8G-STALE")


def test_mesh_heartbeat_does_not_auto_register(monkeypatch):
    """T8g-10: der tote Auto-Register-Zweig ist weg.

    Der Peers-Speicher ist ein Modul-Dict und lebt über die Tests im
    Prozess weiter (in der CI-Reihenfolge registerieren andere Mesh-Tests
    Knoten wie NODE-BERLIN); der Test isoliert es deshalb bewusst.
    """
    monkeypatch.setattr(farm_mesh_relay, "_mesh_nodes", {})
    result = farm_mesh_relay.record_node_heartbeat("NODE-T8G-FREMD")
    assert result["success"] is False
    assert farm_mesh_relay.list_peer_nodes() == []


@pytest.mark.asyncio
async def test_mesh_overview_is_real(async_client):
    resp = await async_client.get("/api/v1/mesh/overview")
    assert resp.status_code == 200
    assert resp.json()["simulated"] is False
    assert resp.json()["local_node"]["printers_count"] == 0  # aus der Datenbank, nicht geraten


def test_mesh_routing_ignores_a_node_that_never_answered():
    reg = farm_mesh_relay.register_peer_node("NODE-T8G-SIM", "Sim", "Ort", "http://sim:8000")
    routed = farm_mesh_relay.route_job_across_mesh("job", local_farm_busy=True)
    assert reg["node"]["status"] == "PENDING"
    assert routed.get("target_node_id") != "NODE-T8G-SIM"
    farm_mesh_relay.remove_peer_node("NODE-T8G-SIM")


# ---------------------------------------------------------------------------
# (2) T8g-02 — Prometheus-Label-Maskierung
# ---------------------------------------------------------------------------


def test_format_labels_escapes_quotes_newlines_and_backslashes():
    evil = 'a"\nprintlab_injected_total 999\n# end'
    out = format_labels(name=evil, path="c\\dir\\x")
    assert "\n" not in out  # keine neue Metrikzeile
    assert "\\n" in out and '\\"' in out and "\\\\" in out
    assert out == '{name="a\\"\\nprintlab_injected_total 999\\n# end",path="c\\\\dir\\\\x"}'


def test_format_labels_rejects_invalid_label_names():
    # Ein nicht regelkonformer Labelname wird neutralisiert statt durchgereicht.
    assert format_labels(**{"bad-name": "x"}) == ""
    assert format_labels(**{"2nd label": "x"}) == ""
    assert format_labels(ok="1", **{"bad-name": "2"}) == '{ok="1"}'


# ---------------------------------------------------------------------------
# (3) T8g-03 — LAN-Guard schließt Oktal-/Kurzform-IPv4
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "http://0x0A/",  # Hex-Ganzform
        "http://10.1/",  # Kurzform (libc-Deutung: 10.0.0.1)
        "http://0300.0.0.1/",  # Oktal-Form (192.0.0.1)
        "http://0251.0376.0251.0376/",  # Oktal-codierte Metadata-Adresse
        "http://0x7f.1/",  # Hex-Mix
        "http://1.2.3.04/",  # führende Null
        "http://10.1.2.3.4/",  # zu viele numerische Teile
    ],
)
def test_lan_tier_rejects_legacy_ipv4_spellings(url):
    with pytest.raises(ValueError, match="dotted-decimal"):
        assert_safe_lan_service_url(url, label="Test URL")


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:7912/",
        "http://10.0.0.7:3333/",
        "http://spoolman.lan:7912/",
        "https://ntfy.example.com/",
    ],
)
def test_lan_tier_still_permits_canonical_targets(url):
    assert_safe_lan_service_url(url, label="Test URL")


# ---------------------------------------------------------------------------
# (4) T8g-05 / T8g-17 — E-Commerce-Persistenz + Echo-Kennzeichnung
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ecommerce_config_survives_a_restart(async_client, monkeypatch, tmp_path):
    from backend.app.services import ecommerce_bridge as bridge

    config_file = tmp_path / "ecommerce_bridge.json"
    monkeypatch.setattr(bridge, "_CONFIG_FILE", config_file)
    snapshot = dict(bridge._config)
    try:
        resp = await async_client.put(
            "/api/v1/integrations/ecommerce/config",
            json={
                "shopify_webhook_secret": "neues-shopify-geheimnis-123456",
                "default_material": "PETG",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["persisted"] is True
        assert data["default_material"] == "PETG"
        assert "neues-shopify-geheimnis" not in json.dumps(data)

        # Auf der Platte liegt keine Klartext-Ausprägung.
        raw = config_file.read_text(encoding="utf-8")
        assert "neues-shopify-geheimnis-123456" not in raw

        # Neustart simulieren: Modul-Dict auf den Auslieferungszustand zurück,
        # dann den Import-Rücklesepfad ausführen.
        for key in bridge.UPDATE_KEYS:
            bridge._config[key] = "" if key in bridge._SECRET_KEYS else bridge._config.get(key)
        bridge._config["default_material"] = "PLA"
        restored = bridge.load_persisted_config()
        bridge._config.update(restored)
        assert bridge._config["shopify_webhook_secret"] == "neues-shopify-geheimnis-123456"
        assert bridge._config["default_material"] == "PETG"

        # Die Signaturprüfung funktioniert mit dem zurückgelesenen Geheimnis weiter.
        import base64
        import hashlib
        import hmac

        body = b'{"hello": "world"}'
        sig = base64.b64encode(hmac.new(b"neues-shopify-geheimnis-123456", body, hashlib.sha256).digest()).decode()
        assert bridge.verify_shopify_signature(body, sig) is True
    finally:
        bridge._config.update(snapshot)


@pytest.mark.asyncio
async def test_order_conversion_alone_is_marked_simulated(async_client):
    from backend.app.services.ecommerce_bridge import (
        process_sap_erp_order,
        process_shopify_order,
        process_woocommerce_order,
    )

    assert process_shopify_order({"id": 1})["simulated"] is True
    assert process_woocommerce_order({"id": 2})["simulated"] is True
    assert process_sap_erp_order({"sap_sales_order_id": "3"})["simulated"] is True


# ---------------------------------------------------------------------------
# (5) T8g-11 — rtsps-Proxy-Userinfo percent-re-encodiert
# ---------------------------------------------------------------------------


def test_rtsps_proxy_userinfo_survives_at_and_colon_password():
    from urllib.parse import unquote, urlparse

    from backend.app.services.external_camera import _proxy_userinfo, _raw_userinfo_parts

    # Fall A: Kennwort percent-kodiert notiert — der Helfer darf nicht
    # doppelt kodieren, sondern führt die Rohform unverändert durch.
    url = "rtsps://admin:p%40ss%3Aword@192.168.1.5:322/stream"
    parsed = urlparse(url)
    raw_user, raw_pass = _raw_userinfo_parts(parsed.netloc)
    userinfo = _proxy_userinfo(raw_user, raw_pass)
    assert userinfo == "admin:p%40ss%3Aword@"

    rebuilt = f"rtsp://{userinfo}127.0.0.1:9322{parsed.path}"
    reparsed = urlparse(rebuilt)
    assert reparsed.hostname == "127.0.0.1"
    assert unquote(reparsed.username or "") == "admin"
    assert unquote(reparsed.password or "") == "p@ss:word"  # nichts zerschreddert

    # Fall B: Kennwort roh notiert (mit freiliegendem @ und :) — genau der
    # Fall, den die Sanitierung bewusst durchreicht. Der Proxy-Ziel-Aufbau
    # kodiert die Strukturzeichen nach, sodass die URL eindeutig bleibt.
    raw_user2, raw_pass2 = _raw_userinfo_parts("admin:p@ss:word@192.168.1.5")
    userinfo2 = _proxy_userinfo(raw_user2, raw_pass2)
    assert userinfo2 == "admin:p%40ss%3Aword@"
    assert urlparse(f"rtsp://{userinfo2}127.0.0.1:x/").hostname == "127.0.0.1"


def test_rtsps_proxy_userinfo_without_credentials():
    from backend.app.services.external_camera import _proxy_userinfo

    assert _proxy_userinfo("", "") == ""
    assert _proxy_userinfo("user", "") == "user@"


# ---------------------------------------------------------------------------
# (6) T8g-14 — /remote-access/disable hinter dem Auth-Standard
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_disable_follows_the_auth_convention(monkeypatch):
    from backend.app.api.routes import remote_access as ra_route

    monkeypatch.setattr(ra_route, "is_auth_enabled", AsyncMock(return_value=False))
    with pytest.raises(HTTPException) as excinfo:
        await ra_route.disable(db=MagicMock())
    assert excinfo.value.status_code == 403

    # Mit eingeschalteter Anmeldung läuft die Route durch den Guard. Der
    # Serviceweg wird gstubbt: ob das Fernzugriffsprofil "supported" meldet,
    # hängt vom Betriebssystem ab (Windows nein, Linux/CI ja) — das prüft
    # dieser Test nicht, nur die Auth-Konvention.
    monkeypatch.setattr(ra_route, "is_auth_enabled", AsyncMock(return_value=True))
    stub = AsyncMock(return_value={"supported": False, "message": "stub"})
    monkeypatch.setattr(ra_route.remote_access, "disable", stub)
    result = await ra_route.disable(db=MagicMock())
    assert result["supported"] is False
    stub.assert_awaited_once()


# ---------------------------------------------------------------------------
# (7) T8g-20 — Discovery-Dauer-Deckel und lokal gebundener Scan
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_discovery_duration_is_capped(async_client, monkeypatch):
    from backend.app.api.routes import discovery as disc_route

    svc = MagicMock(is_running=False)
    svc.start = AsyncMock()
    svc.stop = AsyncMock()
    monkeypatch.setattr(disc_route, "discovery_service", svc)

    for bad in ("0.5", "999", "1e9", "61"):
        resp = await async_client.post(f"/api/v1/discovery/start?duration={bad}")
        assert resp.status_code == 422, bad
    ok = await async_client.post("/api/v1/discovery/start?duration=60")
    assert ok.status_code == 200
    svc.start.assert_awaited_once_with(duration=60.0)


@pytest.mark.asyncio
async def test_subnet_scan_is_limited_to_local_networks(async_client, monkeypatch):
    from backend.app.api.routes import discovery as disc_route

    monkeypatch.setattr(
        disc_route,
        "get_network_interfaces",
        lambda: [{"name": "eth0", "subnet": "192.168.77.0/24"}],
    )
    scanner = MagicMock(is_running=False, progress=(0, 0))
    scanner.scan_subnet = AsyncMock()
    monkeypatch.setattr(disc_route, "subnet_scanner", scanner)

    local = await async_client.post("/api/v1/discovery/scan", json={"subnet": "192.168.77.0/30", "timeout": 0.1})
    assert local.status_code == 200

    foreign = await async_client.post("/api/v1/discovery/scan", json={"subnet": "10.9.9.0/24", "timeout": 0.1})
    assert foreign.status_code == 403

    garbage = await async_client.post("/api/v1/discovery/scan", json={"subnet": "invalid-subnet", "timeout": 0.1})
    assert garbage.status_code == 422


# ---------------------------------------------------------------------------
# T8g-04 — Orca- und Obico-Tokens verschlüsselt
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_orca_tokens_are_persisted_encrypted_and_read_back(db_session):
    from backend.app.api.routes.orca_cloud import (
        _load_credentials,
        _persist_pending_device,
        _persist_tokens,
    )
    from backend.app.models.settings import Settings
    from backend.app.services.secret_codec import is_encrypted

    await _persist_tokens(
        db_session,
        None,  # Settings-Fallback
        "klartext-access-token-12345",
        "klartext-refresh-token-67890",
        datetime.now(timezone.utc) + timedelta(hours=1),
        "ops@example.com",
        "user-1",
    )
    await _persist_pending_device(db_session, None, "device-code-abcde", 5, datetime.now(timezone.utc))
    await db_session.commit()

    async def stored_value(key: str) -> str:
        from sqlalchemy import select

        result = await db_session.execute(select(Settings).where(Settings.key == key))
        return result.scalar_one().value

    assert is_encrypted(await stored_value("orca_cloud_token"))
    assert is_encrypted(await stored_value("orca_cloud_refresh_token"))
    assert "klartext-access-token-12345" not in await stored_value("orca_cloud_token")
    assert "klartext-refresh-token-67890" not in await stored_value("orca_cloud_refresh_token")
    assert "device-code-abcde" not in await stored_value("orca_cloud_pending_verifier")
    assert is_encrypted(await stored_value("orca_cloud_pending_verifier"))

    creds = await _load_credentials(db_session, None)
    assert creds.token == "klartext-access-token-12345"
    assert creds.refresh_token == "klartext-refresh-token-67890"
    assert creds.pending_device_code == "device-code-abcde"
    assert creds.user_id == "user-1"


@pytest.mark.asyncio
async def test_orca_legacy_plaintext_tokens_migrate_on_read(db_session):
    from sqlalchemy import select

    from backend.app.api.routes.orca_cloud import _SETTINGS_KEYS, _load_credentials
    from backend.app.models.settings import Settings
    from backend.app.services.secret_codec import is_encrypted

    db_session.add(Settings(key=_SETTINGS_KEYS["token"], value="bestand-klartext-token-xyz"))
    await db_session.commit()

    creds = await _load_credentials(db_session, None)
    assert creds.token == "bestand-klartext-token-xyz"  # Klartext-Bestand bleibt lesbar

    result = await db_session.execute(select(Settings).where(Settings.key == _SETTINGS_KEYS["token"]))
    stored = result.scalar_one().value
    assert is_encrypted(stored)  # Upgrade-on-read
    assert "bestand-klartext-token-xyz" not in stored


@pytest.mark.asyncio
async def test_obico_ml_token_migrates_to_encrypted_on_first_read(monkeypatch, db_session):
    from sqlalchemy import select

    from backend.app.models.settings import Settings
    from backend.app.services import obico_detection
    from backend.app.services.secret_codec import is_encrypted

    class _Ctx:
        def __init__(self):
            self.session = None

        async def __aenter__(self):
            return db_session

        async def __aexit__(self, *exc):
            return False

    db_session.add(Settings(key="obico_ml_token", value="klartext-ml-token-9f8e7d"))
    await db_session.commit()

    monkeypatch.setattr(obico_detection, "async_session", lambda: _Ctx())

    from backend.app.services.obico_detection import ObicoDetectionService

    svc = ObicoDetectionService()
    settings = await svc._load_settings()
    assert settings["ml_token"] == "klartext-ml-token-9f8e7d"

    result = await db_session.execute(select(Settings).where(Settings.key == "obico_ml_token"))
    stored = result.scalar_one().value
    assert is_encrypted(stored)
    assert "klartext-ml-token-9f8e7d" not in stored

    # Zweitlesung: die verschlüsselte Form wird transparent aufgelöst.
    settings2 = await svc._load_settings()
    assert settings2["ml_token"] == "klartext-ml-token-9f8e7d"


# ---------------------------------------------------------------------------
# T8g-08 — Frame-Cache-Cap
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_frame_cache_is_size_capped():
    from backend.app.services import obico_detection as od

    od._frame_cache.clear()
    try:
        for _ in range(od.FRAME_CACHE_MAX_ENTRIES + 10):
            await od.stash_frame(b"jpeg-bytes")
        assert len(od._frame_cache) <= od.FRAME_CACHE_MAX_ENTRIES
    finally:
        od._frame_cache.clear()


# ---------------------------------------------------------------------------
# T8g-09 — HA-Sensor-Create mit IntegrityError-Rückstop
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ha_sensor_create_race_reads_like_the_pre_check():
    from sqlalchemy.exc import IntegrityError

    from backend.app.api.routes import ha_sensors as hs_route
    from backend.app.schemas.printer_ha_sensor import PrinterHASensorCreate

    result = MagicMock()
    result.scalar_one_or_none.return_value = None  # Vorprüfung frei
    db = MagicMock()
    db.get = AsyncMock(return_value=MagicMock(id=1))
    db.execute = AsyncMock(return_value=result)
    db.commit = AsyncMock(side_effect=IntegrityError("race", None, None))
    db.rollback = AsyncMock()

    data = PrinterHASensorCreate(printer_id=1, entity_id="binary_sensor.window", name="Fenster")
    with pytest.raises(HTTPException) as excinfo:
        await hs_route.create_ha_sensor(data=data, db=db)
    assert excinfo.value.status_code == 400
    assert "already bound" in str(excinfo.value.detail)
    db.rollback.assert_awaited_once()


# ---------------------------------------------------------------------------
# T8g-06 — Dead-Letter-Reaktivierung
# ---------------------------------------------------------------------------


def test_revive_webhook_restores_a_dead_lettered_hook(monkeypatch, tmp_path):
    from backend.app.services import outbound_webhooks as ow

    store = tmp_path / "outbound_webhooks.json"
    monkeypatch.setattr(ow, "WEBHOOKS_FILE", store)
    hook = {
        "id": "wh_revive1",
        "url": "https://example.com/hook",
        "secret": "",
        "events": ["*"],
        "format": "generic",
        "description": "",
        "enabled": False,
        "dead_lettered": True,
        "failure_streak": 5,
    }
    store.write_text(json.dumps([hook]), encoding="utf-8")

    revived = ow.revive_webhook("wh_revive1")
    assert revived["enabled"] is True
    assert revived["dead_lettered"] is False
    assert revived["failure_streak"] == 0

    stored = json.loads(store.read_text(encoding="utf-8"))[0]
    assert stored["enabled"] is True and stored["dead_lettered"] is False

    with pytest.raises(ValueError):
        ow.revive_webhook("wh_unbekannt")


@pytest.mark.asyncio
async def test_revive_route_resumes_a_dead_lettered_hook(async_client, monkeypatch, tmp_path):
    from backend.app.services import outbound_webhooks as ow

    store = tmp_path / "outbound_webhooks_route.json"
    monkeypatch.setattr(ow, "WEBHOOKS_FILE", store)
    hook = {
        "id": "wh_route_revive",
        "url": "https://example.com/hook",
        "secret": "",
        "events": ["*"],
        "format": "generic",
        "description": "",
        "enabled": False,
        "dead_lettered": True,
        "failure_streak": 5,
    }
    store.write_text(json.dumps([hook]), encoding="utf-8")

    resp = await async_client.post("/api/v1/webhooks/outbound/wh_route_revive/revive")
    assert resp.status_code == 200
    assert resp.json()["webhook"]["enabled"] is True

    missing = await async_client.post("/api/v1/webhooks/outbound/wh_nirgends/revive")
    assert missing.status_code == 404
