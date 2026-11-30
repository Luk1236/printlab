"""Unit-Tests für Moonraker-/PrusaLink-Backends und die Registry (E2)."""

from __future__ import annotations

import httpx
import pytest

from backend.app.services.printer_backends import (
    CrealityBackend,
    MoonrakerBackend,
    OctoPrintBackend,
    PrusaLinkBackend,
    registry,
)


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


@pytest.mark.asyncio
async def test_creality_octoprint_and_fleet_statuses(async_client):
    def creality_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/printer/objects/query":
            return httpx.Response(
                200,
                json={
                    "result": {
                        "status": {
                            "print_stats": {"state": "printing", "filename": "k1_part.gcode"},
                            "heater_bed": {"temperature": 60.0},
                            "extruder": {"temperature": 220.0},
                            "display_status": {"progress": 0.75},
                        }
                    }
                },
            )
        return httpx.Response(200, json={"result": "ok"})

    creality = CrealityBackend(
        "http://192.168.178.70:4408",
        printer_id="cr1",
        name="Creality K1C",
        transport=httpx.MockTransport(creality_handler),
    )
    c_status = await creality.get_status()
    assert c_status.backend_type == "creality"
    assert c_status.state == "RUNNING"
    assert c_status.progress == 75.0
    assert await creality.pause() is True

    def octo_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("X-Api-Key") == "octo-key"
        if request.url.path == "/api/job":
            return httpx.Response(
                200,
                json={
                    "state": "Printing",
                    "progress": {"completion": 51.2, "printTimeLeft": 420},
                    "job": {"file": {"display": "ender_bracket.gcode"}},
                },
            )
        if request.url.path == "/api/printer":
            return httpx.Response(
                200,
                json={"temperature": {"bed": {"actual": 59.5}, "tool0": {"actual": 210.0}}},
            )
        if request.url.path == "/api/files/local":
            return httpx.Response(200, json={"files": [{"display": "ender_bracket.gcode", "size": 512}]})
        return httpx.Response(204)

    octo = OctoPrintBackend(
        "http://192.168.178.71:5000",
        "octo-key",
        printer_id="op1",
        name="Ender OctoPrint",
        transport=httpx.MockTransport(octo_handler),
    )
    o_status = await octo.get_status()
    assert o_status.backend_type == "octoprint"
    assert o_status.connected is True
    assert o_status.state == "RUNNING"
    assert o_status.progress == 51.2
    assert o_status.bed_temp == 59.5
    assert o_status.nozzle_temp == 210.0
    assert await octo.pause() is True
    assert await octo.resume() is True
    assert await octo.stop() is True
    assert len(await octo.list_files()) == 1

    # Registry + Batch-Endpoint
    registry.add_external_printer(
        name="K1 Max",
        backend_type="creality",
        base_url="http://192.168.178.72:4408",
    )
    fleet_resp = await async_client.get("/api/v1/external-printers/fleet/statuses")
    assert fleet_resp.status_code == 200
    assert fleet_resp.json()["count"] == 1
    assert fleet_resp.json()["printers"][0]["backend_type"] == "creality"

    bad_test = await async_client.post(
        "/api/v1/external-printers/test",
        json={"name": "Probe", "backend_type": "octoprint", "base_url": "http://169.254.169.254", "api_key": "k"},
    )
    assert bad_test.status_code == 400


@pytest.mark.asyncio
async def test_upload_and_start_across_backends_and_route(async_client, monkeypatch, tmp_path):
    from backend.app.services.printer_backends import (
        CrealityBackend,
        MoonrakerBackend,
        OctoPrintBackend,
        PrusaLinkBackend,
        registry,
    )

    monkeypatch.setattr(registry, "_REGISTRY_FILE", tmp_path / "external_printers.json")
    seen: list[tuple[str, str]] = []

    def upload_handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path))
        return httpx.Response(201, json={"ok": True, "done": True})

    transport = httpx.MockTransport(upload_handler)
    gcode = b";FLAVOR:Marlin\nG28\nM104 S200\n"

    for backend in (
        MoonrakerBackend("http://192.168.178.50:7125", "k", transport=transport),
        CrealityBackend("http://192.168.178.51:4408", transport=transport),
        PrusaLinkBackend("http://192.168.178.52", "k", transport=transport),
        OctoPrintBackend("http://192.168.178.53:5000", "k", transport=transport),
    ):
        started = await backend.upload_and_start("test_part.gcode", gcode)
        assert started is True

    assert ("POST", "/server/files/upload") in seen
    assert ("PUT", "/api/v1/files/local/test_part.gcode") in seen
    assert ("POST", "/api/files/local") in seen

    printer = registry.add_external_printer(
        name="Voron Upload",
        backend_type="moonraker",
        base_url="http://192.168.178.55:7125",
    )

    async def fake_upload_and_start(self, _filename: str, _content: bytes) -> bool:
        return True

    monkeypatch.setattr(MoonrakerBackend, "upload_and_start", fake_upload_and_start)

    bad_ext = await async_client.post(
        f"/api/v1/external-printers/{printer['id']}/print",
        files={"file": ("malware.exe", b"MZ", "application/octet-stream")},
    )
    assert bad_ext.status_code == 400

    ok_resp = await async_client.post(
        f"/api/v1/external-printers/{printer['id']}/print",
        files={"file": ("bracket.gcode", gcode, "application/octet-stream")},
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["success"] is True
    assert ok_resp.json()["filename"] == "bracket.gcode"
