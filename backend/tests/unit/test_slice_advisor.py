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
            ("Haken ohne Überhänge", {"load": "light", "load_guessed": True, "overhangs": False}),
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

    def test_a_filled_in_template_keeps_only_load_and_clear_yes(self):
        # So antwortete LFM3 auf „Spielzeug für den Garten“.
        reply = (
            '{"load": "light", "outdoor": true, "flexible": false, "watertight": false, "visible": true, '
            '"fast": true, "precise": true, "tall_narrow": false, "overhangs": false}'
        )
        assert advisor.parse_model_traits(reply) == {"outdoor": True, "load": "light"}

    def test_fast_and_precise_together_cancel_out(self):
        assert advisor.parse_model_traits('{"fast": true, "precise": true, "heat": false}') == {"heat": False}

    def test_two_examples_before_the_text(self):
        messages = advisor.model_messages("Haken")
        assert [m["role"] for m in messages] == ["system", "user", "assistant", "user", "assistant", "user"]
        assert messages[-1]["content"] == "Haken"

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


def ask(text, answers=None, current=None, material="PLA", lang="de"):
    """Wie die Schnittstelle: Stichwörter, dann Antworten, dann Vorschlag samt offener Rückfragen."""
    traits = advisor.resolve_traits(advisor.detect_traits(text), None, answers)
    return advisor.build_advice(
        traits, STANDARD if current is None else current, material=material, lang=lang, answers=answers
    )


def question_ids(result):
    return [q["id"] for q in result["questions"]]


class TestQuestions:
    def test_a_vague_text_asks_the_most_important_things_first(self):
        result = ask("Ersatzteil für die Spülmaschinenklappe")
        assert question_ids(result) == ["load", "priority", "overhangs"]
        assert len(result["questions"]) == advisor.MAX_QUESTIONS
        load = result["questions"][0]
        assert load["text"] == "Muss das Teil Gewicht tragen oder Kraft aushalten?"
        assert [o["id"] for o in load["options"]] == ["none", "light", "heavy"]

    def test_what_the_text_already_says_is_not_asked(self):
        result = ask("Wandhalter, trägt 5 kg, steht draußen, muss schön aussehen, braucht Stützen")
        assert "load" not in question_ids(result)
        assert "environment" not in question_ids(result)
        assert "priority" not in question_ids(result)
        assert "overhangs" not in question_ids(result)

    def test_answers_change_the_advice(self):
        before = ask("Ersatzteil für die Klappe")
        after = ask("Ersatzteil für die Klappe", {"load": "heavy", "environment": "hot"})
        assert "wall_loops" not in settings_of(before)
        assert settings_of(after)["wall_loops"] == "5"
        assert "heat_material" in [n["code"] for n in after["notes"]]
        assert {"load_heavy", "heat"} <= {t["code"] for t in after["traits"]}

    def test_an_answer_beats_the_keywords(self):
        assert settings_of(ask("muss schön aussehen", {"priority": "speed"}))["layer_height"] == "0.28"

    def test_answered_and_skipped_questions_are_not_asked_again(self):
        result = ask("Ersatzteil", {"load": "none", "priority": advisor.SKIP})
        assert "load" not in question_ids(result) and "priority" not in question_ids(result)
        assert result["answered"] == [
            {"id": "load", "question": "Muss das Teil Gewicht tragen oder Kraft aushalten?", "answer": "Nein"}
        ]

    def test_the_next_question_follows_from_an_answer(self):
        result = ask("Ersatzteil", {"load": "heavy"})
        assert question_ids(result)[0] == "load_duration"
        assert "load_duration" not in question_ids(ask("Ersatzteil", {"load": "heavy"}, material="PETG"))

    @pytest.mark.parametrize(
        ("load", "duration", "creep"),
        [("heavy", None, True), ("heavy", "constant", True), ("heavy", "short", False),
         ("light", None, False), ("light", "constant", True)],
    )  # fmt: skip
    def test_creep_warning_follows_how_long_the_load_lasts(self, load, duration, creep):
        answers = {"load": load, **({"load_duration": duration} if duration else {})}
        assert ("load_creep" in [n["code"] for n in ask("Ersatzteil", answers)["notes"]]) is creep

    def test_figures_are_not_asked_about_load(self):
        assert "load" not in question_ids(ask("Deko-Figur fürs Regal"))

    @pytest.mark.parametrize("material", ["ASA", "ABS", "PC"])
    def test_robust_materials_need_no_environment_question(self, material):
        assert "environment" not in question_ids(ask("Ersatzteil", {"load": "none"}, material=material))

    def test_supports_already_on_need_no_overhang_question(self):
        result = ask(
            "Ersatzteil", {"load": "none", "priority": "balanced"}, current={**STANDARD, "enable_support": "1"}
        )
        assert "overhangs" not in question_ids(result)

    @pytest.mark.parametrize(
        "answers",
        [{"load": "riesig"}, {"wetter": "gut"}, {"load": 3}, None, "load=heavy", {"__class__": "x"}],
    )
    def test_unknown_answers_are_ignored(self, answers):
        assert advisor.clean_answers(answers) == {}
        assert ask("Ersatzteil", answers)["answered"] == []

    def test_english_questions(self):
        result = ask("spare part", lang="en")
        texts = json.dumps([result["questions"], ask("spare part", {"load": "light"}, lang="en")["answered"]])
        assert "Does the part have to carry weight" in texts and "ä" not in texts

    def test_every_question_has_texts_in_both_languages(self):
        for lang in ("de", "en"):
            for question, options in advisor._QUESTIONS.items():
                texts = advisor._QUESTION_TEXTS[lang][question]
                assert set(texts) == {"text", *options}


class TestGuessedLoad:
    @pytest.mark.parametrize("text", ["Wandhalter für den Akkuschrauber", "Haken für die Garage", "phone holder"])
    def test_a_guessed_load_is_asked_about(self, text):
        result = ask(text)
        assert question_ids(result)[0] == "load"
        assert "load_duration" not in question_ids(result)

    @pytest.mark.parametrize("text", ["Haken, trägt 500 g", "stabiler Haken", "Halter ohne Last"])
    def test_a_stated_load_is_not_asked_about(self, text):
        assert "load" not in question_ids(ask(text))

    def test_answering_settles_the_guess(self):
        result = ask("Wandhalter für den Akkuschrauber", {"load": "heavy"})
        assert "load" not in question_ids(result) and question_ids(result)[0] == "load_duration"
        assert settings_of(result)["wall_loops"] == "5"
