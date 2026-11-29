"""Unit-Tests für Fertigwaren-Lager & Order-to-Print-Abgleich (E1)."""

from __future__ import annotations

import pytest

from backend.app.services import finished_goods


@pytest.fixture(autouse=True)
def isolated_store(tmp_path, monkeypatch):
    monkeypatch.setattr(finished_goods, "_STORAGE_FILE", tmp_path / "finished_goods.json")


def test_crud_and_reload_persistence():
    created = finished_goods.upsert_item(
        {
            "sku": "bracket-v2",
            "name": "Halterung V2",
            "quantity_on_hand": 5,
            "min_stock": 2,
            "bin_location": "Regal A3",
            "library_file_id": 42,
            "filament_material": "PETG",
            "unit_price_eur": 7.5,
        }
    )
    assert created["sku"] == "BRACKET-V2"
    assert finished_goods.get_item("BRACKET-V2")["bin_location"] == "Regal A3"
    assert len(finished_goods.list_items()) == 1

    assert finished_goods.delete_item("bracket-v2") is True
    assert finished_goods.delete_item("bracket-v2") is False
    assert finished_goods.list_items() == []


def test_adjust_stock_prevents_negative_and_tracks_low_stock():
    finished_goods.upsert_item({"sku": "CLIP-1", "name": "Clip", "quantity_on_hand": 3, "min_stock": 2})
    assert finished_goods.low_stock_items() == []

    updated = finished_goods.adjust_stock("clip-1", -1, reason="Versand")
    assert updated["quantity_on_hand"] == 2
    assert len(finished_goods.low_stock_items()) == 1

    with pytest.raises(ValueError, match="Negativer Bestand"):
        finished_goods.adjust_stock("clip-1", -5)


def test_plan_order_fulfillment_without_and_with_reserve():
    finished_goods.upsert_item(
        {"sku": "CLIP-1", "name": "Clip", "quantity_on_hand": 4, "bin_location": "B1", "library_file_id": 11}
    )
    order = [
        {"sku": "CLIP-1", "quantity": 6},
        {"sku": "NEW-PART", "quantity": 2, "title": "Neuheit", "filament_material": "ASA"},
    ]

    preview = finished_goods.plan_order_fulfillment(order, reserve=False)
    assert preview["fully_in_stock"] is False
    assert preview["total_from_stock"] == 4
    assert preview["total_to_print"] == 4
    assert preview["pack_list"] == [{"sku": "CLIP-1", "name": "Clip", "quantity": 4, "bin_location": "B1"}]
    assert len(preview["production_needed"]) == 2
    assert preview["reserved"] is False
    assert finished_goods.get_item("CLIP-1")["quantity_on_hand"] == 4

    committed = finished_goods.plan_order_fulfillment(order, reserve=True)
    assert committed["reserved"] is True
    assert finished_goods.get_item("CLIP-1")["quantity_on_hand"] == 0
