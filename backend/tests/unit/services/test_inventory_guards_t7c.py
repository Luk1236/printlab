"""Unittests für die T7c-/T7b-Befundumsetzungen im Spool-Inventar.

Abgedeckt:
- get_spool_by_tag: Mehrfachtreffer im Suffix-/Variance-Fallback weisen ab
  statt still auf die erste Zeile der früheren ``.limit(100)`` zu (#T7c-03).
- CSV-Roundtrip: Export mit UTF-8-BOM, Import einer cp1252-Datei (Excel
  ANSI) mit Umlauten (#T7c-04).
- sync_weights_from_ams: meldet standardmäßig, überschreibt kein präzises
  Tracking-Ergebnis ohne ``apply`` (#T7b-15).
"""

from unittest.mock import MagicMock

import pytest

from backend.app.models.spool import Spool
from backend.app.models.spool_usage_history import SpoolUsageHistory
from backend.app.services.inventory_support import sync_weights_from_ams
from backend.app.services.spool_csv import parse_and_validate, serialize
from backend.app.services.spool_tag_matcher import get_spool_by_tag

# -- get_spool_by_tag: eindeutige Treffer -------------------------------------


@pytest.mark.asyncio
async def test_suffix_multiple_matches_refuse(db_session):
    """Zwei Spools können durch denselben Suffix-Hit treffen: keine automatische
    Zuweisung, Warnung statt stiller Treffer auf die erste Zeile (#T7c-03)."""
    db_session.add(
        Spool(material="PLA", tag_uid="AAAA112233445566", label_weight=1000, core_weight=250)
    )
    db_session.add(
        Spool(material="PETG", tag_uid="BBBB112233445566", label_weight=1000, core_weight=250)
    )
    db_session.add(Spool(material="PLA", tag_uid="AABB112233445566", label_weight=1000, core_weight=250))
    await db_session.commit()

    # Scanned = reiner Suffix ("112233445566") — 3 Kandidaten: abgewiesen.
    found = await get_spool_by_tag(db_session, "112233445566", "")
    assert found is None


@pytest.mark.asyncio
async def test_fuzzy_fallback_is_ignored_when_scan_is_fully_ambiguous(db_session):
    """First-char variance mit zwei Kandidaten trifft nicht (T7c-03):
    A/B-Varianten denselben Rest, ein Scan mit anderem Erstzeichen."""
    db_session.add(Spool(material="PLA", tag_uid="A4501234CCDDEE88", label_weight=1000, core_weight=250))
    db_session.add(Spool(material="PETG", tag_uid="B4501234CCDDEE88", label_weight=1000, core_weight=250))
    await db_session.commit()

    found = await get_spool_by_tag(db_session, "C4501234CCDDEE88", "")
    assert found is None


# -- CSV roundtrip ------------------------------------------------------------


def test_export_writes_utf8_bom(db_session):
    """Der Export ist `utf-8-sig` — Excel auf Windows liest die Umlaute direkt (#T7c-04)."""
    spool = Spool(
        material="PLA",
        brand="Bambu Lab",
        color_name="Jade Weiß",
        note="Münster Regal 3",
        label_weight=1000,
    )
    payload = serialize([spool])

    assert payload.startswith(b"\xef\xbb\xbf")
    text = payload.decode("utf-8-sig")
    assert "Jade Weiß" in text
    assert "Münster Regal 3" in text


@pytest.mark.asyncio
async def test_import_accepts_cp1252_file_with_umlauts(db_session):
    """Eine von Excel-ANSI angefasste Exportdatei (cp1252) wird importiert;
    die Herkunft wird als Preview-Warnung benannt (#T7c-04)."""
    csv_text = "material,brand,note\nPLA,Bambu Lab,Münster Regal 3\n"
    raw = csv_text.encode("cp1252")

    preview = await parse_and_validate(raw, db_session)

    assert preview.valid_count == 1
    valid_row = next(row for row in preview.rows if row.status == "valid")
    assert valid_row.spool["note"] == "Münster Regal 3"
    assert any("cp1252" in warning for warning in preview.warnings)


@pytest.mark.asyncio
async def test_import_still_accepts_utf8_bom_files(db_session):
    """Regression: das alte Format (UTF-8 mit BOM) importiert ohne Warnung."""
    csv_text = "material,brand,note\nPLA,Bambu Lab,Münster Regal 3\n"
    raw = csv_text.encode("utf-8-sig")

    preview = await parse_and_validate(raw, db_session)

    assert preview.valid_count == 1
    valid_row = next(row for row in preview.rows if row.status == "valid")
    assert valid_row.spool["note"] == "Münster Regal 3"
    assert not preview.warnings


# -- sync-ams-weights: melden statt überschreiben (T7b-15) --------------------


def _printer_manager_with_tray(remain: int):
    manager = MagicMock()
    tray = {"id": 0, "tray_type": "PLA", "remain": remain}
    state = MagicMock(raw_data={"ams": [{"id": 0, "tray": [tray]}]})
    manager.get_status.return_value = state
    return manager


def _find_tray(ams_data, ams_id, tray_id):
    for unit in ams_data:
        for tray in unit.get("tray", []):
            if tray.get("id") == tray_id:
                return tray
    return None


@pytest.mark.asyncio
async def test_sync_weights_defaults_to_report_only(db_session):
    """Ohne ``apply`` schreibt die Route nichts, meldet aber den Diff."""
    spool = Spool(material="PLA", label_weight=1000, weight_used=1000)
    db_session.add(spool)
    await db_session.commit()
    await _make_sync_setup(db_session, spool)

    manager = _printer_manager_with_tray(remain=50)

    summary = await sync_weights_from_ams(db_session, manager, _find_tray, apply=False)

    assert summary["apply"] is False
    assert summary["would_sync"] == 1
    await db_session.refresh(spool)
    assert spool.weight_used == 1000  # unverändert


@pytest.mark.asyncio
async def test_sync_weights_never_overwrites_precise_tracking(db_session):
    """Spools mit SpoolUsageHistory-Zeilen (präzises 3MF-Tracking, T7b-15)
    werden auch mit apply nicht von der AMS-%-Tabelle überrollt."""
    spool = Spool(material="PLA", label_weight=1000, weight_used=300)
    db_session.add(spool)
    await db_session.commit()
    await _make_sync_setup(db_session, spool)
    db_session.add(SpoolUsageHistory(spool_id=spool.id, weight_used=50, percent_used=5))
    await db_session.commit()

    manager = _printer_manager_with_tray(remain=50)

    summary = await sync_weights_from_ams(db_session, manager, _find_tray, apply=True)

    assert spool.id in summary["blocked_precise_tracking"]
    await db_session.refresh(spool)
    assert spool.weight_used == 300


@pytest.mark.asyncio
async def test_sync_weights_apply_writes_without_history(db_session):
    """Ohne Tracking-Ergebnis schreibt apply wie vorher."""
    spool = Spool(material="PLA", label_weight=1000, weight_used=1000)
    db_session.add(spool)
    await db_session.commit()
    await _make_sync_setup(db_session, spool)

    manager = _printer_manager_with_tray(remain=50)

    summary = await sync_weights_from_ams(db_session, manager, _find_tray, apply=True)

    assert summary["synced"] == 1
    await db_session.refresh(spool)
    assert spool.weight_used == 500.0


# helpers ----------------------------------------------------------------------


async def _make_sync_setup(db, spool):
    """Ein Assignment für den Sync-Loop."""
    from backend.app.models.spool_assignment import SpoolAssignment

    row = SpoolAssignment(spool_id=spool.id, printer_id=1, ams_id=0, tray_id=0)
    db.add(row)
    await db.commit()
    return row
