"""KI-Slice-Berater: Schnittstelle, Rückfall auf Stichwörter und Schutz vor unbrauchbaren Modellantworten."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient

from backend.app.api.routes import assistant as route
from backend.app.services import assistant_config, assistant_llm

URL = "/api/v1/assistant/slice-advice"


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(route, "settings", SimpleNamespace(base_dir=tmp_path))
    return tmp_path


def keys(body):
    return {s["key"] for s in body["settings"]}


class TestSliceAdvice:
    @pytest.mark.asyncio
    async def test_works_without_the_assistant(self, async_client: AsyncClient):
        with patch.object(assistant_llm, "chat", AsyncMock()) as chat:
            resp = await async_client.post(URL, json={"purpose": "muss viel Last tragen", "material": "PLA"})
        body = resp.json()
        assert resp.status_code == 200 and body["ai"] == "off"
        assert "wall_loops" in keys(body) and "load_creep" in [n["code"] for n in body["notes"]]
        chat.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_the_model_fills_in_what_the_keywords_miss(self, async_client: AsyncClient, isolated):
        assistant_config.write(isolated, {"enabled": True, "timeout_seconds": 300})
        with patch.object(assistant_llm, "chat", AsyncMock(return_value='{"load": "heavy", "wall_loops": 99}')) as chat:
            body = (await async_client.post(URL, json={"purpose": "Regal für meine Bücher"})).json()
        assert body["ai"] == "used"
        assert next(s for s in body["settings"] if s["key"] == "wall_loops")["serialized"] == "5"
        config = chat.await_args.args[0]
        assert config["timeout_seconds"] == 60 and config["max_tokens"] == 200

    @pytest.mark.asyncio
    @pytest.mark.parametrize("reply", ["keine Ahnung", assistant_llm.AssistantError("aus")])
    async def test_a_failing_model_falls_back_and_frees_the_lock(self, async_client: AsyncClient, isolated, reply):
        assistant_config.write(isolated, {"enabled": True})
        with patch.object(assistant_llm, "chat", AsyncMock(side_effect=[reply])):
            body = (await async_client.post(URL, json={"purpose": "trägt 5 kg"})).json()
        assert body["ai"] == "failed" and "wall_loops" in keys(body)
        assert not route._lock.locked()

    @pytest.mark.asyncio
    async def test_a_busy_model_does_not_block(self, async_client: AsyncClient, isolated):
        assistant_config.write(isolated, {"enabled": True})
        async with route._lock:
            body = (await async_client.post(URL, json={"purpose": "trägt 5 kg"})).json()
        assert body["ai"] == "busy" and "wall_loops" in keys(body)

    @pytest.mark.asyncio
    async def test_current_values_nozzle_and_language_are_used(self, async_client: AsyncClient):
        payload = {
            "purpose": "nice surface",
            "current": {"layer_height": "0.4", "top_shell_layers": "8", "outer_wall_speed": ["200"]},
            "nozzle": 0.6,
            "lang": "en",
        }
        body = (await async_client.post(URL, json=payload)).json()
        assert [(s["label"], s["current"], s["serialized"]) for s in body["settings"]] == [
            ("Layer height", "0.4", "0.18")
        ]

    @pytest.mark.asyncio
    async def test_questions_come_back_and_answers_refine_the_advice(self, async_client: AsyncClient):
        first = (await async_client.post(URL, json={"purpose": "Ersatzteil", "material": "PLA"})).json()
        assert [q["id"] for q in first["questions"]][:2] == ["load", "environment"]
        assert first["answered"] == [] and first["model_traits"] is None
        payload = {
            "purpose": "Ersatzteil",
            "material": "PLA",
            "answers": {"load": "heavy", "environment": "skip", "unbekannt": "x"},
            "model_traits": {},
        }
        second = (await async_client.post(URL, json=payload)).json()
        assert second["ai"] == "reused" and "wall_loops" in keys(second)
        assert [a["id"] for a in second["answered"]] == ["load"]
        ids = [q["id"] for q in second["questions"]]
        assert ids[0] == "load_duration" and "load" not in ids and "environment" not in ids

    @pytest.mark.asyncio
    async def test_follow_ups_reuse_the_model_traits_without_asking_again(self, async_client: AsyncClient, isolated):
        assistant_config.write(isolated, {"enabled": True})
        with patch.object(assistant_llm, "chat", AsyncMock(return_value='{"load": "light"}')) as chat:
            first = (await async_client.post(URL, json={"purpose": "Regal für Bücher"})).json()
            payload = {
                "purpose": "Regal für Bücher",
                "answers": {"priority": "looks"},
                "model_traits": {**first["model_traits"], "wall_loops": 99, "heat": "ja"},
            }
            second = (await async_client.post(URL, json=payload)).json()
        assert chat.await_count == 1
        assert first["model_traits"] == {"load": "light"} == second["model_traits"]
        assert {"load_light", "visible"} <= {t["code"] for t in second["traits"]}

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "payload",
        [
            {},
            {"purpose": "  "},
            {"purpose": "x" * 1001},
            {"purpose": "ok", "nozzle": 0},
            {"purpose": "ok", "nozzle": 5},
            {"purpose": "ok", "material": "x" * 81},
            {"purpose": "ok", "current": {str(i): "1" for i in range(501)}},
            {"purpose": "ok", "answers": {str(i): "skip" for i in range(21)}},
            {"purpose": "ok", "answers": {"load": 3}},
            {"purpose": "ok", "model_traits": "heavy"},
        ],
    )
    async def test_bad_requests(self, async_client: AsyncClient, payload):
        assert (await async_client.post(URL, json=payload)).status_code == 422
