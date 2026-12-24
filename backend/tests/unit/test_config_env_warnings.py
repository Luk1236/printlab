"""S6: warn on unknown MFA_*/PRINTLAB_* env vars so typos like
``MFA_ENCYPTION_KEY`` are not silently swallowed by ``extra="ignore"``."""

from __future__ import annotations

import ast
import importlib
import logging
import re
from pathlib import Path

import pytest

_APP_DIR = Path(__file__).resolve().parents[2] / "app"
_ENV_NAME = re.compile(r"^(MFA|PRINTLAB)_[A-Z0-9_]+$")


def _typo_warnings_for(name: str, records) -> list[logging.LogRecord]:
    """Nur Meldungen, die ``name`` selbst als unbekannt melden.

    Die Meldung hängt die Liste aller erkannten Variablen an; eine Textsuche nach dem Namen träfe deshalb auch die
    Meldung zu einer ganz anderen Variable.
    """
    return [rec for rec in records if rec.msg.startswith("Unknown env var") and rec.args and rec.args[0] == name]


@pytest.fixture(autouse=True)
def _restore_config_module():
    """Undo the ``importlib.reload`` these tests depend on.

    Reloading ``backend.app.core.config`` re-executes it, so ``settings`` becomes
    a *new* object built from the environment as it stands mid-test. Nothing put
    the old one back. ``monkeypatch`` unwinds the env vars, not the reload.

    The result is two live ``Settings`` instances in one process: every module
    that did ``from ... config import settings`` at import time keeps the
    original, while anything resolving ``config.settings`` afterwards gets the
    replacement — and under xdist that split persisted for every later test in
    the same worker. It surfaced as unrelated path assertions failing with a
    ``base_dir`` from *this* module's tmp_path (``TestLibraryPathHelpers``,
    ``TestUploadSourceThreeMF``, ``TestArchivePlatesDesignOverrides``,
    ``TestSystemHealthAPI``), which is why it looked like a random flake and
    moved between runs as the work distribution changed.

    Snapshotting the whole module dict rather than just ``settings`` restores
    object *identity*, which is what the two views have to agree on.
    """
    import backend.app.core.config as cfg_mod

    saved = dict(cfg_mod.__dict__)
    yield
    cfg_mod.__dict__.clear()
    cfg_mod.__dict__.update(saved)


@pytest.mark.unit
def test_unknown_mfa_env_var_logs_info(monkeypatch, caplog):
    """A typo'd MFA_* env var must be logged at INFO so operators see it."""
    monkeypatch.setenv("MFA_ENCYPTION_KEY", "typo-value")  # missing R

    import backend.app.core.config as cfg_mod

    with caplog.at_level(logging.INFO):
        importlib.reload(cfg_mod)

    assert _typo_warnings_for("MFA_ENCYPTION_KEY", caplog.records)


@pytest.mark.unit
def test_unknown_printlab_env_var_logs_info(monkeypatch, caplog):
    """An unrecognised PRINTLAB_* env var must also be logged."""
    monkeypatch.setenv("PRINTLAB_NEW_FEATURE", "v1")

    import backend.app.core.config as cfg_mod

    with caplog.at_level(logging.INFO):
        importlib.reload(cfg_mod)

    assert _typo_warnings_for("PRINTLAB_NEW_FEATURE", caplog.records)


@pytest.mark.unit
@pytest.mark.parametrize(("name", "value"), [("MFA_ENCRYPTION_KEY", "x" * 44), ("PRINTLAB_REQUIRE_AUTH", "1")])
def test_known_intentional_env_var_does_not_log(monkeypatch, caplog, name, value):
    """Variablen aus _INTENTIONAL_UNSETTINGS dürfen nicht als Tippfehler gemeldet werden."""
    monkeypatch.setenv(name, value)

    import backend.app.core.config as cfg_mod

    with caplog.at_level(logging.INFO):
        importlib.reload(cfg_mod)

    assert _typo_warnings_for(name, caplog.records) == []


def _env_names_in_app_code() -> dict[str, set[str]]:
    """Jedes String-Literal im App-Code, das wie eine MFA_/PRINTLAB_-Variable aussieht, mit den Dateien, die es nennen.

    Gelesen wird auf mehreren Wegen (``os.environ.get``, ``os.getenv``, ``env_bool``, Namenstabellen wie in
    ``oidc_env.py`` und ``alert_channels.py``); ein Literal-Scan erfasst alle, ohne jeden Weg einzeln zu kennen.
    """
    found: dict[str, set[str]] = {}
    for path in _APP_DIR.rglob("*.py"):
        if path.name == "config.py" and path.parent.name == "core":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and _ENV_NAME.match(node.value):
                found.setdefault(node.value, set()).add(path.relative_to(_APP_DIR).as_posix())
    return found


@pytest.mark.unit
def test_every_env_var_read_by_the_app_is_registered():
    """Eine neue direkt gelesene Variable muss in _INTENTIONAL_UNSETTINGS, sonst meldet jeder Start einen Tippfehler."""
    import backend.app.core.config as cfg_mod

    known = cfg_mod._INTENTIONAL_UNSETTINGS | {f.upper() for f in type(cfg_mod.settings).model_fields}
    missing = {name: sorted(files) for name, files in _env_names_in_app_code().items() if name not in known}
    assert missing == {}, f"In backend/app/core/config.py::_INTENTIONAL_UNSETTINGS eintragen: {missing}"
