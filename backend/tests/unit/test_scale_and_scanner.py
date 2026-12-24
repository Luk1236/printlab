"""Unit-Tests für HX711 Spulen-Wägezelle und Handscanner-Workflow (Phase 21).

T7d-01/T7d-02: sowohl der HX711-Waagen-Stub als auch der Handscanner-Stub
stehen hinter Einstellungs-Schaltern (``scale_stub_enabled`` /
``scanner_stub_enabled``, jeweils Standard: aus). Ausgeschaltet antworten die
Endpunkte mit 503 und es entsteht kein Erfolg und kein Datenbankeintrag;
eingeschaltet tragen die Antworten ``simulated: true``. Die
Preflight-Prüfung ("can_safely_print") meldet ohne echte Hardware **nie**
True.
"""

import pytest
from httpx import AsyncClient

from backend.app.services import spool_scale_hx711 as scale
from backend.app.services.handheld_scanner import (
    assign_spool_to_printer_slot,
    process_barcode_input,
)
from backend.app.services.spool_scale_hx711 import (
    calibrate_scale,
    get_empty_spool_tare,
    get_scale_status,
    read_spool_net_weight,
    tare_scale,
    verify_job_filament_preflight,
)


@pytest.fixture(autouse=True)
def scale_state_in_tmp(tmp_path, monkeypatch):
    """T10-04: Kalibrierung/Tara persistieren nach data/hx711_scale.json —
    die Tests lenken die Datei in ein tmp-Verzeichnis, damit der Arbeitsbaum
    unberührt bleibt."""
    monkeypatch.setattr(scale, "STATE_FILE", tmp_path / "hx711_scale.json")
    monkeypatch.setattr(scale, "DATA_DIR", tmp_path)


def test_spool_tare_weights() -> None:
    assert get_empty_spool_tare("bambu_reusable") == 230.0
    assert get_empty_spool_tare("polymaker") == 240.0
    assert get_empty_spool_tare("prusament") == 195.0
    assert get_empty_spool_tare("cardboard") == 180.0
    assert get_empty_spool_tare("custom", custom_tare=215.5) == 215.5


def test_scale_tare_and_calibration() -> None:
    t_res = tare_scale()
    assert t_res["success"] is True

    c_res = calibrate_scale(known_weight_grams=500.0, raw_reading=210000.0)
    assert c_res["success"] is True
    assert c_res["calibration_factor"] == 420.0

    stat = get_scale_status()
    assert stat["is_active"] is True
    assert "bambu_reusable" in stat["spool_profiles"]


def test_read_spool_net_weight() -> None:
    # 1000g Gesamtgewicht auf der Waage, Bambu Spule (230g Tara) -> 770g Netto
    res = read_spool_net_weight(spool_type="bambu_reusable", mock_gross_grams=1000.0)
    assert res["gross_weight_grams"] == 1000.0
    assert res["tare_weight_grams"] == 230.0
    assert res["net_filament_grams"] == 770.0


def test_spool_preflight_is_never_safe_without_real_hardware() -> None:
    """T7d-02: ohne echte Wägezelle gibt die Preflight-Prüfung nie „safe“."""
    ok_res = verify_job_filament_preflight(
        required_grams=400.0,
        spool_type="bambu_reusable",
        safety_margin_grams=15.0,
        mock_gross_grams=1000.0,
    )
    # Selbst mit scheinbar ausreichend Material auf der (simulierten) Spule
    # gilt: keine echte Hardware → keine Freigabe, sondern neutrales Ergebnis
    # mit Grund.
    assert ok_res["can_safely_print"] is False
    assert ok_res["hardware_available"] is False
    assert ok_res["simulated"] is True
    assert "Keine echte Wägezelle" in ok_res["warning"]

    # Auch ein (simulierter) Mangel bleibt ein Mangel — aber nie eine Freigabe.
    fail_res = verify_job_filament_preflight(
        required_grams=800.0,
        spool_type="bambu_reusable",
        safety_margin_grams=10.0,
        mock_gross_grams=1000.0,
    )
    assert fail_res["can_safely_print"] is False
    assert "Keine echte Wägezelle" in fail_res["warning"]


def test_calibration_survives_a_reload(tmp_path) -> None:
    """T10-04: Faktor und Tara überleben einen Neustart (Persistenz + Lade)."""
    calib = calibrate_scale(known_weight_grams=500.0, raw_reading=210000.0)
    tare = tare_scale()
    assert (tmp_path / "hx711_scale.json").is_file()

    # "Neustart": Zustand auf die Import-Defaults zurück, dann laden.
    scale._state.update(calibration_factor=420.0, tare_offset=42000.0, simulated_gross_grams=980.0)
    scale.load_state()
    assert scale._state["calibration_factor"] == calib["calibration_factor"] == 420.0
    assert scale._state["tare_offset"] == tare["tare_offset"]


def test_load_state_without_a_file_keeps_the_current_values(tmp_path, monkeypatch) -> None:
    """Ohne Datei (frische Installation) ändert load_state nichts."""
    monkeypatch.setattr(scale, "STATE_FILE", tmp_path / "does_not_exist.json")
    scale._state["calibration_factor"] = 555.0
    try:
        scale.load_state()
        assert scale._state["calibration_factor"] == 555.0
    finally:
        scale._state["calibration_factor"] = 420.0


def test_load_state_survives_a_corrupted_state_file(tmp_path, monkeypatch) -> None:
    """Eine unlesbare (kaputte) Datei wird ignoriert, Defaults bleiben."""
    state_file = tmp_path / "hx711_scale.json"
    state_file.write_text("{ nicht-json", encoding="utf-8")
    monkeypatch.setattr(scale, "STATE_FILE", state_file)
    scale._state["calibration_factor"] = 777.0
    try:
        scale.load_state()
        assert scale._state["calibration_factor"] == 777.0
    finally:
        scale._state["calibration_factor"] = 420.0


def test_handheld_scanner_classifies_without_fabricated_inventory() -> None:
    """Ohne Simulation liefert der Scanner nur die Klassifikation (T7d-01)."""
    s_res = process_barcode_input("SPOOL-10482")
    assert s_res["action_type"] == "spool_identify"
    assert s_res["matched_entity"] == {"spool_id": "10482"}
    assert "remaining_grams" not in s_res["matched_entity"]
    assert "simulated" not in s_res

    num_res = process_barcode_input("42")
    assert num_res["action_type"] == "spool_identify"
    assert num_res["matched_entity"] == {"spool_id": "42"}

    o_res = process_barcode_input("ORD-2026-0091")
    assert o_res["action_type"] == "order_update"
    assert o_res["matched_entity"] == {"order_id": "2026-0091"}


def test_handheld_scanner_simulated_mode_is_marked() -> None:
    """Mit Simulation bleiben die Demo-Daten, aber ausdrücklich markiert."""
    s_res = process_barcode_input("SPOOL-10482", simulated=True)
    assert s_res["simulated"] is True
    assert s_res["matched_entity"]["spool_id"] == "10482"

    assign = assign_spool_to_printer_slot(spool_id="10482", printer_id="P1", tray_slot=2, simulated=True)
    assert assign["success"] is True
    assert assign["simulated"] is True
    assert assign["tray_slot"] == 2


def test_handheld_scanner_slot_assignment_rejected_without_simulated() -> None:
    """T7d-01: ohne Simulation wird kein „Erfolg“ gemeldet."""
    with pytest.raises(ValueError):
        assign_spool_to_printer_slot(spool_id="10482", printer_id="P1", tray_slot=2)


@pytest.mark.asyncio
async def test_scale_and_scanner_api_endpoints_disabled_by_default(async_client: AsyncClient) -> None:
    """Standard (Schalter aus) → 503 mit Handlungsvorschlag; kein Erfolg."""
    # Scale Status bleibt erreichbar (ehrliche Anzeige), Mess-/Schreibendpunkte nicht.
    st_resp = await async_client.get("/api/v1/hardware/scale/status")
    assert st_resp.status_code == 200
    assert st_resp.json()["stub_enabled"] is False

    t_resp = await async_client.post("/api/v1/hardware/scale/tare")
    assert t_resp.status_code == 503
    assert "Waagen-Hardware" in t_resp.json()["detail"]

    r_resp = await async_client.post(
        "/api/v1/hardware/scale/read-spool",
        json={"spool_type": "bambu_reusable"},
    )
    assert r_resp.status_code == 503

    pf_resp = await async_client.post(
        "/api/v1/hardware/scale/verify-preflight",
        json={"required_grams": 120.0, "spool_type": "bambu_reusable"},
    )
    assert pf_resp.status_code == 503

    sc_resp = await async_client.post(
        "/api/v1/hardware/scanner/scan",
        json={"raw_barcode": "SPOOL:502"},
    )
    assert sc_resp.status_code == 200  # ohne Simulation gegen die Datenbank
    assert (sc_resp.json()["found"], sc_resp.json()["simulated"]) == (False, False)

    as_resp = await async_client.post(
        "/api/v1/hardware/scanner/assign-spool-to-slot",
        json={"spool_id": "502", "printer_id": "P1", "tray_slot": 1},
    )
    assert as_resp.status_code == 400


@pytest.mark.asyncio
async def test_scale_and_scanner_api_endpoints_enabled(async_client: AsyncClient, db_session) -> None:
    """Schalter an → Endpunkte antworten, mit simulated: true."""
    from backend.app.models.settings import Settings

    db_session.add(Settings(key="scanner_stub_enabled", value="true"))
    db_session.add(Settings(key="scale_stub_enabled", value="true"))
    await db_session.commit()

    # Scale Status
    st_resp = await async_client.get("/api/v1/hardware/scale/status")
    assert st_resp.status_code == 200
    assert st_resp.json()["stub_enabled"] is True

    # Scale Tare
    t_resp = await async_client.post("/api/v1/hardware/scale/tare")
    assert t_resp.status_code == 200
    assert t_resp.json()["simulated"] is True

    # Scale Read Spool
    r_resp = await async_client.post(
        "/api/v1/hardware/scale/read-spool",
        json={"spool_type": "bambu_reusable"},
    )
    assert r_resp.status_code == 200
    assert "net_filament_grams" in r_resp.json()
    assert r_resp.json()["simulated"] is True

    # Preflight Check
    pf_resp = await async_client.post(
        "/api/v1/hardware/scale/verify-preflight",
        json={"required_grams": 120.0, "spool_type": "bambu_reusable"},
    )
    assert pf_resp.status_code == 200
    body = pf_resp.json()
    assert "can_safely_print" in body
    assert body["simulated"] is True
    assert body["can_safely_print"] is False  # nie „safe“ ohne echte Waage

    # Scanner Scan
    sc_resp = await async_client.post(
        "/api/v1/hardware/scanner/scan",
        json={"raw_barcode": "SPOOL:502"},
    )
    assert sc_resp.status_code == 200
    assert sc_resp.json()["action_type"] == "spool_identify"
    assert sc_resp.json()["simulated"] is True

    # Scanner Spool Assignment
    as_resp = await async_client.post(
        "/api/v1/hardware/scanner/assign-spool-to-slot",
        json={"spool_id": "502", "printer_id": "P1", "tray_slot": 1},
    )
    assert as_resp.status_code == 200
    assert as_resp.json()["success"] is True
    assert as_resp.json()["simulated"] is True


@pytest.mark.asyncio
async def test_hardware_simulation_settings_route_roundtrip(async_client: AsyncClient) -> None:
    """GET/PUT /settings/hardware-simulation writes the stub switches (T7d-01/02)."""
    resp = await async_client.get("/api/v1/settings/hardware-simulation")
    assert resp.status_code == 200
    assert resp.json() == {"scanner_stub_enabled": "false", "scale_stub_enabled": "false"}

    put = await async_client.put(
        "/api/v1/settings/hardware-simulation",
        json={"scanner_stub_enabled": True},  # JSON boolean normalises to "true"
    )
    assert put.status_code == 200
    body = put.json()
    assert body["scanner_stub_enabled"] == "true"
    assert body["scale_stub_enabled"] == "false"

    # The read side of the stubs follows the switch.
    sc_resp = await async_client.post(
        "/api/v1/hardware/scanner/scan",
        json={"raw_barcode": "SPOOL:502"},
    )
    assert sc_resp.status_code == 200
    assert sc_resp.json()["simulated"] is True


@pytest.mark.asyncio
async def test_scanner_stub_leaves_no_spool_assignment_in_db(async_client: AsyncClient, db_session) -> None:
    """T7d-01/Regression: der Stub darf keinen Spool-Eintrag in der DB erzeugen."""
    from sqlalchemy import select

    from backend.app.models.settings import Settings
    from backend.app.models.spool import Spool
    from backend.app.models.spool_assignment import SpoolAssignment

    async def _count():
        result = await db_session.execute(select(SpoolAssignment))
        return len(list(result.scalars().all()))

    before = await _count()

    # Schalter aus → echte Zuweisung; unbekannte Spule wird abgelehnt
    as_resp = await async_client.post(
        "/api/v1/hardware/scanner/assign-spool-to-slot",
        json={"spool_id": "502", "printer_id": "P1", "tray_slot": 1},
    )
    assert as_resp.status_code == 400
    assert await _count() == before

    # Schalter an → zwar 200, aber weiterhin kein DB-Eintrag (der Stub ist
    # ein Stub: er schreibt nichts).
    db_session.add(Settings(key="scanner_stub_enabled", value="true"))
    await db_session.commit()
    as_resp = await async_client.post(
        "/api/v1/hardware/scanner/assign-spool-to-slot",
        json={"spool_id": "502", "printer_id": "P1", "tray_slot": 1},
    )
    assert as_resp.status_code == 200
    assert await _count() == before
    spool_rows = (await db_session.execute(select(Spool))).scalars().all()
    assert all(not getattr(s, "tag_uid", None) for s in spool_rows)
