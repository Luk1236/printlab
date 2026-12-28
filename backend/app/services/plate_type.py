"""Druckplatte der Datei gegen die eingelegte Platte halten und das Neu-Slicen vorbereiten.

Der Drucker sagt nur, *dass* die Platte nicht zur Datei passt (``print_error`` 0300-8011 / 0500-8051). Welche Platte
wirklich liegt, meldet er nicht. PrintLab merkt sich deshalb je Drucker die zuletzt benutzte Platte
(``Printer.loaded_bed_type``): nach einem fertigen Druck die der Datei, sonst die, die der Benutzer angibt. Das ist ein
Hinweis und keine Messung - wer die Platte danach wechselt, weiß es besser.

Neu slicen geht auf zwei Wegen:

* ``direct`` - das Slice-Ergebnis trägt die Anfrage, mit der es entstand (``slice_request``), und die Quelle ist noch
  da. Dieselbe Anfrage mit anderer Platte genügt.
* ``dialog`` - die Quelle ist da, die Einstellungen sind aber unbekannt (älteres Ergebnis, Slicen im Browser, Datei aus
  Bambu Studio mit Modell). Dann öffnet die Oberfläche das Slice-Fenster mit vorgewählter Platte.
"""

from __future__ import annotations

import asyncio
import logging
import zipfile
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import settings
from backend.app.models.archive import PrintArchive
from backend.app.models.library import LibraryFile
from backend.app.models.printer import Printer

logger = logging.getLogger(__name__)

# Die zwei ``print_error``-Codes für „Platte passt nicht zur G-Code-Datei“.
PLATE_MISMATCH_CODES = frozenset({"03008011", "05008051"})

# Die Werte, die Bambu Studio und OrcaSlicer als ``curr_bed_type`` annehmen; dieselben wie im Slice-Fenster.
BED_TYPES = (
    "Cool Plate",
    "Cool Plate (SuperTack)",
    "Engineering Plate",
    "High Temp Plate",
    "Textured PEI Plate",
    "Smooth PEI Plate",
)

_ALIASES = {
    "pc plate": "Cool Plate",
    "supertack plate": "Cool Plate (SuperTack)",
    "bambu cool plate supertack": "Cool Plate (SuperTack)",
    "pei plate": "Textured PEI Plate",
}
_BY_LOWER = {name.lower(): name for name in BED_TYPES} | _ALIASES

# Der Slicer kennt für beide nur „High Temp Plate“; so steht es danach auch in der Datei.
_SAME_PLATE = {"Smooth PEI Plate": "High Temp Plate"}

SLICE_REQUEST_KEY = "slice_request"


def normalize_bed_type(value: object) -> str | None:
    """Die einheitliche Schreibweise einer Platte, ``None`` für unbekannte Werte (auch ``Default Plate``)."""
    if not isinstance(value, str):
        return None
    return _BY_LOWER.get(value.strip().lower())


def plates_differ(left: object, right: object) -> bool:
    """Nur wahr, wenn beide Platten bekannt und verschieden sind. Unbekannt ist kein Widerspruch."""
    a, b = normalize_bed_type(left), normalize_bed_type(right)
    return a is not None and b is not None and _SAME_PLATE.get(a, a) != _SAME_PLATE.get(b, b)


def is_plate_mismatch(full_code: str | None) -> bool:
    return (full_code or "").strip().upper() in PLATE_MISMATCH_CODES


def slice_request_metadata(request) -> dict:
    """Was ein Slice-Ergebnis über seine Entstehung mitbekommt: nur Profilverweise und Änderungen, keine Geheimnisse."""
    if request is None:
        return {}
    return {SLICE_REQUEST_KEY: request.model_dump(mode="json", exclude_none=True, exclude_defaults=True)}


def _has_model(path: Path) -> bool:
    """Ob sich aus der Datei neu slicen lässt. Eine reine G-Code-3MF hat keine Geometrie."""
    name = path.name.lower()
    if name.endswith(".stl"):
        return path.is_file()
    if not name.endswith(".3mf") or not path.is_file():
        return False
    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            if any(n.startswith("3D/Objects/") and n.endswith(".model") for n in names):
                return True
            if "3D/3dmodel.model" not in names:
                return False
            # Stückweise lesen: das Modell kann sehr groß sein, gebraucht wird nur die Antwort auf „steht ein Netz drin“.
            # Punkte stehen vor den Dreiecken; bei großen Netzen kommen diese erst nach der Lesegrenze.
            with zf.open("3D/3dmodel.model") as fh:
                tail = b""
                for _ in range(64):
                    chunk = fh.read(65536)
                    if not chunk:
                        return False
                    if b"<vertex " in tail + chunk or b"<triangle " in tail + chunk:
                        return True
                    tail = chunk[-16:]
                return False
    except (OSError, zipfile.BadZipFile, KeyError):
        return False


async def _library_file(db: AsyncSession, file_id: object) -> LibraryFile | None:
    if not isinstance(file_id, int):
        return None
    return (await db.execute(LibraryFile.active().where(LibraryFile.id == file_id))).scalar_one_or_none()


async def _archive(db: AsyncSession, archive_id: object) -> PrintArchive | None:
    if not isinstance(archive_id, int):
        return None
    archive = await db.get(PrintArchive, archive_id)
    return archive if archive is not None and archive.deleted_at is None else None


def _path(relative: str | None) -> Path | None:
    if not relative:
        return None
    # Externe Bibliotheksordner stehen mit vollem Pfad in der Datenbank; ``/`` lässt den unverändert.
    return Path(settings.base_dir) / relative  # SEC-PATH-OK: Pfad aus der eigenen Datenbank, nie aus der Anfrage


async def _usable(path: Path | None) -> bool:
    return path is not None and await asyncio.to_thread(_has_model, path)


def _library_source(lib: LibraryFile) -> dict:
    return {"kind": "libraryFile", "id": lib.id, "filename": lib.filename}


def _archive_source(archive: PrintArchive) -> dict:
    return {"kind": "archive", "id": archive.id, "filename": archive.filename}


def _saved_request(metadata: dict) -> dict | None:
    """Die gespeicherte Anfrage, wenn sie sich mit anderer Platte wiederholen lässt.

    Beim Slicen mit den Einstellungen aus der Datei kommt die Plattenwahl nie beim Slicer an; ein zweiter Lauf ergäbe
    wieder die alte Platte. Solche Ergebnisse gehen über das Slice-Fenster.
    """
    saved = metadata.get(SLICE_REQUEST_KEY)
    if not isinstance(saved, dict) or saved.get("use_embedded_settings") or metadata.get("used_embedded_settings"):
        return None
    # Eine eigene Platte bringt ihren Grundtyp mit und würde die neue Wahl überstimmen.
    saved = {key: value for key, value in saved.items() if key != "build_plate_id"}
    # Die Platte kann auch als einzelne Profiländerung drinstehen und würde die neue Wahl sonst überstimmen.
    overrides = saved.get("process_overrides")
    if isinstance(overrides, dict) and "curr_bed_type" in overrides:
        saved = {**saved, "process_overrides": {k: v for k, v in overrides.items() if k != "curr_bed_type"}}
    return saved


async def find_reslice(
    db: AsyncSession,
    *,
    archive: PrintArchive | None = None,
    library_file: LibraryFile | None = None,
    can_use_library=lambda _row: True,
    can_use_archive=lambda _row: True,
) -> dict:
    """Woraus sich dieser Auftrag neu slicen lässt: ``{"mode", "source", "request"}``.

    Die beiden Prüfungen entscheiden, ob der Aufrufer eine Quelle überhaupt sehen darf; was er nicht sehen darf, wird
    behandelt wie nicht vorhanden.
    """
    if archive is not None:
        metadata = archive.extra_data or {}
        origin = await _archive(db, metadata.get("sliced_from_archive_id"))
        if origin is not None and origin.id != archive.id and can_use_archive(origin):
            if await _usable(_path(origin.source_3mf_path or origin.file_path)):
                request = _saved_request(metadata)
                return {
                    "mode": "direct" if request else "dialog",
                    "source": _archive_source(origin),
                    "request": request,
                }
        if library_file is None:
            library_file = await _library_file(db, archive.library_file_id)
            if library_file is not None and not can_use_library(library_file):
                library_file = None

    if library_file is not None:
        metadata = library_file.file_metadata or {}
        origin_file = await _library_file(db, metadata.get("sliced_from_library_file_id"))
        if origin_file is not None and can_use_library(origin_file) and await _usable(_path(origin_file.file_path)):
            request = _saved_request(metadata)
            return {
                "mode": "direct" if request else "dialog",
                "source": _library_source(origin_file),
                "request": request,
            }
        if await _usable(_path(library_file.file_path)):
            return {"mode": "dialog", "source": _library_source(library_file), "request": None}

    if archive is not None and await _usable(_path(archive.source_3mf_path or archive.file_path)):
        return {"mode": "dialog", "source": _archive_source(archive), "request": None}
    return {"mode": "none", "source": None, "request": None}


async def active_archive(db: AsyncSession, printer_id: int, state) -> PrintArchive | None:
    """Das Archiv des laufenden Drucks: über die Auftragsnummer, sonst das neueste „druckt gerade“ dieses Druckers."""
    base = select(PrintArchive).where(PrintArchive.printer_id == printer_id, PrintArchive.deleted_at.is_(None))
    subtask_id = getattr(state, "subtask_id", None)
    if subtask_id:
        found = await db.scalar(
            base.where(PrintArchive.subtask_id == subtask_id).order_by(PrintArchive.created_at.desc()).limit(1)
        )
        if found is not None:
            return found
    return await db.scalar(
        base.where(PrintArchive.status == "printing").order_by(PrintArchive.created_at.desc()).limit(1)
    )


async def file_bed_type(relative_path: str | None, plate_id: int | None, fallback: object) -> str | None:
    """Platte, für die geslicet wurde. Bei mehreren Druckplatten in einer Datei zählt die gedruckte, nicht die erste."""
    from backend.app.utils.threemf_tools import extract_bed_type_from_3mf

    path = _path(relative_path)
    if plate_id is not None and path is not None and path.name.lower().endswith(".3mf") and path.is_file():
        try:
            found = normalize_bed_type(await asyncio.to_thread(extract_bed_type_from_3mf, path, plate_id))
        except Exception as exc:  # beschädigte Datei: der Wert aus der Datenbank reicht
            logger.debug("Could not read the plate type of %s: %s", path, exc)
            found = None
        if found:
            return found
    return normalize_bed_type(fallback)


async def archive_bed_type(archive: PrintArchive, plate_id: int | None = None) -> str | None:
    return await file_bed_type(archive.file_path, plate_id or archive.plate_id, archive.bed_type)


async def set_loaded_bed_type(db: AsyncSession, printer_id: int, bed_type: str | None) -> bool:
    """Merkt sich die Platte am Drucker. ``False``, wenn es den Drucker nicht gibt."""
    printer = await db.get(Printer, printer_id)
    if printer is None:
        return False
    if printer.loaded_bed_type != bed_type:
        printer.loaded_bed_type = bed_type
        await db.commit()
    return True


async def note_print_finished(session_factory, printer_id: int, archive_id: int | None, status: str) -> None:
    """Nach einem fertigen Druck liegt die Platte der Datei im Drucker. Andere Enden sagen darüber nichts aus."""
    if status != "completed" or not archive_id:
        return
    try:
        async with session_factory() as db:
            archive = await _archive(db, archive_id)
            bed_type = await archive_bed_type(archive) if archive is not None else None
            if bed_type:
                from backend.app.services.build_plates import forget_if_different

                await set_loaded_bed_type(db, printer_id, bed_type)
                forget_if_different(printer_id, bed_type)
    except Exception as exc:  # reine Merkhilfe, darf den Abschluss nie stören
        logger.warning("Could not remember the build plate of printer %s: %s", printer_id, exc)


# Zusatz zur Störungsmeldung, in denselben Sprachen wie die übrigen Meldungstexte (notification_texts).
_HINTS: dict[str, tuple[str, str]] = {
    "en": (
        "The file was sliced for: {plate}.",
        "Fit that plate, or open the fault in PrintLab and slice again for the plate in the printer.",
    ),
    "de": (
        "Die Datei wurde geslicet für: {plate}.",
        "Lege diese Platte ein, oder öffne den Fehler in PrintLab und slice neu für die eingelegte Platte.",
    ),
    "es": (
        "El archivo se laminó para: {plate}.",
        "Coloca esa placa o abre el error en PrintLab y lamina de nuevo para la placa colocada.",
    ),
    "fr": (
        "Le fichier a été tranché pour : {plate}.",
        "Installez ce plateau ou ouvrez l'erreur dans PrintLab et tranchez à nouveau pour le plateau en place.",
    ),
    "it": (
        "Il file è stato elaborato per: {plate}.",
        "Monta quel piatto oppure apri l'errore in PrintLab ed elabora di nuovo per il piatto inserito.",
    ),
    "ja": (
        "このファイルのスライス対象プレート: {plate}。",
        "そのプレートを取り付けるか、PrintLabでエラーを開き、取り付け済みのプレート用に再スライスしてください。",
    ),
    "zh-CN": (
        "该文件是为以下打印板切片的：{plate}。",
        "请装上该打印板，或在 PrintLab 中打开此故障，为已装的打印板重新切片。",
    ),
}


def mismatch_hint(bed_type: str | None, language: str | None) -> str:
    sliced_for, advice = _HINTS.get(language or "en", _HINTS["en"])
    return f"{sliced_for.format(plate=bed_type)} {advice}" if bed_type else advice


async def note_mismatch(db: AsyncSession, printer_id: int, state, language: str | None) -> str:
    """Der Drucker lehnt die Platte ab: falsche Merkhilfe löschen und den Zusatztext der Meldung liefern."""
    from backend.app.services.printer_manager import resolve_plate_id

    archive = await active_archive(db, printer_id, state)
    bed_type = await archive_bed_type(archive, resolve_plate_id(state)) if archive is not None else None
    printer = await db.get(Printer, printer_id)
    remembered = normalize_bed_type(printer.loaded_bed_type) if printer is not None else None
    if bed_type and remembered and not plates_differ(remembered, bed_type):
        await set_loaded_bed_type(db, printer_id, None)
    return mismatch_hint(bed_type, language)
