"""Unit-Tests für das Normalprofil der Schichtanalyse."""

from __future__ import annotations

import json

import numpy as np
import pytest

from backend.app.services.layer_inspection_profile import LayerProfileStore


@pytest.fixture
def path(tmp_path):
    return tmp_path / "p.json"


@pytest.fixture
def store(path):
    return LayerProfileStore(path)


def _s(chaos: float, progress: float = 50.0) -> dict:
    return {"chaos_score": chaos, "orientation_entropy": 0.99, "edge_density": 0.04, "progress": progress}


def _print(store, values, progress=50.0, printer_id=1):
    for chaos in values:
        store.add_pending(printer_id, _s(chaos, progress))
    return store.commit_print(printer_id)


def test_new_printer_is_learning(store):
    assert store.is_learning(1)
    assert store.limit_for(1, 50.0, 0.65) is None
    assert store.summary(1) == {"samples": 0, "prints": 0, "learning": True, "pending": 0, "saturated": False}


def test_commit_moves_pending_into_profile(store):
    store.add_pending(1, _s(0.8))
    store.add_pending(1, _s(0.82))
    assert store.summary(1)["pending"] == 2
    assert store.commit_print(1) == 2
    assert store.summary(1) == {"samples": 2, "prints": 1, "learning": True, "pending": 0, "saturated": False}


def test_discard_drops_pending(store):
    store.add_pending(1, _s(0.9))
    store.discard_pending(1)
    assert store.commit_print(1) == 0
    assert store.summary(1)["prints"] == 0


def test_commit_without_pending_is_noop(store):
    assert store.commit_print(1) == 0
    assert store.summary(1)["prints"] == 0


def test_learning_ends_after_two_prints_and_twenty_samples(store):
    values = [0.80 + i * 0.01 for i in range(10)]
    _print(store, values)
    assert store.is_learning(1)
    _print(store, values)
    assert not store.is_learning(1)


def test_many_samples_from_one_print_stay_learning(store):
    _print(store, [0.8] * 40)
    assert store.is_learning(1)


def test_limit_uses_window_percentile_plus_margin(store):
    values = [0.80 + i * 0.01 for i in range(10)]
    _print(store, values)
    _print(store, values)
    _print(store, [0.99] * 10, progress=90.0)

    expected = float(np.percentile(values * 2, 98)) + 0.05
    assert store.limit_for(1, 50.0, 0.65) == pytest.approx(expected)
    assert store.limit_for(1, 55.0, 0.65) == pytest.approx(expected)


def test_limit_falls_back_to_all_samples_when_window_sparse(store):
    _print(store, [0.90] * 10, progress=10.0)
    _print(store, [0.90] * 10, progress=10.0)
    assert store.limit_for(1, 80.0, 0.65) == pytest.approx(0.95)


def test_limit_never_below_base_threshold(store):
    _print(store, [0.5] * 10)
    _print(store, [0.5] * 10)
    assert store.limit_for(1, 50.0, 0.65) == pytest.approx(0.65)


def test_profile_capped_at_400_oldest_dropped(store, path):
    for i in range(450):
        store.add_normal(1, _s(i / 1000))
    samples = json.loads(path.read_text(encoding="utf-8"))["printers"]["1"]["samples"]
    assert len(samples) == 400
    assert samples[0]["chaos_score"] == pytest.approx(0.05)


def test_add_normal_does_not_count_a_print(store):
    store.add_normal(1, _s(0.9))
    assert store.summary(1) == {"samples": 1, "prints": 0, "learning": True, "pending": 0, "saturated": False}


def test_profile_survives_reload(store, path):
    _print(store, [0.8, 0.81])
    store.add_pending(1, _s(0.7))
    reloaded = LayerProfileStore(path)
    assert reloaded.summary(1) == {"samples": 2, "prints": 1, "learning": True, "pending": 0, "saturated": False}


def test_reset_clears_profile_and_pending(store, path):
    _print(store, [0.8])
    store.add_pending(1, _s(0.7))
    store.reset(1)
    assert store.summary(1) == {"samples": 0, "prints": 0, "learning": True, "pending": 0, "saturated": False}
    assert LayerProfileStore(path).summary(1)["samples"] == 0


def test_printers_are_separate(store):
    _print(store, [0.8], printer_id=1)
    assert store.summary(2)["samples"] == 0


def test_corrupt_file_loads_empty(path):
    path.write_text("{kaputt", encoding="utf-8")
    assert LayerProfileStore(path).summary(1)["samples"] == 0


def test_wrong_structure_loads_empty(path):
    path.write_text(json.dumps({"printers": {"1": {"samples": "nein"}}}), encoding="utf-8")
    assert LayerProfileStore(path).summary(1)["samples"] == 0


def test_saturated_when_normal_chaos_reaches_the_ceiling(store):
    _print(store, [0.95] * 10)
    _print(store, [0.95] * 10)
    assert store.summary(1)["saturated"] is True


def test_not_saturated_with_headroom(store):
    _print(store, [0.6] * 10)
    _print(store, [0.6] * 10)
    assert store.summary(1)["saturated"] is False


def test_learning_profile_is_never_saturated(store):
    _print(store, [0.99] * 30)
    assert store.summary(1)["saturated"] is False
