"""Backup-Integritätsprüfung: prüft ZIP-CRC und SQLite ``PRAGMA integrity_check`` (ohne Entpacken ins Produktivverzeichnis)."""

from __future__ import annotations

import logging
import os
import sqlite3
import tempfile
import zipfile
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

MAX_DB_ENTRY_BYTES = 512 * 1024 * 1024  # 512 MB Schutz gegen ZIP-Bomben


def verify_backup_zip(zip_path: Path) -> dict[str, Any]:
    """Prüft ZIP-Integrität und jede enthaltene SQLite-Datenbank per ``PRAGMA integrity_check``."""
    if not zip_path.is_file():
        raise FileNotFoundError(f"Sicherungsdatei nicht gefunden: {zip_path.name}")

    result: dict[str, Any] = {
        "ok": False,
        "filename": zip_path.name,
        "zip_valid": False,
        "entries_count": 0,
        "db_checked": [],
        "db_integrity": {},
        "error": None,
    }

    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            names = zf.namelist()
            result["entries_count"] = len(names)
            bad_member = zf.testzip()
            if bad_member is not None:
                result["error"] = f"Korrupter ZIP-Eintrag: {bad_member}"
                return result
            result["zip_valid"] = True

            db_members = [
                info
                for info in zf.infolist()
                if not info.is_dir()
                and not info.filename.startswith(("/", "\\"))
                and ".." not in Path(info.filename).parts
                and info.filename.lower().endswith((".db", ".sqlite", ".sqlite3"))
            ]

            for info in db_members:
                if info.file_size > MAX_DB_ENTRY_BYTES:
                    result["error"] = f"Datenbank {info.filename} überschreitet das Prüf-Limit."
                    return result
                fd, tmp_name = tempfile.mkstemp(prefix="printlab_verify_", suffix=".db")
                tmp_path = Path(tmp_name)
                try:
                    os.close(fd)
                    with zf.open(info, "r") as src, tmp_path.open("wb") as dst:
                        while True:
                            chunk = src.read(1024 * 1024)
                            if not chunk:
                                break
                            dst.write(chunk)
                    con = sqlite3.connect(str(tmp_path), timeout=10.0)
                    try:
                        rows = con.execute("PRAGMA integrity_check").fetchall()
                    finally:
                        con.close()
                    verdict = str(rows[0][0]) if rows else "error"
                    result["db_checked"].append(info.filename)
                    result["db_integrity"][info.filename] = verdict
                    if verdict.lower() != "ok":
                        result["error"] = f"SQLite-Integritätsfehler in {info.filename}: {verdict}"
                        return result
                finally:
                    tmp_path.unlink(missing_ok=True)
    except (zipfile.BadZipFile, OSError, sqlite3.DatabaseError) as exc:
        result["error"] = str(exc)[:240]
        return result

    result["ok"] = True
    return result
