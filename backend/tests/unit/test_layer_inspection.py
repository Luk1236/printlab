"""Unit-Tests für den kontinuierlichen Schichtanalyse-Dienst."""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

import cv2
import numpy as np
import pytest

from backend.app.services.layer_inspection import (
    DEFAULT_PRINTER_CONFIG,
    LayerInspectionService,
)
from backend.app.services.layer_inspection_profile import LayerProfileStore


def _make_dummy_spaghetti_image() -> bytes:
    img = np.zeros((480, 640, 3), dtype=np.uint8) + 30
    np.random.seed(42)
    for _ in range(80):
        c = (int(np.random.randint(180, 460)), int(np.random.randint(140, 360)))
        ax = (int(np.random.randint(12, 50)), int(np.random.randint(12, 50)))
        cv2.ellipse(img, c, ax, int(np.random.randint(0, 360)), 0, 360, (230, 230, 230), 2)
    _, encoded = cv2.imencode(".jpg", img)
    return encoded.tobytes()


def _make_clean_image() -> bytes:
    img = np.zeros((480, 640, 3), dtype=np.uint8) + 40
    for y in range(100, 380, 20):
        cv2.line(img, (150, y), (490, y), (200, 200, 200), 2)
    _, encoded = cv2.imencode(".jpg", img)
    return encoded.tobytes()


@pytest.fixture
def service(tmp_path):
    cfg_file = tmp_path / "layer_inspection.json"
    return LayerInspectionService(path=cfg_file, profile=LayerProfileStore(tmp_path / "profile.json"))


def _teach(service, chaos, prints=2, n=10, progress=50.0, printer_id=1):
    """Füllt das Normalprofil, als wären ``prints`` Drucke mit diesen Werten gelungen."""
    for _ in range(prints):
        for i in range(n):
            service._profile.add_pending(
                printer_id,
                {
                    "chaos_score": chaos + i * 0.01,
                    "orientation_entropy": 0.9,
                    "edge_density": 0.04,
                    "progress": progress,
                },
            )
        service._profile.commit_print(printer_id)


def test_default_config(service):
    cfg = service.get_config(printer_id=1)
    assert cfg["enabled"] is False
    assert cfg["layer_interval"] == 2
    assert cfg["sensitivity_threshold"] == 0.65
    assert cfg["consecutive_alerts"] == 2
    assert cfg["auto_pause"] is True


def test_configure(service):
    updated = service.configure(
        printer_id=1,
        updates={
            "enabled": True,
            "layer_interval": 5,
            "sensitivity_threshold": 0.70,
            "consecutive_alerts": 3,
            "auto_pause": False,
        },
    )
    assert updated["enabled"] is True
    assert updated["layer_interval"] == 5
    assert updated["sensitivity_threshold"] == 0.70
    assert updated["consecutive_alerts"] == 3
    assert updated["auto_pause"] is False

    # Status prüfen
    status = service.get_status(printer_id=1)
    assert status["config"]["enabled"] is True
    assert status["consecutive_alerts"] == 0


def test_should_inspect(service):
    # Standardmäßig deaktiviert
    assert not service.should_inspect(1, layer_num=4)

    service.configure(1, {"enabled": True, "layer_interval": 3, "min_layer": 3})
    assert not service.should_inspect(1, layer_num=2)  # < min_layer
    assert service.should_inspect(1, layer_num=3)  # min_layer und % 3 == 0
    assert not service.should_inspect(1, layer_num=4)  # 4 % 3 != 0
    assert not service.should_inspect(1, layer_num=5)  # 5 % 3 != 0
    assert service.should_inspect(1, layer_num=6)  # 6 % 3 == 0


@pytest.mark.asyncio
async def test_observe_clean_print(service):
    service.configure(1, {"enabled": True, "layer_interval": 1, "min_layer": 1})
    clean_bytes = _make_clean_image()

    res = await service.observe(
        printer_id=1,
        printer_name="Bambu X1C",
        layer_num=2,
        image_data=clean_bytes,
    )
    assert res is not None
    assert not res["analysis"]["is_failure"]
    assert res["history_item"]["action_taken"] == "ok"
    assert service.get_status(1)["consecutive_alerts"] == 0


@pytest.mark.asyncio
async def test_observe_failure_and_auto_pause(service, monkeypatch):
    service.configure(
        1,
        {
            "enabled": True,
            "layer_interval": 1,
            "min_layer": 1,
            "consecutive_alerts": 2,
            "auto_pause": True,
            "save_debug_snapshots": False,
        },
    )
    _teach(service, 0.30)
    spag_bytes = _make_dummy_spaghetti_image()

    mock_client = MagicMock()
    mock_client.state = MagicMock()
    mock_client.state.state = "RUNNING"
    mock_client.pause_print = MagicMock(return_value=True)

    mock_db = MagicMock()

    # Schicht 1: Erster Fehler erkannt -> Status Warning (1/2)
    res1 = await service.observe(
        printer_id=1,
        printer_name="Bambu X1C",
        layer_num=3,
        image_data=spag_bytes,
        client=mock_client,
        db=mock_db,
    )
    assert res1 is not None
    assert res1["analysis"]["is_failure"]
    assert "warning (1/2)" in res1["history_item"]["action_taken"]
    assert mock_client.pause_print.call_count == 0

    # Schicht 2: Zweiter Fehler in Folge -> Trigger Pause!
    res2 = await service.observe(
        printer_id=1,
        printer_name="Bambu X1C",
        layer_num=4,
        image_data=spag_bytes,
        client=mock_client,
        db=mock_db,
    )
    assert res2 is not None
    assert res2["analysis"]["is_failure"]
    assert res2["history_item"]["action_taken"] == "paused"
    assert mock_client.pause_print.call_count == 1


@pytest.mark.asyncio
async def test_pause_resets_the_counter_so_a_resumed_print_needs_the_full_count_again(service):
    """Nach einer Pause setzt der Benutzer fort; ein einzelner weiterer Treffer darf nicht sofort wieder pausieren."""
    service.configure(
        1,
        {
            "enabled": True,
            "layer_interval": 1,
            "min_layer": 1,
            "consecutive_alerts": 2,
            "auto_pause": True,
            "save_debug_snapshots": False,
        },
    )
    _teach(service, 0.30)
    spag_bytes = _make_dummy_spaghetti_image()
    client = MagicMock()
    client.state = MagicMock()
    client.state.state = "RUNNING"
    client.pause_print = MagicMock(return_value=True)

    for layer in (3, 4):
        await service.observe(1, "lukas", layer, spag_bytes, client=client, task_name="job")
    assert client.pause_print.call_count == 1
    assert service.get_status(1)["consecutive_alerts"] == 0

    after_resume = await service.observe(1, "lukas", 5, spag_bytes, client=client, task_name="job")
    assert after_resume["history_item"]["action_taken"] == "warning (1/2)"
    assert client.pause_print.call_count == 1


@pytest.mark.asyncio
async def test_auto_pause_not_sent_stays_alert(service):
    """pause_print() ist synchron und meldet False, wenn der Befehl nicht rausging: dann nicht als pausiert verbuchen."""
    service.configure(
        1,
        {
            "enabled": True,
            "layer_interval": 1,
            "min_layer": 1,
            "consecutive_alerts": 1,
            "auto_pause": True,
            "save_debug_snapshots": False,
        },
    )
    _teach(service, 0.30)
    mock_client = MagicMock()
    mock_client.state.state = "RUNNING"
    mock_client.pause_print = MagicMock(return_value=False)

    res = await service.observe(
        printer_id=1,
        printer_name="Bambu X1C",
        layer_num=3,
        image_data=_make_dummy_spaghetti_image(),
        client=mock_client,
        db=MagicMock(),
    )
    assert res is not None
    assert res["history_item"]["action_taken"] == "alert"
    assert mock_client.pause_print.call_count == 1


def _watch(service, consecutive=2):
    service.configure(
        1,
        {
            "enabled": True,
            "layer_interval": 1,
            "min_layer": 1,
            "consecutive_alerts": consecutive,
            "auto_pause": True,
            "save_debug_snapshots": False,
        },
    )
    client = MagicMock()
    client.state.state = "RUNNING"
    client.pause_print = MagicMock(return_value=True)
    return client


@pytest.mark.asyncio
async def test_learning_phase_never_pauses(service):
    client = _watch(service)
    spag = _make_dummy_spaghetti_image()
    await service.observe(1, "lukas", 3, spag, client=client, task_name="job", progress=50.0)
    res = await service.observe(1, "lukas", 4, spag, client=client, task_name="job", progress=50.0)
    assert res["history_item"]["action_taken"] == "learning"
    assert res["history_item"]["profile_limit"] is None
    assert client.pause_print.call_count == 0
    assert service.get_status(1)["consecutive_alerts"] == 0


@pytest.mark.asyncio
async def test_learning_phase_notifies_once_per_print_without_images(service, monkeypatch):
    from unittest.mock import AsyncMock

    from backend.app.services import layer_inspection as li

    notify = AsyncMock()
    save = MagicMock(return_value="x.jpg")
    monkeypatch.setattr(li.notification_service, "on_ai_failure_detection", notify)
    monkeypatch.setattr(li.failure_images, "save_failure_image", save)
    client = _watch(service, consecutive=1)
    service.configure(1, {"save_debug_snapshots": True})
    spag = _make_dummy_spaghetti_image()

    for layer in (3, 4, 5, 6):
        res = await service.observe(1, "lukas", layer, spag, client=client, db=MagicMock(), task_name="job")
        assert res["history_item"]["action_taken"] == "learning"
    assert notify.await_count == 1
    assert notify.await_args.kwargs["image_data"] is None
    assert notify.await_args.kwargs["action"] == "spaghetti_learning"
    save.assert_not_called()

    await service.observe(1, "lukas", 3, spag, client=client, db=MagicMock(), task_name="next")
    assert notify.await_count == 2


@pytest.mark.asyncio
async def test_profile_tolerates_normal_texture(service):
    _teach(service, 0.95)
    client = _watch(service, consecutive=1)
    res = await service.observe(1, "lukas", 3, _make_dummy_spaghetti_image(), client=client, progress=50.0)
    assert not res["history_item"]["is_failure"]
    assert res["history_item"]["action_taken"] == "ok"
    assert res["history_item"]["profile_limit"] == pytest.approx(1.09, abs=0.01)
    assert client.pause_print.call_count == 0


@pytest.mark.asyncio
async def test_profile_still_pauses_clear_outlier(service):
    _teach(service, 0.30)
    client = _watch(service)
    spag = _make_dummy_spaghetti_image()
    await service.observe(1, "lukas", 3, spag, client=client, task_name="job", progress=50.0)
    res = await service.observe(1, "lukas", 4, spag, client=client, task_name="job", progress=50.0)
    assert res["history_item"]["action_taken"] == "paused"
    assert client.pause_print.call_count == 1


@pytest.mark.asyncio
async def test_observe_without_progress(service):
    _watch(service)
    res = await service.observe(1, "lukas", 3, _make_clean_image())
    assert res["history_item"]["progress"] == 0.0
    assert res["history_item"]["false_positive"] is False
    assert len(res["history_item"]["id"]) == 12


@pytest.mark.asyncio
async def test_completed_print_feeds_profile(service):
    _watch(service)
    for layer in (3, 4, 5):
        await service.observe(1, "lukas", layer, _make_clean_image(), task_name="job", progress=layer)
    assert service.get_status(1)["profile"]["pending"] == 3
    assert service.on_print_finished(1, "completed") == 3
    assert service.get_status(1)["profile"]["prints"] == 1
    assert service.get_status(1)["profile"]["pending"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["failed", "aborted", None])
async def test_unsuccessful_print_is_discarded(service, status):
    _watch(service)
    await service.observe(1, "lukas", 3, _make_clean_image(), task_name="job")
    assert service.on_print_finished(1, status) == 0
    assert service.get_status(1)["profile"] == {
        "samples": 0,
        "prints": 0,
        "learning": True,
        "pending": 0,
        "saturated": False,
    }


@pytest.mark.asyncio
async def test_new_job_discards_previous_pending(service):
    _watch(service)
    await service.observe(1, "lukas", 3, _make_clean_image(), task_name="a")
    await service.observe(1, "lukas", 4, _make_clean_image(), task_name="b")
    assert service.on_print_finished(1, "completed") == 1


@pytest.mark.asyncio
async def test_false_positive_is_idempotent(service):
    client = _watch(service, consecutive=3)
    res = await service.observe(1, "lukas", 3, _make_dummy_spaghetti_image(), client=client, task_name="job")
    assert service.get_status(1)["consecutive_alerts"] == 1
    entry_id = res["history_item"]["id"]
    assert service.mark_false_positive(1, entry_id) is True
    assert service.mark_false_positive(1, entry_id) is True
    status = service.get_status(1)
    assert status["profile"]["samples"] == 1
    assert status["consecutive_alerts"] == 0
    assert status["history"][-1]["false_positive"] is True


def test_false_positive_unknown_entry(service):
    assert service.mark_false_positive(1, "fehltgibts") is False


@pytest.mark.asyncio
async def test_reset_profile(service):
    _teach(service, 0.5)
    service.reset_profile(1)
    assert service.get_status(1)["profile"]["samples"] == 0


@pytest.mark.asyncio
async def test_test_frame(service):
    img_bytes = _make_clean_image()
    res = await service.test_frame(printer_id=1, image_data=img_bytes)
    assert res["printer_id"] == 1
    assert "result" in res
    assert "debug_image_b64" in res["result"]


def test_print_complete_hook_passes_status(monkeypatch):
    from backend.app.services import mqtt_print_complete
    from backend.app.services.layer_inspection import layer_inspection_service

    calls = []
    monkeypatch.setattr(layer_inspection_service, "on_print_finished", lambda pid, st: calls.append((pid, st)) or 0)
    mqtt_print_complete._feed_layer_inspection_profile(1, {"status": "completed"})
    assert calls == [(1, "completed")]


def test_print_complete_hook_never_raises(monkeypatch):
    from backend.app.services import mqtt_print_complete
    from backend.app.services.layer_inspection import layer_inspection_service

    monkeypatch.setattr(layer_inspection_service, "on_print_finished", MagicMock(side_effect=RuntimeError("kaputt")))
    mqtt_print_complete._feed_layer_inspection_profile(1, {"status": "completed"})
