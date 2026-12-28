"""Abfallbilanz: der Spülabfall wird am G-Code gemessen, nicht geschätzt."""

from __future__ import annotations

import zipfile
from datetime import datetime

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from backend.app.models.archive import PrintArchive
from backend.app.models.print_log import PrintLogEntry
from backend.app.models.print_waste import PrintWaste
from backend.app.services import filament_waste
from backend.app.services.filament_waste import _evaluate, _scan, balance, measure, measure_next

HEADER = """; filament_density: 1.25,1.25,1.25
; filament_diameter: 1.75,1.75,1.75
; filament_colour = #FFFFFF;#000000;#FF0000
; flush_volumes_matrix = 0,200,200,800,0,400,600,300,0
; flush_multiplier = 1
"""
START = "  M620 S0A\n  T0\n  M621 S0A\n; CHANGE_LAYER\n"


def swap(tool: int, length: float | None = None) -> str:
    flush = f"M620.10 A1 F374 L{length} H0.4 T270 P240 S1\n" if length else ""
    return f"M620 S{tool}A\nM204 S9000\n{flush}T{tool}\nM621 S{tool}A\n"


def waste(body: str):
    return _evaluate(_scan((HEADER + START + body).encode().splitlines(keepends=True)))


def test_a_single_colour_print_wastes_nothing():
    assert waste("G1 X1 E5\n").changes == 0
    assert waste("G1 X1 E5\n").flush_grams == 0


def test_loading_the_first_filament_is_not_a_change():
    assert waste("M620 S0A\nT0\nM621 S0A\nG1 X1 E1\n").changes == 0


def test_the_unload_at_the_end_is_not_a_change():
    assert waste("M620 S65535\nT65535\nM621 S65535\n").changes == 0


def test_flush_length_from_the_gcode_wins_over_the_matrix():
    # 100 mm Filament zu 1,75 mm sind 240,5 mm³, bei 1,25 g/cm³ also 0,30 g
    result = waste(swap(1, 100))
    assert (result.changes, result.flush_grams) == (1, 0.3)
    assert result.worst_change == "#FFFFFF>#000000"


def test_the_matrix_counts_when_the_gcode_names_no_length():
    assert waste(swap(1)).flush_grams == 0.25  # 200 mm³
    assert waste(swap(1) + swap(0)).flush_grams == 1.25  # + 800 mm³ zurück auf Weiß


def test_the_prime_tower_counts_and_the_part_does_not():
    body = "; FEATURE: Prime tower\nG1 X1 Y1 E10\n; FEATURE: Outer wall\nG1 X2 E500\n"
    assert waste(swap(1, 100) + body).tower_grams == 0.03


def test_a_better_colour_order_is_worked_out():
    # Jede Schicht beginnt wieder mit Weiß: zwei Wechsel je Schicht. Abwechselnd reicht einer.
    layer = swap(1) + swap(0) + "; CHANGE_LAYER\n"
    result = waste(layer * 10)
    assert result.changes == 20
    assert result.order_saving_grams > 5


def test_an_order_that_is_already_best_gets_no_hint():
    layers = "".join(swap(tool) + "; CHANGE_LAYER\n" for tool in (1, 0) * 5)
    assert waste(layers).order_saving_grams == 0


def _file(path, body: str, plate: int = 1):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(f"Metadata/plate_{plate}.gcode", HEADER + START + body)


def test_files_that_cannot_be_read_count_as_no_waste(tmp_path):
    broken = tmp_path / "kaputt.3mf"
    broken.write_bytes(b"kein zip")
    assert measure(broken, 1).changes == 0
    empty = tmp_path / "leer.3mf"
    with zipfile.ZipFile(empty, "w") as archive:
        archive.writestr("3D/3dmodel.model", "<model/>")
    assert measure(empty, 1).changes == 0


async def _archive(db, **fields) -> PrintArchive:
    archive = PrintArchive(
        **{"filename": "a.3mf", "file_path": "a.3mf", "file_size": 1, "status": "completed", **fields}
    )
    db.add(archive)
    await db.commit()
    return archive


@pytest.fixture
def factory(test_engine, tmp_path, monkeypatch):
    monkeypatch.setattr(filament_waste.settings, "base_dir", tmp_path)
    return async_sessionmaker(test_engine, expire_on_commit=False)


@pytest.mark.asyncio
async def test_prints_are_measured_once_and_running_ones_wait(db_session, factory, tmp_path):
    _file(tmp_path / "a.3mf", swap(1, 100))
    done = await _archive(db_session)
    await _archive(db_session, status="printing")
    await _archive(db_session, file_path="fehlt.3mf")

    assert await measure_next(factory) is True  # neuester zuerst: die fehlende Datei
    assert await measure_next(factory) is True
    assert await measure_next(factory) is False
    async with factory() as db:
        assert (await db.get(PrintWaste, done.id)).flush_grams == 0.3


@pytest.mark.asyncio
async def test_a_reused_archive_id_is_measured_again(db_session, factory, tmp_path):
    """SQLite vergibt die id eines gelöschten Archivs neu und räumt die alte Messung nicht weg."""
    _file(tmp_path / "neu.3mf", swap(1, 100))
    archive = await _archive(db_session, file_path="neu.3mf")
    db_session.add(PrintWaste(archive_id=archive.id, file_path="alt.3mf", changes=9, flush_grams=99))
    await db_session.commit()

    assert (await balance(db_session, [], 25.0))["prints"] == 0
    assert await measure_next(factory) is True
    async with factory() as db:
        assert (await db.get(PrintWaste, archive.id)).flush_grams == 0.3


@pytest.mark.asyncio
async def test_balance_sums_months_and_scales_aborted_prints(db_session):
    archive = await _archive(db_session, filament_used_grams=100.0)
    db_session.add(
        PrintWaste(
            archive_id=archive.id,
            file_path=archive.file_path,
            changes=5,
            flush_grams=8,
            tower_grams=2,
            order_saving_grams=0,
            worst_change_grams=4,
        )
    )
    for month, status, used, cost in ((11, "completed", 100.0, 2.0), (12, "aborted", 50.0, None)):
        db_session.add(
            PrintLogEntry(
                archive_id=archive.id,
                print_name="Vase",
                status=status,
                filament_used_grams=used,
                cost=cost,
                completed_at=datetime(2026, month, 3),
            )
        )
    await db_session.commit()

    result = await balance(db_session, [], 30.0)
    assert [(m["month"], m["grams"], m["cost"]) for m in result["months"]] == [
        ("2026-11", 10.0, 0.2),  # Preis des Drucks: 2 € für 100 g
        ("2026-12", 5.0, 0.15),  # halber Druck, Standardpreis 30 €/kg
    ]
    assert (result["total_grams"], result["share_percent"], result["prints"]) == (15.0, 10.0, 2)
    assert result["measuring"] is False


@pytest.mark.asyncio
async def test_the_route_is_not_swallowed_by_the_archive_id(async_client, db_session):
    await _archive(db_session)
    response = await async_client.get("/api/v1/archives/stats/waste")
    assert response.status_code == 200
    assert response.json()["prints"] == 0
