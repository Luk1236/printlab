"""Prüfung der generierten 3D-Druckteile (bauteile.json & STL-Binärdateien für den Bambu Lab P2S)."""

from __future__ import annotations

import json
import struct
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
STL_DIR = ROOT / "werkzeuge" / "automation_hardware" / "models_stl" / "bauteile"
MANIFEST = STL_DIR / "bauteile.json"
P2S_MAX_DIM_MM = 250.0  # 256 mm Druckbett abzüglich 2 × 3 mm Rand


@pytest.fixture(autouse=True)
def _stl_dir_present():
    if not MANIFEST.is_file():
        pytest.skip("werkzeuge/automation_hardware/models_stl/bauteile fehlt in dieser Umgebung")


def test_manifest_matches_all_stl_files_and_fits_p2s_bed():
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    parts = data["teile"]
    # 39 bis 2026-11-22, ohne die 11 Arm-Teile 28, dann vier Schrägräder (4i–4l), ab 2026-11-23 abends die Teleskopteile
    # 3a–3h statt der vier alten Entwürfe 3c_neu–3f_neu
    assert len(parts) == 36

    expected_files = {p["datei"] for p in parts}
    actual_files = {p.name for p in STL_DIR.glob("*.stl")}
    assert expected_files == actual_files
    assert {
        "hubwange_links.stl",
        "hubwange_rechts.stl",
        "ritzel_44z.stl",
        "lagerkopf_links.stl",
        "lagerkopf_rechts.stl",
        "motorhalter_nema11.stl",
        "brueckenwinkel.stl",
        "riemenklemme_teleskop.stl",
        "trennboden_halter_schacht.stl",
    } <= expected_files

    for entry in parts:
        stl_path = STL_DIR / entry["datei"]
        raw = stl_path.read_bytes()
        assert len(raw) >= 84, entry["datei"]
        tri_count = struct.unpack("<I", raw[80:84])[0]
        assert tri_count == entry["dreiecke"] > 0, entry["datei"]
        assert len(raw) == 84 + tri_count * 50, entry["datei"]
        assert max(entry["groesse_mm"]) <= P2S_MAX_DIM_MM, entry["datei"]
        assert entry["material"] in ("ASA", "PETG", "PETG-CF")
        assert entry["gewicht_g"] > 0 and entry["volumen_cm3"] > 0


def test_alu_end_angles_are_listed_with_their_drawing_data():
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    alu = data["alu_teile"]["endwinkel_stufe1.stl"]
    assert alu["menge"] == 4 and alu["laenge_mm"] > 0
    assert (STL_DIR.parent / "alu" / "endwinkel_stufe1.stl").is_file()
