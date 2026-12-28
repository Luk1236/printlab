"""Ziel der täglichen Sicherung nach außen: USB-Stick, Festplatte oder NAS, in der Oberfläche gewählt.

Zur Wahl steht nur, was eingehängt ist, auf einem anderen Datenträger als die Daten liegt und beschreibbar ist. Der
Unterordner entsteht einmal bei der Wahl. Später legt ihn niemand mehr an, damit bei nicht eingestecktem Stick nichts auf
der SD-Karte landet. ``PRINTLAB_BACKUP_TARGET`` aus ``~/.config/printlab.env`` hat Vorrang.

Nur Standardbibliothek: ``werkzeuge/sicherung_extern.py`` und ``abnahme.py`` laufen ohne die App.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess  # nosec B404
import sys
from pathlib import Path
from typing import Any

FILE_NAME = "external_backup.json"
FOLDER = "printlab-sicherung"
ENV_KEY = "PRINTLAB_BACKUP_TARGET"
MOUNTS = Path("/proc/mounts")
_ROOTS = ("/media/", "/mnt/", "/run/media/")
_VIRTUAL = {"autofs", "tmpfs", "overlay", "proc", "sysfs"}
_SCRIPT = Path(__file__).resolve().parents[3] / "werkzeuge" / "sicherung_extern.py"
_RUN_SECONDS = 600


class BackupTargetError(ValueError):
    """Ungültige Wahl; die Meldung darf der Benutzer lesen."""


def target(data_dir: Path | str, environ: dict[str, str] | None = None) -> tuple[str, str | None]:
    """Wirksames Ziel und woher es kommt: ``env``, ``app`` oder ``None`` (nichts eingestellt)."""
    value = str((os.environ if environ is None else environ).get(ENV_KEY, "")).strip()
    if value:
        return value, "env"
    try:
        saved = json.loads(Path(data_dir).joinpath(FILE_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = None
    value = saved.get("target") if isinstance(saved, dict) else None
    return (value, "app") if isinstance(value, str) and value.strip() else ("", None)


def _device(path: Path | str) -> int | None:
    try:
        return os.stat(path).st_dev
    except OSError:
        return None


def drives(data_dir: Path | str) -> list[dict[str, Any]]:
    """Eingehängte, beschreibbare Datenträger außer dem, auf dem die Daten liegen."""
    try:
        lines = MOUNTS.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    own = _device(data_dir)
    found: dict[str, dict[str, Any]] = {}
    for line in lines:
        parts = line.split()
        if len(parts) < 3 or parts[2] in _VIRTUAL:
            continue
        # Leerzeichen und Ähnliches stehen dort oktal, z. B. „\\040“
        path = re.sub(r"\\([0-7]{3})", lambda match: chr(int(match.group(1), 8)), parts[1])
        device = _device(path) if path.startswith(_ROOTS) else None
        if device is None or device == own or not os.access(path, os.W_OK):
            continue
        try:
            usage = shutil.disk_usage(path)
        except OSError:
            continue
        found[path] = {"path": path, "free_bytes": usage.free, "total_bytes": usage.total}
    return [found[path] for path in sorted(found)]


def choose(data_dir: Path | str, drive: str | None) -> None:
    """Einen der gefundenen Datenträger als Ziel speichern; ``None`` schaltet die Sicherung nach außen ab."""
    if target(data_dir)[1] == "env":
        raise BackupTargetError(f"Das Ziel ist in ~/.config/printlab.env ({ENV_KEY}) fest eingetragen.")
    path = Path(data_dir).joinpath(FILE_NAME)  # SEC-PATH-OK: feste Namenskonstante
    if drive is None:
        path.unlink(missing_ok=True)
        return
    known = next((entry["path"] for entry in drives(data_dir) if entry["path"] == drive), None)
    if known is None:
        raise BackupTargetError("Dieser Datenträger ist nicht eingehängt oder nicht beschreibbar.")
    folder = Path(known) / FOLDER  # SEC-PATH-OK: "known" stammt aus drives(), FOLDER ist fest
    try:
        folder.mkdir(exist_ok=True)
    except OSError as exc:
        raise BackupTargetError(f"Der Ordner {folder} ließ sich nicht anlegen: {exc}") from exc
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps({"target": str(folder)}, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def status(data_dir: Path | str) -> dict[str, Any]:
    from backend.app.services import pi_health

    path, source = target(data_dir)
    return {
        "target": path or None,
        "source": source,
        "reachable": bool(path) and Path(path).is_dir(),
        "drives": drives(data_dir),
        "last": pi_health.external_backup_status(data_dir),
    }


def run(data_dir: Path | str) -> dict[str, Any]:
    """Jetzt sichern, mit demselben Skript wie der Tages-Timer (es prüft die Kopie und meldet Fehler)."""
    if not target(data_dir)[0]:
        raise BackupTargetError("Es ist noch kein Sicherungsziel gewählt.")
    try:
        subprocess.run(  # nosec B603  # noqa: S603
            [sys.executable, str(_SCRIPT)],
            env={**os.environ, "DATA_DIR": str(data_dir)},
            capture_output=True,
            timeout=_RUN_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise BackupTargetError(f"Die Sicherung lief nicht durch: {type(exc).__name__}") from exc
    return status(data_dir)
