"""Sichert die pip-audit-Ausnahme für CVE-2026-137940 ab.

Pillow bis 13.0.0 kann bei ``ImageMath``-Division/Modulo abstürzen, eine korrigierte Version gibt es noch nicht.
Die Ausnahme in ``ci.yml`` und ``security.yml`` gilt nur, solange PrintLab ``ImageMath`` nicht benutzt.
"""

from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[2] / "app"


def test_backend_does_not_use_pillow_imagemath():
    files = list(APP_DIR.rglob("*.py"))
    assert files
    hits = [str(p.relative_to(APP_DIR)) for p in files if "ImageMath" in p.read_text(encoding="utf-8")]
    assert hits == [], f"ImageMath wird benutzt, die Ausnahme für CVE-2026-137940 gilt dann nicht mehr: {hits}"
