"""Werkseinstellungen: PrintLab auf den Auslieferungszustand zurücksetzen, mit Sicherung vorher.

Der Ablauf ist bewusst zweistufig, damit nichts halb passiert:

1. :func:`perform_reset` legt zuerst eine ZIP-Sicherung an (Datenbank und Konfigurationsdateien) und schreibt eine
   Auftragsdatei. Danach werden alle Daten in ``data/reset-<Zeitstempel>/`` **verschoben** — nichts wird gelöscht.
   Anschließend wird das Schema neu angelegt.
2. :func:`apply_pending` läuft beim Start **vor** ``init_db`` und führt einen unterbrochenen Auftrag zu Ende.

Damit ist der Reset umkehrbar: Die Sicherung enthält Datenbank und Einstellungen, die verschobenen Ordner enthalten
Bilder, Archive und Bibliothek. Wer sicher ist, löscht ``reset-<Zeitstempel>`` und die ZIP-Datei von Hand.

Die Datenbank im Sicherungs-ZIP entsteht über die SQLite-Backup-API (T8f-07) — kein rohes Kopieren von
``.db``/``-wal``/``-shm`` bei laufender App. Nach Reset und Rückholung werden Planer und Drucker-Verbindungen
wieder angelassen (T8f-08) — der Betrieb endet nicht still bis zum nächsten Neustart.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import shutil
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

PENDING_FILE = "factory-reset.json"
RESET_PREFIX = "reset-"
RESTORE_PREFIX = "before-restore-"
RESET_NAME_RX = re.compile(r"reset-\d{8}-\d{6}")
# Diese Ordner bleiben stehen: Sicherungen sind die Rettung, Protokolle helfen beim Nachsehen.
KEEP = ("backups", "logs", PENDING_FILE)
CONFIG_DIRS = ("certs",)
SUPPORTED_PREFIX = "sqlite"

_lock = asyncio.Lock()


class FactoryResetError(RuntimeError):
    """Der Reset ist nicht möglich; die Meldung ist für die Oberfläche bestimmt."""


def _keep(name: str) -> bool:
    return name in KEEP or name.startswith(RESET_PREFIX)


def _pending_path(data_dir: Path) -> Path:
    """Auftragsdatei des Resets; der Name ist eine Konstante dieses Moduls."""
    return data_dir / PENDING_FILE  # SEC-PATH-OK: PENDING_FILE ist eine Konstante dieses Moduls


def sqlite_db_path(database_url: str) -> Path:
    """Dateipfad der lokalen Datenbank aus ``sqlite+aiosqlite:///…``."""
    if not database_url.startswith(SUPPORTED_PREFIX):
        raise FactoryResetError(
            "Die Werkseinstellungen setzen eine lokale Datenbank voraus. Bei einer externen Datenbank "
            "(DATABASE_URL) bitte die Datenbank von Hand leeren."
        )
    _, _, raw = database_url.partition(":///")
    if not raw or raw == ":memory:":
        raise FactoryResetError("Die Datenbank liegt nur im Arbeitsspeicher; es gibt nichts zurückzusetzen.")
    return Path(raw)


def preview(data_dir: Path, database_url: str) -> dict[str, Any]:
    """Was würde verschwinden und was bleibt? Ändert nichts."""
    supported = database_url.startswith(SUPPORTED_PREFIX)
    entries = []
    if data_dir.is_dir():
        entries = sorted(
            entry.name for entry in data_dir.iterdir() if not _keep(entry.name) and entry.name != PENDING_FILE
        )
    return {
        "supported": supported,
        "data_dir": str(data_dir),
        "items": entries,
        "kept": ["backups", "logs"],
        "pending": _pending_path(data_dir).is_file(),
    }


def _write_marker(data_dir: Path, target: Path, backup: Path) -> None:
    marker = {
        "requested_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "target": target.name,
        "backup": backup.name,
    }
    _pending_path(data_dir).write_text(json.dumps(marker, indent=2), encoding="utf-8")


def _snapshot_database(db_path: Path, target: Path) -> None:
    """Konsistenter Datenbank-Schnappschuss über die SQLite-Backup-API (T8f-07).

    Statt ``.db``/``-wal``/``-shm`` roh und zu unterschiedlichen Zeitpunkten zu kopieren, während die
    App weiterschreibt, öffnet SQLite die Quelle schreibgeschützt und spiegelt sie in eine in sich
    stimmige Datei. WAL und SHM werden nie mitkopiert.
    """
    src = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    try:
        dst = sqlite3.connect(str(target))
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()


def create_backup(data_dir: Path, db_path: Path) -> Path:
    """Datenbank und Einstellungen in eine ZIP-Datei; Bilder und Archive bleiben in ``reset-…``.

    Erst als ``.<name>.zip.tmp`` schreiben, dann umziehen (T8f-06-Muster): ein Abbruch lässt kein
    halbes Krüppel-ZIP unter dem offiziellen Namen zurück; die Datenbank im ZIP entsteht über die
    SQLite-Backup-API (T8f-07) — ``-wal``/``-shm`` werden nie mitkopiert.
    """
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backups = data_dir / "backups"
    backups.mkdir(parents=True, exist_ok=True)
    target = backups / f"factory-reset-{stamp}.zip"
    tmp_target = backups / f".factory-reset-{stamp}.zip.tmp"
    db_path = Path(db_path)
    try:
        with zipfile.ZipFile(tmp_target, "w", zipfile.ZIP_DEFLATED) as archive:
            # Datenbank als konsistenter Schnappschuss (T8f-07).
            snapshot = backups / f".factory-reset-db-{stamp}.tmp"
            try:
                _snapshot_database(db_path, snapshot)
                archive.write(snapshot, f"db/{db_path.name}")
            finally:
                snapshot.unlink(missing_ok=True)
            for entry in sorted(data_dir.iterdir()):
                if entry.is_dir() or _keep(entry.name) or entry.name == PENDING_FILE:
                    continue
                archive.write(entry, f"config/{entry.name}")
            for folder in CONFIG_DIRS:
                root = data_dir / folder  # SEC-PATH-OK: folder stammt ausschließlich aus der Konstante CONFIG_DIRS
                if not root.is_dir():
                    continue
                for path in sorted(root.rglob("*")):
                    if path.is_file():
                        archive.write(path, f"{folder}/{path.relative_to(root).as_posix()}")
        tmp_target.replace(target)
    except BaseException:
        tmp_target.unlink(missing_ok=True)
        raise
    logger.info("Werkseinstellungen: Sicherung geschrieben (%s)", target.name)
    return target


def apply_pending(data_dir: Path) -> Path | None:
    """Verschiebt alle Daten in den Reset-Ordner. Gibt den Ordner zurück, sonst ``None``."""
    marker_path = _pending_path(data_dir)
    if not marker_path.is_file():
        return None
    try:
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("Werkseinstellungen: Auftragsdatei unlesbar (%s); sie wird entfernt.", exc)
        marker_path.unlink(missing_ok=True)
        return None

    # Die Auftragsdatei liegt im Datenordner und ist damit von außen änderbar. Nur einen Namen in der Form
    # ``reset-JJJJMMTT-HHMMSS`` übernehmen; alles andere würde beim Verschieben aus dem Datenordner herausführen.
    raw_target = str(marker.get("target") or "")
    if not RESET_NAME_RX.fullmatch(raw_target):
        raw_target = f"{RESET_PREFIX}{datetime.now():%Y%m%d-%H%M%S}"
    target = data_dir / raw_target  # SEC-PATH-OK: raw_target ist direkt darüber per RESET_NAME_RX geprüft
    target.mkdir(parents=True, exist_ok=True)
    for entry in data_dir.iterdir():
        if entry in (marker_path, target) or _keep(entry.name) or entry.name.startswith(RESET_PREFIX):
            continue
        destination = target / entry.name
        if destination.exists():
            # Zweiter Anlauf nach einem Abbruch: die frühere Datei gewinnt, die neue bekommt einen Zusatz.
            destination = target / f"{entry.name}.neu"
        shutil.move(str(entry), str(destination))
    (target / "README.txt").write_text(
        "PrintLab wurde auf den Auslieferungszustand zurückgesetzt.\n\n"
        f"Zeitpunkt: {marker.get('requested_at', 'unbekannt')}\n"
        f"Sicherung: backups/{marker.get('backup', '-')}\n\n"
        "Hier liegen die verschobenen Daten (Archive, Bibliothek, Bilder, Einstellungen, Datenbank).\n"
        "Zum Wiederherstellen PrintLab stoppen, die Dateien an ihren Platz zurücklegen und die Sicherung\n"
        "aus dem Ordner backups entpacken.\n"
        "Wenn alles läuft, darf dieser Ordner gelöscht werden.\n",
        encoding="utf-8",
    )
    marker_path.unlink(missing_ok=True)
    logger.info("Werkseinstellungen: Daten nach %s verschoben", target.name)
    return target


def list_archives(data_dir: Path) -> list[dict[str, Any]]:
    """Vorhandene Reset-Ordner, neueste zuerst."""
    if not data_dir.is_dir():
        return []
    archives = []
    for entry in sorted(data_dir.iterdir(), reverse=True):
        if not entry.is_dir() or not RESET_NAME_RX.fullmatch(entry.name):
            continue
        stamp = entry.name.removeprefix(RESET_PREFIX)
        backup = data_dir / "backups" / f"factory-reset-{stamp}.zip"
        archives.append(
            {
                "name": entry.name,
                "modified": datetime.fromtimestamp(entry.stat().st_mtime).astimezone().isoformat(timespec="seconds"),
                "has_database": (entry / "printlab.db").is_file(),
                "backup": backup.name if backup.is_file() else None,
            }
        )
    return archives


def _archive_dir(data_dir: Path, name: str) -> Path:
    if not RESET_NAME_RX.fullmatch(name):
        raise FactoryResetError("Unbekannter Reset-Ordner.")
    target = data_dir / name  # SEC-PATH-OK: name ist direkt darüber per RESET_NAME_RX geprüft
    if not target.is_dir():
        raise FactoryResetError("Diesen Reset-Ordner gibt es nicht mehr.")
    return target


def restore_files(data_dir: Path, name: str) -> dict[str, Any]:
    """Dateien eines Reset-Ordners zurücklegen; der aktuelle Stand wandert nach ``before-restore-…``."""
    target = _archive_dir(data_dir, name)
    safety = data_dir / f"{RESTORE_PREFIX}{datetime.now():%Y%m%d-%H%M%S}"
    safety.mkdir(parents=True, exist_ok=True)

    for entry in list(data_dir.iterdir()):
        if entry in (safety, target) or _keep(entry.name) or entry.name.startswith((RESET_PREFIX, RESTORE_PREFIX)):
            continue
        shutil.move(str(entry), str(safety / entry.name))

    restored = 0
    for entry in target.iterdir():
        if entry.name == "README.txt":
            continue
        destination = data_dir / entry.name
        if destination.exists():
            destination = safety / f"{entry.name}.vorhanden"
        shutil.move(str(entry), str(destination))
        restored += 1
    # Der Hinweiszettel des Resets gehört nicht zurück; ohne ihn ist der Ordner leer und kann weg.
    (target / "README.txt").unlink(missing_ok=True)
    try:
        target.rmdir()
    except OSError:
        pass
    logger.info("Wiederhergestellt: %s Dateien aus %s", restored, name)
    return {"safety": safety.name, "items": restored}


async def resume_core_services() -> bool:
    """Planer und Drucker-Verbindungen nach Reset/Rückholung wieder anlassen (T8f-08).

    ``perform_reset``/``restore`` stoppen beides — bislang lief die App bis zum Neustart halbtot:
    keine Autostart-Warteschlange, keine Drucker-Verbindungen. Hier laufen die Kern-Dienste der
    Startreihenfolge (``lifespan_flow.start_background_services`` / ``setup_mqtt_and_connections``)
    wieder an; übrige Hintergrunddienste können beim nächsten Dienstneustart anlaufen. Fehler sind
    kein Abbruch des Resets — das Protokoll trägt den Grund, die Antwort meldet den Zustand.
    """

    def _scheduler_stopped() -> bool:
        from backend.app.services.print_scheduler import scheduler as print_scheduler

        return not getattr(print_scheduler, "_running", False)

    restarted = False
    try:
        from backend.app.core.database import async_session
        from backend.app.services.printer_manager import init_printer_connections

        if _scheduler_stopped():
            from backend.app.services.print_scheduler import scheduler as print_scheduler

            # Wie der App-Start: Planer-Loop als Hintergrund-Task auf dem laufenden Loop.
            asyncio.get_running_loop().create_task(print_scheduler.run(), name="print-scheduler-resumed")
            restarted = True
        async with async_session() as db:
            await init_printer_connections(db)
    except Exception as exc:  # noqa: BLE001 - Anlassen ist Best-Müh, der Reset darf nicht scheitern
        logger.warning("Werkseinstellungen: Kern-Dienste nicht wieder angelassen (%s)", exc, exc_info=True)
    else:
        if restarted:
            logger.info("Werkseinstellungen: Druckplaner und Drucker-Verbindungen laufen wieder")
    return restarted


async def restore(data_dir: Path, name: str) -> dict[str, Any]:
    """Reset rückgängig machen. Der aktuelle Stand bleibt in ``before-restore-…`` erhalten."""
    _archive_dir(data_dir, name)
    async with _lock:
        from backend.app.services.print_scheduler import scheduler as print_scheduler
        from backend.app.services.printer_manager import printer_manager

        print_scheduler.stop()
        printer_manager.disconnect_all()

        from backend.app.core import database as database_module

        await database_module.engine.dispose()
        result = await asyncio.to_thread(restore_files, data_dir, name)
        await database_module.init_db()
        restarted = await resume_core_services()
        return {
            "ok": True,
            "restored": name,
            **result,
            "restarted_core_services": restarted,
            "message": "Der Stand wurde zurückgeholt. Die Seite neu laden — Planer und Drucker wurden wieder gestartet.",
        }


async def perform_reset(data_dir: Path, database_url: str) -> dict[str, Any]:
    """Sichern, verschieben, Schema neu anlegen. Wirft :class:`FactoryResetError`, wenn es nicht geht."""
    db_path = sqlite_db_path(database_url)
    async with _lock:
        backup = await asyncio.to_thread(create_backup, data_dir, db_path)
        stamp = backup.stem.removeprefix("factory-reset-")
        target = data_dir / f"{RESET_PREFIX}{stamp}"
        _write_marker(data_dir, target, backup)

        # Schreibzugriffe anhalten, Verbindungen schließen, dann die Datei verschieben (Windows sperrt sie sonst).
        from backend.app.services.print_scheduler import scheduler as print_scheduler
        from backend.app.services.printer_manager import printer_manager

        print_scheduler.stop()
        printer_manager.disconnect_all()

        from backend.app.core import database as database_module

        await database_module.engine.dispose()
        moved_to = await asyncio.to_thread(apply_pending, data_dir)
        await database_module.init_db()

        restarted = await resume_core_services()
        return {
            "ok": True,
            "backup": f"backups/{backup.name}",
            "moved_to": moved_to.name if moved_to else None,
            "restarted_core_services": restarted,
            "message": "PrintLab wurde zurückgesetzt. Die Seite neu laden — die Einrichtung beginnt von vorn; "
            "Planer und Drucker-Verbindungen laufen wieder.",
        }
