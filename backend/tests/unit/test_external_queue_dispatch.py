"""Tests fuer Multi-Brand Queue Dispatch und Status-Normalisierung."""

from __future__ import annotations

import json

import httpx
import pytest

from backend.app.services.external_queue_dispatch import (
    dispatch_file_to_external_printer,
    find_ready_external_printer,
    normalize_external_status,
)

pytestmark = pytest.mark.unit


def test_normalize_and_select_ready_external_printer():
    statuses = [
        {
            "id": "p1",
            "name": "Voron 2.4",
            "backend_type": "moonraker",
            "connected": True,
            "state": "RUNNING",
            "progress": 42.34,
            "nozzle_temp": 245.0,
            "bed_temp": 100.0,
            "current_file": "bracket.gcode",
        },
        {
            "id": "p2",
            "name": "Prusa MK4",
            "backend_type": "prusalink",
            "connected": True,
            "state": "IDLE",
            "progress": 0.0,
        },
        {
            "id": "p3",
            "name": "RatRig V-Core",
            "backend_type": "moonraker",
            "connected": True,
            "state": "READY",
        },
    ]

    norm = normalize_external_status(statuses[0])
    assert norm["state"] == "printing"
    assert norm["progress_pct"] == 42.3
    assert norm["ready_for_job"] is False

    picked_any = find_ready_external_printer(statuses)
    assert picked_any is not None and picked_any["id"] == "p2"

    picked_moonraker = find_ready_external_printer(statuses, preferred_backend="moonraker")
    assert picked_moonraker is not None and picked_moonraker["id"] == "p3"


@pytest.mark.asyncio
async def test_dispatch_file_to_external_printer_uploads_and_starts():
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(f"{request.method} {request.url.path}")
        return httpx.Response(200, content=json.dumps({"item": {"path": "cube.gcode"}}).encode())

    transport = httpx.MockTransport(handler)
    printer_cfg = {
        "id": "voron1",
        "name": "Voron",
        "backend_type": "moonraker",
        "base_url": "http://192.168.178.40:7125",
        "api_key": "",
    }
    result = await dispatch_file_to_external_printer(
        printer_cfg,
        "cube.gcode",
        b"G28\nG1 X10\n",
        transport=transport,
    )
    assert result["dispatched"] is True
    assert result["started"] is True
    assert any("/server/files/upload" in call for call in seen)


@pytest.mark.asyncio
async def test_scheduler_external_queue_dispatch_empty_and_active(tmp_path, monkeypatch):
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from backend.app.core.database import Base
    from backend.app.models.library import LibraryFile
    from backend.app.models.print_queue import PrintQueueItem
    from backend.app.services.printer_backends import registry
    from backend.app.services.scheduler.external_dispatch import dispatch_external_queue_items

    db_path = tmp_path / "ext_sched.db"
    eng = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async_sess = async_sessionmaker(eng, expire_on_commit=False)

    try:
        async with eng.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        # 1. Keine externen Queue-Items -> 0 ohne Backend-Abfragen
        assert await dispatch_external_queue_items(async_sess) == 0

        # 2. Item + LibraryFile anlegen & freien Moonraker-Drucker simulieren
        gcode_file = tmp_path / "benchy.gcode"
        gcode_file.write_text("G28\nG1 X10 Y10\n", encoding="utf-8")

        async with async_sess() as db:
            lf = LibraryFile(filename="benchy.gcode", file_path=str(gcode_file), file_type="gcode", file_size=20)
            db.add(lf)
            await db.flush()
            qi = PrintQueueItem(
                library_file_id=lf.id,
                target_model="moonraker",
                status="pending",
                manual_start=False,
                position=1,
            )
            db.add(qi)
            await db.commit()
            qi_id = qi.id

        printer_cfg = {
            "id": "v1",
            "name": "Voron 2.4",
            "backend_type": "moonraker",
            "base_url": "http://192.168.178.41:7125",
            "api_key": "",
        }
        monkeypatch.setattr(
            registry,
            "fetch_fleet_statuses",
            lambda **kw: __import__("asyncio").sleep(
                0,
                result=[{**printer_cfg, "connected": True, "state": "IDLE", "progress": 0.0}],
            ),
        )
        monkeypatch.setattr(registry, "get_external_printer_raw", lambda pid: printer_cfg if pid == "v1" else None)

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, content=json.dumps({"item": {"path": "benchy.gcode"}}).encode())

        dispatched = await dispatch_external_queue_items(async_sess, transport=httpx.MockTransport(handler))
        assert dispatched == 1

        async with async_sess() as db:
            updated = await db.get(PrintQueueItem, qi_id)
            assert updated is not None and updated.status == "printing"
            assert updated.started_at is not None
    finally:
        await eng.dispose()
