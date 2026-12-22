"""Stützen mit Trennschicht: Die letzten Schichten vor dem Modell kommen aus einem anderen Material.

PLA und PETG haften kaum aneinander. Liegt zwischen Stütze und Modell PETG (oder umgekehrt), darf die Trennschicht ohne
Luftspalt anliegen: Die Unterseite wird glatter und die Stütze löst sich leichter.
"""

from __future__ import annotations

import json
import logging
import re
import zipfile
from io import BytesIO
from typing import Any

from backend.app.services.slice_calibration import _first, _full_filament, _set_all, material_key

logger = logging.getLogger(__name__)

_TEMPERATURES = ("nozzle_temperature", "nozzle_temperature_initial_layer")

# Ohne diese Werte gibt es keine Trennschicht aus dem zweiten Material.
_REQUIRED = {
    "enable_support": "1",
    "support_interface_not_for_body": "1",
    # Beim Materialwechsel muss die Düse sich sauber drucken können.
    "enable_prime_tower": "1",
}
# Dicht und ohne Luftspalt. Unten ebenso: Eine Stütze, die auf dem Modell steht, würde sonst damit verschmelzen.
_TUNING = {
    "support_top_z_distance": "0",
    "support_bottom_z_distance": "0",
    "support_interface_top_layers": "3",
    "support_interface_bottom_layers": "3",
    "support_interface_spacing": "0",
}

_BED_TEMPERATURE = {
    "Cool Plate": "cool_plate_temp",
    "Engineering Plate": "eng_plate_temp",
    "High Temp Plate": "hot_plate_temp",
    "Smooth PEI Plate": "hot_plate_temp",
    "Textured PEI Plate": "textured_plate_temp",
    "Supertack Plate": "supertack_plate_temp",
    "Cool Plate (SuperTack)": "supertack_plate_temp",
}

# Spülmenge in mm³ beim Wechsel in die Trennschicht und zurück. Der Slicer nimmt für Stützmaterial dieselben Werte; der
# Rückweg braucht mehr, weil Reste der Trennschicht das Modell schwächen.
_PURGE_IN, _PURGE_OUT, _PURGE_DEFAULT = 230.0, 700.0, 280.0

_PROJECT_SETTINGS = "Metadata/project_settings.config"
# Angaben zum Profil selbst, keine Werte je Filament.
_NOT_PER_FILAMENT = {
    "compatible_printers",
    "compatible_prints",
    "filament_settings_id",
    "filament_self_index",
    "filament_colour",
}


def _family(profile: dict[str, Any]) -> str:
    """Materialien einer Familie verschweißen miteinander und taugen nicht als Trennschicht."""
    material = material_key(_first(profile.get("filament_type")) or _first(profile.get("name"))).split("-")[0]
    return {"ASA": "ABS", "PCTG": "PETG", "PET": "PETG"}.get(material, material)


def _number(value: object) -> int | None:
    try:
        return int(float(_first(value)))
    except (TypeError, ValueError):
        return None


def _align_temperatures(profiles: list[dict[str, Any]]) -> None:
    """Verschiebt die Düsentemperaturen in den Bereich, den alle Filamente vertragen.

    Der Slicer lehnt den Druck sonst ab, denn in der Düse treffen beide Materialien aufeinander.
    """
    lows = [n for p in profiles if (n := _number(p.get("nozzle_temperature_range_low")))]
    highs = [n for p in profiles if (n := _number(p.get("nozzle_temperature_range_high")))]
    low, high = max(lows, default=0), min(highs, default=999)
    if low > high:
        names = " und ".join(dict.fromkeys(material_key(_first(p.get("filament_type"))) for p in profiles))
        raise ValueError(
            f"{names} lassen sich nicht zusammen drucken: Es gibt keine Düsentemperatur, die beide vertragen. "
            "Bitte ein anderes Filament für die Trennschicht wählen."
        )
    for profile in profiles:
        for key in _TEMPERATURES:
            wanted = _number(profile.get(key))
            if wanted is not None and not low <= wanted <= high:
                _set_all(profile, key, min(max(wanted, low), high))


def _check_plate(profiles: list[dict[str, Any]], plate: str) -> None:
    """Bett 0 °C heißt: auf dieser Platte nicht erlaubt. Der Slicer meldet dazu nur einen unverständlichen Düsenfehler."""
    key = _BED_TEMPERATURE.get(plate)
    for profile in profiles if key else []:
        if key in profile and _number(profile[key]) == 0:
            raise ValueError(
                f"{material_key(_first(profile.get('filament_type')))} ist auf der Druckplatte „{plate}“ nicht "
                "erlaubt. Bitte eine andere Druckplatte wählen, zum Beispiel „Textured PEI Plate“."
            )


def _purge_matrix(old: object, slots: int, multiplier: float, old_nozzles: int, nozzles: int) -> list[str]:
    """Erweitert die Spülmatrix (eine je Düse) um Zeile und Spalte der Trennschicht."""
    before = slots - 1
    # Passt die Größe nicht (oft steht eine Vorgabe für vier Filamente drin), gelten Standardwerte.
    values = old if isinstance(old, list) and len(old) == before * before * old_nozzles else []
    result: list[str] = []
    for nozzle in range(nozzles):
        offset = min(nozzle, old_nozzles - 1) * before * before
        for source in range(slots):
            for target in range(slots):
                if source == target:
                    result.append("0")
                elif source == before:
                    result.append(f"{_PURGE_OUT / multiplier:g}")
                elif target == before:
                    result.append(f"{_PURGE_IN / multiplier:g}")
                elif values:
                    result.append(str(values[offset + source * before + target]))
                else:
                    result.append(f"{_PURGE_DEFAULT:g}")
    return result


def _nozzle_count(printer_json: str) -> int:
    machine = json.loads(printer_json)
    if "nozzle_diameter" not in machine:
        # Mitgelieferte Drucker kommen hier nur als Name an.
        from backend.app.services.slicer_cli import resolve_bbl_profile

        machine = resolve_bbl_profile("machine", machine) or machine
    return len(machine.get("nozzle_diameter") or [""])


def add_project_slot(model_bytes: bytes, printer_json: str, process_json: str, filament_jsons: list[str]) -> bytes:
    """Ergänzt in den Einstellungen einer 3MF den Platz für die Trennschicht.

    Der Slicer stürzt ab, wenn dort weniger Filamente stehen als geladen werden. Die Listen kommen vollständig aus den
    geladenen Profilen: Manche Drucker führen mehrere Werte je Filament (Standard- und High-Flow-Düse), und ein
    einzelner angehängter Wert verschöbe zum Beispiel die Temperaturen auf das falsche Filament.
    """
    with zipfile.ZipFile(BytesIO(model_bytes)) as source:
        if _PROJECT_SETTINGS not in source.namelist():
            return model_bytes
        config = json.loads(source.read(_PROJECT_SETTINGS).decode("utf-8"))
        profiles = [json.loads(text) for text in filament_jsons]
        slots = len(profiles)
        shared = set.intersection(*(set(profile) for profile in profiles)) - _NOT_PER_FILAMENT
        for key, old in list(config.items()):
            if not isinstance(old, list):
                continue
            if key in shared and all(isinstance(profile[key], list) for profile in profiles):
                config[key] = [value for profile in profiles for value in profile[key]]
            elif key.startswith("filament_") and len(old) == slots - 1:
                config[key] = [*old, old[-1]]
        colours = [str(c) for c in config.get("filament_colour") or []][: slots - 1]
        colours += ["#FFFFFF"] * (slots - len(colours))
        config["filament_colour"] = [
            _first(profile.get("filament_colour")) or colour for profile, colour in zip(profiles, colours, strict=True)
        ]
        config["filament_settings_id"] = [_first(profile.get("name")) for profile in profiles]
        if "filament_self_index" in config:
            config["filament_self_index"] = [
                str(index)
                for index, profile in enumerate(profiles, 1)
                for _ in profile.get("filament_extruder_variant") or [""]
            ]
        process = json.loads(process_json)
        multiplier = _first(process.get("flush_multiplier")) or _first(config.get("flush_multiplier")) or "1"
        config["flush_volumes_matrix"] = _purge_matrix(
            config.get("flush_volumes_matrix"),
            slots,
            float(multiplier) or 1.0,
            len(config.get("nozzle_diameter") or [""]),
            _nozzle_count(printer_json),
        )
        config["flush_volumes_vector"] = ["140"] * (2 * slots)

        target = BytesIO()
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
            for item in source.infolist():
                data = json.dumps(config) if item.filename == _PROJECT_SETTINGS else source.read(item)
                out.writestr(item, data)
    return target.getvalue()


def apply(
    printer_json: str,
    process_json: str,
    filament_jsons: list[str],
    interface_json: str,
    *,
    chosen: dict[str, Any] | None = None,
) -> tuple[str, list[str]]:
    """Hängt das Filament der Trennschicht hinten an und stellt die Stützen darauf ein.

    ``chosen``: Werte aus dem Slice-Fenster. Abstand, Dichte und Schichtzahl daraus haben Vorrang.
    ``ValueError``, wenn das Material nicht als Trennschicht taugt.
    """
    machine, process = json.loads(printer_json), json.loads(process_json)
    name = _first(machine.get("name")) or _first(machine.get("inherits"))
    size = re.search(r"(\d\.\d+)\s*nozzle", name, re.I)
    nozzle = _first(machine.get("nozzle_diameter")) or (size.group(1) if size else "0.4")

    profiles = [_full_filament(json.loads(text), nozzle) for text in (*filament_jsons, interface_json)]
    *bodies, interface = profiles
    made_for_support = _first(interface.get("filament_is_support")) == "1"
    if not made_for_support and _family(interface) in {_family(body) for body in bodies}:
        raise ValueError(
            f"{material_key(_first(interface.get('filament_type')))} verschweißt mit dem Modell und taugt hier nicht "
            "als Trennschicht. Bitte ein anderes Material wählen, zum Beispiel PETG für PLA-Modelle."
        )
    _check_plate(profiles, _first(process.get("curr_bed_type")))
    _align_temperatures(profiles)
    # Damit spült der Slicer beim Wechsel so viel wie bei echtem Stützmaterial. Reste davon würden das Modell schwächen.
    interface["filament_is_support"] = ["1"]

    process.update(_REQUIRED)
    process.update({key: value for key, value in _TUNING.items() if key not in (chosen or {})})
    process["support_interface_filament"] = str(len(profiles))
    if len({json.dumps(body, sort_keys=True) for body in bodies}) == 1:
        # Bambu spült sonst nur 30 % der berechneten Menge. Bei mehrfarbigen Modellen bliebe das nicht auf die
        # Trennschicht beschränkt und würde jeden Farbwechsel verteuern.
        process["flush_multiplier"] = ["1"]
    logger.info(
        "Stützen mit Trennschicht aus %s, Düse %s °C",
        _first(interface.get("name")),
        "/".join(_first(p.get("nozzle_temperature")) for p in profiles),
    )
    return json.dumps(process), [json.dumps(profile) for profile in profiles]
