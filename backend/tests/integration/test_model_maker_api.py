"""Modell-Werkstatt: Generatoren, Texterkennung, KI-Baulisten und Speichern in den Dateien."""

from __future__ import annotations

import io
import json

import pytest
import trimesh

from backend.app.services import assistant_config, assistant_llm, model_maker, model_planner

URL = "/api/v1/model-maker"
PLATE = {
    "name": "Lochplatte",
    "parts": [
        {"op": "add", "shape": "box", "x": 40, "y": 30, "z": 5},
        {"op": "cut", "shape": "cylinder", "d": 10, "h": 7, "pos": [0, 0, -1]},
    ],
}


def mesh(stl: bytes) -> trimesh.Trimesh:
    return trimesh.load(io.BytesIO(stl), file_type="stl")


class TestGeometry:
    @pytest.mark.parametrize("generator", list(model_maker.GENERATORS))
    def test_defaults_are_closed_and_on_the_plate(self, generator):
        model = model_maker.build_generator(generator, {})
        body = mesh(model.stl)
        assert body.is_watertight
        assert body.bounds[0][2] == pytest.approx(0, abs=1e-3)
        assert model.pieces == (2 if generator == "box" else 1)

    @pytest.mark.parametrize("size", list(model_maker.METRIC))
    def test_nut_turns_on_the_bolt(self, size):
        assert mesh(model_maker.build_generator("bolt", {"size": size}).stl).is_watertight
        assert mesh(model_maker.build_generator("nut", {"size": size}).stl).is_watertight
        pitch, head = model_maker.METRIC[size][0], model_maker.METRIC[size][2]
        bolt = model_maker._bolt(model_maker.clean_params("bolt", {"size": size, "length": 60}))
        nut = model_maker._nut(model_maker.clean_params("nut", {"size": size}))
        # Bolzengewinde beginnt bei head/2, Mutterngewinde 1 mm unter ihrer Unterkante: ganze Gänge Abstand = passend.
        height = head / 2 + 1 + pitch * round((head / 2 + 10) / pitch)
        assert (bolt ^ nut.translate((0, 0, height))).volume() < 0.01
        # Um eine halbe Steigung versetzt greifen die Gänge ineinander, das Gewinde trägt also wirklich.
        assert (bolt ^ nut.translate((0, 0, height + pitch / 2))).volume() > 0.1

    def test_sizes_follow_the_request(self):
        assert model_maker.build_generator("bolt", {"size": "M8", "length": 30}).size[2] == pytest.approx(35.3)
        box = model_maker.build_generator("box", {"width": 80, "depth": 60, "height": 40, "wall": 2, "lid": False})
        assert box.size == (84.0, 64.0, 42.0)

    def test_parts_are_rotated_correctly(self):
        rod = {"op": "add", "shape": "cylinder", "d": 10, "h": 40, "rot": [0, 90, 0]}
        model = model_maker.build_parts([rod])
        assert model.size == (40.0, 10.0, 10.0)
        assert model.volume_cm3 == pytest.approx(3.14, abs=0.02)

    @pytest.mark.parametrize(
        ("parts", "code"),
        [
            ([], "parts"),
            ([{"op": "cut", "shape": "sphere", "d": 5}], "parts"),
            ([{"shape": "torus", "d": 5}], "shape"),
            ([{"shape": "sphere"}], "value"),
            ([{"shape": "sphere", "d": float("nan")}], "range"),
            ([{"shape": "sphere", "d": 1e9}], "range"),
            ([{"shape": "sphere", "d": 5}] * 41, "too_many"),
            ([{"shape": "sphere", "d": 5}, {"op": "cut", "shape": "sphere", "d": 9, "pos": [0, 0, -2]}], "empty"),
        ],
    )
    def test_bad_parts_are_refused(self, parts, code):
        with pytest.raises(model_maker.ModelMakerError) as error:
            model_maker.build_parts(parts)
        assert error.value.code == code


class TestRules:
    @pytest.mark.parametrize(
        ("text", "generator", "expected"),
        [
            ("M8 Schraube 30 mm lang", "bolt", {"size": "M8", "length": 30}),
            ("make me an M6 bolt 5 cm long", "bolt", {"size": "M6", "length": 50}),
            ("Mutter für eine M8 Schraube", "nut", {"size": "M8"}),
            ("Unterlegscheibe M6", "washer", {"size": "M6"}),
            ("Box 80x60x40 mit Deckel", "box", {"width": 80, "depth": 60, "height": 40, "lid": True}),
            ("Kiste 8 x 6 x 4 cm ohne Deckel", "box", {"width": 80, "lid": False}),
            ("Schild „Werkbank“", "sign", {"text": "Werkbank", "hole": True}),
        ],
    )
    def test_clear_requests_need_no_ai(self, text, generator, expected):
        plan, complete = model_planner.plan_by_rules(text)
        assert plan["generator"] == generator
        assert expected.items() <= plan["params"].items()
        assert complete

    def test_leftover_words_are_not_swallowed(self):
        assert model_planner.plan_by_rules("Box 80x60x40 mit drei Fächern")[1] is False
        assert model_planner.plan_by_rules("Handyhalter fürs Auto") is None
        assert model_planner.plan_by_rules("M7 Schraube") is None


@pytest.mark.asyncio
@pytest.mark.integration
class TestApi:
    @pytest.fixture
    def ai(self, monkeypatch):
        """KI eingeschaltet; liefert der Reihe nach die Antworten aus der Liste."""
        replies, asked = [], []
        config = {**assistant_config.DEFAULTS, "enabled": True}
        monkeypatch.setattr(assistant_config, "read", lambda _dir: dict(config))

        async def chat(used, messages, transport=None):
            asked.append((used, messages))
            return replies.pop(0)

        monkeypatch.setattr(assistant_llm, "chat", chat)
        return replies, asked

    async def test_build_view_and_save(self, async_client):
        built = (await async_client.post(f"{URL}/build", json={"generator": "nut", "params": {"size": "M6"}})).json()
        stl = await async_client.get(f"{URL}/build/{built['id']}")
        assert stl.status_code == 200
        assert mesh(stl.content).is_watertight
        saved = await async_client.post(f"{URL}/build/{built['id']}/save", json={"name": 'Mutter: "M6"/a'})
        assert saved.status_code == 200
        assert saved.json()["filename"] == "Mutter M6 a.stl"
        stored = await async_client.get(f"/api/v1/library/files/{saved.json()['id']}")
        assert stored.json()["file_type"] == "stl"

    async def test_unknown_preview_is_reported(self, async_client):
        response = await async_client.get(f"{URL}/build/weg")
        assert response.status_code == 404
        assert response.json()["detail"]["code"] == "model_maker_expired"

    async def test_bad_value_names_the_field(self, async_client):
        response = await async_client.post(f"{URL}/build", json={"generator": "bolt", "params": {"length": 9999}})
        assert response.status_code == 422
        assert response.json()["detail"]["detail"] == "length: 5 – 120"

    async def test_without_ai(self, async_client):
        assert (await async_client.get(f"{URL}/generators")).json()["ai"] is False
        half = (await async_client.post(f"{URL}/plan", json={"text": "Box 80x60x40 mit drei Fächern"})).json()
        assert (half["source"], half["partial"]) == ("rules", True)
        free = await async_client.post(f"{URL}/plan", json={"text": "Handyhalter fürs Auto"})
        assert free.status_code == 409
        assert free.json()["detail"]["code"] == "model_maker_ai_off"

    async def test_ai_plan_is_checked_and_corrected_once(self, async_client, ai):
        replies, asked = ai
        replies += ['{"parts": [{"shape": "box", "x": 10}]}', f"Gern!\n```json\n{json.dumps(PLATE)}\n```"]
        plan = (await async_client.post(f"{URL}/plan", json={"text": "Platte mit Loch"})).json()
        assert plan["source"] == "ai"
        assert [p["op"] for p in plan["parts"]] == ["add", "cut"]
        assert "#1 y" in asked[1][1][-1]["content"]
        built = await async_client.post(f"{URL}/build", json={"parts": plan["parts"]})
        assert built.json()["volume_cm3"] == pytest.approx(5.61, abs=0.02)

    async def test_ai_nonsense_is_an_error(self, async_client, ai):
        ai[0].extend(["Das kann ich nicht.", "import os"])
        response = await async_client.post(f"{URL}/plan", json={"text": "Handyhalter fürs Auto"})
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "model_maker_ai_unusable"

    async def test_change_sends_the_current_part(self, async_client, ai):
        replies, asked = ai
        replies.append(json.dumps(PLATE))
        body = {"text": "M8 Schraube 30 mm", "previous": PLATE}
        assert (await async_client.post(f"{URL}/plan", json=body)).json()["source"] == "ai"
        assert '"d": 10.0' in asked[0][1][-1]["content"]
