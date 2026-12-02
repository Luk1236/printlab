"""Release-Skript: Prüfung vor dem Tag, Tag-Nachricht aus dem Changelog."""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "werkzeuge" / "release.py"

pytestmark = pytest.mark.skipif(
    not SCRIPT.is_file() or not (ROOT / ".git").exists(),
    reason="Release-Skript und Git-Repository sind im Test-Container nicht vorhanden",
)


def _load():
    sys.path.insert(0, str(ROOT / "werkzeuge"))
    try:
        spec = importlib.util.spec_from_file_location("printlab_release", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.pop(0)


def test_release_title_comes_from_the_changelog():
    module = _load()
    assert module.release_title("v1.13.0") == "Fehlerhilfe"
    assert module.release_title("v1.12.0") == "Geschäft, Warteschlange und Assistent"


def test_a_mismatched_tag_is_refused_before_anything_is_created(capsys):
    module = _load()
    assert module.main(["--check-only", "v999.0.0"]) == 1
    output = capsys.readouterr().err
    assert "MANGEL" in output
    tags = subprocess.run(
        ["git", "tag", "--list", "v999.0.0"],  # noqa: S607 - fixed arguments
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert tags == ""


def test_a_dirty_tree_blocks_the_release(monkeypatch, tmp_path):
    module = _load()
    monkeypatch.setattr(module.gate, "check", lambda tag, root: [])
    monkeypatch.setattr(module, "_git", lambda *args: " M frontend/src/App.tsx\n")
    assert module.main(["v1.13.0"]) == 1


@pytest.mark.parametrize("tag", ["1.13.0", "v1.13", "release-1"])
def test_requires_a_semver_tag(tag):
    module = _load()
    assert module.main(["--check-only", tag]) == 1


def _fake_ci(module, monkeypatch, runs_by_sha, static_shas=(), parents=None):
    parents = parents or {}

    def fake_git(*args):
        if args[:2] == ("remote", "get-url"):
            return "https://github.com/owner/repo.git\n"
        if args[:1] == ("rev-parse",):
            ref = args[1]
            return (parents[ref[:-1]] if ref.endswith("^") else ref) + "\n"
        if args[:1] == ("diff-tree",):
            return "static/index.html\n" if args[-1] in static_shas else "backend/app/main.py\n"
        raise AssertionError(args)

    monkeypatch.setattr(module, "_git", fake_git)
    monkeypatch.setattr(module.shutil, "which", lambda _name: "gh")
    monkeypatch.setattr(module, "_ci_runs", lambda sha, repo: runs_by_sha.get(sha, []))


def test_ci_gate_accepts_only_a_green_run():
    module = _load()
    mp = pytest.MonkeyPatch()
    try:
        _fake_ci(module, mp, {"a" * 40: [{"status": "completed", "conclusion": "success"}]})
        assert module.ci_problem("a" * 40) is None

        _fake_ci(module, mp, {"a" * 40: [{"status": "completed", "conclusion": "failure"}]})
        assert "nicht grün" in module.ci_problem("a" * 40)

        _fake_ci(module, mp, {"a" * 40: [{"status": "in_progress", "conclusion": ""}]})
        assert "läuft noch" in module.ci_problem("a" * 40)

        _fake_ci(module, mp, {})
        assert "keinen CI-Lauf" in module.ci_problem("a" * 40)
    finally:
        mp.undo()


def test_ci_gate_follows_static_rebuild_commits_to_their_source(monkeypatch):
    module = _load()
    bot, src = "b" * 40, "c" * 40
    _fake_ci(
        module,
        monkeypatch,
        {src: [{"status": "completed", "conclusion": "failure"}]},
        static_shas={bot},
        parents={bot: src},
    )
    assert "nicht grün" in module.ci_problem(bot)


def test_red_ci_blocks_the_tag(monkeypatch, capsys):
    module = _load()
    monkeypatch.setattr(module.gate, "check", lambda tag, root: [])
    monkeypatch.setattr(module, "_git", lambda *args: "")
    monkeypatch.setattr(module, "ci_problem", lambda sha=None: "CI auf abc ist nicht grün (failure) — kein Release.")
    monkeypatch.setattr(module, "tag_exists", lambda tag: pytest.fail("darf ohne grüne CI nicht weiterlaufen"))
    assert module.main(["v1.13.0"]) == 1
    assert "nicht grün" in capsys.readouterr().err


def test_ci_runs_falls_back_when_the_commit_filter_lags(monkeypatch):
    """GitHubs ``head_sha``-Filter findet einen frischen Lauf manchmal noch nicht, die Laufliste schon."""
    module = _load()
    sha = "d" * 40
    calls: list[list[str]] = []

    def fake_run(cmd, **_kwargs):
        calls.append(cmd)
        if "--commit" in cmd:
            return subprocess.CompletedProcess(cmd, 0, stdout="[]", stderr="")
        recent = [
            {"status": "completed", "conclusion": "success", "databaseId": 2, "headSha": sha},
            {"status": "completed", "conclusion": "failure", "databaseId": 1, "headSha": "e" * 40},
        ]
        return subprocess.CompletedProcess(cmd, 0, stdout=module.json.dumps(recent), stderr="")

    monkeypatch.setattr(module.subprocess, "run", fake_run)
    runs = module._ci_runs(sha, "owner/repo")
    assert [run["databaseId"] for run in runs] == [2]
    assert len(calls) == 2


def test_ci_runs_reports_gh_failure_as_none(monkeypatch):
    module = _load()
    monkeypatch.setattr(
        module.subprocess, "run", lambda cmd, **_kw: subprocess.CompletedProcess(cmd, 1, stdout="", stderr="auth")
    )
    assert module._ci_runs("f" * 40, "owner/repo") is None
