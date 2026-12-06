"""Unit-Tests fuer den Etikettendrucker-Direktdruck und die Live-Barcode-Aufloesung."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from backend.app.models.archive import PrintArchive
from backend.app.models.print_queue import PrintQueueItem
from backend.app.models.printer import Printer
from backend.app.models.spool import Spool
from backend.app.models.spool_assignment import SpoolAssignment
from backend.app.services import label_printer as lp
from backend.app.services.handheld_scanner import (
    assign_spool_live,
    process_barcode_input,
    resolve_barcode_live,
)


def _sample_label_image() -> Image.Image:
    img = Image.new("RGB", (320, 160), (255, 255, 255))
    for x in range(20, 120):
        for y in range(20, 100):
            img.putpixel((x, y), (0, 0, 0))
    return img


def test_label_printer_config_atomic_roundtrip(tmp_path: Path) -> None:
    cfg_file = tmp_path / "label_printer_config.json"
    initial = lp.load_label_printer_config(store_file=cfg_file)
    assert initial["enabled"] is False
    assert initial["protocol"] == "brother_ql_tcp"

    saved = lp.save_label_printer_config(
        {
            "enabled": True,
            "name": "Brother QL-820NWBc Werkstatt",
            "protocol": "brother_ql_tcp",
            "host": "192.168.178.77",
            "port": 9100,
            "media": "62x29",
            "dpi": 300,
            "auto_cut": True,
            "default_copies": 2,
        },
        store_file=cfg_file,
    )
    assert saved["enabled"] is True
    assert saved["host"] == "192.168.178.77"
    assert saved["default_copies"] == 2

    reloaded = lp.load_label_printer_config(store_file=cfg_file)
    assert reloaded == saved


def test_encode_brother_ql_raster_markers_and_frame_structure() -> None:
    payload = lp.encode_brother_ql_raster(_sample_label_image(), media="62x29", auto_cut=True, copies=1)
    assert payload.startswith(b"\x00" * 200 + b"\x1b@\x1bia\x01")
    assert b"\x1biz" in payload
    assert b"\x1biM\x40" in payload
    assert b"\x1biK\x08" in payload
    assert b"g\x00\x5a" in payload  # 90 bytes per 720-px raster row
    assert payload.endswith(b"\x1a")


def test_encode_zpl_and_tspl_and_custom_pdf() -> None:
    img = lp.render_custom_label_image("Regal A1", "PLA+ · Schwarz", "LOC-REGAL-A1", width_mm=62, height_mm=29, dpi=300)
    assert img.width > 500
    assert img.height > 200

    zpl = lp.encode_zpl_graphic(img, copies=2)
    assert zpl.startswith(b"^XA\n")
    assert b"^GFA," in zpl
    assert b"^PQ2,0,1,Y" in zpl
    assert zpl.endswith(b"^XZ\n")

    tspl = lp.encode_tspl_bitmap(img, width_mm=62, height_mm=29, copies=2)
    assert tspl.startswith(b"SIZE 62 mm, 29 mm\r\n")
    assert b"BITMAP 0,0," in tspl
    assert tspl.endswith(b"\r\nPRINT 2,1\r\n")

    pdf = lp.render_custom_label_pdf("Regal A1", "PLA+", "LOC-REGAL-A1")
    assert pdf.startswith(b"%PDF-")


def test_dispatch_label_print_tcp_and_cups_and_disabled() -> None:
    img = _sample_label_image()

    with pytest.raises(ValueError, match="deaktiviert"):
        lp.dispatch_label_print({"enabled": False}, pil_images=[img])

    with patch.object(lp, "send_raw_tcp") as mock_tcp:
        res = lp.dispatch_label_print(
            {
                "enabled": True,
                "protocol": "brother_ql_tcp",
                "host": "10.0.0.55",
                "port": 9100,
                "media": "62x29",
                "auto_cut": True,
                "default_copies": 1,
            },
            pil_images=[img],
            template="box_62x29",
        )
        assert res["ok"] is True
        assert res["protocol"] == "brother_ql_tcp"
        assert res["pages"] == 1
        assert res["bytes_sent"] > 200
        mock_tcp.assert_called_once()

    with patch.object(lp, "send_cups_pdf") as mock_cups:
        res_cups = lp.dispatch_label_print(
            {
                "enabled": True,
                "protocol": "cups",
                "cups_queue": "Brother_QL_820",
            },
            pdf_bytes=b"%PDF-1.4 mock",
            copies=3,
        )
        assert res_cups["ok"] is True
        assert res_cups["queue"] == "Brother_QL_820"
        assert res_cups["copies"] == 3
        mock_cups.assert_called_once_with("Brother_QL_820", b"%PDF-1.4 mock", copies=3)


def test_process_barcode_input_extended_printlab_formats() -> None:
    res_url = process_barcode_input("https://printlab.local/inventory?spool=42", simulated=False)
    assert res_url["action_type"] == "spool_identify"
    assert res_url["matched_entity"]["spool_id"] == "42"

    res_loc = process_barcode_input("LOC-REGAL-A1", simulated=False)
    assert res_loc["action_type"] == "location_identify"
    assert res_loc["matched_entity"]["location"] == "REGAL-A1"

    res_arc = process_barcode_input("ARCHIVE-7", simulated=False)
    assert res_arc["action_type"] == "archive_inspect"
    assert res_arc["matched_entity"]["archive_id"] == "7"


@pytest.mark.asyncio
async def test_live_scanner_resolve_and_assign_spool() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Printer.__table__.create)
        await conn.run_sync(Spool.__table__.create)
        await conn.run_sync(SpoolAssignment.__table__.create)
        await conn.run_sync(PrintArchive.__table__.create)
        await conn.run_sync(PrintQueueItem.__table__.create)

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as db:
        printer = Printer(
            id=1,
            name="X1C Werkstatt",
            serial_number="00M09A123456789",
            ip_address="192.168.1.20",
            access_code="12345678",
        )
        spool = Spool(
            id=42,
            material="PLA",
            subtype="Basic",
            brand="Bambu Lab",
            color_name="Jade White",
            rgba="FFFFFFFF",
            label_weight=1000.0,
            weight_used=250.0,
            storage_location="REGAL-A1",
            tag_uid="AABBCCDD",
        )
        db.add_all([printer, spool])
        await db.commit()

        by_url = await resolve_barcode_live("https://printlab.local/inventory?spool=42", db)
        assert by_url["found"] is True
        assert by_url["matched_entity"]["spool_id"] == 42
        assert by_url["matched_entity"]["remaining_grams"] == 750.0
        assert by_url["suggested_route"] == "/inventory?spool=42"

        by_tag = await resolve_barcode_live("aabbccdd", db)
        assert by_tag["found"] is True
        assert by_tag["matched_entity"]["spool_id"] == 42

        by_loc = await resolve_barcode_live("LOC-REGAL-A1", db)
        assert by_loc["found"] is True
        assert by_loc["matched_entity"]["spool_count"] == 1

        assign_res = await assign_spool_live(42, 1, 0, 2, db)
        assert assign_res["success"] is True
        assert assign_res["spool_id"] == 42
        assert assign_res["ams_id"] == 0
        assert assign_res["tray_id"] == 2

        # Zweite Zuweisung auf denselben Tray ersetzt den Spulenbezug sauber
        spool2 = Spool(
            id=43,
            material="PETG",
            brand="Prusament",
            color_name="Jet Black",
            label_weight=1000.0,
            weight_used=100.0,
        )
        db.add(spool2)
        await db.commit()
        await assign_spool_live(43, 1, 0, 2, db)

        row = (
            await db.execute(
                select(SpoolAssignment).where(
                    SpoolAssignment.printer_id == 1,
                    SpoolAssignment.ams_id == 0,
                    SpoolAssignment.tray_id == 2,
                )
            )
        ).scalar_one()
        assert row.spool_id == 43

    await engine.dispose()
