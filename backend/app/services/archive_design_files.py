"""Design- und Quell-Dateien (Source-3MF & F3D) für Druckarchive (P2).

Aus ``backend/app/api/routes/archives.py`` ausgelagert, damit der Router unter
seinem Zeilenbudget bleibt. Pfadauflösung und Dateisystem-Operationen liegen
hier gebündelt.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import HTTPException

from backend.app.models.archive import PrintArchive
from backend.app.utils.archive_paths import f3d_target
from backend.app.utils.safe_path import safe_join_under


def resolve_source_3mf_path(archive: PrintArchive, source_filename: str, base_dir: Path) -> Path:
    """Resolve where to write a source 3MF for ``archive``.

    Normal archives nest the source under ``<archive_file_dir>/source/``.
    Fallback archives with ``file_path == ""`` land under
    ``<base_dir>/archive/no_source/<archive_id>/`` instead of escaping to
    ``base_dir.parent``.
    """
    if archive.file_path:
        raw_archive_path = Path(archive.file_path)
        if raw_archive_path.is_absolute() or str(archive.file_path).startswith(("/", "\\")):
            raise HTTPException(
                500,
                f"Archive {archive.id} resolves to a path outside the data directory; cannot attach source.",
            )
        archive_file = (
            base_dir / archive.file_path
        )  # SEC-PATH-OK: absolute paths rejected above and source_dir.resolve().relative_to(base_dir.resolve()) checked below
        source_dir = archive_file.parent / "source"
    else:
        source_dir = base_dir / "archive" / "no_source" / str(archive.id)

    try:
        source_dir.resolve().relative_to(base_dir.resolve())
    except ValueError as exc:
        raise HTTPException(
            500,
            f"Archive {archive.id} resolves to a path outside the data directory; cannot attach source.",
        ) from exc

    source_dir.mkdir(parents=True, exist_ok=True)
    return (
        source_dir / source_filename
    )  # SEC-PATH-OK: callers pass basename-stripped filename; source_dir resolve+relative_to checked above


def _resolve_existing_attachment(archive: PrintArchive, attr: str, label: str, base_dir: Path) -> Path:
    rel_path = getattr(archive, attr, None)
    if not rel_path:
        raise HTTPException(404, f"No {label} attached to this archive")
    full_path = safe_join_under(base_dir, str(rel_path))
    if not full_path.exists():
        raise HTTPException(404, f"{label.capitalize()} file not found on disk")
    return full_path


def _delete_attachment(archive: PrintArchive, attr: str, label: str, base_dir: Path) -> None:
    rel_path = getattr(archive, attr, None)
    if not rel_path:
        raise HTTPException(404, f"No {label} attached to this archive")
    full_path = safe_join_under(base_dir, str(rel_path))
    if full_path.exists():
        full_path.unlink()
    setattr(archive, attr, None)


def save_source_3mf_file(archive: PrintArchive, safe_filename: str, content: bytes, base_dir: Path) -> Path:
    """Speichert eine Source-3MF-Datei und entfernt ggf. die Vorgängerdatei."""
    source_path = resolve_source_3mf_path(archive, safe_filename, base_dir)
    if archive.source_3mf_path:
        old_source_path = safe_join_under(base_dir, str(archive.source_3mf_path))
        if old_source_path.exists():
            old_source_path.unlink()
    source_path.write_bytes(content)
    try:
        rel_path = source_path.relative_to(base_dir)
    except ValueError:
        rel_path = source_path.resolve().relative_to(base_dir.resolve())
    archive.source_3mf_path = rel_path.as_posix()
    return source_path


def resolve_existing_source_3mf_path(archive: PrintArchive, base_dir: Path) -> Path:
    """Prüft und liefert den vorhandenen Source-3MF-Pfad oder wirft HTTP 404."""
    return _resolve_existing_attachment(archive, "source_3mf_path", "source 3MF", base_dir)


def delete_source_3mf_file(archive: PrintArchive, base_dir: Path) -> None:
    """Löscht eine angehängte Source-3MF-Datei von der Platte."""
    _delete_attachment(archive, "source_3mf_path", "source 3MF", base_dir)


def save_f3d_file(archive: PrintArchive, safe_filename: str, content: bytes, base_dir: Path) -> Path:
    """Speichert eine hochgeladene ``.f3d``-Datei für das Archiv und entfernt eine Vorgängerdatei."""
    f3d_path = f3d_target(archive, safe_filename)
    f3d_path.parent.mkdir(parents=True, exist_ok=True)

    if archive.f3d_path:
        old_f3d_path = safe_join_under(base_dir, str(archive.f3d_path))
        if old_f3d_path.exists():
            old_f3d_path.unlink()

    f3d_path.write_bytes(content)
    archive.f3d_path = f3d_path.relative_to(base_dir.resolve()).as_posix()
    return f3d_path


def resolve_existing_f3d_path(archive: PrintArchive, base_dir: Path) -> Path:
    """Prüft und liefert den vorhandenen F3D-Pfad eines Archivs oder wirft HTTP 404."""
    return _resolve_existing_attachment(archive, "f3d_path", "F3D file", base_dir)


def delete_f3d_file(archive: PrintArchive, base_dir: Path) -> None:
    """Löscht eine angehängte F3D-Datei von der Platte und leert ``archive.f3d_path``."""
    _delete_attachment(archive, "f3d_path", "F3D file", base_dir)
