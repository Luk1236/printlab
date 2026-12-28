"""Sicherungsziel aus der Oberfläche: nur echte, fremde, beschreibbare Datenträger, und die Umgebung hat Vorrang."""

import json
import sqlite3

import pytest

from backend.app.services import external_backup as eb


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.delenv(eb.ENV_KEY, raising=False)
    data, stick, card = tmp_path / "data", tmp_path / "USB Stick", tmp_path / "card"
    for folder in (data, stick, card):
        folder.mkdir()
    lines = [
        f"/dev/sda1 {stick.as_posix().replace(' ', chr(92) + '040')} vfat rw 0 0",
        f"/dev/mmcblk0p2 {card.as_posix()} ext4 rw 0 0",
        f"systemd-1 {stick.as_posix()}/auto autofs rw 0 0",
        "/dev/sdb1 /anderswo ext4 rw 0 0",
    ]
    mounts = tmp_path / "mounts"
    mounts.write_text("\n".join(lines), encoding="utf-8")
    monkeypatch.setattr(eb, "MOUNTS", mounts)
    monkeypatch.setattr(eb, "_ROOTS", (tmp_path.as_posix(),))
    # Der Stick ist ein eigenes Gerät, alles andere liegt auf der SD-Karte
    monkeypatch.setattr(eb, "_device", lambda path: 2 if "USB" in str(path) else 1)
    return data, stick


def test_only_other_writable_drives_are_offered(setup):
    data, stick = setup
    assert [entry["path"] for entry in eb.drives(data)] == [stick.as_posix()]


def test_choosing_creates_the_folder_once_and_can_be_undone(setup):
    data, stick = setup
    assert eb.target(data) == ("", None)
    eb.choose(data, stick.as_posix())
    assert (stick / eb.FOLDER).is_dir()
    path, source = eb.target(data)
    assert source == "app" and path == str(stick / eb.FOLDER)
    eb.choose(data, None)
    assert eb.target(data) == ("", None)


@pytest.mark.parametrize("wrong", ["/etc", "../data", ""])
def test_anything_else_is_refused(setup, wrong):
    data, _stick = setup
    with pytest.raises(eb.BackupTargetError):
        eb.choose(data, wrong)
    assert not (data / eb.FILE_NAME).exists()


def test_the_environment_wins_and_blocks_the_choice(setup, monkeypatch):
    data, stick = setup
    monkeypatch.setenv(eb.ENV_KEY, "/fest")
    assert eb.target(data) == ("/fest", "env")
    with pytest.raises(eb.BackupTargetError, match="printlab.env"):
        eb.choose(data, stick.as_posix())


def test_a_broken_file_means_no_target(setup):
    data, _stick = setup
    (data / eb.FILE_NAME).write_text("[]", encoding="utf-8")
    assert eb.target(data) == ("", None)


def test_run_uses_the_script_and_reports_its_result(setup, monkeypatch):
    data, stick = setup
    with pytest.raises(eb.BackupTargetError):
        eb.run(data)
    connection = sqlite3.connect(data / "printlab.db")
    connection.execute("create table t (v text)")
    connection.commit()
    connection.close()
    eb.choose(data, stick.as_posix())
    # Im Test liegt der „Stick“ auf derselben Platte
    monkeypatch.setenv("PRINTLAB_BACKUP_ALLOW_SAME_DISK", "1")
    result = eb.run(data)
    assert result["last"]["ok"] is True, result
    saved = next((stick / eb.FOLDER).iterdir())
    assert (saved / "printlab.db").is_file()
    assert json.loads((data / "last_external_backup.json").read_text(encoding="utf-8"))["ok"] is True
