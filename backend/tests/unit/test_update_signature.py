"""Signaturprüfung der Updates: nur Tags mit einem auf dem Pi hinterlegten Schlüssel werden angenommen."""

import shutil
import subprocess

import pytest

from backend.app.services import update_signature as us

needs_tools = pytest.mark.skipif(
    shutil.which("git") is None or shutil.which("ssh-keygen") is None, reason="git oder ssh-keygen fehlt"
)


def run(repo, *args):
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=repo, check=True, capture_output=True
    )


def make_key(tmp_path, name):
    key = tmp_path / name
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", str(key)], check=True)
    return key, (tmp_path / f"{name}.pub").read_text().strip()


@pytest.fixture
def repo(tmp_path):
    path = tmp_path / "repo"
    path.mkdir()
    run(path, "init", "-q")
    (path / "a.txt").write_text("1")
    run(path, "add", "-A")
    run(path, "commit", "-q", "-m", "eins")
    return path


def sign_tag(repo, key, tag):
    run(repo, "-c", "gpg.format=ssh", "-c", f"user.signingkey={key}", "tag", "-s", "-m", tag, tag)


def allowed(tmp_path, *pubkeys):
    path = tmp_path / "allowed"
    path.write_text("".join(f'printlab namespaces="git" {k}\n' for k in pubkeys))
    return path


class TestRefNames:
    @pytest.mark.parametrize("name", ["v1.6.2", "v1.0.0b3", "release/1.2", "1.2.3-rc1"])
    def test_normal_tags_pass(self, name):
        assert us.is_safe_ref_name(name)

    @pytest.mark.parametrize(
        "name",
        ["", "-x", "--upload-pack=evil", "a..b", "v1 .0", "v1;rm", "v1.lock", "v1/", ".hidden", "a" * 200, "v1\n2"],
    )
    def test_dangerous_names_are_refused(self, name):
        assert not us.is_safe_ref_name(name)


class TestPolicy:
    def test_off_without_a_signers_file(self, tmp_path, monkeypatch):
        monkeypatch.delenv(us.ENV_SIGNERS, raising=False)
        assert us.policy(tmp_path) == {"enforced": False, "reason": None}

    def test_enforced_with_a_valid_file(self, tmp_path, monkeypatch):
        monkeypatch.delenv(us.ENV_SIGNERS, raising=False)
        (tmp_path / us.SIGNERS_NAME).write_text('me namespaces="git" ssh-ed25519 AAAAC3Nza\n')
        assert us.policy(tmp_path) == {"enforced": True, "reason": None}

    def test_an_empty_or_garbage_file_still_enforces_but_can_never_verify(self, tmp_path, monkeypatch):
        monkeypatch.delenv(us.ENV_SIGNERS, raising=False)
        (tmp_path / us.SIGNERS_NAME).write_text("# nur ein Kommentar\nkein schluessel\n")
        result = us.policy(tmp_path)
        assert result["enforced"] is True and result["reason"]

    def test_environment_variable_points_to_another_file(self, tmp_path, monkeypatch):
        other = tmp_path / "woanders"
        other.write_text('x namespaces="git" ssh-ed25519 AAAAC3Nza\n')
        monkeypatch.setenv(us.ENV_SIGNERS, str(other))
        assert us.signers_file(tmp_path / "leer") == other


@needs_tools
class TestVerifyTag:
    @pytest.mark.asyncio
    async def test_tag_signed_with_an_allowed_key_is_accepted(self, tmp_path, repo):
        key, pub = make_key(tmp_path, "erlaubt")
        sign_tag(repo, key, "v1.0.0")
        ok, message = await us.verify_tag("git", repo, "v1.0.0", allowed(tmp_path, pub))
        assert ok, message

    @pytest.mark.asyncio
    async def test_tag_signed_with_a_stranger_key_is_refused(self, tmp_path, repo):
        _, pub = make_key(tmp_path, "erlaubt")
        stranger, _ = make_key(tmp_path, "fremd")
        sign_tag(repo, stranger, "v1.0.0")
        ok, message = await us.verify_tag("git", repo, "v1.0.0", allowed(tmp_path, pub))
        assert not ok and "nicht gültig signiert" in message

    @pytest.mark.asyncio
    async def test_unsigned_annotated_and_lightweight_tags_are_refused(self, tmp_path, repo):
        _, pub = make_key(tmp_path, "erlaubt")
        run(repo, "tag", "-a", "-m", "x", "v-annotated")
        run(repo, "tag", "v-light")
        for tag in ("v-annotated", "v-light"):
            ok, _ = await us.verify_tag("git", repo, tag, allowed(tmp_path, pub))
            assert not ok

    @pytest.mark.asyncio
    async def test_a_branch_with_the_tag_name_cannot_stand_in(self, tmp_path, repo):
        _, pub = make_key(tmp_path, "erlaubt")
        run(repo, "branch", "v9.9.9")
        ok, _ = await us.verify_tag("git", repo, "v9.9.9", allowed(tmp_path, pub))
        assert not ok

    @pytest.mark.asyncio
    async def test_a_tag_moved_after_signing_is_refused(self, tmp_path, repo):
        key, pub = make_key(tmp_path, "erlaubt")
        sign_tag(repo, key, "v1.0.0")
        (repo / "a.txt").write_text("2")
        run(repo, "commit", "-q", "-am", "zwei")
        # ein Angreifer legt einen neuen, unsignierten Tag gleichen Namens auf einen anderen Stand
        run(repo, "tag", "-f", "-a", "-m", "gefaelscht", "v1.0.0")
        ok, _ = await us.verify_tag("git", repo, "v1.0.0", allowed(tmp_path, pub))
        assert not ok

    @pytest.mark.asyncio
    async def test_refuses_without_a_usable_key_or_with_a_bad_name(self, tmp_path, repo):
        key, pub = make_key(tmp_path, "erlaubt")
        sign_tag(repo, key, "v1.0.0")
        empty = tmp_path / "leer"
        empty.write_text("# nichts\n")
        assert not (await us.verify_tag("git", repo, "v1.0.0", empty))[0]
        assert not (await us.verify_tag("git", repo, "--hard", allowed(tmp_path, pub)))[0]

    @pytest.mark.asyncio
    async def test_missing_ssh_keygen_fails_closed(self, tmp_path, repo, monkeypatch):
        _, pub = make_key(tmp_path, "erlaubt")
        monkeypatch.setattr(us.shutil, "which", lambda name: None)
        ok, message = await us.verify_tag("git", repo, "v1.0.0", allowed(tmp_path, pub))
        assert not ok and "ssh-keygen" in message

    @pytest.mark.asyncio
    async def test_crlf_allowed_signers_file_verifies_and_diagnoses(self, tmp_path, repo, monkeypatch):
        key, pub = make_key(tmp_path, "erlaubt")
        sign_tag(repo, key, "v1.0.1")
        sig = allowed(tmp_path, pub)
        sig.write_bytes(sig.read_text(encoding="utf-8").replace("\n", "\r\n").encode("utf-8"))

        ok, message = await us.verify_tag("git", repo, "v1.0.1", sig)
        assert ok, message

        monkeypatch.setenv(us.ENV_SIGNERS, str(sig))
        diag = await us.diagnose_signature("git", repo, tmp_path, tag="v1.0.1")
        assert diag["enforced"] is True
        assert diag["has_valid_key"] is True
        assert diag["key_count"] == 1
        assert diag["has_crlf"] is True
        assert diag["tag_valid"] is True


@pytest.mark.asyncio
async def test_signature_check_endpoint_returns_diagnostic(async_client, monkeypatch, tmp_path):
    monkeypatch.setattr(
        us,
        "diagnose_signature",
        lambda *_args, **_kwargs: _fake_diag(tmp_path),
    )
    resp = await async_client.get("/api/v1/updates/signature-check")
    assert resp.status_code == 200
    body = resp.json()
    assert body["has_valid_key"] is True
    assert body["ssh_keygen_available"] is True


async def _fake_diag(tmp_path):
    return {
        "enforced": True,
        "signers_path": str(tmp_path / "update_allowed_signers"),
        "has_valid_key": True,
        "key_count": 1,
        "has_crlf": False,
        "ssh_keygen_available": True,
        "git_available": True,
        "tag_checked": None,
        "tag_valid": None,
        "detail": None,
    }
