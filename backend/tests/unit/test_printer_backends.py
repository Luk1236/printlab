"""Unit-Tests für Moonraker-/PrusaLink-Backends und die Registry (E2)."""

from __future__ import annotations

import httpx
import pytest

from backend.app.services.printer_backends import MoonrakerBackend, PrusaLinkBackend, registry


@pytest.fixture(autouse=True)
def isolated_registry(tmp_path, monkeypatch):
    monkeypatch.setattr(registry, "_REGISTRY_FILE", tmp_path / "external_printers.json")


@pytest.mark.asyncio
async def test_moonraker_status_actions_and_files():
    seen: list[tuple[str, str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, request.headers.get("X-Api-Key", "")))
        if request.url.path == "/printer/objects/query":
            return httpx.Response(
                200,
                json={
                    "result": {
                        "status": {
                            "print_stats": {"state": "printing", "filename": "voron_cube.gcode"},
                            "heater_bed": {"temperature": 60.5},
                            "extruder": {"temperature": 215.0},
                            "display_status": {"progress": 0.42},
                        }
                    }
                },
            )
        if request.url.path == "/server/files/list":
            return httpx.Response(200, json={"result": [{"path": "benchy.gcode", "size": 1234}]})
        return httpx.Response(200, json={"result": "ok"})

    backend = MoonrakerBackend(
        "http://192.168.178.50:7125",
        "mr-key-123",
        printer_id="mr1",
        name="Voron 2.4",
        transport=httpx.MockTransport(handler),
    )
    status = await backend.get_status()
    assert status.connected is True
    assert status.state == "RUNNING"
    assert status.progress == 42.0
    assert status.bed_temp == 60.5
    assert status.nozzle_temp == 215.0
    assert status.current_file == "voron_cube.gcode"
    assert backend.camera_snapshot_url() == "http://192.168.178.50:7125/webcam/?action=snapshot"

    assert await backend.pause() is True
    assert await backend.resume() is True
    assert await backend.stop() is True
    files = await backend.list_files()
    assert files == [{"name": "benchy.gcode", "size": 1234, "modified": None}]
    assert all(hdr == "mr-key-123" for _, _, hdr in seen)


@pytest.mark.asyncio
async def test_prusalink_status_and_job_control():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/status":
            return httpx.Response(
                200,
                json={
                    "printer": {"state": "PAUSED", "temp_bed": 85.0, "temp_nozzle": 240.0},
                    "job": {"progress": 67.5, "time_remaining": 900, "file": {"display_name": "core_one.bgcode"}},
                },
            )
        if request.url.path == "/api/v1/job":
            return httpx.Response(200, json={"id": 99})
        if request.url.path in ("/api/v1/job/99/pause", "/api/v1/job/99/resume", "/api/v1/job/99"):
            return httpx.Response(204)
        if request.url.path == "/api/v1/files/local":
            return httpx.Response(200, json={"children": [{"name": "part.bgcode", "size": 456}]})
        return httpx.Response(404)

    backend = PrusaLinkBackend(
        "http://192.168.178.60",
        "prusa-secret",
        printer_id="pl1",
        name="Prusa Core One",
        transport=httpx.MockTransport(handler),
    )
    status = await backend.get_status()
    assert status.connected is True
    assert status.state == "PAUSE"
    assert status.progress == 67.5
    assert status.remaining_seconds == 900
    assert status.current_file == "core_one.bgcode"
    assert await backend.pause() is True
    assert await backend.resume() is True
    assert await backend.stop() is True
    assert len(await backend.list_files()) == 1


def test_registry_ssrf_and_secret_masking(tmp_path):
    with pytest.raises(ValueError):
        registry.add_external_printer(
            name="Bad",
            backend_type="moonraker",
            base_url="http://169.254.169.254/latest",
            api_key="secret",
        )

    created = registry.add_external_printer(
        name="Voron",
        backend_type="moonraker",
        base_url="http://192.168.178.55:7125",
        api_key="super-secret-api-key",
    )
    assert created["api_key_set"] is True
    assert created["api_key"] == "***"
    disk_text = (tmp_path / "external_printers.json").read_text(encoding="utf-8")
    assert "super-secret-api-key" not in disk_text

    raw = registry.get_external_printer_raw(created["id"])
    assert raw is not None and raw["api_key"] == "super-secret-api-key"
    assert registry.delete_external_printer(created["id"]) is True
    assert registry.list_external_printers() == []
