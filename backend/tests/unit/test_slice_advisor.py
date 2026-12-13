"""KI-Slice-Berater: Anforderungen erkennen und daraus geprüfte Slicer-Werte ableiten."""

import json
from pathlib import Path

import pytest

from backend.app.services import slice_advisor as advisor

SCHEMA = Path(__file__).resolve().parents[3] / "frontend" / "src" / "data" / "slicer" / "process-schema.json"
STANDARD = {
    "layer_height": "0.2",
    "wall_loops": "2",
    "top_shell_layers": "4",
    "bottom_shell_layers": "3",
    "sparse_infill_density": "15%",
    "sparse_infill_pattern": "grid",
    "enable_support": "0",
    "brim_type": "auto_brim",
}


def settings_of(result):
    return {s["key"]: s["serialized"] for s in result["settings"]}


def advise(text, current=None, **kw):
    traits = advisor.resolve_traits(advisor.detect_traits(text), None)
    return advisor.build_advice(traits, STANDARD if current is None else current, **kw)


class TestDetectTraits:
    @pytest.mark.parametrize(
        ("text", "trait", "value"),
        [
            ("Wandhalter für den Akkuschrauber, muss viel Last tragen", "load", "heavy"),
            ("Halterung, trägt 5 kg", "load", "heavy"),
            ("Haken, trägt 500 g", "load", "light"),
            ("Kleiner Kabelhalter", "load", "light"),
            ("bracket that must be strong", "load", "heavy"),
            ("liegt im Sommer im Auto", "heat", True),
            ("Blumentopf für den Garten", "outdoor", True),
            ("flexible Dichtung", "flexible", True),
            ("muss wasserdicht sein", "watertight", True),
            ("Deko-Figur mit schöner Oberfläche", "visible", True),
            ("schneller Prototyp", "fast", True),
            ("muss passgenau auf die Welle", "precise", True),
            ("hoher, schmaler Turm", "tall_narrow", True),
            ("hat starke Überhänge", "overhangs", True),
        ],
    )
    def test_keywords(self, text, trait, value):
        assert advisor.detect_traits(text)[trait] == value

    @pytest.mark.parametrize(
        ("text", "trait", "value"),
        [
            ("muss nicht wasserdicht sein", "watertight", False),
            ("keine Last", "load", "none"),
            ("Figur ohne Überhänge", "overhangs", False),
            ("does not need to be strong", "load", "none"),
        ],
    )
    def test_negation(self, text, trait, value):
        assert advisor.detect_traits(text)[trait] == value

    def test_a_negation_only_reaches_its_own_clause(self):
        found = advisor.detect_traits("nicht schön, aber sehr stabil")
        assert found["visible"] is False and found["load"] == "heavy"

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("Haken ohne Überhänge", {"load": "light", "overhangs": False}),
            ("schön muss es nicht sein", {"visible": False}),
            ("Aussehen egal, Oberfläche egal", {"visible": False}),
            ("this is the last part of the set", {}),
            ("Teil soll ein Regal stützen", {}),
            ("this supports a shelf", {}),
            ("Schnellverschluss", {}),
            ("braucht Stützen", {"overhangs": True}),
            ("wiegt 1,5 kg, hängt an der Wand", {"load": "light"}),
            ("1.5 kg und 3 kg", {"load": "heavy"}),
        ],
    )
    def test_tricky_sentences(self, text, expected):
        assert advisor.detect_traits(text) == expected

    @pytest.mark.parametrize("text", ["Ersatzteil", "Das Auto-Modell 911 als Spielzeug", "Gartenzwerg-Fan"])
    def test_unrelated_words_do_not_trigger_load(self, text):
        assert "load" not in advisor.detect_traits(text)


class TestParseModelReply:
    def test_json_inside_chatter_is_read(self):
        reply = 'Klar! ```json\n{"load": "heavy", "heat": true, "visible": false}\n```'
        assert advisor.parse_model_traits(reply) == {"load": "heavy", "heat": True, "visible": False}

    def test_unknown_keys_and_wrong_types_are_dropped(self):
        reply = '{"load": "extreme", "heat": "ja", "wall_loops": 99, "fast": true}'
        assert advisor.parse_model_traits(reply) == {"fast": True}

    @pytest.mark.parametrize("reply", ["", "keine Ahnung", "{kaputt", "[1, 2]", "}{"])
    def test_garbage_is_none(self, reply):
        assert advisor.parse_model_traits(reply) is None

    def test_keywords_beat_the_model(self):
        merged = advisor.resolve_traits({"watertight": False}, {"watertight": True, "heat": True})
        assert merged["watertight"] is False and merged["heat"] is True


class TestAdvice:
    def test_heavy_load_raises_walls_and_infill(self):
        got = settings_of(advise("muss viel Last tragen"))
        assert got == {
            "wall_loops": "5",
            "sparse_infill_density": "40%",
            "sparse_infill_pattern": "gyroid",
            "top_shell_layers": "5",
            "bottom_shell_layers": "5",
        }

    def test_values_that_are_already_strong_enough_are_not_lowered(self):
        strong = {**STANDARD, "wall_loops": "6", "sparse_infill_density": "60%", "sparse_infill_pattern": "cubic"}
        got = settings_of(advise("muss viel Last tragen", strong))
        assert set(got) == {"top_shell_layers", "bottom_shell_layers"}

    @pytest.mark.parametrize(
        ("nozzle", "fine", "fast"), [(0.2, "0.06", "0.14"), (0.4, "0.12", "0.28"), (0.6, "0.18", "0.42")]
    )
    def test_layer_height_follows_the_nozzle(self, nozzle, fine, fast):
        coarse = {**STANDARD, "layer_height": "0.3"}
        assert settings_of(advise("schöne Oberfläche", coarse, nozzle=nozzle))["layer_height"] == fine
        assert settings_of(advise("schneller Prototyp", {"layer_height": "0.1"}, nozzle=nozzle))["layer_height"] == fast

    def test_quality_wins_over_speed_and_says_so(self):
        result = advise("schneller Prototyp mit schöner Oberfläche")
        assert settings_of(result)["layer_height"] == "0.12"
        assert any(n["code"] == "fast_vs_quality" for n in result["notes"])

    def test_speed_never_thins_a_loaded_part(self):
        got = settings_of(advise("schnell, muss aber viel Last tragen"))
        assert got["sparse_infill_density"] == "40%"

    def test_overhangs_turn_on_tree_supports_in_both_value_forms(self):
        result = advise("hat starke Überhänge")
        support = next(s for s in result["settings"] if s["key"] == "enable_support")
        assert support["value"] is True and support["serialized"] == "1"
        assert settings_of(result)["support_type"] == "tree(auto)"

    def test_percent_has_no_sign_in_the_editing_value(self):
        infill = next(s for s in advise("viel Last")["settings"] if s["key"] == "sparse_infill_density")
        assert infill["value"] == "40" and infill["current"] == "15%"

    def test_unknown_current_values_still_give_a_suggestion(self):
        result = advise("viel Last", {})
        assert settings_of(result)["wall_loops"] == "5"
        assert all(s["current"] is None for s in result["settings"])

    def test_vector_and_broken_current_values_do_not_crash(self):
        got = settings_of(advise("viel Last", {"wall_loops": ["2"], "sparse_infill_density": "n/a"}))
        assert got["wall_loops"] == "5" and got["sparse_infill_density"] == "40%"

    def test_nothing_recognised_gives_nothing(self):
        result = advise("Ersatzteil")
        assert result["settings"] == [] and result["traits"] == []

    @pytest.mark.parametrize(
        ("text", "material", "code"),
        [
            ("liegt im Auto in der Sonne", "PLA", "heat_material"),
            ("für den Garten", "PLA-CF", "outdoor_material"),
            ("flexible Dichtung", "PETG", "flexible_material"),
            ("muss viel Last tragen", "TPU 95A", "load_soft_material"),
            ("muss viel Last tragen", "PLA", "load_creep"),
        ],
    )
    def test_wrong_material_is_named(self, text, material, code):
        assert code in [n["code"] for n in advise(text, material=material)["notes"]]

    @pytest.mark.parametrize(("text", "material"), [("liegt im Auto", "ASA"), ("für den Garten", "PETG")])
    def test_fitting_material_gets_no_warning(self, text, material):
        assert [n for n in advise(text, material=material)["notes"] if n["level"] == "warning"] == []

    def test_english_texts(self):
        result = advise("must be strong", lang="en")
        assert result["settings"][0]["label"] == "Walls"
        assert "ä" not in json.dumps(result, ensure_ascii=False)

    def test_every_rule_fits_the_slicer_schema(self):
        if not SCHEMA.is_file():
            pytest.skip("Frontend-Quellen fehlen in dieser Umgebung")
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        everything = {
            "load": "heavy", "heat": True, "outdoor": True, "flexible": True, "watertight": True,
            "visible": True, "fast": True, "precise": True, "tall_narrow": True, "overhangs": True,
        }  # fmt: skip
        cases = [everything] + [{k: v} for k, v in everything.items()] + [{"load": "light"}]
        seen = set()
        for traits in cases:
            for item in advisor.build_advice(traits, {})["settings"]:
                option = schema[item["key"]]
                seen.add(item["key"])
                if "enum_values" in option:
                    assert item["serialized"] in option["enum_values"]
                if option["type"] == "coPercent":
                    assert item["serialized"].endswith("%")
        assert seen == set(advisor.SETTING_LABELS["de"]) == set(advisor.SETTING_LABELS["en"])
