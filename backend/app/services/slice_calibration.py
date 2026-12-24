"""Kalibrierwerte: vier Testdrucke von MakerWorld, Ergebnis eintragen, beim Slicen automatisch benutzen.

Ein Eintrag gilt für einen Test, ein Material (oder ein bestimmtes Filamentprofil), eine Düse und wahlweise ein
Druckermodell und eine Druckplatte. Der genaueste passende Eintrag gewinnt. Die Werte ersetzen nur, was das gewählte
Profil mitbringt; was jemand im Slice-Fenster selbst einstellt, hat immer Vorrang.

Die Werte liegen in ``slice_calibrations.json`` im Datenordner. Die ZIP-Sicherung nimmt sie wie die übrigen
JSON-Dateien dort nicht mit.
"""

from __future__ import annotations

import io
import json
import logging
import re
import threading
import uuid
import zipfile
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.app.core.config import settings
from backend.app.services.plate_type import normalize_bed_type, plates_differ

logger = logging.getLogger(__name__)

FILE_NAME = "slice_calibrations.json"
# Kennung in den mitgelieferten Testdrucken: „temperature:PETG“, „block“ …
MARKER = "PrintLabCalibration"
HISTORY_LIMIT = 10
MAX_ENTRIES = 500
_LOCK = threading.Lock()

# Herkunft der Datei, die gerade gesliced wird (MakerWorld-Adresse aus der Bibliothek).
SOURCE_URL: ContextVar[str | None] = ContextVar("slice_calibration_source_url", default=None)

# Reihenfolge = empfohlene Reihenfolge der Testdrucke. ``fields``: Slicer-Schlüssel -> (kleinster, größter Wert).
TESTS: dict[str, dict[str, Any]] = {
    "temperature": {
        "model_id": 54325,
        "title": re.compile(r"temp(erature)?[ _-]*tower|tower[ _-]*temp", re.I),
        "fields": {"nozzle_temperature": (170, 320)},
    },
    "first_layer": {
        "model_id": 1096452,
        "title": re.compile(r"(initial|first)[ _-]*layer[ _-]*flow", re.I),
        "fields": {"initial_layer_flow_ratio": (0.5, 1.5)},
    },
    "block": {
        "model_id": 1451728,
        "title": re.compile(r"ultimate[ _-]*3d[ _-]*printer[ _-]*calibration", re.I),
        "fields": {
            "filament_retraction_length": (0.0, 6.0),
            "support_threshold_angle": (1, 89),
            "xy_hole_compensation": (-0.5, 0.5),
        },
    },
    "ironing": {
        "model_id": 175615,
        "title": re.compile(r"ultimate[ _-]*ironing", re.I),
        "fields": {"ironing_flow": (1, 100), "ironing_speed": (1, 300)},
    },
}
FILAMENT_KEYS = frozenset({"nozzle_temperature", "filament_retraction_length"})
_INTEGER_KEYS = frozenset({"nozzle_temperature", "support_threshold_angle"})
_PERCENT_KEYS = frozenset({"ironing_flow"})

# Temperaturturm 54325: Bereich je Material. Laut Ersteller wechselt die Temperatur ab Schicht 44 alle 40 Schichten
# (0,2 mm) um 5 °C nach unten; die Datei selbst enthält diese Wechsel nicht.
TOWER_RANGES = {"PLA": (230, 190), "PETG": (250, 220), "ABS": (270, 230), "ASA": (270, 230)}
TOWER_BASE_MM = 0.7
TOWER_STEP_MM = 8.0
TOWER_STEP_C = 5

_MATERIAL_RX = re.compile(
    r"\b(PLA-CF|PETG-CF|PETG-HF|PA6-CF|PET-CF|PCTG|PETG|PLA|ABS|ASA|TPU|PVA|HIPS|PPA|PA|PC)\b", re.I
)


def _path() -> Path:
    return Path(settings.base_dir) / FILE_NAME  # SEC-PATH-OK: feste Namenskonstante


def load() -> dict[str, Any]:
    """Gespeicherter Stand; eine fehlende oder kaputte Datei bedeutet „noch nichts kalibriert“."""
    try:
        raw = json.loads(_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        raw = {}
    except (OSError, ValueError) as exc:
        logger.warning("Kalibrierwerte nicht lesbar: %s", exc)
        raw = {}
    raw = raw if isinstance(raw, dict) else {}
    entries = [e for e in raw.get("entries") or [] if isinstance(e, dict) and e.get("test") in TESTS]
    return {
        "enabled": raw.get("enabled") is not False,
        "entries": entries,
        "handled_archives": [a for a in raw.get("handled_archives") or [] if isinstance(a, int)],
    }


def _store(data: dict[str, Any]) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Eine unlesbare Datei beiseitelegen statt überschreiben.
    if path.is_file():
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            path.replace(path.with_name(FILE_NAME + ".defekt"))
    tmp = path.with_name(FILE_NAME + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def material_key(raw: str | None) -> str:
    """„PLA Basic“, „Bambu PLA Matte @BBL P2S“ → „PLA“; mehrere Materialien („PLA, PETG“) → das erste."""
    text = str(raw or "").split(",")[0].split(";")[0].strip()
    match = _MATERIAL_RX.search(text)
    return match.group(1).upper() if match else text.upper()


def filament_key(raw: str | None) -> str:
    """Profilname ohne Druckerzusatz: „Bambu PLA Basic @BBL P2S 0.4 nozzle“ → „bambu pla basic“."""
    return " ".join(str(raw or "").removeprefix("# ").split("@")[0].split()).lower()


def nozzle_key(raw: object) -> str:
    if isinstance(raw, list):
        raw = raw[0] if raw else None
    try:
        return f"{float(str(raw).lower().removesuffix('mm')):.1f}"
    except (TypeError, ValueError):
        return "0.4"


def printer_key(raw: str | None) -> str:
    from backend.app.utils.printer_models import normalize_printer_model, normalize_printer_model_id

    name = re.sub(r"\s+\d\.\d+\s+nozzle$", "", str(raw or "").removeprefix("# ").strip(), flags=re.I)
    if not name:
        return ""
    return normalize_printer_model(normalize_printer_model_id(name) or name) or name


def clean_values(test: str, values: dict[str, Any]) -> dict[str, float | int]:
    """Prüft die Werte gegen die erlaubten Bereiche (``ValueError`` mit lesbarem Grund)."""
    fields = TESTS[test]["fields"]
    clean: dict[str, float | int] = {}
    for key, value in values.items():
        if value is None:
            continue
        if key not in fields:
            raise ValueError(f"Unbekannter Wert: {key}")
        low, high = fields[key]
        number = float(value)
        if not low <= number <= high:  # NaN fällt hier ebenfalls durch
            raise ValueError(f"{key}: {value} liegt nicht zwischen {low} und {high}")
        clean[key] = round(number) if key in _INTEGER_KEYS else round(number, 3)
    if not clean:
        raise ValueError("Es wurde kein Wert eingetragen.")
    return clean


def _scope(entry: dict[str, Any]) -> tuple[str, ...]:
    return tuple(
        str(entry.get(k) or "") for k in ("test", "material", "filament", "nozzle", "printer_model", "bed_type")
    )


def save_entry(
    *,
    test: str,
    values: dict[str, Any],
    material: str,
    filament: str = "",
    nozzle: object = "0.4",
    printer_model: str = "",
    bed_type: str = "",
    archive_id: int | None = None,
    replace_id: str = "",
) -> dict[str, Any]:
    """Legt einen Eintrag an oder ersetzt den mit demselben Geltungsbereich (alter Stand geht in den Verlauf).

    ``replace_id``: der bearbeitete Eintrag. Gilt er jetzt für etwas anderes, verschwindet der alte.
    """
    if test not in TESTS:
        raise ValueError(f"Unbekannter Test: {test}")
    clean = clean_values(test, values)
    entry: dict[str, Any] = {
        "id": uuid.uuid4().hex[:12],
        "test": test,
        "material": material_key(material),
        "filament": filament_key(filament),
        "nozzle": nozzle_key(nozzle),
        "printer_model": printer_key(printer_model),
        # Nur der Fluss der ersten Schicht hängt an der Platte.
        "bed_type": (normalize_bed_type(bed_type) or "") if test == "first_layer" else "",
        "values": clean,
        "active": True,
        "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "history": [],
    }
    if not entry["material"]:
        raise ValueError("Bitte ein Material angeben.")
    with _LOCK:
        data = load()
        for index, old in enumerate(data["entries"]):
            if _scope(old) == _scope(entry):
                entry["id"] = old.get("id") or entry["id"]
                past = {"values": old.get("values") or {}, "saved_at": old.get("saved_at")}
                entry["history"] = [past, *(old.get("history") or [])][:HISTORY_LIMIT]
                data["entries"][index] = entry
                break
        else:
            if len(data["entries"]) >= MAX_ENTRIES:
                raise ValueError("Zu viele Einträge. Bitte zuerst alte löschen.")
            data["entries"].append(entry)
        if replace_id and replace_id != entry["id"]:
            data["entries"] = [e for e in data["entries"] if e.get("id") != replace_id]
        if archive_id is not None:
            _mark_handled(data, archive_id)
        _store(data)
    return entry


def _mark_handled(data: dict[str, Any], archive_id: int) -> None:
    data["handled_archives"] = [*[a for a in data["handled_archives"] if a != archive_id], archive_id][-200:]


def mark_handled(archive_id: int) -> None:
    with _LOCK:
        data = load()
        _mark_handled(data, archive_id)
        _store(data)


def set_enabled(enabled: bool) -> None:
    with _LOCK:
        data = load()
        data["enabled"] = enabled
        _store(data)


def set_active(entry_id: str, active: bool) -> bool:
    with _LOCK:
        data = load()
        for entry in data["entries"]:
            if entry.get("id") == entry_id:
                entry["active"] = active
                _store(data)
                return True
    return False


def delete_entry(entry_id: str) -> bool:
    with _LOCK:
        data = load()
        kept = [e for e in data["entries"] if e.get("id") != entry_id]
        if len(kept) == len(data["entries"]):
            return False
        data["entries"] = kept
        _store(data)
    return True


def test_for_url(url: str | None) -> str | None:
    match = re.search(r"/models/(\d+)", str(url or ""))
    if match:
        for test, spec in TESTS.items():
            if spec["model_id"] == int(match.group(1)):
                return test
    return None


def test_for_name(name: str | None) -> str | None:
    for test, spec in TESTS.items():
        if spec["title"].search(str(name or "")):
            return test
    return None


def _head_of_3mf(content: bytes) -> str:
    if content[:2] != b"PK":
        return ""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive, archive.open("3D/3dmodel.model") as handle:
            return handle.read(262144).decode("utf-8", errors="replace")
    except (KeyError, OSError, ValueError, zipfile.BadZipFile, NotImplementedError, RuntimeError):
        return ""


def built_in_test(content: bytes) -> tuple[str, str] | None:
    """Test und Turm-Material aus der Kennung eines mitgelieferten Testdrucks (``calibration_models``)."""
    match = re.search(rf'name="{MARKER}">([a-z_]+):?([A-Z]*)<', _head_of_3mf(content))
    return (match.group(1), match.group(2)) if match and match.group(1) in TESTS else None


def _model_id_in_3mf(content: bytes) -> int | None:
    """MakerWorld-Nummer aus dem Kopf der 3MF (MakerWorld schreibt sie in die Bildadressen)."""
    head = _head_of_3mf(content)
    match = re.search(r"makerworld\.com/[^\s<>\"']*models/(\d+)", head) or re.search(r"DSM0*(\d+)", head)
    return int(match.group(1)) if match else None


async def remember_source(db: Any, library_file_id: int | None) -> None:
    """Merkt sich für den laufenden Slice, von welchem MakerWorld-Modell die Bibliotheksdatei stammt."""
    from backend.app.models.library import LibraryFile

    source = await db.get(LibraryFile, library_file_id) if library_file_id else None
    url = source.source_url if source else None
    known = (source.file_metadata or {}).get("calibration_test") if source else None
    if known in TESTS and not test_for_url(url):  # schon einmal gesliced: die Adresse steht nur an der ersten Datei
        url = f"https://makerworld.com/models/{TESTS[known]['model_id']}"
    SOURCE_URL.set(url)


def detect_test(filename: str, content: bytes = b"", source_url: str | None = None) -> str | None:
    """Erkennt einen der vier Testdrucke: Adresse aus der Bibliothek, Nummer in der 3MF, zuletzt der Name.

    Beim Temperaturturm reicht der Name nicht: Ein anderer Turm hat andere Stufenhöhen oder eigene Temperaturwechsel.
    """
    own = built_in_test(content)
    if own:
        return own[0]
    found = test_for_url(source_url)
    if found:
        return found
    if content[:2] == b"PK":
        number = _model_id_in_3mf(content)
        if number is not None:
            return next((test for test, spec in TESTS.items() if spec["model_id"] == number), None)
    found = test_for_name(filename)
    return None if found == "temperature" else found


def _best(
    entries: list[dict[str, Any]], test: str, *, material: str, filament: str, nozzle: str, printer: str, bed: str
) -> dict[str, Any] | None:
    """Der genaueste passende Eintrag: Filamentprofil vor Material, dann Druckermodell, dann Platte."""
    best: tuple[tuple[bool, bool, bool], dict[str, Any]] | None = None
    for entry in entries:
        if entry["test"] != test or entry.get("active") is False or entry.get("nozzle") != nozzle:
            continue
        if entry.get("filament"):
            if entry["filament"] != filament:
                continue
        elif entry.get("material") != material:
            continue
        if entry.get("printer_model") and entry["printer_model"] != printer:
            continue
        if entry.get("bed_type") and (not bed or plates_differ(entry["bed_type"], bed)):
            continue
        rank = (bool(entry.get("filament")), bool(entry.get("printer_model")), bool(entry.get("bed_type")))
        if best is None or rank > best[0]:
            best = (rank, entry)
    return best[1] if best else None


def _parse(text: str | None) -> dict[str, Any]:
    try:
        data = json.loads(text) if text else {}
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _first(value: object) -> str:
    if isinstance(value, list):
        value = value[0] if value else ""
    return str(value or "").strip()


def _full_filament(profile: dict[str, Any], nozzle: str) -> dict[str, Any]:
    """Aufgelöstes Filamentprofil. Mitgelieferte Profile kommen nur als Name an."""
    if "nozzle_temperature" in profile and "filament_type" in profile:
        return profile
    from backend.app.services.slicer_cli import resolve_bbl_profile

    return resolve_bbl_profile("filament", profile, nozzle_diameter=nozzle) or profile


def _set_all(profile: dict[str, Any], key: str, value: float | int) -> None:
    """Schreibt den Wert für jede Düsenvariante des Profils (P2S/H2D führen mehrere)."""
    old = profile.get(key)
    profile[key] = [str(value)] * (len(old) if isinstance(old, list) and old else 1)


def _patch_filament(profile: dict[str, Any], values: dict[str, Any]) -> None:
    """Trägt die Werte ein. Ein reiner Profilname bekommt nur sie; den Rest ergänzt der Slicer-Dienst."""
    if "nozzle_temperature" in values:
        target = int(values["nozzle_temperature"])
        try:
            offset = int(float(_first(profile["nozzle_temperature_initial_layer"]))) - int(
                float(_first(profile["nozzle_temperature"]))
            )
        except (KeyError, ValueError):
            offset = 0
        # Die erste Schicht behält ihren Abstand zum Rest (oft 0 bis 5 °C wärmer).
        _set_all(profile, "nozzle_temperature_initial_layer", max(170, min(320, target + offset)))
        _set_all(profile, "nozzle_temperature", target)
    if "filament_retraction_length" in values:
        _set_all(profile, "filament_retraction_length", values["filament_retraction_length"])


def tower_gcode(material: str) -> str | None:
    """G-Code für den Schichtwechsel des Temperaturturms; ``None`` bei Materialien ohne passenden Turm."""
    if material not in TOWER_RANGES:
        return None
    start, end = TOWER_RANGES[material]
    lines = ["; PrintLab: Temperaturturm"]
    for index, temperature in enumerate(range(start, end - 1, -TOWER_STEP_C)):
        # Ab der zweiten Schicht, damit die Starttemperatur der ersten Schicht gilt.
        low = 0.3 if index == 0 else TOWER_BASE_MM + index * TOWER_STEP_MM
        upper = "" if temperature == end else f" && layer_z <= {TOWER_BASE_MM + (index + 1) * TOWER_STEP_MM:.1f}"
        lines.append(f"{{if layer_z > {low:.1f}{upper}}}M104 S{temperature}{{endif}}")
    return "\n".join(lines) + "\n"


def _apply_tower(printer_json: str, filaments: list[dict[str, Any]], material: str) -> tuple[str, int | None]:
    gcode = tower_gcode(material)
    machine = _parse(printer_json)
    if gcode is None or not machine:
        logger.warning("Temperaturturm ohne automatische Temperaturwechsel (Material %s)", material or "unbekannt")
        return printer_json, None
    # Eigenes Feld statt ``layer_change_gcode``: Das füllt Bambu selbst, und bei mitgelieferten Profilen kommt hier
    # nur der Name an, der Inhalt ginge also verloren.
    before = _first(machine.get("before_layer_change_gcode"))
    machine["before_layer_change_gcode"] = f"{before}\n{gcode}" if before else gcode
    start = TOWER_RANGES[material][0]
    for profile in filaments:
        _set_all(profile, "nozzle_temperature", start)
        _set_all(profile, "nozzle_temperature_initial_layer", start)
    return json.dumps(machine), start


def apply(
    printer_json: str,
    process_json: str,
    filament_jsons: list[str],
    *,
    bed_type: str | None = None,
    test: str | None = None,
    tower_material: str = "",
) -> tuple[str, str, list[str]]:
    """Trägt die passenden Kalibrierwerte in die Profile ein.

    ``tower_material``: Material, für das der mitgelieferte Turm beschriftet ist. Passt das Filament nicht dazu, gibt es
    einen ``ValueError``: Die Zahlen am Turm wären falsch und die Temperaturen womöglich viel zu hoch.

    ``test``: Wird gerade einer der Testdrucke gesliced, bleibt dessen eigener Wert weg, sonst misst der Test gegen
    ein schon verändertes Profil. Der Temperaturturm bekommt dafür seine Temperaturwechsel.

    Prozesswerte gelten für die ganze Platte. Bei mehreren Filamenten zählen sie nur, wenn alle denselben Wert haben.
    """
    data = load()
    entries = data["entries"] if data["enabled"] else []
    if not entries and test != "temperature":
        return printer_json, process_json, filament_jsons

    machine = _parse(printer_json)
    process = _parse(process_json)
    machine_name = _first(machine.get("name")) or _first(machine.get("inherits"))
    size = re.search(r"(\d\.\d+)\s*nozzle", machine_name, re.I)
    nozzle = nozzle_key(machine.get("nozzle_diameter") or (size.group(1) if size else None))
    printer = printer_key(_first(machine.get("printer_model")) or _first(machine.get("inherits")) or machine_name)
    bed = normalize_bed_type(bed_type) or normalize_bed_type(_first(process.get("curr_bed_type"))) or ""

    profiles = [_parse(text) for text in filament_jsons]
    full = [_full_filament(dict(p), nozzle) if p else {} for p in profiles]
    changed = [False] * len(full)
    materials: list[str] = []
    process_values: list[dict[str, Any]] = []
    applied: list[str] = []
    for index, profile in enumerate(full):
        name = _first(profile.get("name")) or _first(profiles[index].get("inherits"))
        scope = {
            "material": material_key(_first(profile.get("filament_type")) or name),
            "filament": filament_key(name),
            "nozzle": nozzle,
            "printer": printer,
            "bed": bed,
        }
        materials.append(scope["material"])
        slot_process: dict[str, Any] = {}
        for key in TESTS:
            entry = _best(entries, key, **scope) if key != test else None
            if entry is None:
                continue
            own = {k: v for k, v in entry["values"].items() if k in FILAMENT_KEYS}
            if own and profile:
                _patch_filament(profile, own)
                changed[index] = True
                applied.append(f"{scope['filament']}: {own}")
            slot_process.update({k: v for k, v in entry["values"].items() if k not in FILAMENT_KEYS})
        process_values.append(slot_process)

    if process and process_values:
        shared = {k: v for k, v in process_values[0].items() if all(s.get(k) == v for s in process_values[1:])}
        if shared:
            process.update({k: f"{v:g}%" if k in _PERCENT_KEYS else f"{v:g}" for k, v in shared.items()})
            process_json = json.dumps(process)
            applied.append(f"Prozess: {shared}")

    if test == "temperature":
        loaded = materials[0] if materials else ""
        if tower_material:
            if loaded.split("-")[0] != tower_material:
                raise ValueError(
                    f"Dieser Temperaturturm ist für {tower_material} beschriftet, gewählt ist {loaded or 'nichts'}. "
                    "Bitte auf der Seite „Kalibrierung“ den Turm für dein Material starten."
                )
            loaded = tower_material
        printer_json, start = _apply_tower(printer_json, full, loaded)
        if start is not None:
            changed = [bool(p) for p in full]
            applied.append(f"Temperaturturm ab {start} °C")
    if applied:
        logger.info("Kalibrierwerte benutzt: %s", "; ".join(applied))
    return (
        printer_json,
        process_json,
        [json.dumps(profile) if changed[i] else filament_jsons[i] for i, profile in enumerate(full)],
    )


def hints(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Verbesserungsvorschläge je Material und Düse: was fehlt, was wiederholt werden sollte."""
    groups: dict[tuple[str, str, str, str], dict[str, dict[str, Any]]] = {}
    for entry in entries:
        if entry.get("active") is False:
            continue
        key = tuple(str(entry.get(k) or "") for k in ("material", "filament", "nozzle", "printer_model"))
        newest = groups.setdefault(key, {})
        old = newest.get(entry["test"])
        if old is None or str(entry.get("saved_at")) > str(old.get("saved_at")):
            newest[entry["test"]] = entry
    result: list[dict[str, Any]] = []
    for (material, filament, nozzle, printer), done in groups.items():
        base = {"material": material, "filament": filament, "nozzle": nozzle, "printer_model": printer}
        temperature = done.get("temperature")
        if temperature:
            value = temperature["values"].get("nozzle_temperature")
            span = TOWER_RANGES.get(material)
            if span and value is not None and (value >= span[0] or value <= span[1]):
                # Der beste Wert liegt am Rand des Turms, das Optimum kann also außerhalb liegen.
                result.append({**base, "kind": "edge", "test": "temperature", "value": value})
            for test in ("first_layer", "block", "ironing"):
                other = done.get(test)
                before = (temperature.get("history") or [{}])[0].get("values", {}).get("nozzle_temperature")
                newer = other and str(temperature["saved_at"]) > str(other.get("saved_at"))
                if newer and before != value:
                    result.append({**base, "kind": "repeat", "test": test})
        missing = next((test for test in TESTS if test not in done), None)
        if missing:
            result.append({**base, "kind": "next", "test": missing})
    return result
