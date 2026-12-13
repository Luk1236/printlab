"""Tests für die RAG-Wissensbasis über Bambu Lab HMS-Fehlercodes und Wartung."""

from backend.app.services import hms_knowledge
from backend.app.services.hms_errors import describe_fault


class TestHMSKnowledge:
    def test_search_by_exact_error_code(self):
        results = hms_knowledge.search_knowledge("0300-0200", limit=2)
        assert len(results) >= 1
        top = results[0]
        assert top["code"] == "0300-0200"
        assert "Nozzle" in top["title"] or "Düse" in top["title"]
        assert len(top["steps"]) >= 3
        assert "Inbusschlüssel" in " ".join(top["tools_needed"])

    def test_search_by_maintenance_keyword(self):
        results = hms_knowledge.search_knowledge("Z-Achse schmieren", limit=2)
        assert len(results) >= 1
        found = any("Z-Gewindespindeln" in r["title"] or "MAINT-Z" in r["code"] for r in results)
        assert found

    def test_search_by_symptom_ams(self):
        results = hms_knowledge.search_knowledge("AMS Filament staut sich", limit=2)
        assert len(results) >= 1
        top = results[0]
        assert "AMS" in top["title"] or "0700-1000" in top["code"]

    def test_empty_query_returns_top_entries(self):
        results = hms_knowledge.search_knowledge("", limit=3)
        assert len(results) == 3

    def test_codes_describe_the_fault_bambu_publishes_for_them(self):
        """The nozzle and heatbed codes used to be swapped, and two pointed at another module."""
        expected = {
            "0300020000010002": "nozzle",
            "0300010000010001": "heatbed",
            "0700100000020002": "motor is overloaded",
            "03000D0000020003": "build plate",
        }
        ids = {e["id"].removeprefix("HMS_").replace("_", "") for e in hms_knowledge.HMS_ENTRIES if e["id"][:3] == "HMS"}
        assert ids == set(expected)
        for code, words in expected.items():
            assert words in describe_fault(code)
