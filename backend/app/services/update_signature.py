"""Signaturprüfung für Updates: nur Tags, die mit einem bekannten Schlüssel signiert sind, werden eingespielt.

Der Updater holt einen Release-Tag von GitHub und setzt den Programmordner darauf. Ohne Prüfung genügt die Übernahme des
GitHub-Kontos, um Code auf dem Pi auszuführen. Mit dieser Prüfung muss ein Tag zusätzlich mit einem SSH-Schlüssel
signiert sein, dessen öffentlicher Teil in der Datei ``update_allowed_signers`` **auf dem Pi** steht (Format von
``ssh-keygen``: ``name namespaces="git" ssh-ed25519 AAAA...``). Die Datei liegt bewusst nicht im Repo und nicht bei
GitHub: ein Angreifer mit GitHub-Zugang kann dort eigene Schlüssel eintragen und „Verified" bekommen, aber nicht diese
Datei ändern.

Ist die Datei da, wird erzwungen (kein Tag ohne gültige Signatur, auch kein Branch). Fehlt sie, bleibt das Verhalten wie
bisher; die Oberfläche weist darauf hin. Geprüft wird lokal mit ``git verify-tag`` und ``ssh-keygen``.
"""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any

SIGNERS_NAME = "update_allowed_signers"
ENV_SIGNERS = "PRINTLAB_UPDATE_SIGNERS"
TAG_RX = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,100}")
KEY_LINE_RX = re.compile(
    r"^\S+(\s+\S+=\S+)*\s+(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp\d+|sk-ssh-ed25519@openssh\.com)\s+\S+"
)


def is_safe_ref_name(ref: str) -> bool:
    """Ein Tag-Name, der git nie als Option oder Pfad lesen kann (gilt auch ohne Signaturprüfung)."""
    return bool(TAG_RX.fullmatch(ref)) and ".." not in ref and not ref.endswith((".", "/", ".lock"))


def signers_file(data_dir: Path | str) -> Path | None:
    """Pfad der Datei mit den erlaubten Schlüsseln, wenn eine eingerichtet ist (Umgebungsvariable hat Vorrang)."""
    override = os.environ.get(ENV_SIGNERS, "").strip()
    path = Path(override) if override else Path(data_dir).joinpath(SIGNERS_NAME)  # SEC-PATH-OK: feste Konstante
    return path if path.is_file() else None


def _valid_key_lines(path: Path) -> list[str]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    return [
        line.strip()
        for line in lines
        if line.strip() and not line.lstrip().startswith("#") and KEY_LINE_RX.match(line.strip())
    ]


def has_valid_key(path: Path) -> bool:
    return bool(_valid_key_lines(path))


@contextmanager
def _lf_normalized_signers(signers: Path):
    """Normalisiert Windows-CRLF in temporäre LF-Datei, damit ``ssh-keygen`` unter Linux nicht scheitert."""
    raw = signers.read_bytes()
    if b"\r" not in raw:
        yield signers
        return
    clean = raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    if clean and not clean.endswith(b"\n"):
        clean += b"\n"
    fd, tmp_name = tempfile.mkstemp(prefix="printlab_signers_", suffix=".txt")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(clean)
        try:
            os.chmod(tmp_path, 0o600)
        except OSError:
            pass
        yield tmp_path
    finally:
        tmp_path.unlink(missing_ok=True)


def policy(data_dir: Path | str) -> dict:
    """Zustand für Update-Prüfung und Oberfläche: ``enforced`` und ``reason`` (nur wenn nicht nutzbar)."""
    path = signers_file(data_dir)
    if path is None:
        return {"enforced": False, "reason": None}
    if not has_valid_key(path):
        return {"enforced": True, "reason": "Die Datei mit den erlaubten Schlüsseln enthält keinen gültigen Schlüssel."}
    return {"enforced": True, "reason": None}


async def verify_tag(git_path: str, app_dir: Path, tag: str, signers: Path) -> tuple[bool, str]:
    """True, wenn ``tag`` ein Tag mit gültiger Signatur eines erlaubten Schlüssels ist. Schlägt immer zu (fail-closed)."""
    if not is_safe_ref_name(tag):
        return False, "Ungültiger Tag-Name."
    if not has_valid_key(signers):
        return False, "Die Datei mit den erlaubten Schlüsseln enthält keinen gültigen Schlüssel."
    if shutil.which("ssh-keygen") is None:
        return False, "ssh-keygen fehlt (Paket openssh-client); die Signatur kann nicht geprüft werden."
    with _lf_normalized_signers(signers) as eff_signers:
        process = await asyncio.create_subprocess_exec(
            git_path,
            "-c",
            f"safe.directory={app_dir}",
            "-c",
            "gpg.format=ssh",
            "-c",
            f"gpg.ssh.allowedSignersFile={eff_signers}",
            "verify-tag",
            f"refs/tags/{tag}",
            cwd=str(app_dir),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            _stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=30)
        except TimeoutError:
            process.kill()
            return False, "Die Signaturprüfung hat zu lange gedauert."
    if process.returncode != 0:
        lines = [ln.strip() for ln in (stderr or b"").decode(errors="replace").splitlines() if ln.strip()]
        detail = " | ".join(lines[-2:])[:240] if lines else "keine Signatur"
        return False, f"Der Tag {tag} ist nicht gültig signiert ({detail})."
    return True, ""


async def diagnose_signature(
    git_path: str | None,
    app_dir: Path,
    data_dir: Path | str,
    tag: str | None = None,
) -> dict[str, Any]:
    """Liefert eine detaillierte Diagnose der Update-Signaturprüfung für die Einstellungen."""
    pol = policy(data_dir)
    path = signers_file(data_dir)
    has_crlf = False
    key_count = 0
    if path is not None:
        try:
            has_crlf = b"\r" in path.read_bytes()
        except OSError:
            has_crlf = False
        key_count = len(_valid_key_lines(path))

    tag_valid: bool | None = None
    detail = pol.get("reason") or ""
    if tag and path is not None and git_path and has_valid_key(path):
        tag_valid, err = await verify_tag(git_path, app_dir, tag, path)
        if not tag_valid:
            detail = err

    return {
        "enforced": bool(pol["enforced"]),
        "signers_path": str(path) if path else None,
        "has_valid_key": bool(path and key_count > 0),
        "key_count": key_count,
        "has_crlf": has_crlf,
        "ssh_keygen_available": shutil.which("ssh-keygen") is not None,
        "git_available": bool(git_path),
        "tag_checked": tag,
        "tag_valid": tag_valid,
        "detail": detail or None,
    }
