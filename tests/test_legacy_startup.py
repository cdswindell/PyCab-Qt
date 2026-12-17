#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Replace only the legacy GUI startup pair, preserving manual use and backups."""

from configparser import ConfigParser
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from pytrain_ui.launch_config import LaunchConfig, install, legacy_startup_notice, paths, remove
from pytrain_ui.legacy_startup import find_legacy_startup
from pytrain_ui.qt import configure_cli


def desktop_command(script: Path) -> str:
    return f'"{script}"'


@pytest.fixture
def legacy_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    home = tmp_path / "home with spaces"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "custom config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "custom data"))
    system = SimpleNamespace(platform="linux", executable=sys.executable, stderr=sys.stderr)
    monkeypatch.setattr("pytrain_ui.launch_config.sys", system)
    monkeypatch.setattr("pytrain_ui.qt.configure_cli.sys", system)
    monkeypatch.chdir(tmp_path)
    script = home / "launch_pytrain.bash"
    script.write_text("#!/bin/sh\necho legacy GUI\n", encoding="utf-8")
    entry = paths()["autostart"].with_name("pytrain.desktop")
    entry.parent.mkdir(parents=True)
    entry.write_text(
        "[Desktop Entry]\nType=Application\nName=PyTrain\n"
        f"Exec={desktop_command(script)}\nTerminal=false\n"
        "[Extra]\nHidden=false\n",
        encoding="utf-8",
    )
    return entry, script


@pytest.mark.parametrize("autostart", [False, True])
def test_install_disables_legacy_entry_after_installing_new_launcher(
    legacy_files: tuple[Path, Path], autostart: bool
) -> None:
    entry, script = legacy_files
    original = entry.read_bytes()
    script_source = script.read_bytes()
    mode = entry.stat().st_mode
    notice = legacy_startup_notice()
    assert str(entry) in notice and "will be disabled" in notice
    assert entry.read_bytes() == original
    result = install(LaunchConfig(), desktop=False, autostart=autostart)
    parser = ConfigParser()
    parser.read(entry)
    assert parser["Desktop Entry"].getboolean("Hidden")
    assert parser["Extra"]["Hidden"] == "false"
    assert parser["Desktop Entry"]["Exec"] == desktop_command(script)
    assert parser["Desktop Entry"]["Terminal"] == "false"
    assert entry.stat().st_mode == mode
    assert result["legacy_autostart_backup"].read_bytes() == original
    assert result["launcher"].is_file()
    assert result["autostart"].is_file() == autostart
    assert script.read_bytes() == script_source
    assert legacy_startup_notice() == ""
    install(LaunchConfig(), desktop=False, autostart=autostart)
    assert len(list(entry.parent.glob("pytrain.desktop.bak.*"))) == 1
    remove()
    assert entry.is_file() and script.read_bytes() == script_source
    assert result["legacy_autostart_backup"].read_bytes() == original


@pytest.mark.parametrize("shell", ["", "/bin/sh ", "/bin/bash "])
def test_recognizes_direct_and_shell_wrapped_launchers(legacy_files: tuple[Path, Path], shell: str) -> None:
    entry, script = legacy_files
    entry.write_text(
        f"[Desktop Entry]\nType=Application\nExec={shell}{desktop_command(script)}\nHidden=false\n",
        encoding="utf-8",
    )
    install(LaunchConfig(), desktop=False)
    parser = ConfigParser()
    parser.read(entry)
    assert parser["Desktop Entry"].getboolean("Hidden")
    assert entry.read_text().count("Hidden=") == 1


@pytest.mark.parametrize(
    "case",
    [
        "missing-script",
        "missing-entry",
        "other-command",
        "extra-argument",
        "disabled",
        "malformed",
        "inherited-fields",
        "commented-header",
        "colon-delimiters",
        "entry-symlink",
        "script-symlink",
    ],
)
def test_unmatched_or_disabled_entries_remain_untouched(legacy_files: tuple[Path, Path], case: str) -> None:
    entry, script = legacy_files
    if case == "missing-script":
        script.unlink()
    elif case == "missing-entry":
        entry.unlink()
    elif case == "other-command":
        entry.write_text("[Desktop Entry]\nType=Application\nExec=pytrain -headless\n", encoding="utf-8")
    elif case == "extra-argument":
        entry.write_text(
            f"[Desktop Entry]\nType=Application\nExec={desktop_command(script)} --custom\n", encoding="utf-8"
        )
    elif case == "disabled":
        entry.write_text(
            entry.read_text().replace("Type=Application", "Type=Application\nHidden=true"), encoding="utf-8"
        )
    elif case == "malformed":
        entry.write_text("Not a desktop entry", encoding="utf-8")
    elif case == "inherited-fields":
        entry.write_text(
            f"[DEFAULT]\nType=Application\nExec={desktop_command(script)}\n[Desktop Entry]\nName=Other\n",
            encoding="utf-8",
        )
    elif case == "commented-header":
        entry.write_text(entry.read_text().replace("[Desktop Entry]", "[Desktop Entry] # comment"), encoding="utf-8")
    elif case == "colon-delimiters":
        entry.write_text(entry.read_text().replace("Type=", "Type:").replace("Exec=", "Exec:"), encoding="utf-8")
    elif case in {"entry-symlink", "script-symlink"}:
        selected = entry if case == "entry-symlink" else script
        target = selected.with_suffix(".target")
        selected.rename(target)
        selected.symlink_to(target)
    before = entry.read_bytes() if entry.exists() else None
    result = install(LaunchConfig(), desktop=False)
    assert (entry.read_bytes() if entry.exists() else None) == before
    assert "legacy_autostart_backup" not in result
    assert not list(entry.parent.glob("pytrain.desktop.bak.*"))


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_non_linux_install_preserves_legacy_files(
    legacy_files: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, platform: str
) -> None:
    entry, _script = legacy_files
    original = entry.read_bytes()
    monkeypatch.setattr("pytrain_ui.launch_config.sys.platform", platform)
    assert legacy_startup_notice() == ""
    result = install(LaunchConfig(), desktop=False)
    assert entry.read_bytes() == original
    assert "legacy_autostart_backup" not in result


def test_failed_new_install_preserves_active_legacy_startup(legacy_files: tuple[Path, Path]) -> None:
    entry, _script = legacy_files
    original = entry.read_bytes()
    paths()["launcher"].write_text("User-owned script", encoding="utf-8")
    with pytest.raises(ValueError, match="not owned"):
        install(LaunchConfig(), autostart=True)
    assert entry.read_bytes() == original
    assert not list(entry.parent.glob("pytrain.desktop.bak.*"))


def test_cli_preview_and_install_report_legacy_migration(
    legacy_files: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    entry, script = legacy_files
    original = entry.read_bytes()
    monkeypatch.setattr("pytrain_ui.qt.configure_cli.check_environment", Mock(return_value="3.13"))
    assert configure_cli.main(["-cli", "-no-desktop"]) == 0
    assert "will be disabled" in capsys.readouterr().out
    assert entry.read_bytes() == original
    assert configure_cli.main(["-install", "-no-desktop", "-autostart"]) == 0
    output = capsys.readouterr().out
    assert "Legacy Tk autostart disabled. Old script preserved." in output
    assert "Legacy startup backup:" in output
    assert script.is_file()
    assert find_legacy_startup(script.parent, entry.parent) is None


@pytest.mark.qt_gui
@pytest.mark.qt_smoke
def test_setup_preview_and_install_report_the_legacy_replacement(legacy_files: tuple[Path, Path]) -> None:
    entry, script = legacy_files
    root = Path(__file__).resolve().parents[1]
    # The isolated program uses the configuration widgets' literal Qt API names.
    # noinspection SpellCheckingInspection
    program = r"""
from concurrent.futures import Future
from configparser import ConfigParser
from unittest.mock import patch
from types import SimpleNamespace
import sys
from PySide6.QtWidgets import QApplication
from src.pytrain_ui.qt.configure import ConfigurationDialog
from src.pytrain_ui.launch_config import paths
app = QApplication([])
system = SimpleNamespace(platform="linux", executable=sys.executable, version=sys.version)
with patch("src.pytrain_ui.launch_config.sys", system), patch("src.pytrain_ui.qt.configure.sys", system):
    dialog = ConfigurationDialog(touch_mode=False)
    original = paths()["autostart"].with_name("pytrain.desktop")
    assert "will be disabled" in dialog.output.toPlainText()
    assert "Hidden=true" not in original.read_text()
    dialog.autostart.setChecked(True)
    completed = Future()
    completed.set_result("3.13")
    dialog.pending = ("Install launcher", dialog.configuration(), completed)
    dialog.finish_check()
    output = dialog.output.toPlainText()
    assert "Legacy Tk autostart disabled. Old script preserved." in output
    assert "Legacy startup backup:" in output
    parser = ConfigParser()
    parser.read(original)
    assert parser["Desktop Entry"].getboolean("Hidden")
    assert paths()["autostart"].is_file()
    dialog.close()
print("LEGACY_STARTUP_MIGRATION_OK")
"""
    result = subprocess.run(
        [sys.executable, "-c", program],
        cwd=root,
        env=dict(os.environ, PYTHONPATH=str(root), QT_QPA_PLATFORM="offscreen"),
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "LEGACY_STARTUP_MIGRATION_OK" in result.stdout
    assert entry.is_file() and script.is_file()
