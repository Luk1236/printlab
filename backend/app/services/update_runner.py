"""Unteraufrufe des In-App-Updaters mit Zeitbudget (T8f-04).

``git fetch``/``git reset``/pip/npm liefen in :mod:`backend.app.api.routes.updates` ohne Zeitlimit
und warteten schlicht auf ``process.communicate()``. Hängt ein Schritt — WLAN-Ausfall beim Fetch,
ein nicht erreichbarer Paket-Index, ein npm-Freeze (der OOM-Kommentar im Updater kennt den Fall) —
blieb ``/updates/status`` dauerhaft auf „installing“/„downloading“ und sperrte jeden neuen
Update-Versuch (der Doppelstart-Guard, T8f-02). Hier laufen alle Schritte über :func:`run_step`:
Zeitbudget, Prozess nach Ablauf getötet, Abbruch mit :class:`UpdateStepError` — die Route setzt
daraufhin den Status auf „error“ mit einer klaren Meldung statt ewigem „installing“.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import sys
from collections.abc import Sequence

logger = logging.getLogger(__name__)

# 600 s pro Schritt, im Rahmen des Start-Budgets des Guards (TimeoutStartSec=900): pip gegen einen
# langsamen Index darf dauern, aber nicht ewig — und ein hängender Schritt darf den Status nicht
# für immer einfrieren.
UPDATE_EXEC_TIMEOUT_SECONDS = 600


class UpdateStepError(RuntimeError):
    """Ein Update-Schritt ist fehlgeschlagen.

    ``message`` ist für den Update-Status gedacht (kategorisch, keine Internas, T8f-11);
    ``detail`` trägt stderr/Returncode-Grund und gehört ins Protokoll.
    """

    def __init__(self, message: str, *, detail: str = ""):
        super().__init__(message)
        self.message = message
        self.detail = detail


class UpdateStepTimeout(UpdateStepError):
    """Ein Schritt hat das Zeitbudget überschritten und wurde abgebrochen."""

    def __init__(self, label: str, timeout: int):
        super().__init__(
            f"{label} hängte über {timeout} Sekunden und wurde abgebrochen. Der Update-Vorgang ist "
            "abgebrochen; bitte später erneut versuchen.",
            detail=f"{label}: nach {timeout} s ohne Ende, Prozess getötet",
        )


async def run_step(
    cmd: Sequence[str],
    *,
    cwd: str,
    env: dict[str, str] | None = None,
    label: str,
    timeout: int | None = None,
) -> tuple[bytes, bytes]:
    """Ein Unterauftrag mit Zeitbudget ausführen.

    Bei Timeout wird der Prozess getötet und :class:`UpdateStepTimeout` geworfen; bei
    ``returncode != 0`` :class:`UpdateStepError`. Die Fehlerausgabe wird als ``detail``
    mitgeführt (für ``logger.error`` durch den Aufrufer), an die Oberfläche geht nur die
    kategorische Meldung.
    """
    if timeout is None:
        timeout = UPDATE_EXEC_TIMEOUT_SECONDS
    try:
        process = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=cwd,
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError as exc:
        raise UpdateStepError(f"{label} konnte nicht gestartet werden: {exc}", detail=str(exc)) from exc
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
    except TimeoutError:
        process.kill()
        try:
            await process.communicate()
        except (OSError, asyncio.CancelledError):
            logger.debug("Update-Schritt %s: Prozess nach Timeout nicht erreichbar", label)
        raise UpdateStepTimeout(label, timeout) from None
    if process.returncode != 0:
        stderr_text = (stderr or b"").decode("utf-8", "replace")
        raise UpdateStepError(
            f"{label} ist fehlgeschlagen (Exitcode {process.returncode}).",
            detail=stderr_text,
        )
    return stdout, stderr


def log_step_failure(label: str, exc: UpdateStepError) -> None:
    """Detail eines fehlgeschlagenen Schritts ins Log, Meldung in den Status (T8f-11-Muster)."""
    logger.error("Update-Schritt fehlgeschlagen: %s — %s", label, exc.detail or exc.message)


def user_error_detail(exc: UpdateStepError, generic: str) -> str:
    """Meldung für den Update-Status: bei Timeout der konkrete Grund, sonst die kategorische Meldung."""
    return exc.message if isinstance(exc, UpdateStepTimeout) else generic


# --- Deployment-Formen und Update-Quelle -------------------------------------
# Aus updates.py herausgezogen (Dateigrößen-Budget); die Route hält Aliase auf denselben
# Namen, damit Patch-Ziele und Antwortformate stabil bleiben.

# Mount points the shipped compose file gives PrintLab. Only these are
# consulted when guessing the compose directory — an arbitrary bind mount
# (a NAS share, an external library root) says nothing about where the
# compose file lives.
_COMPOSE_BIND_MOUNTPOINTS = ("/app/data", "/app/logs")

# A named volume resolves to ``.../docker/volumes/<project>_printlab_data/_data``
# in mountinfo. That names the compose *project* but reveals nothing about
# the directory holding the compose file, so these entries are skipped.
_DOCKER_NAMED_VOLUME_ROOT = re.compile(r"/docker/volumes/[^/]+/_data/?$")


def is_docker_environment() -> bool:
    """Detect if running inside a Docker container."""
    if os.path.exists("/.dockerenv"):
        return True
    try:
        with open("/proc/1/cgroup") as f:
            if "docker" in f.read():
                return True
    except (FileNotFoundError, PermissionError):
        pass  # cgroup file unavailable; continue with other detection methods
    # Check container runtime hint (systemd sets this for Docker/podman,
    # but NOT for LXC/LXD — avoids false positives on Proxmox containers)
    try:
        with open("/run/systemd/container") as f:
            runtime = f.read().strip()
            if runtime in ("docker", "podman", "oci"):
                return True
    except (FileNotFoundError, PermissionError):
        pass
    return False


def compose_dir_from_mountinfo() -> str | None:
    """Guess the host directory holding the compose file, or None (#2664).

    ``docker compose pull`` only works from the directory containing the
    compose file, so the command the update box prints is unusable until the
    user remembers where that is.

    ``/proc/self/mountinfo`` exposes the *host* side of a bind mount in its
    root field: a ``./data:/app/data`` line in the compose file surfaces as
    ``/opt/printlab/data``, whose parent is the compose directory. The leaf
    must match the mount point's own name before we take the parent —
    ``/mnt/nas/prints:/app/data`` is a bind mount whose parent is emphatically
    not a compose directory.

    This is a guess and is treated as one — it only ever prefills the setting
    the user can overwrite. The root field is relative to the *mounted device*
    rather than to the host's ``/``, so a compose directory that sits under a
    separate mount loses that mount's own prefix. Nothing inside the container
    can tell the two apart, which is precisely why the field is editable. The
    shipped compose file uses named volumes, for which nothing is inferable
    at all.
    """
    try:
        with open("/proc/self/mountinfo") as f:
            lines = f.readlines()
    except OSError:
        return None

    for line in lines:
        parts = line.split()
        # mountID parentID major:minor root mountPoint ...
        if len(parts) < 5:
            continue
        root, mount_point = parts[3], parts[4]
        if mount_point not in _COMPOSE_BIND_MOUNTPOINTS:
            continue
        if _DOCKER_NAMED_VOLUME_ROOT.search(root):
            continue
        parent, _, leaf = root.rstrip("/").rpartition("/")
        if parent and leaf == mount_point.rsplit("/", 1)[-1]:
            return parent
    return None


def is_ha_addon() -> bool:
    """Detect if running as a Home Assistant Supervisor addon.

    HA Supervisor injects ``SUPERVISOR_TOKEN`` into every addon container;
    the variable is not set in any other environment, so a single env-var
    check is sufficient with no false-positive surface.
    """
    return bool(os.environ.get("SUPERVISOR_TOKEN"))


def is_windows_installer_install() -> bool:
    """Detect a Windows install that came from the Inno Setup installer.

    The installer stages backend source via ``shutil.copytree`` (no ``.git``
    directory) and does not bundle ``git.exe`` — so the git-fetch-and-reset
    update path used everywhere else is structurally inoperable here. We
    surface this as a distinct ``update_method`` and direct the user at the
    release asset instead.

    A Windows developer running from a real ``git clone`` keeps the git
    path (``.git`` present), so this only catches installer users.
    """
    if sys.platform != "win32":
        return False
    from backend.app.core.config import settings as app_settings

    return not (app_settings.app_dir / ".git").exists()


def find_windows_installer_asset(release_data: dict) -> str | None:
    """Pick the Windows installer .exe out of a GitHub release's assets list.

    Both filenames the workflow uploads end in ``windows-x64-setup.exe``
    (versioned ``printlab-<version>-windows-x64-setup.exe`` and the
    unversioned alias ``printlab-windows-x64-setup.exe`` on non-daily tags
    only). Either works as a download URL; we prefer the versioned form
    because it's the one guaranteed to exist on every release including
    dailies.
    """
    assets = release_data.get("assets") or []
    versioned: str | None = None
    unversioned: str | None = None
    for asset in assets:
        name = asset.get("name") or ""
        url = asset.get("browser_download_url")
        if not isinstance(name, str) or not isinstance(url, str):
            continue
        if not name.endswith("windows-x64-setup.exe"):
            continue
        if name == "printlab-windows-x64-setup.exe":
            unversioned = url
        else:
            versioned = url
    return versioned or unversioned
