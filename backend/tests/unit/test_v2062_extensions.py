"""Tests für v2.0.62 Erweiterungen (Energie-Tarife, Portal-Embed & Anfragen, Backup-Integrität)."""

from __future__ import annotations

import sqlite3
import zipfile
from pathlib import Path

import httpx
import pytest


@pytest.mark.asyncio
async def test_energy_tariff_providers_and_routes(async_client, monkeypatch, tmp_path):
    from datetime import UTC, datetime

    from backend.app.services import energy_tariff

    monkeypatch.setattr(energy_tariff, "_CONFIG_FILE", tmp_path / "energy_tariff.json")
    monkeypatch.setattr(energy_tariff, "_config", dict(energy_tariff._config))

    cfg = energy_tariff.update_tariff_config(
        {
            "enabled": True,
            "provider": "awattar_de",
            "max_price_ct_kwh": 25.0,
            "min_solar_surplus_w": 500.0,
            "api_token": "secret-tibber-token",
        }
    )
    assert cfg["enabled"] is True
    assert cfg["api_token_set"] is True
    assert "secret-tibber-token" not in (tmp_path / "energy_tariff.json").read_text(encoding="utf-8")

    # aWATTar DE liefert EUR/MWh: 185.0 EUR/MWh = 18.5 ct/kWh (< 25 ct Limit -> druckfrei)
    now_ms = int(datetime.now(UTC).timestamp() * 1000)

    def awattar_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": [
                    {"start_timestamp": now_ms - 60_000, "end_timestamp": now_ms + 3_540_000, "marketprice": 185.0}
                ]
            },
        )

    win_ok = await energy_tariff.evaluate_dispatch_window(transport=httpx.MockTransport(awattar_handler))
    assert win_ok["allow_start"] is True
    assert win_ok["current_price_ct_kwh"] == pytest.approx(18.5)

    # Tibber-Provider: 0.42 EUR/kWh = 42.0 ct/kWh (> 25 ct Limit -> warten)
    energy_tariff.update_tariff_config({"provider": "tibber", "api_token": "tok"})

    def tibber_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": {"viewer": {"homes": [{"currentSubscription": {"priceInfo": {"current": {"total": 0.42}}}}]}}
            },
        )

    win_tibber = await energy_tariff.evaluate_dispatch_window(transport=httpx.MockTransport(tibber_handler))
    assert win_tibber["allow_start"] is False
    assert win_tibber["current_price_ct_kwh"] == pytest.approx(42.0)

    # Home Assistant PV-Überschuss: 750 W >= 500 W -> Freigabe
    energy_tariff.update_tariff_config({"provider": "ha_solar"})
    win_solar = await energy_tariff.evaluate_dispatch_window(solar_surplus_w=750.0)
    assert win_solar["allow_start"] is True
    assert "750 W" in win_solar["reason"]

    # API-Routen
    put_resp = await async_client.put(
        "/api/v1/energy-tariff/config",
        json={"enabled": True, "provider": "manual", "manual_price_ct_kwh": 45.0, "max_price_ct_kwh": 30.0},
    )
    assert put_resp.status_code == 200
    win_resp = await async_client.get("/api/v1/energy-tariff/window")
    assert win_resp.status_code == 200
    assert win_resp.json()["allow_start"] is False

    cost_resp = await async_client.get("/api/v1/energy-tariff/cost-estimate?kwh=2.5")
    assert cost_resp.status_code == 200
    assert cost_resp.json()["cost_eur"] == pytest.approx(1.125)


@pytest.mark.asyncio
async def test_customer_portal_embed_and_inquiry_flow(async_client, monkeypatch, tmp_path):
    from backend.app.api.routes import customer_portal_route

    monkeypatch.setattr(customer_portal_route, "_INQUIRIES_FILE", tmp_path / "portal_inquiries.json")
    customer_portal_route._hits.clear()

    js_resp = await async_client.get("/api/v1/portal/embed.js")
    assert js_resp.status_code == 200
    assert "application/javascript" in js_resp.headers["content-type"]
    assert "/portal?embed=1" in js_resp.text

    inq_resp = await async_client.post(
        "/api/v1/portal/inquiry",
        json={"name": "Anna Kunde", "email": "anna@example.de", "quote_id": "q_42", "notes": "PETG schwarz, 10 Stück"},
    )
    assert inq_resp.status_code == 200
    assert inq_resp.json()["status"] == "received"

    list_resp = await async_client.get("/api/v1/portal/inquiries")
    assert list_resp.status_code == 200
    data = list_resp.json()
    assert data["count"] == 1
    assert data["inquiries"][0]["name"] == "Anna Kunde"
    assert data["inquiries"][0]["quote_id"] == "q_42"
    # Ohne TRUSTED_FRAME_ORIGINS darf keine fremde Seite einbetten; die Oberfläche warnt dann.
    assert isinstance(data["trusted_frame_origins"], list)


@pytest.mark.asyncio
async def test_backup_integrity_verification_and_route(async_client, monkeypatch, tmp_path):
    from backend.app.services.backup_verify import verify_backup_zip
    from backend.app.services.local_backup import local_backup_service

    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()

    # Gültige SQLite-DB erzeugen und als ZIP packen
    db_path = tmp_path / "bambuddy.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE demo (id INTEGER PRIMARY KEY, name TEXT)")
    conn.execute("INSERT INTO demo (name) VALUES ('ok')")
    conn.commit()
    conn.close()

    good_zip = backup_dir / "printlab-backup-good.zip"
    with zipfile.ZipFile(good_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(db_path, arcname="bambuddy.db")

    ok_report = verify_backup_zip(good_zip)
    assert ok_report["ok"] is True
    assert ok_report["zip_valid"] is True
    assert ok_report["db_integrity"]["bambuddy.db"] == "ok"

    # Korrupte SQLite-DB als ZIP packen
    bad_zip = backup_dir / "printlab-backup-corrupt.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("bambuddy.db", b"not-a-valid-sqlite-database-at-all")

    bad_report = verify_backup_zip(bad_zip)
    assert bad_report["ok"] is False

    async def fake_load_settings():
        return {"path": str(backup_dir)}

    monkeypatch.setattr(local_backup_service, "_load_settings", fake_load_settings)

    route_ok = await async_client.post("/api/v1/local-backup/backups/printlab-backup-good.zip/verify")
    assert route_ok.status_code == 200
    assert route_ok.json()["ok"] is True

    route_missing = await async_client.post("/api/v1/local-backup/backups/printlab-backup-missing.zip/verify")
    assert route_missing.status_code == 404


@pytest.mark.asyncio
async def test_v2063_paket1_and_2_security_scheduler_portal_status(async_client, db_session, monkeypatch, tmp_path):
    from sqlalchemy import select

    from backend.app.api.routes import customer_portal_route
    from backend.app.models.print_queue import PrintQueueItem
    from backend.app.models.settings import Settings
    from backend.app.services import energy_tariff
    from backend.app.services.scheduler.queue_pass import QueuePass
    from backend.app.services.secret_codec import is_encrypted

    # 1) obico_ml_token wird beim PUT /settings verschlüsselt in DB gespeichert & maskiert ausgeliefert
    put_obico = await async_client.put("/api/v1/settings/", json={"obico_ml_token": "secret-obico-9988"})
    assert put_obico.status_code == 200
    assert put_obico.json()["obico_ml_token"] == "***"
    raw_row = (await db_session.execute(select(Settings).where(Settings.key == "obico_ml_token"))).scalar_one()
    assert is_encrypted(raw_row.value)
    assert "secret-obico-9988" not in raw_row.value

    # '***' beim erneuten Speichern überschreibt den gespeicherten Token nicht
    await async_client.put("/api/v1/settings/", json={"obico_ml_token": "***"})
    raw_row_after = (await db_session.execute(select(Settings).where(Settings.key == "obico_ml_token"))).scalar_one()
    assert raw_row_after.value == raw_row.value

    # 2) Energy-Tariff Scheduler Hold (normal prio 1 wartet; Eilig prio 2 überspringt Sperre)
    monkeypatch.setattr(energy_tariff, "_CONFIG_FILE", tmp_path / "energy_tariff.json")
    monkeypatch.setattr(energy_tariff, "_config", dict(energy_tariff._config))
    energy_tariff.update_tariff_config(
        {"enabled": True, "provider": "manual", "manual_price_ct_kwh": 45.0, "max_price_ct_kwh": 25.0}
    )

    dummy_scheduler = type("DummySched", (), {})()
    qpass = QueuePass(dummy_scheduler)
    qpass.db = db_session
    qpass.skip_reasons = {}
    qpass.energy_window = await energy_tariff.evaluate_dispatch_window()
    held_calls: list[tuple[int, str | None]] = []

    async def fake_hold(item, reason):
        held_calls.append((item.id, reason))

    selected_items: list[int] = []

    async def fake_pinned(item):
        selected_items.append(item.id)

    qpass.hold_item = fake_hold
    qpass._select_pinned = fake_pinned

    normal_item = PrintQueueItem(id=101, printer_id=1, priority=1, manual_start=False)
    urgent_item = PrintQueueItem(id=102, printer_id=1, priority=2, manual_start=False)
    await qpass._select_item(normal_item)
    await qpass._select_item(urgent_item)

    assert held_calls and held_calls[0][0] == 101 and "Stromtarif/PV" in (held_calls[0][1] or "")
    assert qpass.skip_reasons["energy_tariff_wait"] == 1
    assert selected_items == [102]

    # 3) Portal-Anfrage Status-Update (PATCH /portal/inquiries/{id})
    monkeypatch.setattr(customer_portal_route, "_INQUIRIES_FILE", tmp_path / "portal_inquiries.json")
    customer_portal_route._hits.clear()
    inq_resp = await async_client.post(
        "/api/v1/portal/inquiry",
        json={"name": "Max", "email": "max@example.de", "notes": "10x Halter"},
    )
    inq_id = inq_resp.json()["inquiry_id"]
    patch_resp = await async_client.patch(f"/api/v1/portal/inquiries/{inq_id}", json={"status": "quoted"})
    assert patch_resp.status_code == 200
    assert patch_resp.json()["inquiry"]["status"] == "quoted"
