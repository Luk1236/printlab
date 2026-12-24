"""Bambu-Studio-CLI als Dienst: Datei + Profile -> druckfertige 3MF.

Portiert aus dem Bambu-Monitor (`slicer.py`) für den PC-Slicer, der PrintLabs
vorhandene Sidecar-Schnittstelle bedient.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backend.app.services import low_prime_tower, slicer_filaments
from backend.app.utils.printer_models import printer_model_code
from backend.app.utils.zip_limits import read_member, read_member_large

logger = logging.getLogger(__name__)

DEFAULT_PROGRAM = r"C:\Program Files\Bambu Studio\bambu-studio.exe"
MAX_3MF_BYTES = 200 * 1024 * 1024


# Diesen Text sucht ``library_slicing._slicer_rejection_message``: Der Slicer hat die gewaehlten Profile
# angewendet und den Auftrag inhaltlich abgelehnt. Ein Versuch mit anderen Einstellungen wuerde das nur verdecken.
REJECTION_PREFIX = "Slicing failed with error from slicer: "

# Rueckgabewerte von OrcaSlicer/Bambu Studio fuer inhaltliche Ablehnungen: Objekt passt nicht auf die Platte,
# Pruefung der Einstellungen, unpassende Filamente, Bahnen im gesperrten Bereich.
_REJECTION_CODES = frozenset({*range(-52, -49), *range(-69, -59), *range(-104, -100)})

# Davon: Das Filament ist für die gewählte Druckplatte nicht erlaubt.
_WRONG_PLATE_CODE = -61

# So heißen diese Platten beim Slicer. Unbekannte Namen ersetzt er ohne Meldung durch „Cool Plate“: PETG bricht dann ab,
# PLA bekommt ein zu kaltes Bett.
_SLICER_BED_NAMES = {
    "smooth pei plate": "High Temp Plate",
    "cool plate (supertack)": "Supertack Plate",
    "bambu cool plate supertack": "Supertack Plate",
    "pei plate": "Textured PEI Plate",
    "pc plate": "Cool Plate",
}

# Platte -> Betttemperatur im Filamentprofil (0 = nicht erlaubt), in der Reihenfolge der automatischen Wahl.
_PLATE_TEMPERATURES = {
    "Textured PEI Plate": "textured_plate_temp",
    "High Temp Plate": "hot_plate_temp",
    "Engineering Plate": "eng_plate_temp",
    "Cool Plate": "cool_plate_temp",
    "Supertack Plate": "supertack_plate_temp",
}

# Von PrintLab angebotene Prozessprofile, die OrcaSlicer unter diesem Namen nicht kennt:
# Name -> (echtes BBL-Profil als Basis, zugesagte Werte). Ohne diese Zuordnung landete jedes davon
# stillschweigend auf dem 0,20-mm-Standardprofil.
PROCESS_ALIASES: dict[str, tuple[str, dict[str, str]]] = {
    "0.16mm Optimal @BBL P2S": (
        "0.16mm Standard @BBL P2S",
        {"layer_height": "0.16", "wall_loops": "3", "sparse_infill_density": "15%"},
    ),
    "0.12mm Fine @BBL P2S": (
        "0.12mm High Quality @BBL P2S",
        {"layer_height": "0.12", "wall_loops": "3", "sparse_infill_density": "18%"},
    ),
    "0.08mm Extra Fine @BBL P2S": (
        "0.08mm High Quality @BBL P2S",
        {"layer_height": "0.08", "wall_loops": "4", "sparse_infill_density": "20%"},
    ),
    "0.24mm Draft @BBL P2S": (
        "0.24mm Standard @BBL P2S",
        {"layer_height": "0.24", "wall_loops": "2", "sparse_infill_density": "12%"},
    ),
    "0.20mm Strength @BBL P2S": (
        "0.20mm Standard @BBL P2S",
        {"layer_height": "0.2", "wall_loops": "6", "sparse_infill_density": "25%"},
    ),
}


class SlicerCliError(Exception):
    """Slicen fehlgeschlagen (Programm fehlt, Eingabe falsch, CLI-Fehler)."""


class SlicerRejectedError(SlicerCliError):
    """Inhaltliche Ablehnung: Mit diesen Einstellungen oder dieser Datei kann nicht gesliced werden."""

    def __init__(self, reason: str) -> None:
        super().__init__(REJECTION_PREFIX + reason)


@dataclass
class SliceOutput:
    content: bytes
    print_time_seconds: int
    filament_grams: float


def program_path() -> str:
    env_prog = (os.environ.get("BAMBU_STUDIO") or os.environ.get("ORCA_SLICER") or "").strip()
    if env_prog and Path(env_prog).is_file():
        return env_prog

    from backend.app.services.slicer_manager import find_existing_slicer

    existing = find_existing_slicer()
    if existing:
        return existing

    if Path(DEFAULT_PROGRAM).is_file():
        return DEFAULT_PROGRAM
    return DEFAULT_PROGRAM


def _find_bbl_profiles_root() -> Path | None:
    """Sucht den OrcaSlicer/BambuStudio-Profilordner ``resources/profiles/BBL`` in allen Layouts."""
    candidates: list[Path] = []
    prog = program_path()
    if prog:
        prog_path = Path(prog)
        prog_dir = prog_path.parent
        candidates.extend(
            [
                prog_dir / "resources" / "profiles" / "BBL",
                prog_dir / "squashfs-root" / "resources" / "profiles" / "BBL",
                prog_dir / "squashfs-root" / "usr" / "share" / "OrcaSlicer" / "resources" / "profiles" / "BBL",
                prog_dir.parent / "share" / "OrcaSlicer" / "resources" / "profiles" / "BBL",
            ]
        )

    try:
        from backend.app.core.config import settings as app_settings

        base_dir = getattr(app_settings, "base_dir", None)
        if base_dir:
            slicer_base = Path(base_dir) / "data" / "slicer"
            candidates.extend(
                [
                    slicer_base / "resources" / "profiles" / "BBL",
                    slicer_base / "squashfs-root" / "resources" / "profiles" / "BBL",
                    slicer_base / "squashfs-root" / "usr" / "share" / "OrcaSlicer" / "resources" / "profiles" / "BBL",
                ]
            )
    except Exception:
        logger.debug("Konnte base_dir fuer BBL-Profile nicht lesen", exc_info=True)

    repo_root = Path(__file__).resolve().parent.parent.parent.parent
    repo_slicer = repo_root / "data" / "slicer"
    candidates.extend(
        [
            repo_slicer / "resources" / "profiles" / "BBL",
            repo_slicer / "squashfs-root" / "resources" / "profiles" / "BBL",
            repo_slicer / "squashfs-root" / "usr" / "share" / "OrcaSlicer" / "resources" / "profiles" / "BBL",
        ]
    )

    for cand in candidates:
        try:
            if cand.is_dir():
                return cand
        except OSError:
            logger.debug("Profilpfad nicht lesbar: %s", cand, exc_info=True)
    return None


_CATEGORY_TO_DIR = {
    "printer": "machine",
    "machine": "machine",
    "process": "process",
    "filament": "filament",
}


def _find_profile_file(cat_root: Path, profile_name: str, nozzle_diameter: str | None = None) -> Path | None:
    """Sucht eine BBL-Profildatei exakt oder mit passendem Duesen-Suffix (z. B. ``0.4 nozzle``)."""
    safe_name = profile_name.replace("/", "_").replace("\\", "_")
    candidates: list[str] = [safe_name]
    nd = (nozzle_diameter or "").strip().lower().removesuffix("mm").strip()

    match = re.search(r"\s+(0\.\d+)\s+nozzle$", safe_name)
    if match:
        base = safe_name[: match.start()]
        candidates.append(base)
        if nd:
            candidates.append(f"{base} {nd} nozzle")
        candidates.append(f"{base} 0.4 nozzle")
    else:
        if nd:
            candidates.append(f"{safe_name} {nd} nozzle")
        for cand in ("0.4", "0.2", "0.6", "0.8"):
            candidates.append(f"{safe_name} {cand} nozzle")

    seen: set[str] = set()
    for stem in candidates:
        if not stem or stem in seen:
            continue
        seen.add(stem)
        pfile = cat_root / f"{stem}.json"
        if pfile.is_file():
            return pfile
    return None


def resolve_bbl_profile(
    category: str,
    name_or_dict: str | dict[str, Any],
    *,
    nozzle_diameter: str | None = None,
) -> dict[str, Any]:
    """Loest eine BBL-Profil-Vererbungskette (``inherits``) rekursiv auf.

    Eltern werden zuerst gemergt, Kindwerte ueberschreiben sie. Selbstvererbung
    (``inherits == name``) wird aufgeloest statt eine Endlosschleife oder einen
    leeren Stub zu erzeugen.
    """
    cat_dir = _CATEGORY_TO_DIR.get((category or "process").lower(), "process")
    bbl_root = _find_bbl_profiles_root()

    raw_dict: dict[str, Any] = dict(name_or_dict) if isinstance(name_or_dict, dict) else {}
    start_name = (
        name_or_dict.strip()
        if isinstance(name_or_dict, str)
        else str(raw_dict.get("inherits") or raw_dict.get("from") or raw_dict.get("name") or "").strip()
    )
    if start_name == "system":
        start_name = str(raw_dict.get("name") or "").strip()

    chain: list[dict[str, Any]] = []
    vendor = slicer_filaments.BBL
    if bbl_root is not None and start_name:
        cat_root = bbl_root / cat_dir
        seen: set[str] = set()
        current_name: str | None = start_name
        for _ in range(16):
            if not current_name or current_name in seen:
                break
            seen.add(current_name)
            # SEC-PATH-OK: safe_path_component prevents traversal via preset names
            in_library = vendor == slicer_filaments.LIBRARY
            pfile = None if in_library else _find_profile_file(cat_root, current_name, nozzle_diameter)
            if pfile is None and cat_dir == "filament":
                # Andere Hersteller liegen in Unterordnern oder in der Filamentbibliothek.
                found = slicer_filaments.load(bbl_root.parent, current_name, vendor)
                if found is None:
                    break
                loaded, vendor = found
                chain.append(loaded)
                parent = str(loaded.get("inherits") or "").strip()
                current_name = parent if parent and parent != current_name else None
                continue
            if pfile is None:
                alias = PROCESS_ALIASES.get(current_name) if cat_dir == "process" else None
                if alias is None:
                    break
                base_name, promised = alias
                chain.append({"name": current_name, "inherits": base_name, **promised})
                current_name = base_name
                continue
            try:
                loaded = json.loads(pfile.read_text(encoding="utf-8"))
            except Exception:
                logger.debug("BBL-Profil konnte nicht gelesen werden: %s", pfile, exc_info=True)
                break
            if not isinstance(loaded, dict):
                break
            chain.append(loaded)
            parent = str(loaded.get("inherits") or "").strip()
            current_name = parent if parent and parent != current_name else None

    merged: dict[str, Any] = {}
    for layer in reversed(chain):
        # Bambu Studio lagert Start-/End-/Layer-Change-G-Code in "include"-Begleitdateien aus.
        includes = layer.get("include")
        if isinstance(includes, list) and bbl_root is not None:
            cat_root = bbl_root / cat_dir
            for inc_name in includes:
                if not isinstance(inc_name, str) or not inc_name.strip():
                    continue
                safe_inc = inc_name.strip().replace("/", "_").replace("\\", "_")
                inc_file = cat_root / f"{safe_inc}.json"
                if not inc_file.is_file():
                    continue
                try:
                    inc_data = json.loads(inc_file.read_text(encoding="utf-8"))
                    if isinstance(inc_data, dict):
                        merged.update(
                            {
                                k: v
                                for k, v in inc_data.items()
                                if v is not None and k not in ("name", "instantiation", "from", "type")
                            }
                        )
                except Exception:
                    logger.debug("Include-Profil konnte nicht gelesen werden: %s", inc_file, exc_info=True)
        merged.update({k: v for k, v in layer.items() if v is not None and k != "include"})
    merged.pop("include", None)

    if raw_dict:
        merged_name = str(merged.get("name") or raw_dict.get("name") or "").strip()
        for k, v in raw_dict.items():
            if v is None:
                continue
            # Verhindern, dass ein {name: X, inherits: X}-Stub das echte Eltern-inherits ueberschreibt
            if k == "inherits" and str(v).strip() == merged_name and merged:
                continue
            merged[k] = v

    if merged:
        merged.setdefault("type", cat_dir)
        merged["from"] = "system"
        if merged.get("inherits") == merged.get("name"):
            merged.pop("inherits", None)
    return merged


def get_default_machine_json(name: str = "Bambu Lab P1S 0.4 nozzle") -> str:
    """Liefert vollstaendige Standard-Maschinenkonfiguration fuer OrcaSlicer."""
    data = resolve_bbl_profile("machine", name)
    if not data or not data.get("machine_start_gcode"):
        fallback = resolve_bbl_profile("machine", "Bambu Lab P1S 0.4 nozzle")
        if fallback and fallback.get("machine_start_gcode"):
            data = fallback
    if data:
        data["layer_gcode"] = ";AFTER_LAYER_CHANGE\nG92 E0"
        return json.dumps(data)
    return json.dumps(
        {
            "type": "machine",
            "name": name,
            "from": "system",
            "setting_id": "GM014",
            "instantiation": "true",
            "nozzle_diameter": ["0.4"],
            "printer_model": "Bambu Lab P1S",
            "printer_variant": "0.4",
            "printable_area": ["0x0", "256x0", "256x256", "0x256"],
            "printable_height": "256",
            "use_relative_e_distances": "1",
            "layer_gcode": ";AFTER_LAYER_CHANGE\nG92 E0",
        }
    )


def get_default_process_json(name: str = "0.20mm Standard @BBL X1C") -> str:
    """Liefert vollstaendige Standard-Prozesskonfiguration fuer OrcaSlicer."""
    data = resolve_bbl_profile("process", name)
    if not data:
        data = resolve_bbl_profile("process", "0.20mm Standard @BBL X1C")
    if data:
        return json.dumps(data)
    return json.dumps(
        {
            "type": "process",
            "name": name,
            "from": "system",
            "setting_id": "GP004",
            "instantiation": "true",
            "layer_height": "0.2",
            "initial_layer_print_height": "0.2",
            "wall_loops": "2",
            "sparse_infill_density": "15%",
        }
    )


def get_default_filament_json(name: str, *, nozzle_diameter: str | None = None) -> str | None:
    """Liefert vollstaendige Standard-Filamentkonfiguration fuer OrcaSlicer."""
    data = resolve_bbl_profile("filament", name, nozzle_diameter=nozzle_diameter)
    if data and ("nozzle_temperature" in data or "filament_type" in data):
        return json.dumps(data)
    return None


def sanitize_process_profile_dict(p: dict) -> dict:
    """Bereinigt Prozess-Parameter gegen Range-Validierungsfehler von OrcaSlicer CLI."""
    if not isinstance(p, dict):
        return p

    # 1. tree_support_wall_count: OrcaSlicer Bereich [0.0, 2.0].
    # Bambu Studio speichert oft "-1" ("Auto"), was OrcaSlicer mit Returncode 238 ablehnt.
    if "tree_support_wall_count" in p and p.get("tree_support_wall_count") is not None:
        val = p["tree_support_wall_count"]
        try:
            num = float(val)
            if num < 0:
                p["tree_support_wall_count"] = "0"
            elif num > 2:
                p["tree_support_wall_count"] = "2"
            else:
                p["tree_support_wall_count"] = str(int(num))
        except (ValueError, TypeError):
            p["tree_support_wall_count"] = "0"
    else:
        p["tree_support_wall_count"] = "0"

    # 2. Nicht-negative Parameter, die in Bambu Studio teils -1 als Sentinel tragen
    non_negative_keys = (
        "raft_first_layer_expansion",
        "prime_tower_brim_width",
        "support_bottom_interface_spacing",
        "support_interface_spacing",
    )
    for k in non_negative_keys:
        if k in p:
            val = p[k]
            try:
                num = float(val)
                if num < 0:
                    p[k] = "0"
            except (ValueError, TypeError):
                p[k] = "0"

    # 3. Druckplatte unter dem Namen, den der Slicer kennt
    bed = p.get("curr_bed_type")
    if isinstance(bed, str):
        p["curr_bed_type"] = _SLICER_BED_NAMES.get(bed.strip().lower(), bed)

    return p


def sanitize_process_json_str(process_json_str: str | None) -> str | None:
    """Deserialisiert, bereinigt und serialisiert Prozess-JSON."""
    if not process_json_str or not isinstance(process_json_str, str):
        return process_json_str
    try:
        data = json.loads(process_json_str)
        if isinstance(data, dict):
            return json.dumps(sanitize_process_profile_dict(data))
    except Exception:
        logger.debug("Fehler ignoriert", exc_info=True)
    return process_json_str


def build_command(
    program: str,
    source: Path,
    out_dir: Path,
    name: str = "",
    printer_json: str | None = None,
    process_json: str | None = None,
    filament_jsons: list[str] | None = None,
    arrange: bool = False,
    orient: bool = False,
    plate: int | None = None,
) -> list[str]:
    """Baut den Bambu-Studio-Aufruf; Profile werden vorher als Dateien geschrieben.

    ``plate`` (1-indexiert): Bambu Studio CLI verwendet ``--slice <N>`` für die Plattenwahl
    (1 für Platte 1, 2 für Platte 2, 0 für alle Platten).
    """
    plate_arg = str(plate) if (plate is not None and plate > 0) else "0"
    cmd = [program, "--orient", "1" if orient else "0", "--arrange", "1" if arrange else "0", "--slice", plate_arg]
    if source.suffix.lower() == ".3mf":
        # Dateien aus neuerem Bambu Studio (z. B. von MakerWorld) lehnt OrcaSlicer sonst mit -24 ab.
        cmd.append("--allow-newer-file")
    if printer_json is not None and process_json is not None:
        machine = out_dir / "machine.json"
        process = out_dir / "process.json"
        safe_p = sanitize_process_json_str(process_json) or process_json
        machine.write_text(printer_json, encoding="utf-8")
        process.write_text(safe_p, encoding="utf-8")
        cmd += ["--load-settings", f"{machine};{process}"]
        if filament_jsons:
            filament_paths = []
            for idx, text in enumerate(filament_jsons, start=1):
                try:
                    fj = json.loads(text) if text else {}
                except Exception:
                    fj = {}
                path = out_dir / f"filament_{idx}.json"
                if len(fj) > 2:
                    if not fj.get("type"):
                        fj["type"] = "filament"
                    if not fj.get("from"):
                        fj["from"] = "system"
                    path.write_text(json.dumps(fj), encoding="utf-8")
                else:
                    path.write_text(text, encoding="utf-8")
                filament_paths.append(str(path))
            cmd += ["--load-filaments", ";".join(filament_paths)]
    cmd += ["--outputdir", str(out_dir), str(source)]
    return cmd


def _first_str_value(val: object, default: str = "") -> str:
    if isinstance(val, list):
        return str(val[0]).strip() if val and val[0] is not None else default
    return str(val).strip() if val is not None else default


def _used_per_filament(gcode_files: list[Path], unit: str) -> list[float]:
    """Verbrauch je Filament über alle Platten; der Slicer schreibt ihn mit Kommas getrennt ans Dateiende."""
    totals: list[float] = []
    for path in gcode_files:
        with path.open("rb") as handle:
            handle.seek(max(0, path.stat().st_size - 262144))
            tail = handle.read().decode("utf-8", "replace")
        match = re.search(rf"^; filament used \[{unit}\]\s*=\s*([\d., ]+)", tail, re.M)
        values = [float(part) for part in match.group(1).split(",") if part.strip()] if match else []
        totals += [0.0] * (len(values) - len(totals))
        for index, value in enumerate(values):
            totals[index] += value
    return totals


# Angaben zur Profildatei selbst, keine Druckeinstellungen.
_PROFILE_META_KEYS = {"name", "inherits", "from", "type", "setting_id", "instantiation", "version", "include"}


def _project_settings_as_sliced(
    data: bytes,
    machine_meta: dict | None,
    process_meta: dict | None,
    filament_metas: list[dict],
    used_g: list[float],
) -> bytes:
    """Trägt in die Einstellungen der Quelldatei ein, womit wirklich geslict wurde.

    Sonst nennt eine für den P2S geslicte Datei weiter den Drucker, für den ihre Vorlage gedacht war.
    """
    try:
        config = json.loads(data)
    except ValueError:
        return data
    if not isinstance(config, dict):
        return data
    for meta, name_key in ((machine_meta, "printer_settings_id"), (process_meta, "print_settings_id")):
        if meta:
            config.update({k: v for k, v in meta.items() if k not in _PROFILE_META_KEYS})
            if name := _first_str_value(meta.get("name")):
                config[name_key] = name
    # Unbenutzte Plätze behalten ihr Material aus der Datei; geladen war dort nur ein Platzhalter.
    for key, source_key in (("filament_type", "filament_type"), ("filament_settings_id", "name")):
        values = config.get(key)
        for index, meta in enumerate(filament_metas if isinstance(values, list) else []):
            value = _first_str_value(meta.get(source_key)) if isinstance(meta, dict) else ""
            if value and index < len(values) and index < len(used_g) and used_g[index] > 0:
                values[index] = value
    return json.dumps(config, ensure_ascii=False).encode("utf-8")


def _package_gcode_3mf(
    source: Path,
    tmp_path: Path,
    out_path: Path,
    plate: int | None = None,
    *,
    machine_meta: dict | None = None,
    process_meta: dict | None = None,
    filament_metas: list[dict] | None = None,
) -> tuple[int, float]:
    """Paketiert die vom Slicer erzeugten plate_*.gcode-Dateien in eine druckfertige .gcode.3mf.

    Bambu Studio CLI erzeugt unter Windows/Linux mit --outputdir standardmaessig
    plate_1.gcode (etc.) und result.json. Diese Funktion fuehrt die echten Werkzeugbahnen
    mit der 3D-Geometrie und einem vollstaendigen Metadata/slice_info.config zusammen.
    """
    import hashlib
    from xml.sax.saxutils import escape as xml_escape

    gcode_files = sorted(tmp_path.glob("plate_*.gcode"))
    if not gcode_files:
        raise SlicerCliError("Keine G-Code-Dateien (plate_*.gcode) vom Slicer erzeugt.")

    rj_path = tmp_path / "result.json"
    pred_sec = 0
    weight_g = 0.0
    if rj_path.is_file():
        try:
            rj = json.loads(rj_path.read_text(encoding="utf-8", errors="replace"))
            for sp in rj.get("sliced_plates", []):
                pred_sec += int(sp.get("total_predication", 0))
                for f in sp.get("filaments", []):
                    weight_g += float(f.get("total_used_g", 0.0))
        except Exception:
            logger.debug("Fehler ignoriert", exc_info=True)

    first_gcode = gcode_files[0].read_text(encoding="utf-8", errors="replace")
    if pred_sec <= 0:
        m_total = re.search(r"total estimated time:\s*(?:(\d+)h\s*)?(?:(\d+)m\s*)?(?:(\d+)s)?", first_gcode)
        m_model = re.search(r"model printing time:\s*(?:(\d+)h\s*)?(?:(\d+)m\s*)?(?:(\d+)s)?", first_gcode)
        m_time = (
            m_total
            or m_model
            or re.search(r"estimated printing time.*?=\s*(?:(\d+)h\s*)?(?:(\d+)m\s*)?(?:(\d+)s)?", first_gcode)
        )
        if m_time:
            hours = int(m_time.group(1) or 0)
            mins = int(m_time.group(2) or 0)
            secs = int(m_time.group(3) or 0)
            pred_sec = hours * 3600 + mins * 60 + secs

    if weight_g <= 0.0:
        m_w = re.search(r"filament used \[g\]\s*=\s*([\d.]+)", first_gcode)
        m_cm3 = re.search(r"filament used \[cm3\]\s*=\s*([\d.]+)", first_gcode)
        if m_w:
            weight_g = float(m_w.group(1))
        elif m_cm3:
            weight_g = round(float(m_cm3.group(1)) * 1.24, 2)

    # Verbrauch je Filament. Ohne ihn gilt ein zweites Filament als unbenutzt und fehlt bei der AMS-Zuordnung.
    used_g = _used_per_filament(gcode_files, "g")
    used_mm = _used_per_filament(gcode_files, "mm")
    if len(used_g) > 1:
        weight_g = sum(used_g)

    # Echten Filamenttyp und echte Farbe aus Metadaten / G-Code-Kommentaren ableiten
    header_type_match = re.search(r";\s*filament_type\s*=\s*([^\r\n]+)", first_gcode)
    header_colour_match = re.search(r";\s*filament_colour\s*=\s*([^\r\n]+)", first_gcode)
    header_types = [t.strip() for t in header_type_match.group(1).split(";") if t.strip()] if header_type_match else []
    header_colours = (
        [c.strip() for c in header_colour_match.group(1).split(";") if c.strip()] if header_colour_match else []
    )

    f_metas = filament_metas or []
    fil_count = max(1, len(f_metas))
    filament_xml_rows: list[str] = []
    project_types: list[str] = []
    project_colours: list[str] = []
    for idx in range(fil_count):
        meta = f_metas[idx] if idx < len(f_metas) and isinstance(f_metas[idx], dict) else {}
        ftype = (
            _first_str_value(meta.get("filament_type"))
            or (header_types[idx] if idx < len(header_types) else "")
            or "PLA"
        )
        fcolour = (
            _first_str_value(meta.get("filament_colour"))
            or _first_str_value(meta.get("default_filament_colour"))
            or (header_colours[idx] if idx < len(header_colours) else "")
            or "#00AE42"
        )
        project_types.append(ftype)
        project_colours.append(fcolour)
        slot_used = used_g[idx] if len(used_g) > 1 and idx < len(used_g) else (weight_g if idx == 0 else 0.0)
        slot_metres = used_mm[idx] / 1000 if idx < len(used_mm) else 0.0
        filament_xml_rows.append(
            f'    <filament id="{idx + 1}" type="{xml_escape(ftype)}" '
            f'color="{xml_escape(fcolour)}" used_g="{slot_used:.2f}" used_m="{slot_metres:.2f}"/>'
        )

    plate_idx = plate if (plate is not None and plate >= 1) else 1
    bed_type = _first_str_value((process_meta or {}).get("curr_bed_type"))
    printer_model_name = _first_str_value((machine_meta or {}).get("printer_model")) or _first_str_value(
        (machine_meta or {}).get("name")
    )
    if not printer_model_name:
        # Mit den Einstellungen der Datei geslict: Dann weiß nur der G-Code, für welchen Drucker er ist.
        header_model = re.search(r"^; printer_model = ([^\r\n]+)", first_gcode, re.M)
        printer_model_name = header_model.group(1).strip() if header_model else ""
    nozzle_diam = _first_str_value((machine_meta or {}).get("nozzle_diameter")) or "0.4"

    extra_plate_meta: list[str] = []
    if bed_type:
        extra_plate_meta.append(f'    <metadata key="curr_bed_type" value="{xml_escape(bed_type)}"/>')
    if printer_model_name:
        # Der Drucker erwartet seinen internen Code („N7“). Beim Namen meldet er „Gerätemodell inkompatibel“.
        model_id = printer_model_code(printer_model_name) or printer_model_name
        extra_plate_meta.append(f'    <metadata key="printer_model_id" value="{xml_escape(model_id)}"/>')
    if nozzle_diam:
        extra_plate_meta.append(f'    <metadata key="nozzle_diameters" value="{xml_escape(nozzle_diam)}"/>')

    slice_info_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n<config>\n  <plate>\n'
        f'    <metadata key="index" value="{plate_idx}"/>\n'
        f'    <metadata key="prediction" value="{pred_sec}"/>\n'
        f'    <metadata key="weight" value="{weight_g:.2f}"/>\n'
        + ("\n".join(extra_plate_meta) + "\n" if extra_plate_meta else "")
        + "\n".join(filament_xml_rows)
        + "\n  </plate>\n</config>"
    )

    project_settings_payload: dict[str, Any] = {
        "filament_type": project_types,
        "filament_colour": project_colours,
        "nozzle_diameter": [nozzle_diam],
    }
    if printer_model_name:
        project_settings_payload["printer_model"] = printer_model_name
    if bed_type:
        project_settings_payload["curr_bed_type"] = bed_type
    start_gcode_str = _first_str_value((machine_meta or {}).get("machine_start_gcode"))
    if not start_gcode_str:
        # Aus dem echten erzeugten G-Code den Startblock bis zur ersten Schicht nehmen
        for marker in (";LAYER_CHANGE", "; LAYER 0", "; EXECUTABLE_BLOCK_START"):
            pos = first_gcode.find(marker)
            if pos > 0:
                start_gcode_str = first_gcode[: min(pos, 65536)]
                break
        if not start_gcode_str:
            start_gcode_str = first_gcode[:16384]
    project_settings_payload["machine_start_gcode"] = start_gcode_str
    project_settings_bytes = json.dumps(project_settings_payload, ensure_ascii=False).encode("utf-8")

    if source.suffix.lower() == ".3mf" and zipfile.is_zipfile(source):
        with zipfile.ZipFile(source, "r") as zin, zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zout:
            src_names = set(zin.namelist())
            skip = {"Metadata/slice_info.config"}
            if "Metadata/project_settings.config" not in src_names:
                skip.add("Metadata/project_settings.config")
            for gf in gcode_files:
                skip.add(f"Metadata/{gf.name}")
                skip.add(f"Metadata/{gf.name}.md5")
            for item in zin.infolist():
                if item.filename in skip:
                    continue
                data = read_member_large(zin, item.filename)
                if item.filename == "Metadata/project_settings.config":
                    data = _project_settings_as_sliced(data, machine_meta, process_meta, f_metas, used_g or [weight_g])
                zout.writestr(item, data)
            for gf in gcode_files:
                gdata = gf.read_bytes()
                md5_hex = hashlib.md5(gdata, usedforsecurity=False).hexdigest().upper()
                zout.writestr(f"Metadata/{gf.name}", gdata)
                zout.writestr(f"Metadata/{gf.name}.md5", md5_hex)
            zout.writestr("Metadata/slice_info.config", slice_info_xml)
            if "Metadata/project_settings.config" not in src_names:
                zout.writestr("Metadata/project_settings.config", project_settings_bytes)
    else:
        with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zout:
            zout.writestr(
                "[Content_Types].xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
                '<Default Extension="gcode" ContentType="text/x.gcode"/>'
                '<Default Extension="md5" ContentType="application/x-cdfile"/>'
                '<Override PartName="/Metadata/slice_info.config" ContentType="application/x-config"/>'
                '<Override PartName="/Metadata/project_settings.config" ContentType="application/x-config"/>'
                "</Types>",
            )
            zout.writestr(
                "_rels/.rels",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>'
                "</Relationships>",
            )
            zout.writestr(
                "3D/3dmodel.model",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<model unit="millimeter" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
                "<resources/><build/></model>",
            )
            for gf in gcode_files:
                gdata = gf.read_bytes()
                md5_hex = hashlib.md5(gdata, usedforsecurity=False).hexdigest().upper()
                zout.writestr(f"Metadata/{gf.name}", gdata)
                zout.writestr(f"Metadata/{gf.name}.md5", md5_hex)
            zout.writestr("Metadata/slice_info.config", slice_info_xml)
            zout.writestr("Metadata/project_settings.config", project_settings_bytes)

    return pred_sec, weight_g


def _read_slice_info(path: Path) -> tuple[int, float]:
    """Druckzeit (Sekunden) und Filament (Gramm) aus der erzeugten 3MF lesen."""
    try:
        with zipfile.ZipFile(path) as zf:
            text = read_member(zf, "Metadata/slice_info.config").decode("utf-8", "replace")
    except (KeyError, OSError, zipfile.BadZipFile):
        return 0, 0.0
    prediction = re.search(r'key="prediction"\s+value="([\d.]+)"', text)
    weight = re.search(r'key="weight"\s+value="([\d.]+)"', text)
    # Bambu Studio schreibt die prediction in Sekunden (am echten Slice geprüft:
    # 1124 = 18,7 min für Platte 1).
    seconds = int(float(prediction.group(1))) if prediction else 0
    grams = float(weight.group(1)) if weight else 0.0
    return seconds, grams


def _is_incomplete_profile(profile: dict[str, Any]) -> bool:
    """True fuer Namens-Stubs und fuer Profile, die nur die Abweichungen von ihrem Elternprofil enthalten."""
    return len(profile) < 10 or (bool(profile.get("inherits")) and len(profile) < 100)


def _base_profile(category: str, own: dict[str, Any], default_json: str, required_key: str) -> dict[str, Any]:
    """Sucht das Basisprofil zu *own* ueber Name und Elternprofil.

    Das Standardprofil gibt es nur, wenn kein Elternprofil genannt ist oder *own* die Kernwerte selbst
    mitbringt. Sonst wuerde unbemerkt mit anderen Einstellungen gesliced als gewaehlt.
    """
    for key in ("name", "inherits"):
        wanted = str(own.get(key) or "").strip()
        if wanted:
            found = resolve_bbl_profile(category, wanted)
            if found:
                return found
    if own.get("inherits") and not own.get(required_key) and _find_bbl_profiles_root() is not None:
        kind = "Druckerprofil" if category == "machine" else "Prozessprofil"
        raise SlicerRejectedError(
            f"Das {kind} '{own.get('name') or own['inherits']}' kennt der installierte Slicer nicht. "
            "Bitte ein anderes Profil wählen."
        )
    return json.loads(default_json)


def _wrong_plate_reason(bed: str, filament_metas: list[dict[str, Any]]) -> str:
    """Sagt, welches Material nicht auf die Platte darf und welche Platten gehen. Leer, wenn die Profile es nicht hergeben."""
    key = _PLATE_TEMPERATURES.get(bed)
    blocked = [meta for meta in filament_metas if key and not _temp_positive(meta, key)]
    if not blocked:
        return ""
    materials = ", ".join(dict.fromkeys(_first_str_value(m.get("filament_type")) or "Das Filament" for m in blocked))
    fitting = [
        "High Temp Plate / Smooth PEI Plate" if name == "High Temp Plate" else name
        for name, temp in _PLATE_TEMPERATURES.items()
        if all(temp in meta and _temp_positive(meta, temp) for meta in filament_metas)
    ]
    advice = f" Es passen: {', '.join(fitting)}." if fitting else ""
    return (
        f"{materials} ist auf der Druckplatte „{bed}“ nicht erlaubt. "
        f"Bitte beim Slicen unter „Druckbett“ die Platte wählen, die im Drucker liegt.{advice}"
    )


def _cli_failure(
    result: subprocess.CompletedProcess,
    out_dir: Path,
    bed: str = "",
    filament_metas: list[dict[str, Any]] | None = None,
) -> SlicerCliError:
    """Macht aus einem gescheiterten Slicer-Lauf eine Fehlermeldung mit dem eigentlichen Grund."""
    output = (result.stderr or result.stdout or "").strip()
    if "WebKitGTK" in output or "libwebkit2gtk" in output:
        return SlicerCliError(
            "OrcaSlicer benötigt die Linux-Bibliothek WebKitGTK 4.1 auf dem Raspberry Pi.\n\n"
            "Bitte im Terminal auf dem Raspberry Pi einmalig ausführen:\n"
            "sudo apt update && sudo apt install -y libwebkit2gtk-4.1-0 libjavascriptcoregtk-4.1-0 xvfb\n\n"
            "(Oder: sudo bash werkzeuge/pi_slicer_installieren.sh)"
        )
    reason = ""
    try:
        reason = str(json.loads((out_dir / "result.json").read_text(encoding="utf-8")).get("error_string") or "")
    except (OSError, ValueError, AttributeError):
        logger.debug("result.json nicht lesbar", exc_info=True)
    reason = reason.strip() or output[-500:]

    # Linux meldet den negativen Rueckgabewert als 256-n, Windows als vorzeichenlose 32-Bit-Zahl.
    code = result.returncode
    if code >= 2**31:
        code -= 2**32
    elif 128 < code < 256:
        code -= 256
    if code == -50 and (not reason or "run found error" in reason):
        # OrcaSlicer nennt hier keinen Grund: Kein Objekt liegt vollstaendig im Bauraum.
        reason = "Das Modell passt nicht auf die Druckplatte: Es ist zu groß oder liegt außerhalb."
    if code == _WRONG_PLATE_CODE:
        reason = _wrong_plate_reason(bed, filament_metas or []) or reason
    if code in _REJECTION_CODES and reason:
        return SlicerRejectedError(reason)
    return SlicerCliError(f"Slicen fehlgeschlagen (Returncode {result.returncode}): {reason or 'keine Ausgabe'}")


def _has_usable_filament_params(data: dict[str, Any] | None) -> bool:
    return bool(data and ("nozzle_temperature" in data or "filament_max_volumetric_speed" in data))


def _resolve_single_filament(
    parsed: dict[str, Any],
    machine_nozzle: str,
    target_m_name: str,
) -> dict[str, Any] | None:
    """Loest ein Filament-Profil auf und verhindert selbstvererbende leere Stubs."""
    resolved_f: dict[str, Any] | None = None
    if len(parsed) >= 6 and _has_usable_filament_params(parsed):
        resolved_f = dict(parsed)
    else:
        cand = resolve_bbl_profile("filament", parsed, nozzle_diameter=machine_nozzle)
        if _has_usable_filament_params(cand):
            resolved_f = cand

    if not _has_usable_filament_params(resolved_f):
        ftype = _first_str_value(parsed.get("filament_type"), "")
        fallback_names = [f"Generic {ftype} @BBL P2S", f"Generic {ftype}"] if ftype else []
        fallback_names.append("Bambu PLA Basic @BBL X1C")
        for fb_name in fallback_names:
            fb = resolve_bbl_profile("filament", fb_name, nozzle_diameter=machine_nozzle)
            if _has_usable_filament_params(fb):
                merged_fb = dict(fb)
                fb_own_name = str(merged_fb.get("name") or "").strip()
                for k, v in parsed.items():
                    if v is None or k == "from":
                        continue
                    if k == "inherits" and str(v).strip() in (fb_own_name, str(parsed.get("name") or "").strip()):
                        continue
                    merged_fb[k] = v
                resolved_f = merged_fb
                break

    if not _has_usable_filament_params(resolved_f) or resolved_f is None:
        return None

    resolved_f.setdefault("type", "filament")
    resolved_f["from"] = "system"
    if resolved_f.get("inherits") == resolved_f.get("name"):
        resolved_f.pop("inherits", None)
    if target_m_name:
        compat = resolved_f.get("compatible_printers")
        if isinstance(compat, list):
            compat_list = list(compat)
            if target_m_name not in compat_list:
                compat_list.append(target_m_name)
            resolved_f["compatible_printers"] = compat_list
            resolved_f.pop("compatible_printers_condition", None)
    return resolved_f


def _temp_positive(meta: dict[str, Any], key: str) -> bool:
    if key not in meta or meta.get(key) is None:
        return True
    raw = _first_str_value(meta.get(key), "")
    if not raw:
        return True
    try:
        return float(raw) > 0
    except (ValueError, TypeError):
        return False


def _pick_supported_bed_type(filament_metas: list[dict[str, Any]]) -> str | None:
    """Waehlt eine passende Druckplatte, wenn kein ``curr_bed_type`` gesetzt wurde."""
    if not filament_metas:
        return None
    plate_candidates = tuple(_PLATE_TEMPERATURES.items())
    has_plate_info = any(
        key in meta and meta.get(key) is not None for meta in filament_metas for _, key in plate_candidates
    )
    if not has_plate_info:
        return None
    for plate_name, temp_key in plate_candidates:
        if all(_temp_positive(meta, temp_key) for meta in filament_metas):
            return plate_name
    return None


def _settle_prime_tower(
    tmp_path: Path,
    copy: Path,
    process_json: str | None,
    rerun: Callable[[str, Path, bool], bool],
    *,
    arrange: bool,
    movable: bool,
    plate: int | None,
) -> tuple[str | None, dict[str, str] | None]:
    """Macht aus dem normalen Spülturm einen niedrigen oder, wenn der nicht passt, einen schmalen.

    Liefert das zuletzt benutzte Prozessprofil und was aus dem Turm wurde (``None``: kein Turm auf der Platte).
    """

    def read(path: Path) -> str:
        return path.read_bytes().decode("utf-8", "surrogateescape").replace("\r\n", "\n")

    paths = [path for path in sorted(tmp_path.glob("plate_*.gcode")) if low_prime_tower.has_tower(read(path))]
    if not paths:
        return process_json, None
    reason = "Es werden mehrere Platten auf einmal geslict."
    wanted = process_json
    originals = {
        path: path.read_bytes()
        for path in (*tmp_path.glob("plate_*.gcode"), tmp_path / "result.json")
        if path.is_file()
    }
    if len(paths) == 1 and len(list(tmp_path.glob("plate_*.gcode"))) == 1:
        is_stl = copy.suffix.lower() == ".stl"
        can_move = bool(process_json)
        moved = ""
        try:
            for _attempt in range(2):
                text, measured, placement, reason = low_prime_tower.build(
                    read(paths[0]), move_model=can_move and movable and (is_stl or not arrange)
                )
                if text is not None:
                    paths[0].write_bytes(text.encode("utf-8", "surrogateescape"))
                    low_prime_tower.correct_result(tmp_path / "result.json", text)
                    return process_json, {"kind": "low", "reason": moved}
                if placement is None or not can_move or not process_json:
                    break
                can_move, target, keep_arranging = False, copy, arrange
                if placement.model != (0.0, 0.0):
                    target = copy.with_name(f"verschoben{copy.suffix}")
                    data = copy.read_bytes()
                    target.write_bytes(
                        low_prime_tower.move_stl(data, measured, placement.model)
                        if is_stl
                        else low_prime_tower.move_3mf(data, placement.model)
                    )
                    keep_arranging, moved = False, "moved"
                logger.info("[PC-Slicer] Platz für den niedrigen Spülturm: %s", placement)
                process_json = low_prime_tower.move_tower(process_json, measured, placement, plate or 1)
                if not rerun(process_json, target, keep_arranging):
                    break
        except low_prime_tower.LowTowerError as exc:
            reason = str(exc)

    logger.info("[PC-Slicer] Kein niedriger Spülturm: %s", reason)
    if not process_json:
        # Ohne eigene Profile bleibt der normale Turm.
        return process_json, {"kind": "normal", "reason": reason}
    slim = low_prime_tower.slim(wanted or process_json)
    if rerun(slim, copy, arrange):
        return slim, {"kind": "slim", "reason": reason}
    logger.warning("[PC-Slicer] Auch der schmale Spülturm geht nicht; es bleibt beim normalen.")
    for path in tmp_path.glob("plate_*.gcode"):
        path.unlink()
    for path, data in originals.items():
        path.write_bytes(data)
    return wanted, {"kind": "normal", "reason": reason}


def slice_file(
    source: Path,
    name: str,
    printer_json: str | None = None,
    process_json: str | None = None,
    filament_jsons: list[str] | None = None,
    arrange: bool = False,
    orient: bool = False,
    timeout: float = 900.0,
    plate: int | None = None,
) -> SliceOutput:
    """Slict eine 3MF/STL mit Bambu Studio und liefert die fertige 3MF.

    ``plate``: nur diese Platte (1-indexiert, als ``--slice <N>``).
    """
    program = program_path()
    if not program or not Path(program).is_file():
        raise SlicerCliError(f"Bambu Studio nicht gefunden: {program or '(leer)'}")
    source = Path(source)
    if not source.is_file() or source.stat().st_size > MAX_3MF_BYTES:
        raise SlicerCliError("Datei fehlt oder ist größer als 200 MB.")
    name = Path(str(name).replace("\\", "/")).name or "slice.3mf"  # nur der Dateiname, nie ein Pfad
    if name in (".", ".."):  # Path(...).name lässt diese beiden durch; sie würden aus dem Arbeitsordner zeigen
        name = "slice.3mf"
    if not name.lower().endswith(".3mf"):
        name = Path(name).stem + ".gcode.3mf"
    with tempfile.TemporaryDirectory(prefix="bambu_slice_") as tmp:
        tmp_path = Path(tmp)
        copy = (tmp_path / source.name).resolve()
        shutil.copy2(source, copy)
        if copy.suffix.lower() == ".3mf" and zipfile.is_zipfile(copy):
            try:
                from backend.app.utils.threemf_tools import sanitize_project_settings_sentinels

                raw_bytes = copy.read_bytes()
                sanitized_bytes = sanitize_project_settings_sentinels(raw_bytes)
                if sanitized_bytes != raw_bytes:
                    copy.write_bytes(sanitized_bytes)
            except Exception:
                logger.debug("Fehler ignoriert", exc_info=True)

        # Wenn STL geslict wird (oder Profile unvollstaendig/Stubs sind), mit den Standard-OrcaSlicer-Profilen anreichern
        use_printer_json = printer_json
        use_process_json = sanitize_process_json_str(process_json)

        is_stl = source.suffix.lower() == ".stl"
        if is_stl and not arrange:
            arrange = True
        try:
            pj = json.loads(printer_json) if printer_json else {}
        except Exception:
            pj = {}
        try:
            prj = json.loads(process_json) if process_json else {}
        except Exception:
            prj = {}

        if is_stl or (printer_json and _is_incomplete_profile(pj)) or (process_json and _is_incomplete_profile(prj)):
            base_m = _base_profile("machine", pj, get_default_machine_json(), "printable_area")
            base_m_name = str(base_m.get("name") or "").strip()
            for k, v in pj.items():
                if v is None:
                    continue
                if k == "inherits" and str(v).strip() == base_m_name:
                    continue
                base_m[k] = v
            if base_m.get("inherits") == base_m.get("name"):
                base_m.pop("inherits", None)
            base_m["from"] = "system"
            base_m["layer_gcode"] = ";AFTER_LAYER_CHANGE\nG92 E0"
            use_printer_json = json.dumps(base_m)

            base_p = _base_profile("process", prj, get_default_process_json(), "layer_height")
            base_p_name = str(base_p.get("name") or "").strip()
            for k, v in prj.items():
                if v is None:
                    continue
                if k == "inherits" and str(v).strip() == base_p_name:
                    continue
                base_p[k] = v
            if base_p.get("inherits") == base_p.get("name"):
                base_p.pop("inherits", None)
            base_p["from"] = "system"
            base_p = sanitize_process_profile_dict(base_p)
            use_process_json = json.dumps(base_p)

        resolved_machine_meta: dict | None = None
        resolved_process_meta: dict | None = None
        try:
            resolved_machine_meta = json.loads(use_printer_json) if use_printer_json else None
        except Exception:
            logger.debug("Machine-JSON fuer Metadaten nicht lesbar", exc_info=True)
        try:
            resolved_process_meta = json.loads(use_process_json) if use_process_json else None
        except Exception:
            logger.debug("Process-JSON fuer Metadaten nicht lesbar", exc_info=True)

        machine_nozzle = (
            _first_str_value((resolved_machine_meta or {}).get("nozzle_diameter"), "0.4")
            .lower()
            .removesuffix("mm")
            .strip()
            or "0.4"
        )
        target_m_name = str((resolved_machine_meta or {}).get("name") or "").strip()

        use_filaments: list[str] = []
        resolved_filament_metas: list[dict] = []
        if filament_jsons:
            for fj_str in filament_jsons:
                try:
                    parsed = json.loads(fj_str) if fj_str else {}
                    if not isinstance(parsed, dict) or not parsed:
                        continue
                    resolved_f = _resolve_single_filament(parsed, machine_nozzle, target_m_name)
                    if resolved_f is not None:
                        use_filaments.append(json.dumps(resolved_f))
                        resolved_filament_metas.append(resolved_f)
                    else:
                        # Unvollstaendigen Stub nie an --load-filaments uebergeben (Crash 0xC0000005),
                        # aber Typ/Farbe fuer Metadata/slice_info.config behalten.
                        resolved_filament_metas.append(parsed)
                except Exception:
                    logger.debug("Filament-Profil konnte nicht aufgeloest werden", exc_info=True)

        # Sicherstellen, dass das Prozessprofil mit dem Druckernamen kompatibel ist (OrcaSlicer-Validierung)
        if use_process_json and use_printer_json:
            try:
                cur_m = json.loads(use_printer_json)
                cur_p = json.loads(use_process_json)
                cur_p = sanitize_process_profile_dict(cur_p)
                target_m_name = cur_m.get("name")
                if target_m_name:
                    compat = cur_p.get("compatible_printers")
                    if isinstance(compat, list):
                        if target_m_name not in compat:
                            compat.append(target_m_name)
                    else:
                        cur_p["compatible_printers"] = [target_m_name]
                    cur_p.pop("compatible_printers_condition", None)
                if not cur_p.get("curr_bed_type"):
                    chosen_bed = _pick_supported_bed_type(resolved_filament_metas)
                    if chosen_bed:
                        cur_p["curr_bed_type"] = chosen_bed
                resolved_process_meta = cur_p
                use_process_json = json.dumps(cur_p)
            except Exception:
                logger.debug("Fehler ignoriert", exc_info=True)

        slicer_dir = str(Path(program).parent) if Path(program).is_file() else str(tmp_path)
        slicer_env = dict(os.environ)
        if Path(program).is_file():
            slicer_env["PATH"] = str(Path(program).parent) + os.pathsep + slicer_env.get("PATH", "")

        low_tower_wanted = low_prime_tower.requested(use_process_json)
        if low_tower_wanted and use_process_json:
            use_process_json = low_prime_tower.without_setting(use_process_json)
        if copy.suffix.lower() == ".3mf" and low_prime_tower.take_project_setting(copy) and not use_process_json:
            low_tower_wanted = True

        cmd = build_command(
            program,
            copy,
            tmp_path.resolve(),
            name,
            use_printer_json,
            use_process_json,
            use_filaments or [],
            arrange,
            orient,
            plate,
        )
        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=timeout, cwd=slicer_dir, env=slicer_env, check=False
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise SlicerCliError(f"Bambu Studio konnte nicht gestartet werden: {exc}") from exc

        if result.returncode != 0:
            logger.warning("[PC-Slicer] Initial call code=%s, stderr=%s, cmd=%s", result.returncode, result.stderr, cmd)

        # Retry Stufe 0: Falls OrcaSlicer mit Returncode 238 scheitert ("Param values in 3mf/config error: ... not in range")
        has_gcodes = bool(list(tmp_path.glob("plate_*.gcode")))
        if (result.returncode != 0 or not has_gcodes) and use_process_json:
            stderr = (result.stderr or result.stdout or "").strip()
            range_errors = re.findall(r"(\w+):\s*([-\d.]+)\s*not in range\s*\[([-\d.]+),\s*([-\d.]+)\]", stderr)
            if range_errors:
                logger.warning(
                    "[PC-Slicer] Parameter-Range-Fehler erkannt (%s). Korrigiere Profile und versuche erneut...",
                    range_errors,
                )
                try:
                    cur_p = json.loads(use_process_json)
                    modified = False
                    for key, val_s, min_s, max_s in range_errors:
                        try:
                            v = float(val_s)
                            mi = float(min_s)
                            ma = float(max_s)
                            target_val = str(int(mi)) if mi.is_integer() else str(mi)
                            if v < mi:
                                cur_p[key] = target_val
                                modified = True
                            elif v > ma:
                                cur_p[key] = str(int(ma)) if ma.is_integer() else str(ma)
                                modified = True
                        except Exception:
                            cur_p[key] = "0"
                            modified = True
                    if modified:
                        use_process_json = json.dumps(cur_p)
                        cmd = build_command(
                            program,
                            copy,
                            tmp_path.resolve(),
                            name,
                            use_printer_json,
                            use_process_json,
                            use_filaments or [],
                            arrange,
                            orient,
                            plate,
                        )
                        result = subprocess.run(
                            cmd,
                            capture_output=True,
                            text=True,
                            timeout=timeout,
                            cwd=slicer_dir,
                            env=slicer_env,
                            check=False,
                        )
                except Exception as exc:
                    logger.warning("[PC-Slicer] Auto-Korrektur fehlgeschlagen: %s", exc)

        # Kein stiller Wiederholversuch ohne die gewaehlten Profile: Das entscheidet der Aufrufer
        # (``_run_slicer_with_fallback``) und zeigt es dem Nutzer an.
        failure: SlicerCliError | None = None
        used_bed = _first_str_value((resolved_process_meta or {}).get("curr_bed_type"))

        # Retry Stufe 2: Falls mit spezifischer Platte fehlgeschlagen -> mit allen Platten (--slice 0) probieren
        has_gcodes = bool(list(tmp_path.glob("plate_*.gcode")))
        if (result.returncode != 0 or not has_gcodes) and plate is not None and plate > 0:
            logger.warning("[PC-Slicer] --slice %s fehlgeschlagen; wiederhole mit allen Platten (--slice 0).", plate)
            # Eine fehlende Platte meldet OrcaSlicer als Erfolg ohne G-Code; das klaert erst der zweite Lauf.
            failure = (
                _cli_failure(result, tmp_path.resolve(), used_bed, resolved_filament_metas)
                if result.returncode != 0
                else None
            )
            cmd = build_command(
                program,
                copy,
                tmp_path.resolve(),
                name,
                use_printer_json,
                use_process_json,
                use_filaments or [],
                arrange,
                orient,
                0,
            )
            try:
                result = subprocess.run(
                    cmd, capture_output=True, text=True, timeout=timeout, cwd=slicer_dir, env=slicer_env, check=False
                )
            except (OSError, subprocess.SubprocessError) as exc:
                raise SlicerCliError(f"Bambu Studio konnte nicht gestartet werden: {exc}") from exc

        def rerun(process_text: str, model: Path, arranged: bool) -> bool:
            for old in (*tmp_path.glob("plate_*.gcode"), tmp_path / "result.json"):
                old.unlink(missing_ok=True)
            command = build_command(
                program,
                model,
                tmp_path.resolve(),
                name,
                use_printer_json,
                process_text,
                use_filaments or [],
                arranged,
                orient,
                plate,
            )
            try:
                again = subprocess.run(
                    command,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    cwd=slicer_dir,
                    env=slicer_env,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                raise SlicerCliError(f"Bambu Studio konnte nicht gestartet werden: {exc}") from exc
            return again.returncode == 0 and any(tmp_path.glob("plate_*.gcode"))

        tower_outcome: dict[str, str] | None = None
        if low_tower_wanted and any(tmp_path.glob("plate_*.gcode")):
            use_process_json, tower_outcome = _settle_prime_tower(
                tmp_path, copy, use_process_json, rerun, arrange=arrange, movable=not orient, plate=plate
            )
            if use_process_json:
                resolved_process_meta = json.loads(use_process_json)

        output = tmp_path / name  # SEC-PATH-OK: name ist oben auf einen reinen Dateinamen reduziert
        gcode_names = {p.name for p in tmp_path.glob("plate_*.gcode")}
        if not output.is_file():
            if gcode_names and plate and f"plate_{plate}.gcode" not in gcode_names:
                raise failure or SlicerRejectedError(f"Platte {plate} gibt es in dieser Datei nicht.")
            if gcode_names:
                seconds, grams = _package_gcode_3mf(
                    copy,
                    tmp_path,
                    output,
                    plate,
                    machine_meta=resolved_machine_meta,
                    process_meta=resolved_process_meta,
                    filament_metas=resolved_filament_metas,
                )
            else:
                raise failure or _cli_failure(result, tmp_path.resolve(), used_bed, resolved_filament_metas)
        else:
            seconds, grams = _read_slice_info(output)

        if tower_outcome:
            low_prime_tower.store_outcome(output, **tower_outcome)
        content = output.read_bytes()
        logger.info("[PC-Slicer] %s geslict (Platte %s; %s s, %.1f g)", name, plate or "alle", seconds, grams)
        return SliceOutput(content, seconds, grams)
