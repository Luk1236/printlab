"""Abnahme am Drucker und Sicherungsziel über die API."""

import pytest

from backend.app.services import acceptance, external_backup

pytestmark = [pytest.mark.asyncio, pytest.mark.integration]


@pytest.fixture(autouse=True)
def file(tmp_path, monkeypatch):
    monkeypatch.setattr(acceptance, "PATH", tmp_path / "acceptance.json")


async def test_a_result_is_kept_with_version_and_can_be_taken_back(async_client):
    before = (await async_client.get("/api/v1/acceptance")).json()["features"]
    assert [entry["key"] for entry in before] == list(acceptance.FEATURES)
    assert {entry["result"] for entry in before} == {None}

    url = "/api/v1/acceptance/spool_backup"
    after = (await async_client.put(url, json={"result": "ok", "note": " lief "})).json()["features"]
    entry = next(entry for entry in after if entry["key"] == "spool_backup")
    assert (entry["result"], entry["note"], entry["version"]) == ("ok", "lief", acceptance.APP_VERSION)
    assert (await async_client.get("/api/v1/acceptance")).json()["features"] == after

    assert (await async_client.put(url, json={"result": None})).json()["features"] == before


async def test_unknown_values_are_refused(async_client):
    assert (await async_client.put("/api/v1/acceptance/nix", json={"result": "ok"})).status_code == 404
    assert (await async_client.put("/api/v1/acceptance/spool_backup", json={"result": "ja"})).status_code == 422


async def test_backup_target_only_from_the_offered_drives(async_client, monkeypatch, tmp_path):
    monkeypatch.delenv(external_backup.ENV_KEY, raising=False)
    monkeypatch.setattr("backend.app.api.routes.external_backup_route.settings.base_dir", tmp_path)
    monkeypatch.setattr(external_backup, "drives", lambda _dir: [])
    state = (await async_client.get("/api/v1/external-backup")).json()
    assert state == {"target": None, "source": None, "reachable": False, "drives": [], "last": None}
    assert (await async_client.put("/api/v1/external-backup", json={"drive": "/etc"})).status_code == 400
    assert (await async_client.post("/api/v1/external-backup/run")).status_code == 400
