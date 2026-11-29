"""T8f-14 (minimal): rotierte Zugangsdaten bleiben in lokalen Git-Remote-URLs hängen — der
Cleanup entfernt ``user:token@``-Abzüge aus ``git remote -v``. Was er nicht kann (Historie des
Backup-Repos), trägt der Log-Hinweis des Aufrufs."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from backend.app.services.github_backup import scrub_credential_remotes

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git fehlt in dieser Umgebung")


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


def _origin_url(repo: Path) -> str:
    return subprocess.run(
        ["git", "remote", "get-url", "origin"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def test_embedded_credentials_are_scrubbed_from_remotes(tmp_path):
    repo = tmp_path / "checkout"
    repo.mkdir()
    _git(repo, "init")
    token_url = "https://ghp_oldtoken123:x-oauth-basic@github.com/example/repo.git"
    _git(repo, "remote", "add", "origin", token_url)

    cleaned = scrub_credential_remotes(repo)

    assert cleaned == ["origin"]
    assert _origin_url(repo) == "https://github.com/example/repo.git"


def test_plain_remotes_are_left_alone(tmp_path):
    repo = tmp_path / "checkout"
    repo.mkdir()
    _git(repo, "init")
    clean_url = "https://github.com/example/repo.git"
    _git(repo, "remote", "add", "origin", clean_url)
    ssh_url = "git@github.com:example/repo.git"
    _git(repo, "remote", "add", "fork", ssh_url)

    assert scrub_credential_remotes(repo) == []
    assert _origin_url(repo) == clean_url


def test_without_git_or_checkout_the_cleanup_is_quiet(tmp_path):
    assert scrub_credential_remotes(tmp_path / "gibt-es-nicht") == []
