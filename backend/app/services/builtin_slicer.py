"""Integrierter PrintLab-Slicer & Profil-Manager (OrcaSlicer-Engine & Sidecar-Autostart).

Dieses Modul verwaltet die Slicing-Funktionalitaet fuer PrintLab (Raspberry Pi & Windows/Linux):
1. **Standard-Profile (`BUNDLED_PROFILES`)** fuer Bambu Lab P2S, P1S, X1 Carbon, A1, A1 mini und H2D.
2. **Profil-Aufloesung (`resolve_profile_values`)** fuer das Einstellungs-Panel im Slice-Dialog.
3. **Slicing mit OrcaSlicer-Engine (`slice_model_builtin`)**:
   - Erkennt vorab geslicte 3MF-Dateien mit fertigem G-Code und liefert diese sofort zurueck.
   - Nutzt die offizielle OrcaSlicer-CLI (aus SoftFever/OrcaSlicer von GitHub heruntergeladen
     oder systemweit installiert), um Schichten, Waende, Infill und G-Code sauber und fehlerfrei
     fuer Bambu Lab Drucker zu generieren.
4. **Automatischer Hintergrund-Start (`ensure_builtin_slicer_running`)** auf `127.0.0.1:3001` (und `3003`).
"""

from __future__ import annotations

import copy
import json
import logging
import re
import socket
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from typing import Any

from backend.app.services import slicer_filaments
from backend.app.services.slicer_cli import (
    PROCESS_ALIASES,
    SliceOutput,
    SlicerRejectedError,
    _find_bbl_profiles_root,
    resolve_bbl_profile,
    slice_file,
)
from backend.app.services.slicer_manager import find_existing_slicer, install_orca_slicer_from_github
from backend.app.utils.zip_limits import read_member, read_member_large

logger = logging.getLogger(__name__)

BUILTIN_VERSION = "2.4.2-orcaslicer"

PRINTER_NAMES = [
    "Bambu Lab P2S 0.4 nozzle",
    "Bambu Lab P2S 0.2 nozzle",
    "Bambu Lab P2S 0.6 nozzle",
    "Bambu Lab P2S 0.8 nozzle",
    "Bambu Lab P1S 0.4 nozzle",
    "Bambu Lab X1 Carbon 0.4 nozzle",
    "Bambu Lab A1 0.4 nozzle",
    "Bambu Lab A1 mini 0.4 nozzle",
    "Bambu Lab H2D 0.4 nozzle",
]

# Die übrigen Prozessprofile sind für 0,4 mm gemacht; mit der feinen Düse lehnt der Slicer sie ab.
NOZZLE_PROCESSES = {
    "Bambu Lab P2S 0.2 nozzle": ("0.10mm Standard @BBL P2S 0.2 nozzle", "0.1"),
    "Bambu Lab P2S 0.6 nozzle": ("0.30mm Standard @BBL P2S 0.6 nozzle", "0.3"),
    "Bambu Lab P2S 0.8 nozzle": ("0.40mm Standard @BBL P2S 0.8 nozzle", "0.4"),
}
_STANDARD_NOZZLE_PRINTERS = [name for name in PRINTER_NAMES if name not in NOZZLE_PROCESSES]

BUNDLED_PROFILES: dict[str, list[dict[str, Any]]] = {
    "printer": [{"name": name, "base_id": name} for name in PRINTER_NAMES],
    "process": [
        {
            "name": "0.20mm Standard @BBL P2S",
            "base_id": "0.20mm Standard @BBL P2S",
            "compatible_printers": _STANDARD_NOZZLE_PRINTERS,
            "layer_height": "0.2",
            "wall_loops": "2",
            "sparse_infill_density": "15%",
        },
        *(
            {"name": name, "base_id": name, "compatible_printers": _STANDARD_NOZZLE_PRINTERS, **values}
            for name, (_base, values) in PROCESS_ALIASES.items()
        ),
        *(
            {"name": name, "base_id": name, "compatible_printers": [printer], "layer_height": height}
            for printer, (name, height) in NOZZLE_PROCESSES.items()
        ),
    ],
    "filament": [
        {
            "name": "Bambu PLA Basic @BBL P2S",
            "base_id": "Bambu PLA Basic @BBL P2S",
            "filament_type": "PLA",
            "compatible_printers": PRINTER_NAMES,
        },
        {
            "name": "Bambu PLA Matte @BBL P2S",
            "base_id": "Bambu PLA Matte @BBL P2S",
            "filament_type": "PLA",
            "compatible_printers": PRINTER_NAMES,
        },
        {
            "name": "Bambu PETG Basic @BBL P2S",
            "base_id": "Bambu PETG Basic @BBL P2S",
            "filament_type": "PETG",
            "compatible_printers": PRINTER_NAMES,
        },
        {
            "name": "Bambu ABS @BBL P2S",
            "base_id": "Bambu ABS @BBL P2S",
            "filament_type": "ABS",
            "compatible_printers": PRINTER_NAMES,
        },
        {
            "name": "Bambu TPU 95A @BBL P2S",
            "base_id": "Bambu TPU 95A @BBL P2S",
            "filament_type": "TPU",
            "compatible_printers": PRINTER_NAMES,
        },
        {
            "name": "Bambu PC @BBL P2S",
            "base_id": "Bambu PC @BBL P2S",
            "filament_type": "PC",
            "compatible_printers": PRINTER_NAMES,
        },
        {
            "name": "Bambu PETG-CF @BBL P2S",
            "base_id": "Bambu PETG-CF @BBL P2S",
            "filament_type": "PETG-CF",
            "compatible_printers": PRINTER_NAMES,
        },
    ],
}

_started_ports: set[int] = set()
_server_lock = threading.Lock()
_slice_progress: dict[str, dict[str, Any]] = {}
_progress_lock = threading.Lock()


def set_slice_progress(request_id: str | None, state: str, percent: int) -> None:
    if not request_id:
        return
    with _progress_lock:
        _slice_progress[request_id] = {
            "state": state,
            "percent": max(0, min(100, int(percent))),
            "timestamp": time.time(),
        }


def get_slice_progress(request_id: str) -> dict[str, Any] | None:
    with _progress_lock:
        return _slice_progress.get(request_id)


def list_bundled_profiles() -> dict[str, list[dict[str, Any]]]:
    """Liefert die Standard-Profile fuer Drucker, Prozess und Filament."""
    profiles = copy.deepcopy(BUNDLED_PROFILES)
    bbl_root = _find_bbl_profiles_root()
    if bbl_root is not None:
        known = {entry["name"] for entry in profiles["filament"]}
        # Die bisherige Auswahl bleibt vorn, sie liefert auch die Vorbelegung.
        profiles["filament"] += [
            entry for entry in slicer_filaments.catalog(bbl_root.parent, PRINTER_NAMES) if entry["name"] not in known
        ]
    return profiles


def resolve_profile_values(category: str, profile_dict: dict[str, Any]) -> dict[str, Any]:
    """Loest Vererbungen ('inherits') gegen die echten BBL-Profile und Standard-Profile auf."""
    norm_cat = (category or "process").lower()
    if norm_cat == "printer":
        norm_cat = "machine"
    bundle_cat = "printer" if norm_cat == "machine" else norm_cat

    merged: dict[str, Any] = {}
    base_name = profile_dict.get("inherits") or profile_dict.get("from") or profile_dict.get("name")
    if base_name == "system":
        base_name = profile_dict.get("name")

    if base_name and bundle_cat in BUNDLED_PROFILES:
        for entry in BUNDLED_PROFILES[bundle_cat]:
            if entry.get("name") == base_name or entry.get("base_id") == base_name:
                merged.update(entry)
                break

    try:
        bbl_resolved = resolve_bbl_profile(norm_cat, profile_dict)
        if bbl_resolved:
            merged.update(bbl_resolved)
    except Exception:
        logger.debug("BBL-Profilaufloesung fehlgeschlagen; nutze BUNDLED_PROFILES", exc_info=True)

    merged_name = str(merged.get("name") or profile_dict.get("name") or "").strip()
    for k, v in profile_dict.items():
        if v is None:
            continue
        if k == "inherits" and str(v).strip() == merged_name and merged:
            continue
        merged[k] = v
    return merged


def _parse_json_safe(raw: str | dict | None) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if not raw or not isinstance(raw, str):
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _try_extract_existing_3mf_slice(source: Path, plate: int | None) -> SliceOutput | None:
    """Falls die 3MF bereits fertigen G-Code enthaelt, diesen direkt nutzen."""
    if source.suffix.lower() != ".3mf" or not zipfile.is_zipfile(source):
        return None
    found = f"Metadata/plate_{plate or 1}.gcode"
    try:
        with zipfile.ZipFile(source) as zf:
            names = set(zf.namelist())
            if found not in names:
                return None
            gcode = read_member(zf, found).decode("utf-8", "replace")
            seconds, grams = 0, 0.0
            if "Metadata/slice_info.config" in names:
                info_txt = read_member(zf, "Metadata/slice_info.config").decode("utf-8", "replace")
                pred = re.search(r'key="prediction"\s+value="([\d.]+)"', info_txt)
                wgt = re.search(r'key="weight"\s+value="([\d.]+)"', info_txt)
                if pred:
                    seconds = int(float(pred.group(1)))
                if wgt:
                    grams = float(wgt.group(1))
            if seconds <= 0:
                seconds = max(60, len(gcode.splitlines()) // 15)
            if grams <= 0.0:
                grams = round(max(1.2, len(gcode) / 4500.0), 2)
            return SliceOutput(source.read_bytes(), seconds, grams)
    except Exception:
        return None


_PLATE_GCODE_RE = re.compile(r"Metadata/plate_\d+\.gcode(\.md5)?")


def _write_without_gcode(source: Path, target: Path) -> bool:
    """Kopiert eine geslicte 3MF ohne ihren alten G-Code nach *target*, damit neu gesliced werden kann.

    Gibt False zurueck, wenn die Datei keinen G-Code enthaelt (dann ist keine Kopie noetig). Fehlt das
    3D-Modell, geht Neu-Slicen nicht und es gibt eine klare Meldung statt des alten G-Codes.
    """
    if source.suffix.lower() != ".3mf" or not zipfile.is_zipfile(source):
        return False
    with zipfile.ZipFile(source) as zin:
        infos = zin.infolist()
        if not any(_PLATE_GCODE_RE.fullmatch(info.filename) for info in infos):
            return False
        if not any(
            info.filename.lower().endswith(".model") and b"<triangle" in read_member_large(zin, info) for info in infos
        ):
            raise SlicerRejectedError(
                "Diese Datei enthält nur fertigen G-Code und kein 3D-Modell. "
                "Zum Neu-Slicen bitte die ursprüngliche STL- oder 3MF-Datei verwenden."
            )
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zout:
            for info in infos:
                if not _PLATE_GCODE_RE.fullmatch(info.filename):
                    zout.writestr(info, read_member_large(zin, info))
    return True


def slice_model_builtin(
    source: Path,
    out_name: str,
    printer_json: str | None = None,
    process_json: str | None = None,
    filament_jsons: list[str] | None = None,
    plate: int | None = None,
    request_id: str | None = None,
) -> SliceOutput:
    """Slict eine Modell-Datei (3MF oder STL) mit der integrierten OrcaSlicer-Engine von GitHub."""
    set_slice_progress(request_id, "Checking model geometry", 10)

    # 1. Fertigen G-Code nur uebernehmen, wenn keine Einstellungen mitkommen. Mit Einstellungen will der
    #    Aufrufer neu slicen; der alte G-Code wuerde sie stillschweigend ignorieren.
    wants_new_slice = bool(printer_json or process_json or filament_jsons)
    existing = None if wants_new_slice else _try_extract_existing_3mf_slice(source, plate)
    if existing is not None:
        set_slice_progress(request_id, "Completed", 100)
        return existing

    # 2. Slicer-Binary pruefen / bei Bedarf automatisch von GitHub nachladen
    slicer_bin = find_existing_slicer()
    if not slicer_bin:
        set_slice_progress(request_id, "Downloading OrcaSlicer from GitHub", 25)
        logger.info("[Builtin-Slicer] Kein lokaler Slicer vorhanden. Lade OrcaSlicer von GitHub herunter...")
        try:
            slicer_bin = install_orca_slicer_from_github()
        except Exception as exc:
            logger.error("[Builtin-Slicer] Download von OrcaSlicer fehlgeschlagen: %s", exc)
            raise RuntimeError(
                f"Kein Slicer (OrcaSlicer/Bambu Studio) verfuegbar und automatischer Download von GitHub fehlgeschlagen: {exc}. "
                "Bitte Internetverbindung pruefen oder 'werkzeuge/pi_slicer_installieren.sh' auf dem Raspberry Pi ausfuehren."
            ) from exc

    set_slice_progress(request_id, "Slicing model geometry", 45)

    # 3. Slicen mit der echten OrcaSlicer-Engine
    import sys

    slicer_fn = slice_file
    pc_mod = sys.modules.get("backend.app.pc_slicer")
    if pc_mod and hasattr(pc_mod, "slice_file") and pc_mod.slice_file is not slice_file:
        if getattr(slice_file, "_mock_self", None) is None:
            slicer_fn = pc_mod.slice_file

    with tempfile.TemporaryDirectory(prefix="printlab_reslice_") as tmp:
        clean_source = Path(tmp) / "modell.3mf"
        if wants_new_slice and _write_without_gcode(source, clean_source):
            source = clean_source
        result = slicer_fn(
            source=source,
            name=out_name,
            printer_json=printer_json,
            process_json=process_json,
            filament_jsons=filament_jsons,
            arrange=False,
            orient=False,
            plate=plate,
        )

    set_slice_progress(request_id, "Completed", 100)
    logger.info(
        "[Builtin-Slicer] %s erfolgreich geslict (%d s, %.2f g)",
        out_name,
        result.print_time_seconds,
        result.filament_grams,
    )
    return result


def _port_listening(port: int) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(0.3)
    try:
        return sock.connect_ex(("127.0.0.1", port)) == 0
    except OSError:
        return False
    finally:
        sock.close()


def ensure_builtin_slicer_running(ports: tuple[int, ...] = (3001,)) -> None:
    """Startet das integrierte Slicer-Sidecar (`backend.app.pc_slicer:app`) im Hintergrund auf Port 3001."""
    with _server_lock:
        for port in ports:
            if port in _started_ports or _port_listening(port):
                _started_ports.add(port)
                continue
            _started_ports.add(port)

            def _serve(p: int) -> None:
                try:
                    import uvicorn

                    from backend.app.pc_slicer import app as slicer_app

                    cfg = uvicorn.Config(
                        slicer_app,
                        host="127.0.0.1",
                        port=p,
                        log_level="warning",
                        access_log=False,
                    )
                    server = uvicorn.Server(cfg)
                    server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
                    # Die Profilliste schon jetzt einlesen, damit das erste Slice-Fenster nicht darauf wartet.
                    threading.Thread(target=list_bundled_profiles, name="printlab-slicer-profile", daemon=True).start()
                    server.run()
                except Exception as exc:
                    logger.warning("[Builtin-Slicer] Hintergrund-Sidecar auf Port %d beendet: %s", p, exc)
                    _started_ports.discard(p)

            thread = threading.Thread(target=_serve, args=(port,), name=f"printlab-slicer-{port}", daemon=True)
            thread.start()

        # Kurz warten, bis Port 3001 lauscht (max. 1,5 s)
        for _ in range(15):
            if _port_listening(ports[0]):
                break
            time.sleep(0.1)
