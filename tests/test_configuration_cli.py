#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""CLI launcher configuration shares GUI profiles without opening a Qt window."""

from dataclasses import asdict, replace
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock

import pytest

from pytrain_ui.launch_config import OWNER, LaunchConfig, install, paths
from pytrain_ui.qt import configure, configure_cli


@pytest.fixture
def launch_directory(monkeypatch, tmp_path: Path) -> Path:
    directory = tmp_path / "installation with spaces"
    directory.mkdir()
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.chdir(directory)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local/share"))
    return directory


def test_cli_preview_uses_invoking_python_and_directory_without_opening_gui(launch_directory, monkeypatch, capsys):
    application = Mock(side_effect=AssertionError("CLI must not create a QApplication"))
    monkeypatch.setitem(vars(configure), "QApplication", application)
    assert configure.main(["-cli", "-defaults", "-installation", "package"]) == 0
    output = capsys.readouterr().out
    assert f"Working directory: {launch_directory}" in output
    assert f"Python: {sys.executable}" in output
    assert "pytrain_ui.qt.pycab" in output
    assert "-client" in output
    application.assert_not_called()
    assert not paths()["launcher"].exists()
    assert not paths()["config"].exists()


def test_cli_help_runs_without_a_display_from_source_launcher():
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, "cli/make_pycab.py", "-help"],
        cwd=root,
        env=dict(os.environ, QT_QPA_PLATFORM="unavailable-test-platform"),
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "-install" in result.stdout
    assert "-autostart" in result.stdout
    assert "-connection" in result.stdout
    assert "current working directory" in " ".join(result.stdout.split())


def test_install_preserves_shared_profile_and_uses_current_environment(launch_directory, monkeypatch, capsys):
    saved = LaunchConfig(
        mode="controls",
        installation="package",
        interpreter="/old/python",
        working_directory="/old/directory",
        panels=("switches,routes",),
        connection="base",
        ser2=True,
    )
    profile = paths()["config"]
    profile.write_text(json.dumps({"owner": OWNER, "launch": asdict(saved)}))
    check = Mock(return_value="3.13.18")
    monkeypatch.setitem(vars(configure_cli), "check_environment", check)
    assert configure_cli.main(["-install", "-connection", "client", "-no-desktop", "-no-autostart"]) == 0
    config = check.call_args.args[0]
    assert config.interpreter == sys.executable
    assert config.directory == launch_directory
    assert config.mode == "controls"
    assert config.panels == ("switches,routes",)
    assert not config.ser2
    stored = json.loads(profile.read_text())["launch"]
    assert stored["interpreter"] == sys.executable
    assert stored["working_directory"] == str(launch_directory)
    assert paths()["launcher"].is_file()
    assert "Desktop autostart: DISABLED" in capsys.readouterr().out


def test_cli_installs_and_removes_linux_autostart_without_removing_runtime_data(launch_directory, monkeypatch, capsys):
    monkeypatch.setattr(configure_cli.sys, "platform", "linux")
    monkeypatch.setitem(vars(configure_cli), "check_environment", Mock(return_value="3.13"))
    assert configure_cli.main(["-install", "-installation", "package", "-autostart"]) == 0
    destinations = paths()
    assert destinations["launcher"].is_file()
    assert destinations["desktop"].is_file()
    assert destinations["autostart"].is_file()
    assert "Desktop autostart: ENABLED" in capsys.readouterr().out
    runtime = launch_directory / "config.json"
    runtime.write_text("custom accessories")
    assert configure_cli.main(["-remove"]) == 0
    assert all(not path.exists() for path in destinations.values())
    assert runtime.read_text() == "custom accessories"


@pytest.mark.usefixtures("launch_directory")
def test_failed_environment_check_leaves_existing_launcher_unchanged(monkeypatch, capsys):
    install(LaunchConfig(installation="package"), desktop=False)
    launcher = paths()["launcher"]
    before = launcher.read_bytes()
    monkeypatch.setitem(vars(configure_cli), "check_environment", Mock(side_effect=ValueError("Missing dependency")))
    assert configure_cli.main(["-install", "-no-desktop", "-no-autostart"]) == 2
    assert launcher.read_bytes() == before
    assert "Missing dependency" in capsys.readouterr().err


@pytest.mark.usefixtures("launch_directory")
def test_cli_connection_and_initial_target_options_match_launch_arguments():
    parser = configure_cli.argument_parser()
    options = vars(
        parser.parse_args(
            [
                "-connection",
                "server",
                "-address",
                "192.0.2.5",
                "-ser2",
                "-scope",
                "train",
                "-tmcc-id",
                "41",
                "-env",
                "DISPLAY=:1",
                "-env",
                "CUSTOM=value with spaces",
            ]
        )
    )
    config = configure_cli.configuration(LaunchConfig(installation="package"), options)
    command = config.command()
    assert config.connection_args() == ["-base", "192.0.2.5", "-ser2", "-port", "/dev/ttyUSB0", "-baudrate", "9600"]
    assert command[3] == "41"
    assert command[command.index("-scope") + 1] == "train"
    assert command[command.index("-startup") + 1] == "target"
    assert config.environment == (("DISPLAY", ":1"), ("CUSTOM", "value with spaces"))


def test_cli_source_detection_and_controls_options(launch_directory):
    source = launch_directory / "src/pytrain_ui/qt/pycab.py"
    source.parent.mkdir(parents=True)
    source.touch()
    config = configure_cli.configuration(
        LaunchConfig(),
        {
            "mode": "controls",
            "panels": ["switches,routes", "power"],
            "columns": 3,
            "width": 800,
        },
    )
    assert config.source_install
    assert config.package == "src.pytrain_ui"
    assert config.panels == ("switches,routes", "power")
    assert "-layout" in config.command()
    assert config.command().count("-panels") == 2
    assert config.width == 800 and config.height is None


# Parameter keys retain the public configuration API spelling.
# noinspection SpellCheckingInspection
@pytest.mark.parametrize(
    "overrides,message",
    [
        ({"initial_scope": "switch", "tmcc_id": 1}, "Engine or Train scope"),
        ({"startup_mode": "remember", "tmcc_id": 1}, "target startup"),
        ({"tmcc_id": 0}, "between 1 and 9999"),
        ({"environment": ["missing-equals"]}, "NAME=value"),
        ({"connection": "client", "ser2": True}, "-connection server"),
        ({"width": -10}, "positive"),
    ],
)
@pytest.mark.usefixtures("launch_directory")
def test_cli_rejects_invalid_launch_choices(overrides, message):
    with pytest.raises(ValueError, match=message):
        configure_cli.configuration(LaunchConfig(installation="package"), overrides)


@pytest.mark.usefixtures("launch_directory")
def test_cli_scope_change_discards_saved_target():
    saved = LaunchConfig(installation="package", initial_scope="engine", tmcc_id=41, startup_mode="target")
    config = configure_cli.configuration(saved, {"initial_scope": "route"})
    assert config.tmcc_id is None
    assert config.startup_behavior == "roster"


@pytest.mark.usefixtures("launch_directory")
def test_cli_can_preview_defaults_when_saved_profile_is_invalid(capsys):
    paths()["config"].write_text("not json")
    assert configure_cli.main(["-cli"]) == 2
    assert "make_pycab:" in capsys.readouterr().err
    assert configure_cli.main(["-cli", "-defaults", "-installation", "package"]) == 0


@pytest.mark.usefixtures("launch_directory")
def test_cli_test_launch_does_not_install_integration(monkeypatch, capsys):
    launch = Mock(return_value=Mock(pid=123))
    monkeypatch.setitem(vars(configure_cli), "test_launch", launch)
    assert configure_cli.main(["-test-launch", "-installation", "package"]) == 0
    assert launch.call_args.args[0].interpreter == sys.executable
    assert "PID 123" in capsys.readouterr().out
    assert not paths()["launcher"].exists()
    assert not paths()["config"].exists()


@pytest.mark.usefixtures("launch_directory")
def test_cli_environment_override_keeps_other_saved_values():
    saved = replace(LaunchConfig(installation="package"), environment=(("DISPLAY", ":0"), ("KEEP", "yes")))
    config = configure_cli.configuration(saved, {"environment": ["DISPLAY=:1"]})
    assert dict(config.environment) == {"DISPLAY": ":1", "KEEP": "yes"}


@pytest.mark.parametrize(
    "name,destination",
    [
        ("windowed", "windowed"),
        ("base", "use_base"),
        ("ser2", "ser2"),
        ("debug", "debug"),
        ("echo", "echo"),
        ("desktop", "desktop"),
        ("autostart", "autostart"),
    ],
)
def test_single_dash_boolean_options_preserve_explicit_and_saved_choices(name, destination):
    parser = configure_cli.argument_parser()
    assert vars(parser.parse_args([f"-{name}"]))[destination] is True
    assert vars(parser.parse_args([f"-no-{name}"]))[destination] is False
    assert destination not in vars(parser.parse_args([]))


def test_help_lists_only_single_dash_options(capsys):
    with pytest.raises(SystemExit) as result:
        configure_cli.argument_parser().parse_args(["-help"])
    assert result.value.code == 0
    help_text = capsys.readouterr().out
    assert "-h, -help" in help_text
    assert "-install" in help_text
    assert "-no-autostart" in help_text
    assert "--" not in help_text
