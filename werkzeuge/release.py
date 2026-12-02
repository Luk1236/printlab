#!/usr/bin/env python3
"""Release anlegen — prüfen, signiert taggen, pushen.

Der Tag-Push startet das öffentliche Release samt Docker-Image. Genau hier ist
am 29.10.2026 ein Tag entstanden, dessen Version noch nicht erhöht war: der
Release-Gate-Build scheiterte, der Tag blieb ohne Release zurück. Dieses
Skript dreht die Reihenfolge um — erst prüfen (Version, Changelog, static/),
dann signiert taggen, dann pushen.

Außerdem wird nur getaggt, wenn die CI auf genau diesem Commit grün ist. Reine
„Rebuild static frontend“-Commits des Build-Workflows lösen selbst keine CI aus;
für sie zählt die CI des Quell-Commits darunter (sie ändern nur ``static/``).

Aufruf (im Projektordner):
  python werkzeuge/release.py v1.13.0            prüft, taggt und pusht
  python werkzeuge/release.py v1.13.0 --check-only   nur prüfen (kein Tag)
  python werkzeuge/release.py v1.13.0 --no-push      Tag lokal anlegen
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import release_pruefen as gate

ROOT = Path(__file__).resolve().parent.parent


def _git(*args: str) -> str:
    result = subprocess.run(  # noqa: S603 - feste Argumentliste, keine Shell
        ["git", *args],  # noqa: S607
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise SystemExit(result.stderr.strip() or f"git {' '.join(args)} fehlgeschlagen")
    return result.stdout


def release_title(tag: str) -> str:
    """Erste Zeile des Changelog-Abschnitts als Tag-Nachricht."""
    section = gate.changelog_section(ROOT, tag.lstrip("v")) or ""
    for line in section.splitlines():
        if line.startswith("## "):
            # "## v1.13.0 (29.10.2026) — Fehlerhilfe" -> "Fehlerhilfe"
            return line.split("—", 1)[-1].strip() or tag
    return tag


CI_WORKFLOW = "ci.yml"
_MAX_STATIC_WALK = 5


def _repo_slug() -> str | None:
    """``owner/name`` aus der origin-URL (https oder ssh)."""
    try:
        url = _git("remote", "get-url", "origin").strip()
    except SystemExit:
        return None
    match = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?$", url)
    return match.group(1) if match else None


def _gh_runs(repo: str, *extra: str) -> list[dict] | None:
    result = subprocess.run(  # noqa: S603 - feste Argumentliste, keine Shell
        ["gh", "run", "list", "--repo", repo, "--workflow", CI_WORKFLOW, *extra],  # noqa: S607
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    try:
        runs = json.loads(result.stdout or "[]")
    except ValueError:
        return None
    return runs if isinstance(runs, list) else None


def _ci_runs(sha: str, repo: str) -> list[dict] | None:
    """CI-Läufe für einen Commit, neueste zuerst; ``None``, wenn ``gh`` nicht antwortet.

    GitHubs Commit-Filter (``head_sha``) hinkt nach einem Push manchmal hinterher: Der Lauf steht schon grün in
    der Liste, ``--commit`` findet ihn aber noch nicht. Ohne Treffer wird deshalb die Liste der letzten Läufe
    geholt und selbst nach dem Commit gefiltert.
    """
    runs = _gh_runs(repo, "--commit", sha, "--limit", "20", "--json", "status,conclusion,databaseId")
    if runs:
        return runs
    recent = _gh_runs(repo, "--limit", "100", "--json", "status,conclusion,databaseId,headSha")
    if recent is None:
        return runs
    return [run for run in recent if run.get("headSha") == sha]


def _only_static(sha: str) -> bool:
    files = [f for f in _git("diff-tree", "--no-commit-id", "--name-only", "-r", sha).splitlines() if f.strip()]
    return bool(files) and all(f.startswith("static/") for f in files)


def ci_problem(sha: str | None = None) -> str | None:
    """Grund, warum die CI das Release nicht freigibt (``None`` = grün)."""
    if shutil.which("gh") is None:
        return "GitHub CLI 'gh' fehlt — der CI-Stand lässt sich nicht prüfen."
    repo = _repo_slug()
    if repo is None:
        return "origin ist kein GitHub-Repository — der CI-Stand lässt sich nicht prüfen."
    commit = sha or _git("rev-parse", "HEAD").strip()
    for _ in range(_MAX_STATIC_WALK + 1):
        runs = _ci_runs(commit, repo)
        if runs is None:
            return "CI-Stand nicht abrufbar ('gh auth status' prüfen)."
        if runs:
            latest = runs[0]
            short = commit[:9]
            if latest.get("status") != "completed":
                return f"CI auf {short} läuft noch — erst nach grünem Ergebnis taggen."
            if latest.get("conclusion") != "success":
                return f"CI auf {short} ist nicht grün ({latest.get('conclusion')}) — kein Release."
            return None
        if not _only_static(commit):
            return f"Für {commit[:9]} gibt es keinen CI-Lauf — erst pushen und die CI abwarten."
        commit = _git("rev-parse", f"{commit}^").strip()
    return "Zu viele reine static/-Commits hintereinander — CI-Stand unklar."


def tag_exists(tag: str) -> bool:
    try:
        _git("rev-parse", "--verify", f"refs/tags/{tag}")
    except SystemExit:
        return False
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PrintLab-Release prüfen, taggen und pushen")
    parser.add_argument("tag", help="Ziel-Tag, z. B. v1.13.0")
    parser.add_argument("--check-only", action="store_true", help="nur prüfen, nichts anlegen")
    parser.add_argument("--no-push", action="store_true", help="Tag nur lokal anlegen")
    parser.add_argument("--force", action="store_true", help="vorhandenen Tag ersetzen (nur bewusst)")
    args = parser.parse_args(argv)

    problems = gate.check(args.tag, ROOT)
    if problems:
        print(f"{args.tag} kann nicht veröffentlicht werden:", file=sys.stderr)
        for problem in problems:
            print(f"  MANGEL: {problem}", file=sys.stderr)
        return 1
    print(f"{args.tag}: Version, Changelog und static/ passen zusammen.")
    if args.check_only:
        problem = ci_problem()
        if problem:
            print(f"  MANGEL: {problem}", file=sys.stderr)
            return 1
        print(f"{args.tag}: CI auf diesem Stand ist grün.")
        return 0

    dirty = _git("status", "--porcelain").strip()
    if dirty:
        print("Der Arbeitsbaum ist nicht sauber. Erst committen, dann veröffentlichen:", file=sys.stderr)
        print(dirty, file=sys.stderr)
        return 1
    # Kein Release ohne grüne CI auf genau diesem Commit (dann wird auch lokal nicht getaggt).
    problem = ci_problem()
    if problem:
        print(f"{args.tag} wird nicht getaggt: {problem}", file=sys.stderr)
        return 1
    if tag_exists(args.tag):
        if not args.force:
            print(f"Tag {args.tag} existiert bereits — nichts geändert.", file=sys.stderr)
            return 1
        _git("tag", "-d", args.tag)
        print(f"Alter Tag {args.tag} lokal gelöscht (--force).")

    if not args.no_push:
        # Ein Tag kann auch nur auf origin existieren (anderer Arbeitsplatz hat
        # ihn bereits veröffentlicht): vor dem Neuanlegen prüfen — sonst holt
        # das folgende `git fetch origin` den Verweis zurück und `git tag -s`
        # scheitert an „already exists".
        remote_ref = _git("ls-remote", "--tags", "origin", f"refs/tags/{args.tag}").strip()
        if remote_ref:
            if not args.force:
                print(
                    f"Tag {args.tag} existiert bereits auf origin — nichts geändert (--force zum Ersetzen).",
                    file=sys.stderr,
                )
                return 1
            _git("push", "origin", f":refs/tags/{args.tag}")
            print(f"Alter Tag {args.tag} auch auf origin gelöscht (--force).")

    if not args.no_push:
        subprocess.run(["git", "fetch", "origin"], cwd=str(ROOT), capture_output=True, check=False)
        behind = subprocess.run(
            ["git", "rev-list", "--count", "HEAD..@{u}"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        if behind.returncode == 0 and int(behind.stdout.strip() or "0") > 0:
            print(
                "Der Remote-Branch enthält neuere Commits (z. B. vom Build-static-Workflow). "
                "Erst 'git pull --rebase' ausführen, dann taggen.",
                file=sys.stderr,
            )
            return 1
    message = f"PrintLab {args.tag} — {release_title(args.tag)}"
    _git("tag", args.tag, "-s", "-m", message)
    print(f"Tag {args.tag} signiert angelegt: {message}")
    if args.no_push:
        print("Nicht gepusht (--no-push).")
        return 0

    _git("push", "origin", "HEAD", args.tag)
    print(f"Branch und {args.tag} gepusht. Der Release-Gate-Workflow legt das Release an.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
