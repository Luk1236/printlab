"""Integration tests for Updates API endpoints."""

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, mock_open, patch

import pytest
from httpx import AsyncClient

from backend.app.core.config import GITHUB_REPO


class TestUpdatesAPI:
    @pytest.fixture(autouse=True)
    def _no_update_backup(self):
        """The update backup/rollback guard has its own tests; here git and the data dir are mocked."""
        with (
            patch("backend.app.services.update_guard.prepare", return_value={"backup_dir": "x"}),
            patch("backend.app.services.update_guard.ensure_systemd_guard", return_value=False),
            # Der Ausweg über git-Tags soll in diesen Tests nie das echte Netz erreichen (eigene Tests unten).
            patch("backend.app.api.routes.updates._git_tag_releases", return_value=[]),
        ):
            yield

    @pytest.fixture(autouse=True)
    def _reset_update_status(self):
        """Isolate the module-global ``_update_status`` between tests.

        ``POST /updates/apply`` short-circuits (line 850) when ``_update_status``
        is ``"downloading"``/``"installing"``, returning a payload WITHOUT the
        per-branch keys (``is_windows_installer`` etc.). A prior test that let an
        apply flow run leaves the global mid-update, so a later test in the same
        parallel worker hits the guard instead of its intended branch. This is
        order-dependent — it passes locally but flakes on CI's sharded run
        (``test_apply_update_windows_installer_rejection`` KeyError). Reset to
        idle before every test so the guard never fires spuriously.
        """
        from backend.app.api.routes import updates as updates_module

        updates_module._update_status = {"status": "idle", "progress": 0, "message": "", "error": None}
        yield

    @pytest.mark.asyncio
    async def test_get_version(self, async_client: AsyncClient):
        response = await async_client.get("/api/v1/updates/version")
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_apply_update_docker_rejection(self, async_client: AsyncClient):
        with (
            patch("backend.app.api.routes.updates._is_ha_addon", return_value=False),
            patch("backend.app.api.routes.updates._is_docker_environment", return_value=True),
        ):
            response = await async_client.post("/api/v1/updates/apply")
        result = response.json()
        assert result["success"] is False
        assert result["is_docker"] is True
        assert result.get("is_ha_addon") is not True
        # Docker message tells the user to docker compose, not HA.
        assert "Docker Compose" in result["message"]

    @pytest.mark.asyncio
    async def test_apply_update_ha_addon_rejection(self, async_client: AsyncClient):
        """HA addons are also Docker, so the route must check HA first and
        return the HA-specific message — otherwise users see "run docker
        compose" advice they can't follow."""
        with (
            patch("backend.app.api.routes.updates._is_ha_addon", return_value=True),
            patch("backend.app.api.routes.updates._is_docker_environment", return_value=True),
        ):
            response = await async_client.post("/api/v1/updates/apply")
        result = response.json()
        assert result["success"] is False
        assert result["is_ha_addon"] is True
        assert result["is_docker"] is True
        assert "Home Assistant" in result["message"]
        assert "Docker Compose" not in result["message"]

    @pytest.mark.asyncio
    async def test_apply_update_non_docker(self, async_client: AsyncClient):
        """Test non-Docker path - mock _perform_update + _discover_target_release
        to prevent side effects (network call to GitHub releases API + actual
        git/pip subprocesses)."""
        with (
            patch("backend.app.api.routes.updates._is_ha_addon", return_value=False),
            patch("backend.app.api.routes.updates._is_docker_environment", return_value=False),
            patch(
                "backend.app.api.routes.updates._discover_target_release",
                new_callable=AsyncMock,
                return_value="v9.9.9",
            ),
            patch("backend.app.api.routes.updates._perform_update", new_callable=AsyncMock),
        ):
            response = await async_client.post("/api/v1/updates/apply")
        assert response.json()["success"] is True

    def test_is_docker_with_dockerenv(self):
        from backend.app.api.routes.updates import _is_docker_environment

        with patch("os.path.exists", return_value=True):
            assert _is_docker_environment() is True

    def test_is_ha_addon_detects_supervisor_token(self):
        """HA Supervisor sets SUPERVISOR_TOKEN on every addon container.
        That env-var alone is the canonical HA-addon signal."""
        from backend.app.api.routes.updates import _is_ha_addon

        with patch.dict("os.environ", {"SUPERVISOR_TOKEN": "abc123"}, clear=False):
            assert _is_ha_addon() is True

    def test_is_ha_addon_false_outside_supervisor(self):
        from backend.app.api.routes.updates import _is_ha_addon

        with patch.dict("os.environ", {}, clear=True):
            assert _is_ha_addon() is False

    def test_is_ha_addon_empty_token_treated_as_unset(self):
        """An empty string is not a real token — guard against shells that
        export the variable empty."""
        from backend.app.api.routes.updates import _is_ha_addon

        with patch.dict("os.environ", {"SUPERVISOR_TOKEN": ""}, clear=False):
            assert _is_ha_addon() is False

    @pytest.mark.asyncio
    async def test_check_returns_ha_addon_flag_and_method(self, async_client: AsyncClient):
        """`/updates/check` must surface the deployment shape so the frontend
        can pick the right CTA. HA must take precedence over Docker because
        HA addons run *inside* a Docker container — checking docker first
        would mis-classify them."""
        import httpx as _httpx

        fake_release = {
            "tag_name": "v999.9.9",
            "name": "Far Future Release",
            "body": "",
            "html_url": "https://example.invalid/r",
            "published_at": "2099-01-01T00:00:00Z",
        }

        class _Resp:
            status_code = 200

            def raise_for_status(self):
                return None

            def json(self):
                return [fake_release]

        class _FakeClient:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *_):
                return None

            async def get(self, *_, **__):
                return _Resp()

        with (
            patch.object(_httpx, "AsyncClient", _FakeClient),
            patch("backend.app.api.routes.updates._is_ha_addon", return_value=True),
            patch("backend.app.api.routes.updates._is_docker_environment", return_value=True),
        ):
            response = await async_client.get("/api/v1/updates/check")
        body = response.json()
        assert body["is_ha_addon"] is True
        assert body["update_method"] == "ha_addon"
        # is_docker is preserved alongside so older frontend bundles still
        # hit a managed-deployment branch (degrades to Docker UX) instead of
        # rendering the in-app Install button.
        assert body["is_docker"] is True

    @pytest.mark.asyncio
    async def test_check_docker_only_returns_docker_method(self, async_client: AsyncClient):
        import httpx as _httpx

        fake_release = {
            "tag_name": "v999.9.9",
            "name": "Far Future Release",
            "body": "",
            "html_url": "https://example.invalid/r",
            "published_at": "2099-01-01T00:00:00Z",
        }

        class _Resp:
            status_code = 200

            def raise_for_status(self):
                return None

            def json(self):
                return [fake_release]

        class _FakeClient:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *_):
                return None

            async def get(self, *_, **__):
                return _Resp()

        with (
            patch.object(_httpx, "AsyncClient", _FakeClient),
            patch("backend.app.api.routes.updates._is_ha_addon", return_value=False),
            patch("backend.app.api.routes.updates._is_docker_environment", return_value=True),
        ):
            response = await async_client.get("/api/v1/updates/check")
        body = response.json()
        assert body["is_ha_addon"] is False
        assert body["is_docker"] is True
        assert body["update_method"] == "docker"

    @pytest.mark.asyncio
    async def test_check_backs_off_after_github_rate_limit(self, async_client: AsyncClient):
        """#1420: once GitHub returns 403 with X-RateLimit-Remaining=0, the
        next call must short-circuit on the backoff window instead of hitting
        api.github.com again. Otherwise the user's logs flood with rate-limit
        errors and PrintLab keeps adding to whatever throttle GitHub applies."""
        import time

        import httpx as _httpx

        import backend.app.api.routes.updates as updates_module

        # Reset module-level backoff state between tests.
        updates_module._github_rate_limit_until = 0.0

        # Future reset time, ~10 minutes ahead — the backoff window we expect.
        future_reset = time.time() + 600

        class _RateLimitedResp:
            status_code = 403
            headers = {
                "X-RateLimit-Remaining": "0",
                "X-RateLimit-Reset": str(int(future_reset)),
            }
            text = "API rate limit exceeded"

            def raise_for_status(self):
                raise _httpx.HTTPStatusError("403", request=None, response=self)

            def json(self):
                return {"message": "API rate limit exceeded"}

        call_counter = {"n": 0}

        class _FakeClient:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *_):
                return None

            async def get(self, *_, **__):
                call_counter["n"] += 1
                return _RateLimitedResp()

        try:
            with patch.object(_httpx, "AsyncClient", _FakeClient):
                first = await async_client.get("/api/v1/updates/check")
                second = await async_client.get("/api/v1/updates/check")
        finally:
            updates_module._github_rate_limit_until = 0.0

        # First request reached httpx; second short-circuited on the backoff.
        assert call_counter["n"] == 1

        first_body = first.json()
        second_body = second.json()
        assert "rate limit" in (first_body.get("error") or "").lower()
        assert "rate limit" in (second_body.get("error") or "").lower()
        # Backoff window roughly matches the X-RateLimit-Reset header.
        assert second_body.get("retry_after_seconds", 0) > 0

    def test_parse_version(self):
        from backend.app.api.routes.updates import parse_version

        assert parse_version("0.1.5")[:3] == (0, 1, 5)

    def test_is_newer_version(self):
        from backend.app.api.routes.updates import is_newer_version

        assert is_newer_version("0.1.5", "0.1.5b7") is True

    def test_parse_github_remote_recognises_ssh_https_and_dotgit(self):
        """`_parse_github_remote` must accept the four canonical forms `git
        remote -v` prints; anything else returns None so callers can treat
        it as 'reset to expected URL'."""
        from backend.app.api.routes.updates import _parse_github_remote

        assert _parse_github_remote("git@github.com:Luk1236/printlab.git") == (
            "Luk1236",
            "printlab",
        )
        assert _parse_github_remote("git@github.com:Luk1236/printlab") == (
            "Luk1236",
            "printlab",
        )
        assert _parse_github_remote("https://github.com/Luk1236/printlab.git") == (
            "Luk1236",
            "printlab",
        )
        assert _parse_github_remote("https://github.com/Luk1236/printlab") == (
            "Luk1236",
            "printlab",
        )
        # Non-GitHub host → None (we don't claim ownership over arbitrary
        # forge URLs).
        assert _parse_github_remote("git@gitlab.com:Luk1236/printlab.git") is None
        # Empty / malformed → None.
        assert _parse_github_remote("") is None
        assert _parse_github_remote("not-a-url") is None
        assert _parse_github_remote("https://github.com/maziggy") is None  # no /repo

    @pytest.mark.asyncio
    async def test_perform_update_preserves_ssh_origin_when_pointing_at_correct_repo(self, tmp_path):
        """Regression for the developer-checkout footgun: if origin already
        points at github.com/Luk1236/printlab via SSH, the updater must
        leave it alone instead of clobbering it with HTTPS. Pre-fix, every
        Apply Update click rewrote `git@github.com:...` to `https://...`,
        breaking subsequent `git push` for any developer testing the
        upgrade flow against their own checkout."""
        from backend.app.api.routes import updates as updates_module

        app_dir = tmp_path / "app"
        data_dir = tmp_path / "app" / "data"
        app_dir.mkdir()
        data_dir.mkdir()
        (app_dir / "requirements.txt").write_text("fastapi\n")

        calls: list[dict] = []

        async def fake_create_subprocess_exec(*args, **kwargs):
            calls.append({"args": args, "cwd": kwargs.get("cwd")})
            proc = MagicMock()
            # When the updater asks `git remote get-url origin`, return the
            # SSH URL. Every other subprocess returns successfully with no
            # output.
            if "get-url" in args and "origin" in args:
                proc.communicate = AsyncMock(return_value=(f"git@github.com:{GITHUB_REPO}.git\n".encode(), b""))
            else:
                proc.communicate = AsyncMock(return_value=(b"", b""))
            proc.returncode = 0
            return proc

        with (
            patch.object(updates_module.settings, "base_dir", data_dir),
            patch.object(updates_module.settings, "app_dir", app_dir),
            patch.object(updates_module, "_find_executable", return_value="/usr/bin/git"),
            patch.object(
                updates_module.asyncio,
                "create_subprocess_exec",
                side_effect=fake_create_subprocess_exec,
            ),
        ):
            await updates_module._perform_update("v0.2.4b1")

        # The updater MUST NOT have run `git remote set-url origin <https>`
        # because origin already pointed at the right repo over SSH.
        set_url_calls = [c for c in calls if "set-url" in c["args"] and "origin" in c["args"]]
        assert not set_url_calls, (
            "Updater clobbered an SSH origin pointing at the correct repo. "
            "Captured set-url calls: " + repr([c["args"] for c in set_url_calls])
        )

    @pytest.mark.asyncio
    async def test_perform_update_resets_origin_when_pointing_elsewhere(self, tmp_path):
        """Defensive: if origin points at a fork or unrelated repo (or is
        missing), the updater should still rewrite it to the canonical
        HTTPS URL so subsequent fetch / reset works against the right
        repo. This is the original behaviour that the SSH-preservation
        fix above must NOT regress."""
        from backend.app.api.routes import updates as updates_module
        from backend.app.core.config import GITHUB_REPO

        app_dir = tmp_path / "app"
        data_dir = tmp_path / "app" / "data"
        app_dir.mkdir()
        data_dir.mkdir()
        (app_dir / "requirements.txt").write_text("fastapi\n")

        calls: list[dict] = []

        async def fake_create_subprocess_exec(*args, **kwargs):
            calls.append({"args": args, "cwd": kwargs.get("cwd")})
            proc = MagicMock()
            # origin is set to a fork — must be rewritten.
            if "get-url" in args and "origin" in args:
                proc.communicate = AsyncMock(return_value=(b"git@github.com:somefork/bambuddy.git\n", b""))
            else:
                proc.communicate = AsyncMock(return_value=(b"", b""))
            proc.returncode = 0
            return proc

        with (
            patch.object(updates_module.settings, "base_dir", data_dir),
            patch.object(updates_module.settings, "app_dir", app_dir),
            patch.object(updates_module, "_find_executable", return_value="/usr/bin/git"),
            patch.object(
                updates_module.asyncio,
                "create_subprocess_exec",
                side_effect=fake_create_subprocess_exec,
            ),
        ):
            await updates_module._perform_update("v0.2.4b1")

        set_url_calls = [c for c in calls if "set-url" in c["args"] and "origin" in c["args"]]
        assert set_url_calls, "Updater must rewrite origin when it points at a fork."
        rewritten_to = set_url_calls[0]["args"][-1]
        assert rewritten_to == f"https://github.com/{GITHUB_REPO}.git", (
            f"Expected origin to be reset to canonical HTTPS URL; got: {rewritten_to}"
        )

    @pytest.mark.asyncio
    async def test_perform_update_resets_to_target_ref_not_hardcoded_main(self, tmp_path):
        """Regression for the hardcoded-`origin/main` limitation: the in-app
        updater must reset to the caller-supplied target ref (typically a
        release tag like `v0.2.4b1` discovered from the GitHub releases API)
        so beta releases that don't live on main can actually be installed.
        Pre-fix, `_perform_update` issued `git reset --hard origin/main`
        verbatim and silently no-op'd whenever the latest release wasn't on
        main — leaving a 0.2.3.x user clicking *Apply Update* stranded on
        0.2.3.x. Also asserts the fetch step uses `--tags` so a tag ref is
        actually resolvable post-fetch."""
        from backend.app.api.routes import updates as updates_module

        app_dir = tmp_path / "app"
        data_dir = tmp_path / "app" / "data"
        app_dir.mkdir()
        data_dir.mkdir()
        (app_dir / "requirements.txt").write_text("fastapi\n")

        calls: list[dict] = []

        async def fake_create_subprocess_exec(*args, **kwargs):
            calls.append({"args": args, "cwd": kwargs.get("cwd")})
            proc = MagicMock()
            if "get-url" in args and "origin" in args:
                proc.communicate = AsyncMock(return_value=(f"git@github.com:{GITHUB_REPO}.git\n".encode(), b""))
            else:
                proc.communicate = AsyncMock(return_value=(b"", b""))
            proc.returncode = 0
            return proc

        with (
            patch.object(updates_module.settings, "base_dir", data_dir),
            patch.object(updates_module.settings, "app_dir", app_dir),
            patch.object(updates_module, "_find_executable", return_value="/usr/bin/git"),
            patch.object(
                updates_module.asyncio,
                "create_subprocess_exec",
                side_effect=fake_create_subprocess_exec,
            ),
        ):
            await updates_module._perform_update("v0.2.4b1")

        # Reset target must be the caller-supplied ref, not "origin/main".
        reset_calls = [c for c in calls if "reset" in c["args"] and "--hard" in c["args"]]
        assert reset_calls, "git reset must be invoked"
        reset_target = reset_calls[0]["args"][-1]
        assert reset_target == "v0.2.4b1", (
            f"Expected reset target to be the caller-supplied ref 'v0.2.4b1'; "
            f"got {reset_target!r}. Regression to a hardcoded 'origin/main' "
            "would re-introduce the in-app-updater-can't-install-betas bug."
        )

        # Fetch must include --tags so v0.2.4b1 (a tag) is locally resolvable.
        fetch_calls = [c for c in calls if "fetch" in c["args"]]
        assert fetch_calls
        assert "--tags" in fetch_calls[0]["args"], (
            "Fetch must use --tags so release-tag refs (the production path "
            "for tag-based updates) are resolvable for the subsequent reset. "
            f"Captured fetch call: {fetch_calls[0]['args']}"
        )
        # Fetch must include --force so a re-pointed tag on the remote
        # (common after re-tagging a release post-release-notes edit) doesn't
        # surface as "Failed to fetch updates" to the user just because their
        # local copy of the moved tag would be clobbered. The relevant target
        # ref is fetched fine; we only want git's tag-clobber to be silent.
        assert "--force" in fetch_calls[0]["args"], (
            "Fetch must use --force so re-pointed tags on the remote don't "
            "fail the whole fetch (the rest of the refs update cleanly). "
            f"Captured fetch call: {fetch_calls[0]['args']}"
        )

    def _run_update(self, tmp_path, tag, policy, verify=None):
        """Run _perform_update with fake git; returns the recorded git calls and the final status."""
        import asyncio

        from backend.app.api.routes import updates as updates_module

        app_dir = tmp_path / "app"
        data_dir = app_dir / "data"
        data_dir.mkdir(parents=True)
        (app_dir / "requirements.txt").write_text("fastapi\n")
        calls: list[tuple] = []

        async def fake_exec(*args, **kwargs):
            calls.append(args)
            proc = MagicMock()
            out = f"git@github.com:{GITHUB_REPO}.git\n".encode() if "get-url" in args else b""
            proc.communicate = AsyncMock(return_value=(out, b""))
            proc.returncode = 0
            return proc

        signers = tmp_path / "allowed"
        signers.write_text('x namespaces="git" ssh-ed25519 AAAA\n')
        with (
            patch.object(updates_module.settings, "base_dir", data_dir),
            patch.object(updates_module.settings, "app_dir", app_dir),
            patch.object(updates_module, "_find_executable", return_value="/usr/bin/git"),
            patch.object(updates_module.asyncio, "create_subprocess_exec", side_effect=fake_exec),
            patch.object(updates_module.update_signature, "policy", return_value=policy),
            patch.object(updates_module.update_signature, "signers_file", return_value=signers),
            patch.object(
                updates_module.update_signature, "verify_tag", new=verify or AsyncMock(return_value=(True, ""))
            ),
        ):
            asyncio.run(updates_module._perform_update(tag))
            return calls, dict(updates_module._update_status)

    def test_unsigned_release_is_refused_and_nothing_is_changed(self, tmp_path):
        verify = AsyncMock(return_value=(False, "Der Tag v9.9.9 ist nicht gültig signiert (keine Signatur)."))
        calls, status = self._run_update(tmp_path, "v9.9.9", {"enforced": True, "reason": None}, verify)
        assert status["status"] == "error" and "not signed" in status["message"]
        assert not [c for c in calls if "reset" in c], "ohne gültige Signatur darf nie zurückgesetzt werden"

    def test_signed_release_is_installed_from_exactly_the_verified_tag(self, tmp_path):
        calls, status = self._run_update(tmp_path, "v9.9.9", {"enforced": True, "reason": None})
        resets = [c for c in calls if "reset" in c and "--hard" in c]
        assert resets and resets[0][-1] == "refs/tags/v9.9.9"
        assert status["status"] != "error"

    def test_unusable_signers_file_blocks_the_update(self, tmp_path):
        calls, status = self._run_update(tmp_path, "v9.9.9", {"enforced": True, "reason": "keine Schlüssel"})
        assert status["status"] == "error" and status["error"] == "keine Schlüssel"
        assert not [c for c in calls if "reset" in c]

    def test_without_a_signers_file_updates_work_as_before(self, tmp_path):
        calls, status = self._run_update(tmp_path, "v9.9.9", {"enforced": False, "reason": None})
        resets = [c for c in calls if "reset" in c and "--hard" in c]
        assert resets and resets[0][-1] == "v9.9.9"

    @pytest.mark.parametrize("tag", ["--upload-pack=evil", "-x", "v1..2", "v1;rm"])
    def test_dangerous_release_names_are_never_passed_to_git(self, tmp_path, tag):
        calls, status = self._run_update(tmp_path, tag, {"enforced": False, "reason": None})
        assert status["status"] == "error"
        assert not [c for c in calls if "reset" in c]

    @pytest.mark.asyncio
    async def test_status_reports_whether_signatures_are_enforced(self, async_client: AsyncClient):
        from backend.app.api.routes import updates as updates_module

        with patch.object(updates_module.update_signature, "policy", return_value={"enforced": True, "reason": None}):
            data = (await async_client.get("/api/v1/updates/status")).json()
        assert data["signature_enforced"] is True

    @pytest.mark.asyncio
    async def test_apply_update_passes_discovered_release_to_perform_update(self, async_client: AsyncClient):
        """End-to-end glue: the route handler calls `_discover_target_release`
        to pick the tag (respecting include_beta_updates), then schedules
        `_perform_update` with that tag — not with no arg, not with main."""
        from backend.app.api.routes import updates as updates_module

        captured_ref: list[str] = []

        async def fake_perform_update(target_ref):
            captured_ref.append(target_ref)

        async def fake_discover(_db):
            return "v0.2.4b1"

        with (
            patch.object(updates_module, "_is_ha_addon", return_value=False),
            patch.object(updates_module, "_is_docker_environment", return_value=False),
            # Downgrade-Guard (T8f-03): mit v0.2.4b1 gegen die Installationsversion 2.0.58 würde
            # die Route 409 sagen; die Versionslage dieser Tests ist 0.2.3 → 0.2.4b1.
            patch.object(updates_module, "PRINTLAB_VERSION", "0.2.3"),
            patch.object(updates_module, "_perform_update", side_effect=fake_perform_update),
            patch.object(updates_module, "_discover_target_release", side_effect=fake_discover),
        ):
            response = await async_client.post("/api/v1/updates/apply")

        assert response.json()["success"] is True
        assert captured_ref == ["v0.2.4b1"], (
            f"apply_update must pass the discovered tag to _perform_update; captured invocations: {captured_ref}"
        )

    @pytest.mark.asyncio
    async def test_apply_update_returns_clear_error_when_no_release_resolves(self, async_client: AsyncClient):
        """If GitHub is unreachable or no release matches the user's channel,
        the route returns a useful error instead of silently kicking off an
        update that can't possibly land. Avoids the previous failure mode
        where in-app update appeared to succeed but did nothing."""
        from backend.app.api.routes import updates as updates_module

        async def fake_discover(_db):
            return None

        # The route guards against a concurrent update via the module-global
        # `_update_status` — reset it so a previous test that left the status
        # mid-flight doesn't short-circuit this one.
        updates_module._update_status = {"status": "idle", "progress": 0, "message": "", "error": None}

        with (
            patch.object(updates_module, "_is_ha_addon", return_value=False),
            patch.object(updates_module, "_is_docker_environment", return_value=False),
            patch.object(updates_module, "_discover_target_release", side_effect=fake_discover),
        ):
            response = await async_client.post("/api/v1/updates/apply")

        body = response.json()
        assert body["success"] is False
        assert "release" in body["message"].lower()

    @pytest.mark.asyncio
    async def test_apply_update_refuses_a_concurrent_second_start(self, async_client: AsyncClient):
        """T8f-02: zwei gleichzeitige Apply-Aufrufe — der zweite wartet nicht durch die
        Release-Discovery und startet kein zweites _perform_update, sondern bekommt 409."""
        import asyncio

        from backend.app.api.routes import updates as updates_module

        updates_module._update_status = {"status": "idle", "progress": 0, "message": "", "error": None}
        captured: list[str] = []

        async def slow_discover(_db):
            # Genau das Fenster des alten Races: erster POST wartet in der Discovery,
            # der zweite käme dort durch — unter der Sperre sieht er aber „läuft“.
            await asyncio.sleep(0.1)
            return "v0.2.4b1"

        async def fake_perform_update(target_ref):
            captured.append(target_ref)

        with (
            patch.object(updates_module, "_is_ha_addon", return_value=False),
            patch.object(updates_module, "_is_docker_environment", return_value=False),
            patch.object(updates_module, "_is_windows_installer_install", return_value=False),
            patch.object(updates_module, "PRINTLAB_VERSION", "0.2.3"),
            patch.object(updates_module, "_perform_update", side_effect=fake_perform_update),
            patch.object(updates_module, "_discover_target_release", side_effect=slow_discover),
        ):
            first, second = await asyncio.gather(
                async_client.post("/api/v1/updates/apply"),
                async_client.post("/api/v1/updates/apply"),
            )

        assert first.status_code == 200 and first.json()["success"] is True
        assert second.status_code == 409
        assert second.json()["message"] == "Update already in progress"
        await asyncio.sleep(0)  # Hintergrund-Task des ersten Laufs darf ansetzen
        assert captured == ["v0.2.4b1"], f"Genau ein Update-Lauf darf entstehen; gestartet wurden: {captured}"

    @pytest.mark.asyncio
    async def test_apply_update_refuses_a_downgrade(self, async_client: AsyncClient):
        """T8f-03: Ziel älter als die installierte Version — ohne Bestätigung 409 mit Meldung,
        nichts wird gestartet."""
        from backend.app.api.routes import updates as updates_module

        updates_module._update_status = {"status": "idle", "progress": 0, "message": "", "error": None}
        perform = AsyncMock()

        with (
            patch.object(updates_module, "_is_ha_addon", return_value=False),
            patch.object(updates_module, "_is_docker_environment", return_value=False),
            patch.object(updates_module, "_is_windows_installer_install", return_value=False),
            patch.object(updates_module, "PRINTLAB_VERSION", "0.2.3"),
            patch.object(perform, "__call__", AsyncMock()),
            patch.object(updates_module, "_perform_update", perform),
            patch.object(updates_module, "_discover_target_release", new_callable=AsyncMock, return_value="v0.0.9"),
        ):
            response = await async_client.post("/api/v1/updates/apply")

        assert response.status_code == 409
        assert "Downgrade" in response.json()["detail"]
        perform.assert_not_called()

    @pytest.mark.asyncio
    async def test_apply_update_allows_a_confirmed_downgrade(self, async_client: AsyncClient):
        """T8f-03: mit ``allow_downgrade=true`` gilt das Downgrade als bestätigt und läuft an."""
        from backend.app.api.routes import updates as updates_module

        updates_module._update_status = {"status": "idle", "progress": 0, "message": "", "error": None}
        perform = AsyncMock()

        with (
            patch.object(updates_module, "_is_ha_addon", return_value=False),
            patch.object(updates_module, "_is_docker_environment", return_value=False),
            patch.object(updates_module, "_is_windows_installer_install", return_value=False),
            patch.object(updates_module, "PRINTLAB_VERSION", "0.2.3"),
            patch.object(updates_module, "_perform_update", perform),
            patch.object(updates_module, "_discover_target_release", new_callable=AsyncMock, return_value="v0.0.9"),
        ):
            response = await async_client.post("/api/v1/updates/apply?allow_downgrade=true")

        assert response.status_code == 200 and response.json()["success"] is True

    @pytest.mark.asyncio
    async def test_perform_update_times_out_and_reports_a_clear_failure(self, tmp_path):
        """T8f-04: ein hängender git-fetch wird nach dem Zeitbudget getötet und der Status geht auf
        „error“ mit klarer Meldung — nie ewiges „installing“."""
        import asyncio

        from backend.app.api.routes import updates as updates_module
        from backend.app.services import update_runner

        app_dir = tmp_path / "app"
        data_dir = tmp_path / "data"
        app_dir.mkdir()
        data_dir.mkdir()
        (app_dir / "requirements.txt").write_text("fastapi\n")

        hang = {"first": True}
        killed = []

        async def flaky_communicate():
            if hang.pop("first", None):
                await asyncio.sleep(3600)  # hängt; wird vom Zeitbudget abgebrochen
            return (b"", b"")

        async def hanging_exec(*args, **kwargs):
            proc = MagicMock()
            proc.kill = lambda: killed.append(True)
            proc.returncode = 0
            if "get-url" in args:
                # Der Ursprungs-Check muss nicht hängen: nur der fetch soll das Zeitbudget sprengen.
                proc.communicate = AsyncMock(return_value=(b"git@github.com:x/printlab.git\n", b""))
                return proc
            if "set-url" in args or any(step == "am" or step == "abort" for step in args):
                proc.communicate = AsyncMock(return_value=(b"", b""))
                return proc
            proc.communicate = flaky_communicate
            return proc

        updates_module._update_status = {"status": "idle", "progress": 0, "message": "", "error": None}
        with (
            patch.object(updates_module.settings, "base_dir", data_dir),
            patch.object(updates_module.settings, "app_dir", app_dir),
            patch.object(updates_module, "_find_executable", return_value="/usr/bin/git"),
            patch.object(update_runner, "UPDATE_EXEC_TIMEOUT_SECONDS", 0.05),
            patch.object(updates_module.asyncio, "create_subprocess_exec", side_effect=hanging_exec),
        ):
            await updates_module._perform_update("v0.2.4b1")

        status = dict(updates_module._update_status)
        assert status["status"] == "error", f"Status ist nach demhängenden Schritt: {status}"
        assert "hängte" in status["error"] or "abgebrochen" in status["error"]
        assert "0.05" not in status["message"]
        assert killed, "Der hängende Prozess wurde nicht getötet."

    @pytest.mark.asyncio
    async def test_perform_update_keeps_git_stderr_out_of_the_status(self, tmp_path):
        """T8f-11: stderr-Interna eines fehlgeschlagenen fetch landen im Protokoll, nicht im Status."""
        import asyncio

        from backend.app.api.routes import updates as updates_module
        from backend.app.services import update_runner

        app_dir = tmp_path / "app"
        data_dir = tmp_path / "data"
        app_dir.mkdir()
        data_dir.mkdir()
        (app_dir / "requirements.txt").write_text("fastapi\n")

        async def failing_exec(*args, **kwargs):
            proc = MagicMock()
            proc.communicate = AsyncMock(
                return_value=(b"", b"fatal: repository 'https://github.com/x/y.git/' not found\n")
            )
            proc.returncode = 1
            return proc

        updates_module._update_status = {"status": "idle", "progress": 0, "message": "", "error": None}
        with (
            patch.object(updates_module.settings, "base_dir", data_dir),
            patch.object(updates_module.settings, "app_dir", app_dir),
            patch.object(updates_module, "_find_executable", return_value="/usr/bin/git"),
            patch.object(updates_module.asyncio, "create_subprocess_exec", side_effect=failing_exec),
        ):
            await updates_module._perform_update("v0.2.4b1")

        status = dict(updates_module._update_status)
        assert status["status"] == "error"
        assert "not found" not in status["error"], "Git-Interna dürfen nicht an die Oberfläche (T8f-11)"
        assert "fehlgeschlagen" in status["error"] or "failed" in status["error"].lower()

    @pytest.mark.asyncio
    async def test_status_surfaces_an_interrupted_update_from_the_marker(self, tmp_path, async_client):
        """T8f-18: die Marke des Update-Schutzes meldet nach einem Neustart „unterbrochen“ statt idle."""
        from backend.app.api.routes import updates as updates_module
        from backend.app.services import update_guard

        updates_module._update_status = {"status": "idle", "progress": 0, "message": "", "error": None}
        update_guard.write_marker = None  # Sicherheitshalber nicht gebraucht; die Marke wird direkt geschrieben
        (tmp_path / "update_pending.json").write_text(
            '{"previous_commit": "abc1234", "previous_version": "1.0.0", "target_ref": "v1.0.1", '
            '"backup_dir": "update-backups/x", "saved": [], "started_at": "2026-01-01", "starts": 0}',
            encoding="utf-8",
        )
        with (
            patch.object(updates_module.settings, "base_dir", tmp_path),
            patch.object(updates_module.update_signature, "policy", return_value={"enforced": False, "reason": None}),
        ):
            body = (await async_client.get("/api/v1/updates/status")).json()
        assert body["status"] == "interrupted"
        assert body["interrupted_marker"]["target_ref"] == "v1.0.1"

    @pytest.mark.asyncio
    async def test_perform_update_runs_pip_in_app_dir_not_data_dir(self, tmp_path):
        """Native install: `requirements.txt` lives at INSTALL_PATH (the source-
        code dir), NOT at DATA_DIR (where systemd sets DATA_DIR=INSTALL_PATH/data).
        Pre-fix, the updater ran `pip install -r requirements.txt` with
        `cwd=settings.base_dir`, which on a native install resolves to the data
        dir — `requirements.txt` isn't there and pip fails with `Could not open
        requirements file`. The fix: pip's cwd is `settings.app_dir` (the source
        tree) so it can actually find the file.

        This test mocks every subprocess so it can capture the cwd of each call
        and assert that the pip step runs in app_dir while git steps continue
        to run in base_dir (their existing behaviour — git walks up to find
        `.git` so that path keeps working)."""
        from backend.app.api.routes import updates as updates_module

        # Set up fake install layout: app_dir has requirements.txt, data_dir is
        # a sibling (mirroring `INSTALL_PATH=/opt/printlab`, `DATA_DIR=/opt/printlab/data`).
        app_dir = tmp_path / "app"
        data_dir = tmp_path / "app" / "data"
        app_dir.mkdir()
        data_dir.mkdir()
        (app_dir / "requirements.txt").write_text("fastapi\n")

        # Capture every subprocess call's cwd + the executable token.
        calls: list[dict] = []

        async def fake_create_subprocess_exec(*args, **kwargs):
            calls.append({"args": args, "cwd": kwargs.get("cwd")})
            proc = MagicMock()
            proc.communicate = AsyncMock(return_value=(b"", b""))
            proc.returncode = 0
            return proc

        with (
            patch.object(updates_module.settings, "base_dir", data_dir),
            patch.object(updates_module.settings, "app_dir", app_dir),
            patch.object(updates_module, "_find_executable", return_value="/usr/bin/git"),
            patch.object(
                updates_module.asyncio,
                "create_subprocess_exec",
                side_effect=fake_create_subprocess_exec,
            ),
        ):
            await updates_module._perform_update("v0.2.4b1")

        # Find the pip invocation (sys.executable + "-m" + "pip" + "install").
        pip_calls = [c for c in calls if "pip" in c["args"] and "install" in c["args"]]
        assert pip_calls, "pip install was never invoked. Captured: " + repr([c["args"] for c in calls])
        pip_cwd = pip_calls[0]["cwd"]
        assert pip_cwd == str(app_dir), (
            f"pip install must run in app_dir ({app_dir}) so it finds "
            f"requirements.txt; got cwd={pip_cwd}. Regression to base_dir "
            f"breaks every native-install upgrade."
        )

        # Sanity check: the requirements.txt that pip would read actually exists
        # at the captured cwd. If this fails the cwd is wrong even if it isn't
        # base_dir — useful diagnostic if someone refactors path handling.
        assert (Path(pip_cwd) / "requirements.txt").exists()

    @pytest.mark.asyncio
    async def test_perform_update_runs_git_in_app_dir_when_data_dir_on_separate_mount(self, tmp_path):
        """Regression for #1715: when DATA_DIR is on a path separate from the
        install (e.g. WorkingDirectory=/opt/bambuddy + DATA_DIR=/srv/bambuddy/data),
        ``base_dir`` and the repo working tree are on different mounts. Pre-fix,
        every git subprocess (`remote get-url`, `remote set-url`, `fetch`,
        `reset --hard`) used ``cwd=base_dir`` — and git could no longer walk up
        to find ``.git`` because the data dir is not a subdir of the repo.
        Every update failed with "not a git repository". The fix routes every
        git step (and the embedded ``safe.directory`` config) through
        ``app_dir`` instead. This test pins the cwd of all four git steps so a
        future refactor that re-introduces ``base_dir`` for any of them surfaces
        loudly here instead of silently re-breaking native installs."""
        from backend.app.api.routes import updates as updates_module

        # Separate-mount layout: app_dir and data_dir are SIBLINGS, not parent/
        # child. base_dir is not under app_dir, so git cannot walk up.
        app_dir = tmp_path / "opt" / "bambuddy"
        data_dir = tmp_path / "srv" / "bambuddy" / "data"
        app_dir.mkdir(parents=True)
        data_dir.mkdir(parents=True)
        (app_dir / "requirements.txt").write_text("fastapi\n")

        calls: list[dict] = []

        async def fake_create_subprocess_exec(*args, **kwargs):
            calls.append({"args": args, "cwd": kwargs.get("cwd")})
            proc = MagicMock()
            if "get-url" in args and "origin" in args:
                proc.communicate = AsyncMock(return_value=(f"git@github.com:{GITHUB_REPO}.git\n".encode(), b""))
            else:
                proc.communicate = AsyncMock(return_value=(b"", b""))
            proc.returncode = 0
            return proc

        with (
            patch.object(updates_module.settings, "base_dir", data_dir),
            patch.object(updates_module.settings, "app_dir", app_dir),
            patch.object(updates_module, "_find_executable", return_value="/usr/bin/git"),
            patch.object(
                updates_module.asyncio,
                "create_subprocess_exec",
                side_effect=fake_create_subprocess_exec,
            ),
        ):
            await updates_module._perform_update("v0.2.4b1")

        # Every git subprocess must run in app_dir (the working tree). A
        # regression to base_dir would silently break #1715-class installs.
        git_calls = [c for c in calls if c["args"] and c["args"][0] == "/usr/bin/git"]
        assert git_calls, "no git subprocess was invoked; setup is wrong"
        wrong_cwd = [c for c in git_calls if c["cwd"] != str(app_dir)]
        assert not wrong_cwd, (
            "git subprocess ran with cwd != app_dir; #1715 would resurface. "
            f"Offending calls: {[(c['args'][1:5], c['cwd']) for c in wrong_cwd]}"
        )

        # ``safe.directory`` must equal app_dir (the repo root git discovers),
        # not the data dir — otherwise git refuses with "dubious ownership"
        # even when the cwd is technically correct.
        safe_dir_configs = [
            arg for c in git_calls for arg in c["args"] if isinstance(arg, str) and arg.startswith("safe.directory=")
        ]
        assert safe_dir_configs, "safe.directory config was never set on git calls"
        assert all(s == f"safe.directory={app_dir}" for s in safe_dir_configs), (
            f"safe.directory must point at app_dir ({app_dir}); got {safe_dir_configs}"
        )

    # --- Windows installer update_method ---
    # The Inno-Setup installer stages backend source via ``copytree`` (no
    # ``.git``) and does not bundle ``git.exe``. The git-fetch update path
    # therefore can't run on those installs — surface a distinct
    # ``update_method`` and a release-asset download link instead.

    def test_is_windows_installer_install_true_when_no_dot_git(self, tmp_path: Path):
        from backend.app.api.routes import updates as updates_module

        with (
            patch.object(updates_module.sys, "platform", "win32"),
            patch.object(updates_module.settings, "app_dir", tmp_path),
        ):
            assert updates_module._is_windows_installer_install() is True

    def test_is_windows_installer_install_false_on_dev_checkout(self, tmp_path: Path):
        """A Windows developer with a real ``git clone`` keeps the git path."""
        from backend.app.api.routes import updates as updates_module

        (tmp_path / ".git").mkdir()
        with (
            patch.object(updates_module.sys, "platform", "win32"),
            patch.object(updates_module.settings, "app_dir", tmp_path),
        ):
            assert updates_module._is_windows_installer_install() is False

    def test_is_windows_installer_install_false_off_windows(self, tmp_path: Path):
        from backend.app.api.routes import updates as updates_module

        with (
            patch.object(updates_module.sys, "platform", "linux"),
            patch.object(updates_module.settings, "app_dir", tmp_path),
        ):
            assert updates_module._is_windows_installer_install() is False

    def test_find_windows_installer_asset_prefers_versioned(self):
        from backend.app.api.routes.updates import _find_windows_installer_asset

        release = {
            "assets": [
                {"name": "printlab-0.2.5b1-windows-x64-setup.exe", "browser_download_url": "https://x/v.exe"},
                {"name": "printlab-windows-x64-setup.exe", "browser_download_url": "https://x/alias.exe"},
                {"name": "checksums.txt", "browser_download_url": "https://x/c.txt"},
            ],
        }
        assert _find_windows_installer_asset(release) == "https://x/v.exe"

    def test_find_windows_installer_asset_falls_back_to_alias(self):
        from backend.app.api.routes.updates import _find_windows_installer_asset

        release = {
            "assets": [
                {"name": "printlab-windows-x64-setup.exe", "browser_download_url": "https://x/alias.exe"},
            ],
        }
        assert _find_windows_installer_asset(release) == "https://x/alias.exe"

    def test_find_windows_installer_asset_none_when_missing(self):
        from backend.app.api.routes.updates import _find_windows_installer_asset

        assert _find_windows_installer_asset({"assets": []}) is None
        assert _find_windows_installer_asset({}) is None

    @pytest.mark.asyncio
    async def test_apply_update_windows_installer_rejection(self, async_client: AsyncClient):
        """Direct POST /apply on a Windows-installer install must be rejected
        with a friendly message — the git path would error out with "git not
        found" (or worse, "not a git repository") if it ran."""
        with (
            patch("backend.app.api.routes.updates._is_ha_addon", return_value=False),
            patch("backend.app.api.routes.updates._is_docker_environment", return_value=False),
            patch(
                "backend.app.api.routes.updates._is_windows_installer_install",
                return_value=True,
            ),
        ):
            response = await async_client.post("/api/v1/updates/apply")
        result = response.json()
        assert result["success"] is False
        assert result["is_windows_installer"] is True
        assert "installer" in result["message"].lower()

    @pytest.mark.asyncio
    async def test_check_windows_installer_returns_method_and_url(self, async_client: AsyncClient):
        """/updates/check must surface update_method=windows_installer plus
        the installer .exe URL so the frontend can render a Download button
        instead of the in-app Install button."""
        import httpx as _httpx

        fake_release = {
            # Non-prerelease tag — beta-channel filter defaults to off, so a
            # `b1` suffix would be skipped and the route would return
            # "No releases found" before reaching update_method.
            "tag_name": "v999.9.9",
            "name": "v999.9.9",
            "body": "",
            "html_url": "https://github.com/Luk1236/printlab/releases/tag/v999.9.9",
            "published_at": "2099-01-01T00:00:00Z",
            "assets": [
                {
                    "name": "printlab-999.9.9-windows-x64-setup.exe",
                    "browser_download_url": "https://github.com/Luk1236/printlab/releases/download/v999.9.9/printlab-999.9.9-windows-x64-setup.exe",
                },
            ],
        }

        class _Resp:
            status_code = 200

            def raise_for_status(self):
                return None

            def json(self):
                return [fake_release]

        class _FakeClient:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *_):
                return None

            async def get(self, *_, **__):
                return _Resp()

        with (
            patch.object(_httpx, "AsyncClient", _FakeClient),
            patch("backend.app.api.routes.updates._is_ha_addon", return_value=False),
            patch("backend.app.api.routes.updates._is_docker_environment", return_value=False),
            patch(
                "backend.app.api.routes.updates._is_windows_installer_install",
                return_value=True,
            ),
        ):
            response = await async_client.get("/api/v1/updates/check")
        body = response.json()
        assert "update_method" in body, f"unexpected response shape: {body}"
        assert body["update_method"] == "windows_installer"
        assert body["is_windows_installer"] is True
        assert body["installer_download_url"].endswith("printlab-999.9.9-windows-x64-setup.exe")

    # --- Compose directory detection (#2664, reporter pchulpjoost) ---
    # `docker compose pull` only works from the directory holding the compose
    # file, so the update box's command was unusable until the user remembered
    # where that was. Compose stamps the answer onto every container it
    # creates, but reading your own labels needs the Docker socket — a
    # root-equivalent mount, not worth it for a convenience string. So the
    # host side of a bind mount in /proc/self/mountinfo is inferred instead.

    def _mountinfo(self, *lines: str):
        """Patch /proc/self/mountinfo with the given raw lines."""
        return patch("builtins.open", mock_open(read_data="".join(f"{line}\n" for line in lines)))

    def test_compose_dir_inferred_from_bind_mount(self):
        """`./data:/app/data` surfaces as the host path; its parent is the
        compose directory."""
        from backend.app.api.routes.updates import _compose_dir_from_mountinfo

        with self._mountinfo(
            "2244 1668 0:137 / / rw,relatime - overlay overlay rw,lowerdir=/x",
            "1437 2244 0:48 /opt/bambuddy/data /app/data rw,relatime - ext4 /dev/sda1 rw",
        ):
            assert _compose_dir_from_mountinfo() == "/opt/bambuddy"

    def test_compose_dir_none_for_named_volume(self):
        """The shipped compose file uses named volumes, which resolve to
        /var/lib/docker/volumes/<project>_printlab_data/_data. That names the
        compose *project* and reveals nothing about where the file lives, so
        the correct answer is "don't know" rather than a plausible guess."""
        from backend.app.api.routes.updates import _compose_dir_from_mountinfo

        with self._mountinfo(
            "1290 2246 0:65 /var/lib/docker/volumes/printlab_printlab_data/_data /app/data rw - ext4 /dev/sda1 rw",
        ):
            assert _compose_dir_from_mountinfo() is None

    def test_compose_dir_none_for_relocated_bind_mount(self):
        """`/mnt/nas/prints:/app/data` is a perfectly ordinary bind mount whose
        parent is emphatically not a compose directory. The leaf must match the
        mount point's own name before the parent is trusted."""
        from backend.app.api.routes.updates import _compose_dir_from_mountinfo

        with self._mountinfo(
            "1437 2244 0:48 /mnt/nas/prints /app/data rw,relatime - nfs4 nas:/prints rw",
        ):
            assert _compose_dir_from_mountinfo() is None

    def test_compose_dir_falls_back_to_logs_mount(self):
        """A user who bind-mounts only ./logs still gets the directory."""
        from backend.app.api.routes.updates import _compose_dir_from_mountinfo

        with self._mountinfo(
            "1290 2246 0:65 /var/lib/docker/volumes/printlab_printlab_data/_data /app/data rw - ext4 /dev/sda1 rw",
            "1441 2244 0:48 /srv/bambuddy/logs /app/logs rw,relatime - ext4 /dev/sda1 rw",
        ):
            assert _compose_dir_from_mountinfo() == "/srv/bambuddy"

    def test_compose_dir_none_without_mountinfo(self):
        """Windows and macOS have no /proc; the guess simply doesn't happen."""
        from backend.app.api.routes.updates import _compose_dir_from_mountinfo

        with patch("builtins.open", side_effect=FileNotFoundError):
            assert _compose_dir_from_mountinfo() is None

    def test_detect_compose_dir_prefers_env_var(self):
        """PRINTLAB_COMPOSE_DIR is stated rather than inferred, so it wins over
        a mountinfo guess that would otherwise point somewhere else."""
        from backend.app.api.routes import updates as updates_module

        with (
            patch.dict("os.environ", {"PRINTLAB_COMPOSE_DIR": "/srv/stacks/bambuddy"}),
            patch.object(updates_module, "_compose_dir_from_mountinfo", return_value="/opt/wrong"),
        ):
            assert updates_module._detect_compose_dir() == "/srv/stacks/bambuddy"

    def test_detect_compose_dir_skips_mountinfo_outside_docker(self):
        """A native install has no compose file; mountinfo would still show
        bind mounts on a host that happens to run other containers."""
        from backend.app.api.routes import updates as updates_module

        with (
            patch.dict("os.environ", {"PRINTLAB_COMPOSE_DIR": ""}),
            patch.object(updates_module, "_is_docker_environment", return_value=False),
            patch.object(updates_module, "_compose_dir_from_mountinfo", return_value="/opt/wrong"),
        ):
            assert updates_module._detect_compose_dir() is None

    @pytest.mark.asyncio
    async def test_check_surfaces_compose_dir_only_for_docker(self, async_client: AsyncClient):
        """The prefill rides along with the Docker branch. A git install must
        not receive one — there is no compose file to cd into."""
        import httpx as _httpx

        fake_release = {
            "tag_name": "v999.9.9",
            "name": "Far Future Release",
            "body": "",
            "html_url": "https://example.invalid/r",
            "published_at": "2099-01-01T00:00:00Z",
        }

        class _Resp:
            status_code = 200

            def raise_for_status(self):
                return None

            def json(self):
                return [fake_release]

        class _FakeClient:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *_):
                return None

            async def get(self, *_, **__):
                return _Resp()

        with (
            patch.object(_httpx, "AsyncClient", _FakeClient),
            patch("backend.app.api.routes.updates._is_ha_addon", return_value=False),
            patch("backend.app.api.routes.updates._is_docker_environment", return_value=True),
            patch("backend.app.api.routes.updates._detect_compose_dir", return_value="/opt/bambuddy"),
        ):
            body = (await async_client.get("/api/v1/updates/check")).json()
        assert body["update_method"] == "docker"
        assert body["compose_dir_detected"] == "/opt/bambuddy"

        with (
            patch.object(_httpx, "AsyncClient", _FakeClient),
            patch("backend.app.api.routes.updates._is_ha_addon", return_value=False),
            patch("backend.app.api.routes.updates._is_docker_environment", return_value=False),
            patch("backend.app.api.routes.updates._is_windows_installer_install", return_value=False),
            patch("backend.app.api.routes.updates._detect_compose_dir", return_value="/opt/bambuddy"),
        ):
            body = (await async_client.get("/api/v1/updates/check")).json()
        assert body["update_method"] == "git"
        assert body["compose_dir_detected"] is None


class TestBackupsApi:
    @pytest.fixture(autouse=True)
    def _data_dir(self, tmp_path):
        from backend.app.api.routes import updates as updates_module

        data = tmp_path / "data"
        data.mkdir()
        with patch.object(updates_module.settings, "base_dir", data):
            yield data

    def make_backup(self, data, name="20260101-120000"):
        import sqlite3

        folder = data / "update-backups" / name
        folder.mkdir(parents=True)
        con = sqlite3.connect(folder / "printlab.db")
        con.execute("create table t (v)")
        con.commit()
        con.close()

    @pytest.mark.asyncio
    async def test_lists_backups_and_the_restore_capability(self, async_client: AsyncClient, _data_dir):
        self.make_backup(_data_dir)
        with (
            patch("backend.app.services.update_guard.guard_in_unit", return_value=True),
            patch.dict("os.environ", {"PRINTLAB_AUTO_RESTART": "1"}),
        ):
            data = (await async_client.get("/api/v1/updates/backups")).json()
        assert [b["name"] for b in data["backups"]] == ["20260101-120000"]
        assert data["can_restore"] is True and data["restore_pending"] is None

    @pytest.mark.asyncio
    async def test_cannot_restore_without_the_guard(self, async_client: AsyncClient, _data_dir):
        self.make_backup(_data_dir)
        with patch("backend.app.services.update_guard.guard_in_unit", return_value=False):
            data = (await async_client.get("/api/v1/updates/backups")).json()
        assert data["can_restore"] is False

    @pytest.mark.asyncio
    async def test_restore_needs_authentication(self, async_client: AsyncClient, _data_dir):
        self.make_backup(_data_dir)
        resp = await async_client.post("/api/v1/updates/backups/20260101-120000/restore")
        assert resp.status_code == 403

    @pytest.mark.asyncio
    async def test_restore_is_queued_and_the_service_restarts(self, async_client: AsyncClient, _data_dir):
        from backend.app.api.routes import updates as updates_module

        self.make_backup(_data_dir)

        async def auth_on(db):
            return True

        with (
            patch.object(updates_module, "is_auth_enabled", auth_on),
            patch("backend.app.services.update_guard.guard_in_unit", return_value=True),
            patch.dict("os.environ", {"PRINTLAB_AUTO_RESTART": "1"}),
            patch.object(updates_module, "_schedule_restart_after_update", return_value=True) as restart,
        ):
            resp = await async_client.post("/api/v1/updates/backups/20260101-120000/restore")
        assert resp.status_code == 200 and resp.json()["name"] == "20260101-120000"
        restart.assert_called_once()
        assert (_data_dir / "restore_pending.json").exists()

    @pytest.mark.asyncio
    async def test_restore_refuses_without_the_guard_or_with_a_bad_backup(self, async_client: AsyncClient, _data_dir):
        from backend.app.api.routes import updates as updates_module

        async def auth_on(db):
            return True

        with (
            patch.object(updates_module, "is_auth_enabled", auth_on),
            patch("backend.app.services.update_guard.guard_in_unit", return_value=False),
        ):
            resp = await async_client.post("/api/v1/updates/backups/20260101-120000/restore")
        assert resp.status_code == 409
        with (
            patch.object(updates_module, "is_auth_enabled", auth_on),
            patch("backend.app.services.update_guard.guard_in_unit", return_value=True),
            patch.dict("os.environ", {"PRINTLAB_AUTO_RESTART": "1"}),
        ):
            gone = await async_client.post("/api/v1/updates/backups/20260101-120000/restore")
        assert gone.status_code == 400 and not (_data_dir / "restore_pending.json").exists()

    @pytest.mark.asyncio
    async def test_dismiss_restore_notice(self, async_client: AsyncClient, _data_dir):
        (_data_dir / "restore_done.json").write_text('{"name": "x"}')
        assert (await async_client.post("/api/v1/updates/restore-notice/dismiss")).status_code == 200
        assert not (_data_dir / "restore_done.json").exists()
