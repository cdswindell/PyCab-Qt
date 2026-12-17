#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Configuration saves retain one generated backup without discarding foreign files."""

from dataclasses import replace
import json
import os
from pathlib import Path

import pytest

from pytrain_ui.launch_config import LaunchConfig, install


@pytest.fixture
def launch_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.mark.parametrize("mode", ["cab", "controls"])
def test_repeated_saves_keep_exactly_the_immediately_previous_configuration(launch_home, mode):
    config = LaunchConfig(mode=mode, tmcc_id=11)
    locations = install(config, desktop=False, home=launch_home)
    saved = locations["config"]
    for address in (12, 13, 14):
        previous = saved.read_bytes()
        install(replace(config, tmcc_id=address), desktop=False, home=launch_home)
        backups = list(saved.parent.glob(saved.name + ".bak.*"))
        assert len(backups) == 1
        assert backups[0].read_bytes() == previous
        assert json.loads(saved.read_text())["launch"]["tmcc_id"] == address


def test_save_migrates_old_backups_and_preserves_foreign_files_and_links(launch_home):
    config = LaunchConfig(tmcc_id=11)
    saved = install(config, desktop=False, home=launch_home)["config"]
    previous = saved.read_bytes()
    old_backups = [
        saved.with_name(saved.name + ".bak." + stamp) for stamp in ("20000101T000000000000Z", "20990101T000000000000Z")
    ]
    for backup in old_backups:
        backup.write_bytes(previous)
    foreign = saved.with_name(saved.name + ".bak.20010101T000000000000Z")
    foreign.write_text("User backup")
    notes = saved.with_name(saved.name + ".bak.notes")
    notes.write_bytes(previous)
    link = saved.with_name(saved.name + ".bak.20020101T000000000000Z")
    link.symlink_to(notes)
    binary = saved.with_name(saved.name + ".bak.20030101T000000000000Z")
    binary.write_bytes(bytes([255, 254]))
    directory = saved.with_name(saved.name + ".bak.20040101T000000000000Z")
    directory.mkdir()
    install(replace(config, tmcc_id=12), desktop=False, home=launch_home)
    assert all(not backup.exists() for backup in old_backups)
    assert foreign.read_text() == "User backup"
    assert notes.read_bytes() == previous
    assert link.is_symlink()
    assert binary.read_bytes() == bytes([255, 254])
    assert directory.is_dir()
    generated = [
        backup
        for backup in saved.parent.glob(saved.name + ".bak.*")
        if backup not in (foreign, notes, link, binary, directory)
    ]
    assert len(generated) == 1
    assert generated[0].read_bytes() == previous


def test_install_without_a_current_profile_retains_the_latest_dated_backup(launch_home):
    config = LaunchConfig(tmcc_id=11)
    saved = install(config, desktop=False, home=launch_home)["config"]
    previous = saved.read_bytes()
    older = saved.with_name(saved.name + ".bak.20000101T000000000000Z")
    newer = saved.with_name(saved.name + ".bak.20010101T000000000000Z")
    older.write_bytes(previous)
    newer.write_bytes(previous)
    # Renaming preserves a source file's old modification time, so use the backup date.
    os.utime(newer, (1, 1))
    saved.unlink()
    install(replace(config, tmcc_id=12), desktop=False, home=launch_home)
    assert list(saved.parent.glob(saved.name + ".bak.*")) == [newer]
    assert newer.read_bytes() == previous


def test_failed_configuration_write_does_not_prune_recoverable_backups(launch_home, monkeypatch):
    config = LaunchConfig(tmcc_id=11)
    saved = install(config, desktop=False, home=launch_home)["config"]
    first = saved.read_bytes()
    install(replace(config, tmcc_id=12), desktop=False, home=launch_home)
    second = saved.read_bytes()
    write_text = Path.write_text

    def fail_configuration_write(destination, text, *args, **kwargs):
        if destination == saved:
            raise OSError("Disk is full")
        return write_text(destination, text, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", fail_configuration_write)
    with pytest.raises(OSError, match="Disk is full"):
        install(replace(config, tmcc_id=13), desktop=False, home=launch_home)
    assert {backup.read_bytes() for backup in saved.parent.glob(saved.name + ".bak.*")} == {first, second}


def test_cleanup_failure_is_logged_without_preventing_the_save(launch_home, monkeypatch, caplog):
    config = LaunchConfig(tmcc_id=11)
    saved = install(config, desktop=False, home=launch_home)["config"]
    old = saved.with_name(saved.name + ".bak.20000101T000000000000Z")
    old.write_bytes(saved.read_bytes())
    other_old = saved.with_name(saved.name + ".bak.20010101T000000000000Z")
    other_old.write_bytes(saved.read_bytes())
    unlink = Path.unlink

    def fail_one_removal(destination, *args, **kwargs):
        if destination == old:
            raise PermissionError("Backup is read-only")
        return unlink(destination, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", fail_one_removal)
    install(replace(config, tmcc_id=12), desktop=False, home=launch_home)
    assert json.loads(saved.read_text())["launch"]["tmcc_id"] == 12
    assert old.is_file()
    assert not other_old.exists()
    assert str(old) in caplog.text and "Unable to remove older launcher backup" in caplog.text
