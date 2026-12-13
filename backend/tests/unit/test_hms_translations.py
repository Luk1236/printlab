"""Bambu's own translations of the fault texts."""

import pytest

from backend.app.services import hms_errors
from backend.app.services.fault_notification import localized_title
from backend.app.services.hms_errors import FAULT_LANGUAGES, describe_fault, translate_fault


def test_the_wrong_plate_codes_read_in_german():
    for code in ("03008011", "05008051"):
        assert "Druckplatte" in translate_fault(code, "22E", "de")


def test_every_interface_language_bambu_translates_is_there():
    assert {"de", "es", "fr", "it", "ja", "ko", "nl", "pt-BR", "ru", "sv", "tr", "zh-CN", "zh-TW"} == FAULT_LANGUAGES


@pytest.mark.parametrize("language", ["en", "uk", "xx", "../hms_catalog", "", None])
def test_other_languages_fall_back_to_the_english_text(language):
    assert translate_fault("05008051", "22E", language) is None


@pytest.mark.parametrize("code", [None, "", "FFFFFFFF", "123"])
def test_an_unknown_code_has_no_translation(code):
    assert translate_fault(code, "22E", "de") is None


def test_a_code_bambu_keeps_without_text_stays_silent():
    silent = next(code for code, text in hms_errors._CATALOG["hms"].items() if not text)
    assert describe_fault(silent) is None
    assert translate_fault(silent, None, "de") is None


@pytest.mark.parametrize("language", sorted(FAULT_LANGUAGES))
def test_no_translation_without_an_english_text(language):
    texts = hms_errors._translations(language)
    for section in ("hms", "error"):
        english = hms_errors._CATALOG[section]
        assert all(english.get(code) for code in texts[section])
        for model, codes in texts[f"{section}_by_model"].items():
            assert set(codes) <= set(hms_errors._CATALOG[f"{section}_by_model"][model])


def test_a_model_with_its_own_meaning_never_gets_the_merged_translation(monkeypatch):
    monkeypatch.setattr(
        hms_errors, "_CATALOG", {"error": {"03008001": "a"}, "error_by_model": {"22E": {"03008001": "b"}}}
    )
    monkeypatch.setitem(hms_errors._TABLES, 8, ({"03008001": "a"}, {"22E": {"03008001": "b"}}))
    monkeypatch.setattr(hms_errors, "_translations", lambda lang: {"error": {"03008001": "A"}, "error_by_model": {}})
    assert translate_fault("03008001", "094", "de") == "A"
    assert translate_fault("03008001", "22E", "de") is None


def test_notification_titles():
    assert localized_title(0x0C, "de", "Camera Error") == "Kamera"
    assert localized_title(0x12, "de", "AMS Lite Error") == "AMS Lite"
    assert localized_title(0x77, "de", "Printer Error") == "Printer Error"
    assert localized_title(0x0C, "en", "Camera Error") == "Camera Error"
