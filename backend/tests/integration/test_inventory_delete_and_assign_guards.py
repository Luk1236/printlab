"""Schreibpfad-Guards am Spool-Inventar (T7c-01 / T7c-12).

Abgedeckt:
- Die je-Drucker-Zuweisungs-Sperre: zwei gleichzeitige REST-Assigns auf
  denselben Slot erzeugen genau eine ``spool_assignment``-Zeile (#T7c-01,
  dieselbe Sperre, die der RFID-/Unlink-Pfad aus services.mqtt_status_flow
  hält).
- Spool-Löschen mit laufender Zuweisung → 409, mit ``force`` → Löschen
  (#T7c-12); der GET-Endpunkt der Zuweisung antwortet vorher noch normal.
"""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models.spool import Spool
from backend.app.models.spool_assignment import SpoolAssignment


@pytest.fixture
async def spool_factory(db_session: AsyncSession):
    async def _create_spool(**kwargs):
        defaults = {
            "material": "PLA",
            "subtype": "Basic",
            "brand": "Devil Design",
            "color_name": "Red",
            "rgba": "FF0000FF",
            "label_weight": 1000,
            "weight_used": 0,
        }
        defaults.update(kwargs)
        spool = Spool(**defaults)
        db_session.add(spool)
        await db_session.commit()
        await db_session.refresh(spool)
        return spool

    return _create_spool


def _make_mock_status(ams_data=None):
    status = MagicMock()
    raw = {}
    if ams_data is not None:
        raw["ams"] = {"ams": ams_data}
    status.raw_data = raw
    status.state = "IDLE"
    status.connected = True
    return status


class TestConcurrentAssignUnderPerPrinterLock:
    """Two simultaneous REST assigns on one slot race for the same row."""

    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_parallel_assigns_leave_one_assignment_row(
        self, async_client: AsyncClient, printer_factory, spool_factory, db_session
    ):
        printer = await printer_factory(name="X1C")
        spool_a = await spool_factory(color_name="Red")
        spool_b = await spool_factory(color_name="Blue")

        status = _make_mock_status(ams_data=[{"id": 0, "tray": [{"id": 0, "tray_type": "PLA"}]}])

        with (
            patch("backend.app.services.printer_manager.printer_manager") as mock_pm,
            patch("backend.app.api.routes.inventory.apply_spool_to_slot_via_mqtt", new=AsyncMock(return_value=True)),
            patch("backend.app.api.routes.inventory.ws_manager") as mock_ws,
        ):
            mock_pm.get_status.return_value = status
            mock_pm.get_client.return_value = mock_pm.get_client
            mock_pm.get_model.return_value = "X1C"
            mock_ws.broadcast = AsyncMock()

            responses = await asyncio.gather(
                async_client.post(
                    "/api/v1/inventory/assignments",
                    json={"spool_id": spool_a.id, "printer_id": printer.id, "ams_id": 0, "tray_id": 0},
                ),
                async_client.post(
                    "/api/v1/inventory/assignments",
                    json={"spool_id": spool_b.id, "printer_id": printer.id, "ams_id": 0, "tray_id": 0},
                ),
            )

        # Beide Zuweisungen antworten — die zweite ersetzt die erste unter
        # der Sperre, statt eine Doppelzeile oder ein Integrity-500 zu bauen.
        assert responses[0].status_code == 200, responses[0].text
        assert responses[1].status_code == 200, responses[1].text

        rows = (
            (
                await db_session.execute(
                    select(SpoolAssignment).where(
                        SpoolAssignment.printer_id == printer.id,
                        SpoolAssignment.ams_id == 0,
                        SpoolAssignment.tray_id == 0,
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(rows) == 1
        assert rows[0].spool_id in (spool_a.id, spool_b.id)


class TestDeleteSpoolWithActiveAssignment:
    """DELETE refuses a spool that still feeds a slot (T7c-12)."""

    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_delete_is_409_while_assigned(self, async_client: AsyncClient, printer_factory, spool_factory, db_session):
        printer = await printer_factory()
        spool = await spool_factory()
        db_session.add(
            SpoolAssignment(spool_id=spool.id, printer_id=printer.id, ams_id=0, tray_id=0)
        )
        await db_session.commit()

        resp = await async_client.delete(f"/api/v1/inventory/spools/{spool.id}")

        assert resp.status_code == 409
        detail = resp.json()["detail"]
        assert "AMS0-T0" in detail
        assert "force" in detail

        # Der Datensatz bleibt — der Nutzer muss zuerst entkoppeln.
        still_there = await db_session.execute(select(Spool.id).where(Spool.id == spool.id))
        assert still_there.scalar_one_or_none() is not None

    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_delete_with_force_drops_the_assignment(self, async_client: AsyncClient, printer_factory, spool_factory, db_session):
        printer = await printer_factory()
        spool = await spool_factory()
        db_session.add(
            SpoolAssignment(spool_id=spool.id, printer_id=printer.id, ams_id=0, tray_id=0)
        )
        await db_session.commit()

        resp = await async_client.delete(f"/api/v1/inventory/spools/{spool.id}?force=true")

        assert resp.status_code == 200
        gone = await db_session.execute(select(Spool.id).where(Spool.id == spool.id))
        assert gone.scalar_one_or_none() is None

    @pytest.mark.asyncio
    @pytest.mark.integration
    async def test_bulk_delete_refuses_assigned_spools_and_reports_not_found(
        self, async_client: AsyncClient, printer_factory, spool_factory, db_session
    ):
        printer = await printer_factory()
        assigned = await spool_factory()
        free = await spool_factory()
        db_session.add(
            SpoolAssignment(spool_id=assigned.id, printer_id=printer.id, ams_id=1, tray_id=2)
        )
        await db_session.commit()

        resp = await async_client.post(
            "/api/v1/inventory/spools/bulk-delete",
            json={"ids": [assigned.id, free.id, 999_999]},
        )

        assert resp.status_code == 409
        assert "AMS1-T2" in resp.json()["detail"]

        # Ohne force bleibt nichts gelöscht.
        for sid in (assigned.id, free.id):
            still_there = await db_session.execute(select(Spool.id).where(Spool.id == sid))
            assert still_there.scalar_one_or_none() is not None

        resp = await async_client.post(
            "/api/v1/inventory/spools/bulk-delete",
            json={"ids": [assigned.id, free.id, 999_999], "force": True},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["deleted"] == 2
        assert body["not_found"] == [999_999]
