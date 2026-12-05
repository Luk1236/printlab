"""Update checking and management routes."""

import asyncio
import base64
import logging
import os
import re
import shutil
import signal
import sys
import time
from functools import cmp_to_key

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.auth import RequirePermissionIfAuthEnabled, is_auth_enabled
from backend.app.core.config import GITHUB_REPO, PRINTLAB_VERSION, settings
from backend.app.core.database import get_db
from backend.app.core.permissions import Permission
from backend.app.models.settings import Settings
from backend.app.models.user import User
from backend.app.services import update_guard, update_runner, update_signature

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/updates", tags=["updates"])

# Global state for update progress
_update_status = {
    "status": "idle",  # idle, checking, downloading, installing, interrupted, complete, error
    "progress": 0,
    "message": "",
    "error": None,
}

# Doppelstart-Sperre für /updates/apply (T8f-02): die Prüfung des Status und das Zurückschreiben
# von „läuft“ liegen unter derselben Sperre, damit zwei gleichzeitige POSTs nicht beide durch die
# Release-Discovery-Awaits gleiten und zwei _perform_update-Tasks starten.
_apply_update_lock = asyncio.Lock()

# GitHub rate-limit backoff (#1420): when api.github.com returns 403 with
# X-RateLimit-Remaining=0, refuse to retry until X-RateLimit-Reset (epoch
# seconds). Falls back to a 1-hour pause if the header is absent. Prevents
# the update checker from hammering GitHub once the unauthenticated quota
# (60 req/hr per source IP) is exhausted.
_GITHUB_RATE_LIMIT_FALLBACK_SECONDS = 3600
_github_rate_limit_until: float = 0.0


def _github_headers() -> dict[str, str]:
    """Header für GitHub-API-Aufrufe, mit Token falls konfiguriert.

    Fork: das eigene Repo ist privat — ohne Token antwortet GitHub mit 404
    („keine Releases“), auch wenn Releases existieren. ``PRINTLAB_GITHUB_TOKEN``
    setzt die Authentifizierung (die ältere ``BAMBUDDY_GITHUB_TOKEN`` gilt
    weiter); authentifizierte Aufrufe haben darüber hinaus ein höheres Limit
    (5000 statt 60 je Stunde).
    """
    headers = {"Accept": "application/vnd.github.v3+json"}
    token = (os.environ.get("PRINTLAB_GITHUB_TOKEN") or "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _git_auth_env() -> dict[str, str] | None:
    """Umgebung für git fetch gegen das private Repo (Token als HTTP-Header, nicht in Argumenten oder Konfiguration).

    ``None`` ohne Token. Über ``GIT_CONFIG_*`` (git ≥ 2.31) statt ``-c``, damit das Token nicht in der
    Prozessliste steht und nirgends gespeichert wird.
    """
    token = (os.environ.get("PRINTLAB_GITHUB_TOKEN") or "").strip()
    if not token:
        return None
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return {
        **os.environ,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
        "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {basic}",
    }


def _schedule_restart_after_update() -> bool:
    """Nach einem Update neu starten, wenn der Dienst das ausdrücklich erlaubt (``PRINTLAB_AUTO_RESTART=1``).

    Gedacht für systemd mit ``Restart=always``: PrintLab beendet sich sauber (SIGTERM an sich selbst), systemd
    startet es mit dem neuen Code wieder. Ohne die Variable passiert nichts (Meldung „bitte neu starten“).
    """
    if (os.environ.get("PRINTLAB_AUTO_RESTART") or "").strip().lower() not in ("1", "true", "yes"):
        return False
    loop = asyncio.get_running_loop()
    loop.call_later(3.0, os.kill, os.getpid(), signal.SIGTERM)
    return True


def _seconds_until_github_unblocked() -> float:
    """Return seconds remaining until GitHub backoff lifts, or 0 if unblocked."""
    remaining = _github_rate_limit_until - time.time()
    return remaining if remaining > 0 else 0.0


def _record_github_rate_limit(response: httpx.Response) -> None:
    """Set the backoff window from a GitHub 403 response's headers."""
    global _github_rate_limit_until
    reset_header = response.headers.get("X-RateLimit-Reset")
    reset_at: float | None = None
    if reset_header:
        try:
            reset_at = float(reset_header)
        except ValueError:
            reset_at = None
    if reset_at is None:
        reset_at = time.time() + _GITHUB_RATE_LIMIT_FALLBACK_SECONDS
    # Floor at a 60s minimum: protects against clock skew between the container
    # and GitHub (parsed reset epoch in the past would otherwise leave us with
    # no real backoff and we'd hammer GitHub again immediately).
    reset_at = max(reset_at, time.time() + 60)
    # Only extend the window — never shorten it via an out-of-order response.
    if reset_at > _github_rate_limit_until:
        _github_rate_limit_until = reset_at
    logger.warning(
        "GitHub rate limit hit; suppressing update checks for %.0fs (reset header=%s)",
        _seconds_until_github_unblocked(),
        reset_header,
    )


def _is_github_rate_limit_response(response: httpx.Response) -> bool:
    """Detect a rate-limit response from GitHub (403/429 with Remaining=0)."""
    if response.status_code not in (403, 429):
        return False
    remaining = response.headers.get("X-RateLimit-Remaining")
    if remaining == "0":
        return True
    # Some proxies strip the header; fall back to body inspection.
    try:
        body = response.text or ""
    except Exception:
        body = ""
    return "rate limit" in body.lower() or "API rate limit exceeded" in body


# Deployment-Formen und Compose-Verzeichnis leben in update_runner (Dateigrößen-Budget); die Aliase
# halten Modul-Patch- und Antwortnamen stabil.
def _is_docker_environment() -> bool:
    """Detect if running inside a Docker container."""
    return update_runner.is_docker_environment()


def _is_ha_addon() -> bool:
    """Detect if running as a Home Assistant Supervisor addon."""
    return update_runner.is_ha_addon()


def _is_windows_installer_install() -> bool:
    """Detect a Windows install that came from the Inno Setup installer."""
    return update_runner.is_windows_installer_install()


def _find_windows_installer_asset(release_data: dict) -> str | None:
    """Pick the Windows installer .exe out of a GitHub release's assets list."""
    return update_runner.find_windows_installer_asset(release_data)


def _compose_dir_from_mountinfo() -> str | None:
    """Guess the host directory holding the compose file, or None (#2664)."""
    return update_runner.compose_dir_from_mountinfo()


def _detect_compose_dir() -> str | None:
    """Best-effort compose directory for the update instructions (#2664).

    ``PRINTLAB_COMPOSE_DIR`` wins when set — it is the only source that is
    stated rather than inferred, and the shipped compose file carries a
    commented ``${PWD}`` line for it.
    """
    env_dir = os.environ.get("PRINTLAB_COMPOSE_DIR", "").strip()
    if env_dir:
        return env_dir
    if not _is_docker_environment():
        return None
    return _compose_dir_from_mountinfo()


def _find_executable(name: str) -> str | None:
    """Find an executable in PATH or common locations."""
    # Try standard PATH first
    path = shutil.which(name)
    if path:
        return path

    # Common locations for executables (useful when running as systemd service)
    common_paths = [
        f"/usr/bin/{name}",
        f"/usr/local/bin/{name}",
        f"/opt/homebrew/bin/{name}",
        f"/home/linuxbrew/.linuxbrew/bin/{name}",
        f"{os.path.expanduser('~')}/.nvm/current/bin/{name}",
        f"{os.path.expanduser('~')}/.local/bin/{name}",
    ]

    for p in common_paths:
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p

    return None


def _parse_github_remote(url: str) -> tuple[str, str] | None:
    """Extract `(owner, repo)` from a GitHub remote URL, or None if it isn't a
    GitHub URL we recognise.

    Handles the four forms `git remote -v` typically prints:
      - `git@github.com:owner/repo.git`         (SSH, the dev default)
      - `git@github.com:owner/repo`             (SSH without .git suffix)
      - `https://github.com/owner/repo.git`     (HTTPS, what _perform_update sets)
      - `https://github.com/owner/repo`         (HTTPS without .git)

    Anything else (a fork URL, a different host, a malformed value, the empty
    string from a missing origin) returns None so the caller treats it as
    "not pointing at our repo" and resets it.
    """
    s = url.strip()
    if not s:
        return None
    # SSH form: git@github.com:owner/repo[.git]
    ssh_prefix = "git@github.com:"
    https_prefix_a = "https://github.com/"
    https_prefix_b = "http://github.com/"  # tolerated for legacy
    if s.startswith(ssh_prefix):
        path = s[len(ssh_prefix) :]
    elif s.startswith(https_prefix_a):
        path = s[len(https_prefix_a) :]
    elif s.startswith(https_prefix_b):
        path = s[len(https_prefix_b) :]
    else:
        return None
    if path.endswith(".git"):
        path = path[:-4]
    parts = path.strip("/").split("/")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        return None
    return (parts[0], parts[1])


async def _origin_points_at_repo(git_path: str, git_config: list[str], app_dir, expected_repo: str) -> bool:
    """Return True iff the working tree's `origin` already resolves to
    `<owner>/<repo>` matching `expected_repo` (e.g. "Luk1236/printlab"),
    regardless of whether it's the SSH or HTTPS form. Used to skip the
    `git remote set-url origin https://...` rewrite when the developer's
    SSH origin is already correct — see `_perform_update` for context.

    ``app_dir`` is the working tree (where ``.git`` lives), not the data
    dir — see #1715 for the separate-mount layout that proved why this
    must NOT be ``base_dir``."""
    try:
        process = await asyncio.create_subprocess_exec(
            git_path,
            *git_config,
            "remote",
            "get-url",
            "origin",
            cwd=str(app_dir),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await asyncio.wait_for(process.communicate(), timeout=60)
    except (OSError, asyncio.TimeoutError, asyncio.CancelledError):
        # Fail closed: let the caller go through the rewrite branch if we
        # can't even invoke git. The unconditional set-url is the safer
        # fallback, only mildly destructive.
        return False
    if process.returncode != 0:
        # Most likely cause: no `origin` defined yet (fresh clone-style
        # checkout). Caller will set it.
        return False
    parsed = _parse_github_remote(stdout.decode().strip())
    if parsed is None:
        return False
    owner, repo = parsed
    expected_owner, expected_repo_name = expected_repo.split("/", 1)
    return owner == expected_owner and repo == expected_repo_name


def parse_version(version: str) -> tuple:
    """Parse version string into tuple for comparison.

    Returns (major, minor, patch, micro, is_prerelease, prerelease_num)
    where is_prerelease is 0 for release, 1 for prerelease.
    This ensures releases sort higher than prereleases of same version.

    Examples:
        "0.1.5"    -> (0, 1, 5, 0, 0, 0)   # release
        "0.1.5b7"  -> (0, 1, 5, 0, 1, 7)   # beta 7
        "0.1.5b10" -> (0, 1, 5, 0, 1, 10)  # beta 10
        "0.1.8.1"  -> (0, 1, 8, 1, 0, 0)   # patch release
    """
    # Remove 'v' prefix if present
    version = version.lstrip("v")

    # Strip daily build suffix (e.g., "0.2.2b4-daily.20260313" -> "0.2.2b4")
    version = re.sub(r"-daily\.\d+$", "", version)

    # Match version pattern: major.minor.patch[.micro][b|beta|alpha|rc]N
    match = re.match(r"(\d+)\.(\d+)\.(\d+)(?:\.(\d+))?(?:b|beta|alpha|rc)?(\d+)?", version)

    if match:
        major = int(match.group(1))
        minor = int(match.group(2))
        patch = int(match.group(3))
        micro = int(match.group(4)) if match.group(4) else 0
        prerelease_num = int(match.group(5)) if match.group(5) else 0

        # Check if this is a prerelease (has b/beta/alpha/rc/daily suffix anywhere)
        is_prerelease = 1 if re.search(r"[a-zA-Z]", version) else 0

        return (major, minor, patch, micro, is_prerelease, prerelease_num)

    # Fallback: try simple split
    parts = []
    for part in version.split("."):
        try:
            parts.append(int(part))
        except ValueError:
            num = "".join(c for c in part if c.isdigit())
            parts.append(int(num) if num else 0)

    return tuple(parts) + (0, 0, 0)


def is_newer_version(latest: str, current: str) -> bool:
    """Check if latest version is newer than current.

    Properly handles prerelease versions:
    - 0.1.5 > 0.1.5b7 (release is newer than any beta)
    - 0.1.5b8 > 0.1.5b7 (later beta is newer)
    - 0.1.6b1 > 0.1.5 (next version beta is newer than current release)
    """
    try:
        latest_parsed = parse_version(latest)
        current_parsed = parse_version(current)

        # Compare (major, minor, patch, micro) first
        latest_base = latest_parsed[:4]
        current_base = current_parsed[:4]

        if latest_base > current_base:
            return True
        elif latest_base < current_base:
            return False

        # Same base version - compare prerelease status
        # is_prerelease: 0 = release, 1 = prerelease
        # Release (0) should be "greater" than prerelease (1)
        latest_is_prerelease = latest_parsed[4] if len(latest_parsed) > 4 else 0
        current_is_prerelease = current_parsed[4] if len(current_parsed) > 4 else 0

        if latest_is_prerelease < current_is_prerelease:
            # latest is release, current is prerelease -> latest is newer
            return True
        elif latest_is_prerelease > current_is_prerelease:
            # latest is prerelease, current is release -> latest is NOT newer
            return False

        # Both are same type (both release or both prerelease)
        # Compare prerelease numbers
        latest_prerelease_num = latest_parsed[5] if len(latest_parsed) > 5 else 0
        current_prerelease_num = current_parsed[5] if len(current_parsed) > 5 else 0

        return latest_prerelease_num > current_prerelease_num

    except Exception:
        return False


@router.get("/version")
async def get_version():
    """Get current application version.

    Note: Unauthenticated - needed to display version in UI without login.
    """
    return {
        "version": PRINTLAB_VERSION,
        "repo": GITHUB_REPO,
    }


async def _git_tag_releases() -> list[dict]:
    """Veröffentlichte Versionen über ``git ls-remote --tags`` lesen, neueste zuerst.

    Ausweg, wenn die GitHub-Schnittstelle gesperrt ist (ohne Anmeldung 60 Abfragen pro Stunde und IP): Git-Abrufe zählen
    nicht gegen dieses Limit. Es fehlen Versionshinweise und Datum; Auswahl und Antwort bleiben dieselben. Leere Liste,
    wenn git fehlt oder das Repository nicht erreichbar ist.
    """
    git_path = _find_executable("git")
    if not git_path:
        return []
    try:
        proc = await asyncio.create_subprocess_exec(
            git_path,
            "ls-remote",
            "--tags",
            "--refs",
            f"https://github.com/{GITHUB_REPO}.git",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=_git_auth_env() or {**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=30)
    except (OSError, TimeoutError):
        return []
    if proc.returncode != 0:
        return []
    tags: list[str] = []
    for line in out.decode("utf-8", "replace").splitlines():
        ref = line.split("\t", 1)[-1].strip()
        if ref.startswith("refs/tags/v") and ref[len("refs/tags/v") :][:1].isdigit():
            tags.append(ref[len("refs/tags/") :])
    tags.sort(
        key=cmp_to_key(lambda x, y: 0 if x == y else (-1 if is_newer_version(x.lstrip("v"), y.lstrip("v")) else 1))
    )
    return [
        {
            "tag_name": tag,
            "name": tag,
            "body": "",
            "html_url": f"https://github.com/{GITHUB_REPO}/releases/tag/{tag}",
            "published_at": "",
        }
        for tag in tags
    ]


def _build_update_info(releases: list[dict], include_beta: bool) -> dict:
    """Passendes Release aus der Liste wählen (neuestes zuerst) und die Antwort der Update-Prüfung bauen."""
    global _update_status

    # Find the appropriate release based on beta setting
    release_data = None
    for release in releases:
        tag = release.get("tag_name", "")
        if include_beta:
            # Accept any release (first = newest)
            release_data = release
            break
        else:
            # Skip prereleases (based on version parsing, not GitHub flag)
            parsed = parse_version(tag)
            if parsed[4] == 0:  # is_prerelease == 0
                release_data = release
                break

    if not release_data:
        _update_status = {
            "status": "idle",
            "progress": 100,
            "message": "No releases found",
            "error": None,
        }
        return {
            "update_available": False,
            "current_version": PRINTLAB_VERSION,
            "latest_version": None,
            "message": "No releases found",
        }

    latest_version = release_data.get("tag_name", "").lstrip("v")
    release_name = release_data.get("name", latest_version)
    release_notes = release_data.get("body", "")
    release_url = release_data.get("html_url", "")
    published_at = release_data.get("published_at", "")

    update_available = is_newer_version(latest_version, PRINTLAB_VERSION)

    _update_status = {
        "status": "idle",
        "progress": 100,
        "message": "Update available" if update_available else "Up to date",
        "error": None,
    }

    is_docker = _is_docker_environment()
    is_ha_addon = _is_ha_addon()
    is_windows_installer = _is_windows_installer_install()
    installer_download_url: str | None = None
    if is_ha_addon:
        update_method = "ha_addon"
    elif is_docker:
        update_method = "docker"
    elif is_windows_installer:
        update_method = "windows_installer"
        installer_download_url = _find_windows_installer_asset(release_data)
    else:
        update_method = "git"
    return {
        "update_available": update_available,
        "current_version": PRINTLAB_VERSION,
        "latest_version": latest_version,
        "release_name": release_name,
        "release_notes": release_notes,
        "release_url": release_url,
        "published_at": published_at,
        "is_docker": is_docker,
        "is_ha_addon": is_ha_addon,
        "is_windows_installer": is_windows_installer,
        "update_method": update_method,
        "installer_download_url": installer_download_url,
        # Prefill only — never the value the user saved. The settings
        # response owns ``docker_compose_dir``; keeping the two apart
        # means clearing the field falls back to the guess instead of
        # resurrecting the cleared value from a stale update check.
        "compose_dir_detected": _detect_compose_dir() if update_method == "docker" else None,
    }


@router.get("/check")
async def check_for_updates(
    db: AsyncSession = Depends(get_db),
    _: User | None = RequirePermissionIfAuthEnabled(Permission.SYSTEM_READ),
):
    """Check GitHub for available updates."""
    global _update_status

    # Respect the check_updates setting
    result = await db.execute(select(Settings).where(Settings.key == "check_updates"))
    setting = result.scalar_one_or_none()
    if setting and setting.value.lower() == "false":
        return {
            "update_available": False,
            "current_version": PRINTLAB_VERSION,
            "latest_version": None,
            "message": "Update checks are disabled",
        }

    # Check if beta updates should be included
    result = await db.execute(select(Settings).where(Settings.key == "include_beta_updates"))
    beta_setting = result.scalar_one_or_none()
    include_beta = beta_setting and beta_setting.value.lower() == "true"

    # Short-circuit if we're still inside a GitHub rate-limit backoff window (#1420).
    backoff_remaining = _seconds_until_github_unblocked()
    if backoff_remaining > 0:
        via_git = await _git_tag_releases()
        if via_git:
            return _build_update_info(via_git, include_beta)
        _update_status = {
            "status": "error",
            "progress": 0,
            "message": "GitHub rate limit reached",
            "error": "GitHub rate limit reached; retry later",
        }
        return {
            "update_available": False,
            "current_version": PRINTLAB_VERSION,
            "latest_version": None,
            "error": "GitHub rate limit reached; retry later",
            "retry_after_seconds": int(backoff_remaining),
        }

    _update_status = {
        "status": "checking",
        "progress": 0,
        "message": "Checking for updates...",
        "error": None,
    }

    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"https://api.github.com/repos/{GITHUB_REPO}/releases?per_page=20",
                headers=_github_headers(),
                timeout=10.0,
            )

            if _is_github_rate_limit_response(response):
                _record_github_rate_limit(response)
                via_git = await _git_tag_releases()
                if via_git:
                    return _build_update_info(via_git, include_beta)
                _update_status = {
                    "status": "error",
                    "progress": 0,
                    "message": "GitHub rate limit reached",
                    "error": "GitHub rate limit reached; retry later",
                }
                return {
                    "update_available": False,
                    "current_version": PRINTLAB_VERSION,
                    "latest_version": None,
                    "error": "GitHub rate limit reached; retry later",
                    "retry_after_seconds": int(_seconds_until_github_unblocked()),
                }

            if response.status_code == 404:
                via_git = await _git_tag_releases()
                if via_git:
                    return _build_update_info(via_git, include_beta)
                # No releases yet — or a private repo that needs a token to be seen at all
                no_token = not (os.environ.get("PRINTLAB_GITHUB_TOKEN") or "").strip()
                hint = (
                    "No releases found. The repository is private: set PRINTLAB_GITHUB_TOKEN "
                    "(read access to the repository) to check for updates."
                    if no_token
                    else "No releases found"
                )
                _update_status = {
                    "status": "idle",
                    "progress": 100,
                    "message": hint,
                    "error": None,
                }
                return {
                    "update_available": False,
                    "current_version": PRINTLAB_VERSION,
                    "latest_version": None,
                    "message": hint,
                }

            response.raise_for_status()
            releases = response.json()
            if not releases:
                via_git = await _git_tag_releases()
                if via_git:
                    releases = via_git

            return _build_update_info(releases, include_beta)

    except httpx.HTTPError as e:
        logger.warning("Failed to check for updates via GitHub API (%s); falling back to git tags", e)
        via_git = await _git_tag_releases()
        if via_git:
            return _build_update_info(via_git, include_beta)
        _update_status = {
            "status": "error",
            "progress": 0,
            "message": "Failed to check for updates",
            "error": f"Failed to check for updates: {e}",
        }
        return {
            "update_available": False,
            "current_version": PRINTLAB_VERSION,
            "latest_version": None,
            "error": f"Failed to check for updates: {e}",
        }


async def _discover_target_release(db: AsyncSession) -> str | None:
    """Look up the tag we should install from GitHub releases.

    Same selection logic the GUI's update-check uses: respect
    `include_beta_updates`, skip prereleases when the user opted out, take
    the first matching release. Returns the raw tag name (e.g. `v0.2.4b1`)
    so the git ref is unambiguous, or None if there's no release to install.

    The previous in-app updater path was hardcoded to `git fetch origin main
    && git reset --hard origin/main`, which silently no-ops whenever main
    isn't where the latest release lives — e.g. during a beta release cycle
    where the next stable hasn't been merged to main yet. Anchoring to the
    release tag instead lets the GUI install whatever GitHub says is latest.
    """
    result = await db.execute(select(Settings).where(Settings.key == "include_beta_updates"))
    beta_setting = result.scalar_one_or_none()
    include_beta = beta_setting and beta_setting.value.lower() == "true"

    releases: list[dict] = []
    if _seconds_until_github_unblocked() > 0:
        logger.warning("GitHub rate-limit backoff still active; reading release tags via git instead")
        releases = await _git_tag_releases()
        if not releases:
            return None
    else:
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    f"https://api.github.com/repos/{GITHUB_REPO}/releases?per_page=20",
                    headers=_github_headers(),
                    timeout=10.0,
                )
                if _is_github_rate_limit_response(response):
                    _record_github_rate_limit(response)
                    releases = await _git_tag_releases()
                    if not releases:
                        return None
                else:
                    response.raise_for_status()
                    releases = response.json()
                    if not releases:
                        releases = await _git_tag_releases()
                        if not releases:
                            return None
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Could not fetch GitHub releases for update target (%s); falling back to git tags", exc)
            releases = await _git_tag_releases()
            if not releases:
                return None

    for release in releases:
        tag = release.get("tag_name", "")
        if not tag:
            continue
        if include_beta:
            return tag
        # Skip prereleases (parsed from version, not GitHub flag — GitHub's
        # is_prerelease flag isn't always set on dailies).
        parsed = parse_version(tag)
        if parsed[4] == 0:
            return tag
    return None


async def _perform_update(target_ref: str):
    """Perform the actual update using git fetch and reset.

    `target_ref` is whatever git ref the caller wants to land on — typically
    a release tag like `v0.2.4b1` resolved by `_discover_target_release`,
    but accepts any ref `git reset --hard` understands (`origin/main`, a
    branch, a sha). Tag-based refs are the production path because they pin
    the install to a specific release artifact instead of whatever happens
    to be on a moving branch.
    """
    global _update_status

    try:
        # Every git step runs against the working tree (app_dir), NOT base_dir.
        # On a standard install with DATA_DIR=INSTALL_PATH/data, git happens
        # to walk up from a subdirectory of the repo to find .git so cwd=base_dir
        # used to silently work — but only by accident. On a native install with
        # DATA_DIR mounted at an unrelated path (e.g. /srv/printlab/data while
        # the install is /opt/printlab — see #1715), git can't walk up and every
        # operation fails with "not a git repository". safe.directory has the
        # same requirement: it must equal the repo root git discovers, not the
        # data dir, or every call returns "fatal: detected dubious ownership."
        app_dir = settings.app_dir

        # Find git executable (may not be in PATH when running as systemd service)
        git_path = _find_executable("git")
        if not git_path:
            _update_status = {
                "status": "error",
                "progress": 0,
                "message": "Git not found",
                "error": "Could not find git executable. Please ensure git is installed.",
            }
            return

        logger.info("Using git at: %s", git_path)

        try:
            snap = await asyncio.to_thread(update_runner.create_pre_update_snapshot, settings.base_dir)
            if snap:
                logger.info("Pre-Update-Datenbank-Snapshot erstellt: %s", snap)
        except Exception as snap_exc:
            logger.warning("Pre-Update-Snapshot konnte nicht erstellt werden: %s", snap_exc, exc_info=True)

        # Git config to avoid safe.directory issues — must point at the working
        # tree (where .git lives), see app_dir comment above.
        git_config = ["-c", f"safe.directory={app_dir}"]

        _update_status = {
            "status": "downloading",
            "progress": 10,
            "message": "Configuring git...",
            "error": None,
        }

        # Ensure remote points at the expected repo. We previously rewrote
        # origin to HTTPS unconditionally on the assumption that systemd
        # service users wouldn't have SSH keys configured — which is fine
        # for that case, but stomps on developer checkouts where origin is
        # legitimately `git@github.com:Luk1236/printlab.git` and the user
        # auths via SSH keys. After the rewrite, `git push` prompts for
        # HTTPS credentials and fails.
        # New behaviour: read the current origin, parse out the
        # `<owner>/<repo>` pair, and only rewrite if it doesn't already
        # resolve to the right GitHub repo. SSH origins pointing at the
        # correct repo are preserved; only missing / wrong / corrupted
        # origins get reset to HTTPS.
        https_url = f"https://github.com/{GITHUB_REPO}.git"
        if not await _origin_points_at_repo(git_path, git_config, app_dir, GITHUB_REPO):
            try:
                await update_runner.run_step(
                    (git_path, *git_config, "remote", "set-url", "origin", https_url),
                    cwd=str(app_dir),
                    label="git remote set-url",
                    timeout=60,
                )
            except update_runner.UpdateStepError as exc:
                update_runner.log_step_failure("git remote set-url", exc)
                _update_status = {
                    "status": "error",
                    "progress": 0,
                    "message": "Failed to configure the update source",
                    "error": exc.message,
                }
                return

        _update_status = {
            "status": "downloading",
            "progress": 20,
            "message": "Fetching latest changes...",
            "error": None,
        }

        # Fetch branches AND tags from origin so any ref the caller passes
        # (release tag like `v0.2.4b1`, a branch like `main`, or a sha) is
        # locally resolvable for the reset below. `--tags` is required —
        # plain `git fetch origin` doesn't bring tags by default, so a
        # release tag would not be resolvable.
        #
        # `--force` lets a moved tag on the remote overwrite the local copy.
        # Without it, any tag that was re-tagged upstream (e.g. v0.2.1 being
        # re-pointed after a hotfix re-tag) makes `git fetch --tags` return
        # a non-zero exit even though every other ref fetched cleanly —
        # which we'd then surface as "Failed to fetch updates" to the user.
        # The in-app updater's contract is "sync me to the remote"; force-
        # overwriting a stale local tag matches that intent.
        #
        # Mit Zeitbudget und klarem Abbruch (T8f-04): ein Hänger (WLAN beim
        # Fetch) darf den Status nicht für immer auf „downloading“ lassen.
        try:
            await update_runner.run_step(
                (git_path, *git_config, "fetch", "--prune", "--tags", "--force", "origin"),
                cwd=str(app_dir),
                env=_git_auth_env(),
                label="git fetch",
            )
        except update_runner.UpdateStepError as exc:
            update_runner.log_step_failure("git fetch", exc)
            _update_status = {
                "status": "error",
                "progress": 0,
                "message": "Failed to fetch updates",
                "error": update_runner.user_error_detail(
                    exc,
                    "Der Abruf des Update-Stands aus dem Repository ist fehlgeschlagen. "
                    "Netzverbindung und GitHub-Erreichbarkeit prüfen und erneut versuchen.",
                ),
            }
            return

        # Signaturprüfung: nur ein Tag, der mit einem auf dem Pi hinterlegten Schlüssel signiert ist, wird eingespielt.
        if not update_signature.is_safe_ref_name(target_ref):
            _update_status = {
                "status": "error",
                "progress": 0,
                "message": "Update refused: invalid release name",
                "error": "Der Release-Name ist ungültig.",
            }
            return
        signature = update_signature.policy(settings.base_dir)
        if signature["enforced"]:
            signers = update_signature.signers_file(settings.base_dir)
            ok, reason = (
                (False, signature["reason"])
                if signature["reason"] or signers is None
                else await update_signature.verify_tag(git_path, app_dir, target_ref, signers)
            )
            if not ok:
                logger.error("Update abgelehnt, Signatur nicht gültig: %s", reason)
                _update_status = {
                    "status": "error",
                    "progress": 0,
                    "message": "Update refused: the release is not signed by a trusted key",
                    "error": reason,
                }
                return
            target_ref = f"refs/tags/{target_ref}"  # genau der geprüfte Tag, kein gleichnamiger Branch

        # Vor dem Wechsel: Git-Stand merken und Daten sichern. Scheitert das, wird nichts verändert.
        try:
            marker = await asyncio.to_thread(
                update_guard.prepare, app_dir, settings.base_dir, target_ref, PRINTLAB_VERSION
            )
            logger.info("Sicherung vor dem Update: %s", marker["backup_dir"])
            if await asyncio.to_thread(update_guard.ensure_systemd_guard, app_dir, sys.executable):
                logger.info("Update-Schutz in die systemd-Unit eingetragen")
        except update_guard.UpdateGuardError as exc:
            logger.error("Sicherung vor dem Update fehlgeschlagen: %s", exc)
            _update_status = {
                "status": "error",
                "progress": 0,
                "message": "Backup before the update failed, nothing was changed",
                "error": str(exc),
            }
            return

        _update_status = {
            "status": "downloading",
            "progress": 40,
            "message": "Applying updates...",
            "error": None,
        }

        # Konflikt-Altlasten vor dem Wechsel aufräumen (#Update-Crash mit
        # „Unexpected token '<<'"): Ein offener Rebase/Merge/Cherry-Pick/AM —
        # typisch nach einer händischen Git-Aktion am Gerät — lässt
        # Konfliktmarker in ausgelieferten Dateien stehen. „reset --hard"
        # schmeißt allein den Sequencer-Zustand nicht weg, also jede laufende
        # Operation explizit abbrechen. Best effort: ohne laufende Operation
        # scheitert der Abbruch harmlos und wird ignoriert.
        for abort_cmd in (("rebase", "--abort"), ("merge", "--abort"), ("cherry-pick", "--abort"), ("am", "--abort")):
            try:
                await update_runner.run_step(
                    (git_path, *git_config, *abort_cmd),
                    cwd=str(app_dir),
                    label=f"git {abort_cmd[0]}",
                    timeout=60,
                )
            except update_runner.UpdateStepError as exc:
                text = exc.detail or ""
                if (
                    "no rebase in progress" in text
                    or "No merge" in text
                    or "no cherry-pick" in text.lower()
                    or "not in the middle" in text.lower()
                ):
                    logger.debug("Kein laufender %s-Zustand: nichts abzubrechen.", abort_cmd[0])
                else:
                    logger.info(
                        "Abort-Versuch %s nicht erfolgreich (ignoriert): %s", " ".join(abort_cmd), text.strip()[:200]
                    )
            else:
                logger.warning("Laufende Git-Operation abgebrochen vor dem Update: %s", abort_cmd[0])

        # Hard reset to the target ref (clean update, no merge conflicts).
        # `target_ref` is typically a release tag like `v0.2.4b1` resolved
        # from the GitHub releases API by `_discover_target_release`. The
        # local branch name doesn't change — only HEAD moves. Falling back
        # to `origin/main` here was the source of the "in-app updater can't
        # reach beta releases" bug.
        #
        # Mit Zeitbudget (T8f-04): ein hängender Reset lässt den Status nicht
        # für immer auf „applying“ stehen.
        try:
            await update_runner.run_step(
                (git_path, *git_config, "reset", "--hard", target_ref),
                cwd=str(app_dir),
                label="git reset --hard",
            )
        except update_runner.UpdateStepError as exc:
            update_runner.log_step_failure("git reset --hard", exc)
            _update_status = {
                "status": "error",
                "progress": 0,
                "message": "Failed to apply updates",
                "error": update_runner.user_error_detail(
                    exc,
                    "Das Übernehmen des Update-Stands ist fehlgeschlagen. Der bisherige Stand bleibt "
                    "erhalten; die Einzelheiten stehen im Protokoll.",
                ),
            }
            return

        _update_status = {
            "status": "installing",
            "progress": 50,
            "message": "Installing dependencies...",
            "error": None,
        }

        # Install Python dependencies — must run from the source-code directory
        # (where requirements.txt lives). app_dir is already resolved at the top
        # of this function; see the comment there for why every step uses it
        # instead of base_dir.
        #
        # Auch hier mit Zeitbudget (T8f-04); pip bleibt wie bisher Best-Effort —
        # ein Fehler bricht das Update nicht ab, geht aber mit Grund ins Protokoll.
        try:
            await update_runner.run_step(
                (sys.executable, "-m", "pip", "install", "-r", "requirements.txt", "-q"),
                cwd=str(app_dir),
                label="pip install",
            )
        except update_runner.UpdateStepError as exc:
            logger.warning("pip install warning: %s", exc.detail or exc.message)

        # Only rebuild frontend on the device if pre-built static/index.html is missing
        # or PRINTLAB_FORCE_FRONTEND_BUILD=1 is explicitly set. Running `npm install` +
        # `vite build` on a Raspberry Pi consumes >2.5 GB RAM (OOM-freezing the system)
        # and wipes `static/` at build start via emptyOutDir.
        npm_path = _find_executable("npm")
        frontend_dir = app_dir / "frontend"
        prebuilt_index = app_dir / "static" / "index.html"
        force_frontend_build = (os.environ.get("PRINTLAB_FORCE_FRONTEND_BUILD") or "").strip().lower() in (
            "1",
            "true",
            "yes",
        )

        if npm_path and frontend_dir.exists() and (force_frontend_build or not prebuilt_index.is_file()):
            _update_status = {
                "status": "installing",
                "progress": 70,
                "message": "Building frontend...",
                "error": None,
            }

            # npm install + npm run build, beide mit Zeitbudget (T8f-04); wie
            # bisher Best-Effort — ein Freeze geht als Warnung ins Protokoll,
            # statt den Status für immer auf „installing“ zu lassen.
            try:
                await update_runner.run_step((npm_path, "install"), cwd=str(frontend_dir), label="npm install")
                await update_runner.run_step((npm_path, "run", "build"), cwd=str(frontend_dir), label="npm run build")
            except update_runner.UpdateStepError as exc:
                logger.warning("Frontend build warning: %s", exc.detail or exc.message)
        else:
            logger.info("Using pre-built static files from repository (skipping on-device npm build)")

        restarting = _schedule_restart_after_update()
        _update_status = {
            "status": "complete",
            "progress": 100,
            "message": "Update complete! PrintLab restarts in a few seconds."
            if restarting
            else "Update complete! Please restart the application.",
            "error": None,
            "restarting": restarting,
        }

        logger.info("Update completed successfully")

    except update_runner.UpdateStepError as exc:
        # Kategorisch, ohne Git-Interna (T8f-11); der volle Grund steht im Protokoll.
        update_runner.log_step_failure("Update", exc)
        _update_status = {
            "status": "error",
            "progress": 0,
            "message": "Update aborted",
            "error": exc.message,
        }

    except Exception as e:
        logger.error("Update failed: %s", e)
        _update_status = {
            "status": "error",
            "progress": 0,
            "message": "Update failed",
            "error": "Update failed unexpectedly",
        }


@router.post("/apply")
async def apply_update(
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    _: User | None = RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
    allow_downgrade: bool = Query(
        default=False,
        description="Bewusstes Downgrade bestätigen: Zielversion ist älter als die installierte Version.",
    ),
):
    """Apply available update (git pull + rebuild).

    Downgrades sind bewusst ausgeschlossen (T8f-03): ``_discover_target_release`` kann ein älteres
    Release wählen (Beta abgewählt nach einem Beta-Install, umgezogene Tags), ein „erfolgreiches“
    Update würde still den neueren Stand wegwerfen. Ohne ``allow_downgrade=true`` kommt 409 mit
    Meldung; mit dem Parameter gilt das Downgrade als bestätigt.
    """
    global _update_status

    async with _apply_update_lock:
        # Doppelstart-Race (T8f-02): Check und Status-Setzen ohne Awaits dazwischen. Vor der ersten
        # Await (Release-Discovery) steht der Status fest auf „läuft“, damit der zweite POST nicht
        # mehr durch dieselbe Schleife geht.
        if _update_status["status"] in ["downloading", "installing"]:
            return JSONResponse(
                status_code=409,
                content={
                    "success": False,
                    "message": "Update already in progress",
                    "status": _update_status,
                },
            )
        _update_status = {
            "status": "downloading",
            "progress": 0,
            "message": "Starting update...",
            "error": None,
        }

        # Check for managed deployment shapes that own the update lifecycle.
        # HA addons are also Docker, so check HA first to surface the more
        # specific message.
        if _is_ha_addon():
            _update_status = {"status": "idle", "progress": 0, "message": "", "error": None}
            return {
                "success": False,
                "is_ha_addon": True,
                "is_docker": True,
                "message": (
                    "PrintLab is running as a Home Assistant addon. "
                    "Updates are managed by the Home Assistant Supervisor "
                    "(Settings → Add-ons → PrintLab → Update)."
                ),
            }
        if _is_docker_environment():
            _update_status = {"status": "idle", "progress": 0, "message": "", "error": None}
            return {
                "success": False,
                "is_docker": True,
                "message": (
                    "Docker installations cannot be updated in-app. "
                    "Please update via Docker Compose: "
                    "git pull && docker compose build --pull && docker compose up -d"
                ),
            }
        if _is_windows_installer_install():
            _update_status = {"status": "idle", "progress": 0, "message": "", "error": None}
            # The installer layout has no ``.git`` and no bundled ``git.exe`` —
            # the git-fetch path would fail. Frontend swaps the "Update now"
            # button for a Download Installer link via update_method, so this
            # branch is only reached if /apply is hit directly.
            return {
                "success": False,
                "is_windows_installer": True,
                "message": (
                    "Windows installations are updated by re-running the installer. "
                    "Download the latest installer from the PrintLab releases page."
                ),
            }

        # Discover which release tag to install. Resolved here (where we have
        # a DB session) and passed into the background task; the BG task can't
        # reuse this request's session since FastAPI closes it on response.
        target_ref = await _discover_target_release(db)
        if target_ref is None:
            _update_status = {"status": "idle", "progress": 0, "message": "", "error": None}
            return {
                "success": False,
                "message": (
                    "Could not determine a release to install. Either GitHub is "
                    "unreachable or no release matches your update channel "
                    "(check the include_beta_updates setting)."
                ),
            }

        # Downgrade-Schutz (T8f-03): das Ziel gegen die laufende Version vergleichen. Ohne
        # Bestätigung kein Wechsel auf einen älteren (oder denselben) Stand.
        target_version = target_ref.lstrip("v")
        if not is_newer_version(target_version, PRINTLAB_VERSION):
            same_version = parse_version(target_version)[:4] == parse_version(PRINTLAB_VERSION)[:4]
            _update_status = {"status": "idle", "progress": 0, "message": "", "error": None}
            if same_version:
                detail = (
                    f"Release {target_ref} entspricht der installierten Version {PRINTLAB_VERSION}. "
                    "Es gibt nichts zu installieren."
                )
            else:
                detail = (
                    f"Release {target_ref} ist älter als die installierte Version {PRINTLAB_VERSION} "
                    "(Downgrade). Ein Update würde hier ohne Warnung den neueren Stand entfernen."
                )
            if not allow_downgrade:
                logger.warning("Update abgewiesen (Downgrade-Guard): %s", detail)
                raise HTTPException(
                    409,
                    detail=f"{detail} Wer es trotzdem will, bestätigt das Downgrade mit allow_downgrade=true.",
                )
            logger.warning("Bestätigtes Downgrade: %s", detail)

        # Start update in background
        background_tasks.add_task(_perform_update, target_ref)

        _update_status = {
            "status": "downloading",
            "progress": 10,
            "message": "Starting update...",
            "error": None,
        }

        return {
            "success": True,
            "message": "Update started",
            "status": _update_status,
        }


@router.get("/status")
async def get_update_status(
    _: User | None = RequirePermissionIfAuthEnabled(Permission.SYSTEM_READ),
):
    """Get current update status (plus a notice if the last update was rolled back automatically).

    Der Update-Zustand ist prozesslokal (T8f-18); nach einem Neustart mitten im Update liest diese
    Abfrage die Marke ``update_pending.json`` des Update-Schutzes und meldet die Operation als
    „unterbrochen“, statt „idle“ zu verlauten. Wiederholen heißt: erneut ``POST /updates/apply`` —
    der Guard prüft beim Start, ob der neue Stand stabil läuft, und rollt sonst zurück.
    """
    marker = update_guard.read_marker(settings.base_dir)
    interrupted = marker is not None and _update_status["status"] not in ("downloading", "installing")
    response = {
        **_update_status,
        "status": "interrupted" if interrupted and _update_status["status"] == "idle" else _update_status["status"],
        "message": (
            "Es ist eine unterbrochene Update-Operation offen (Vermerk nach dem letzten Neustart); "
            "erneut „Update anwenden“ drücken, um fortzusetzen oder den Guard zurückbauen zu lassen."
            if interrupted
            else _update_status["message"]
        ),
        "rolled_back": update_guard.read_rollback_notice(settings.base_dir),
        "signature_enforced": update_signature.policy(settings.base_dir)["enforced"],
    }
    if interrupted and isinstance(marker, dict):
        response["interrupted_marker"] = {
            "target_ref": marker.get("target_ref"),
            "previous_version": marker.get("previous_version"),
            "started_at": marker.get("started_at"),
            "starts": marker.get("starts"),
        }
    return response


@router.get("/signature-check")
async def check_update_signature(
    tag: str | None = Query(default=None, max_length=100),
    _: User | None = RequirePermissionIfAuthEnabled(Permission.SYSTEM_READ),
):
    """Diagnose der SSH-Update-Signatur (erlaubte Schlüssel, ssh-keygen, optional Tag-Prüfung)."""
    return await update_signature.diagnose_signature(
        _find_executable("git"),
        settings.app_dir,
        settings.base_dir,
        tag=tag,
    )


@router.get("/backups")
async def list_update_backups(
    _: User | None = RequirePermissionIfAuthEnabled(Permission.SYSTEM_READ),
):
    """Die automatischen Sicherungen vor Updates (neueste zuerst) und ob sich eine wiederherstellen lässt."""
    return {
        "backups": await asyncio.to_thread(update_guard.list_backups, settings.base_dir),
        "restore_pending": update_guard.restore_pending(settings.base_dir),
        "restored": update_guard.read_restore_notice(settings.base_dir),
        "can_restore": update_guard.guard_in_unit() and os.environ.get("PRINTLAB_AUTO_RESTART") == "1",
    }


@router.post("/backups/{name}/restore")
async def restore_update_backup(
    name: str,
    db: AsyncSession = Depends(get_db),
    _: User | None = RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
):
    """Eine Sicherung beim nächsten Start wiederherstellen und den Dienst dafür neu starten.

    Nur mit eingeschalteter Anmeldung: das Einspielen ersetzt die Datenbank samt Benutzern.
    """
    if not await is_auth_enabled(db):
        raise HTTPException(403, "Wiederherstellen nur mit eingeschalteter Anmeldung.")
    if not (update_guard.guard_in_unit() and os.environ.get("PRINTLAB_AUTO_RESTART") == "1"):
        raise HTTPException(
            409, "Wiederherstellen geht nur mit dem Update-Schutz im Dienst (Installer erneut ausführen)."
        )
    try:
        await asyncio.to_thread(update_guard.request_restore, settings.base_dir, name)
    except update_guard.UpdateGuardError as exc:
        raise HTTPException(400, str(exc)) from exc
    logger.warning("Wiederherstellung der Sicherung %s angefordert", name)
    _schedule_restart_after_update()
    return {"success": True, "name": name}


@router.post("/restore-notice/dismiss")
async def dismiss_restore_notice(
    _: User | None = RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
):
    update_guard.clear_restore_notice(settings.base_dir)
    return {"ok": True}


@router.post("/rollback-notice/dismiss")
async def dismiss_rollback_notice(
    _: User | None = RequirePermissionIfAuthEnabled(Permission.SETTINGS_UPDATE),
):
    """Hide the notice about an automatic rollback."""
    update_guard.clear_rollback_notice(settings.base_dir)
    return {"ok": True}
