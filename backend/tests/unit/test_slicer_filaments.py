"""Filamentprofile anderer Hersteller aus dem installierten Slicer (BBL-Unterordner und OrcaFilamentLibrary)."""

import json
import os

import pytest

from backend.app.services import builtin_slicer, slicer_cli, slicer_filaments

P2S = "Bambu Lab P2S 0.4 nozzle"
X1C = "Bambu Lab X1 Carbon 0.4 nozzle"


def _vendor(root, vendor, profiles):
    """profiles: Unterpfad → Inhalt; das Verzeichnis entsteht daraus."""
    listing = []
    for sub_path, data in profiles.items():
        path = root / vendor / sub_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
        listing.append({"name": data["name"], "sub_path": sub_path})
    (root / f"{vendor}.json").write_text(json.dumps({"filament_list": listing}), encoding="utf-8")


@pytest.fixture
def profiles(tmp_path):
    _vendor(
        tmp_path,
        "BBL",
        {
            "filament/SUNLU/PLA base.json": {"name": "SUNLU PLA @base", "filament_type": ["PLA"], "marke": "bbl"},
            "filament/SUNLU/SUNLU PLA @BBL X1C.json": {
                "name": "SUNLU PLA @BBL X1C",
                "inherits": "SUNLU PLA @base",
                "instantiation": "true",
                "compatible_printers": [X1C],
            },
        },
    )
    _vendor(
        tmp_path,
        "OrcaFilamentLibrary",
        {
            "filament/SUNLU/SUNLU PLA @base.json": {
                "name": "SUNLU PLA @base",
                "filament_type": ["PLA"],
                "nozzle_temperature": ["215"],
                "marke": "bibliothek",
            },
            "filament/SUNLU/SUNLU PLA @System.json": {
                "name": "SUNLU PLA @System",
                "inherits": "SUNLU PLA @base",
                "instantiation": "true",
                "compatible_printers": [],
            },
        },
    )
    return tmp_path


def test_library_profile_fills_in_where_the_printer_has_no_own_one(profiles):
    found = {entry["name"]: entry for entry in slicer_filaments.catalog(profiles, [P2S, X1C])}
    assert found["SUNLU PLA @BBL X1C"]["compatible_printers"] == [X1C]
    assert found["SUNLU PLA @System"]["compatible_printers"] == [P2S]
    assert {entry["filament_type"] for entry in found.values()} == {"PLA"}
    assert "SUNLU PLA @base" not in found


def test_catalog_follows_a_slicer_update(profiles):
    assert len(slicer_filaments.catalog(profiles, [P2S])) == 1
    _vendor(profiles, "OrcaFilamentLibrary", {})
    os.utime(profiles / "OrcaFilamentLibrary.json", (1, 1))
    assert slicer_filaments.catalog(profiles, [P2S]) == []


def test_listing_never_leaves_the_vendor_folder(profiles):
    (profiles / "geheim.json").write_text('{"name": "X", "instantiation": "true"}', encoding="utf-8")
    listing = {"filament_list": [{"name": "X", "sub_path": "../geheim.json"}]}
    (profiles / "OrcaFilamentLibrary.json").write_text(json.dumps(listing), encoding="utf-8")
    os.utime(profiles / "OrcaFilamentLibrary.json", (2, 2))
    assert slicer_filaments.load(profiles, "X") is None


def test_slicing_resolves_the_whole_chain_in_its_own_folder(profiles, monkeypatch):
    monkeypatch.setattr(slicer_cli, "_find_bbl_profiles_root", lambda: profiles / "BBL")
    library = slicer_cli.resolve_bbl_profile("filament", "SUNLU PLA @System", nozzle_diameter="0.4")
    assert (library["nozzle_temperature"], library["marke"]) == (["215"], "bibliothek")
    assert slicer_cli.resolve_bbl_profile("filament", "SUNLU PLA @BBL X1C")["marke"] == "bbl"


def test_bundled_list_keeps_its_defaults_first(profiles, monkeypatch):
    monkeypatch.setattr(builtin_slicer, "_find_bbl_profiles_root", lambda: profiles / "BBL")
    names = [entry["name"] for entry in builtin_slicer.list_bundled_profiles()["filament"]]
    assert names[0] == "Bambu PLA Basic @BBL P2S"
    assert "SUNLU PLA @System" in names
