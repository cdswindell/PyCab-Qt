#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Verify launch generation and ownership-safe installation without starting PyTrain."""

from dataclasses import replace
from pathlib import Path
import shlex
import subprocess

import pytest

from pytrain_ui.launch_config import LaunchConfig, OWNER, install, paths, preview, remove


@pytest.fixture
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.mark.parametrize("mode", ["cab", "deck", "controls"])
@pytest.mark.parametrize("connection,address", [("discover", ""), ("server", "192.0.2.10"), ("base", "")])
def test_launch_options_parse_without_starting_runtime(mode, connection, address):
    from pytrain_ui.qt.pycab import QtCabCli

    config = LaunchConfig(mode=mode, connection=connection, address=address)
    arguments = config.command()[3:]
    options = QtCabCli.command_parser().parse_args(arguments)
    assert options.deck == (mode == "deck")
    assert options.layout == (mode == "controls")
    assert options.tmcc_id == config.tmcc_id


@pytest.mark.parametrize("mode", ["cab", "deck", "controls"])
def test_buttons_registers_the_selected_gui(mode: str):
    config = LaunchConfig(mode=mode, buttons=True, train=True)
    source = config.buttons_source()
    compile(source, "buttons.py", "exec")
    expected_gui = "QtControlsGui" if mode == "controls" else "QtCabGui"
    expected_options = "screen_components" if mode == "controls" else "CommandScope.TRAIN"
    assert expected_gui in source
    assert expected_options in source
    from pytrain_ui.qt.pycab import QtCabCli

    command = config.command(Path("buttons.py"))
    assert command[:3] == [config.interpreter, "-m", f"{config.package}.qt.pycab"]
    options = QtCabCli.command_parser().parse_args(command[3:])
    assert options.buttons_file is None, "Generated GUI wrappers must not register a second GUI"
    assert options.deck == (mode == "deck")
    assert options.layout == (mode == "controls")


@pytest.mark.parametrize("mode", ["cab", "deck", "controls"])
@pytest.mark.parametrize("installation", ["source", "package"])
def test_custom_startup_script_keeps_the_qt_launcher_and_all_selected_options(
    isolated_home: Path, mode: str, installation: str
):
    from pytrain_ui.qt.pycab import QtCabCli

    script = isolated_home / "GPIO controls.py"
    script.write_text("# GPIO setup only; the launcher owns the GUI.\n")
    if installation == "source":
        source_entry = isolated_home / "src/pytrain_ui/qt/pycab.py"
        source_entry.parent.mkdir(parents=True)
        source_entry.write_text("# Source-checkout marker; this test never starts a runtime.\n")
    config = LaunchConfig(
        mode=mode,
        installation=installation,
        custom_buttons=str(script),
        connection="server",
        address="192.0.2.10",
        width=800,
        height=480,
        windowed=True,
        scale=0.8,
        debug=True,
        echo=True,
        initial_scope="train",
        train=True,
        tmcc_id=37,
        startup_mode="target",
        panels=("switches,power",),
        columns=2,
        show_tabs=False,
    )
    command = config.command()
    assert command[:3] == [config.interpreter, "-m", f"{config.package}.qt.pycab"]
    options = QtCabCli.command_parser().parse_args(command[3:])
    assert options.buttons_file == str(script)
    assert options.server == "192.0.2.10" and options.debug and options.echo
    assert (options.width, options.height, options.scale_by, options.windowed) == (800, 480, 0.8, True)
    assert options.deck == (mode == "deck") and options.layout == (mode == "controls")
    assert options.tmcc_id == 37
    if mode == "controls":
        assert options.panels == [("switches", "power")] and options.columns == 2
        assert not options.show_tabs
    elif mode == "cab":
        assert options.initial_scope == "train" and options.startup_mode == "target"
    launcher = preview(config, isolated_home)
    shell_command = launcher.splitlines()[-1].removeprefix("exec ").removesuffix(' "$@"')
    assert shlex.split(shell_command) == command
    syntax = subprocess.run(["/bin/sh", "-n"], input=launcher, text=True, capture_output=True, check=False, timeout=30)
    assert syntax.returncode == 0, syntax.stderr


def test_launcher_preserves_literal_arguments(isolated_home):
    profile = isolated_home / "profile $(touch unwanted).json"
    profile.write_text("{}")
    config = LaunchConfig(mode="deck", profile=str(profile))
    source = preview(config, isolated_home)
    syntax = subprocess.run(["/bin/sh", "-n"], input=source, text=True, capture_output=True, check=False, timeout=30)
    assert syntax.returncode == 0, syntax.stderr
    command = source.splitlines()[-1].removeprefix("exec ").removesuffix(' "$@"')
    assert shlex.split(command) == config.command()


def test_install_backs_up_and_remove_preserves_foreign_files(isolated_home):
    config = LaunchConfig(buttons=True)
    locations = install(config, autostart=True, home=isolated_home)
    original = locations["launcher"].read_text()
    install(replace(config, tmcc_id=12), autostart=True, home=isolated_home)
    backups = list(locations["launcher"].parent.glob("launch_pycab.bash.bak.*"))
    assert len(backups) == 1
    assert backups[0].read_text() == original
    locations["desktop"].write_text("User replacement")
    remove(isolated_home)
    assert locations["desktop"].read_text() == "User replacement"
    assert not locations["autostart"].exists()
    assert backups[0].is_file()


def test_install_refuses_foreign_destination_before_writing(isolated_home):
    locations = paths(isolated_home)
    locations["autostart"].parent.mkdir(parents=True)
    locations["autostart"].write_text("User startup file")
    with pytest.raises(ValueError, match="not owned"):
        install(LaunchConfig(), autostart=True, home=isolated_home)
    assert not locations["launcher"].exists()
    assert locations["autostart"].read_text() == "User startup file"


def test_disabling_autostart_removes_only_owned_entry(isolated_home):
    locations = install(LaunchConfig(), autostart=True, home=isolated_home)
    assert OWNER in locations["autostart"].read_text()
    install(LaunchConfig(), autostart=False, home=isolated_home)
    assert not locations["autostart"].exists()
    assert locations["desktop"].is_file()


@pytest.mark.parametrize(
    "connection,address,expected",
    [
        ("client", "", ["-client"]),
        ("client", "192.0.2.10", ["-server", "192.0.2.10"]),
        ("base", "", ["-base"]),
        ("base", "192.0.2.20", ["-base", "192.0.2.20"]),
    ],
)
def test_operating_mode_maps_discovery_and_explicit_addresses(connection, address, expected):
    config = LaunchConfig(connection=connection, address=address)
    assert config.connection_args() == expected


def test_server_serial_only_and_combined_connections_parse(isolated_home):
    from pytrain_ui.qt.pycab import QtCabCli

    assert LaunchConfig().directory == isolated_home
    for use_base in (False, True):
        config = LaunchConfig(
            connection="base", ser2=True, use_base=use_base, port="/dev/serial/by-id/my-device", baudrate=19200
        )
        options = QtCabCli.command_parser().parse_args(config.command()[3:])
        assert options.ser2 is True
        assert options.port == config.port
        assert options.baudrate == 19200
        assert options.base == ("" if use_base else None)
        assert not options.client


def test_source_launch_uses_current_directory_without_installing_the_gui(isolated_home):
    source = isolated_home / "src/pytrain_ui/qt/pycab.py"
    source.parent.mkdir(parents=True)
    source.touch()
    config = LaunchConfig(installation="source")
    command = config.command()
    assert command[2] == "src.pytrain_ui.qt.pycab"
    assert "-width" not in command and "-height" not in command
    assert "sys.path" not in preview(config)
    assert "PYTHONPATH" not in preview(config)
    assert paths(isolated_home)["launcher"] == isolated_home / "launch_pycab.bash"
    assert paths(isolated_home)["config"].parent == isolated_home
    assert "-width" in replace(config, width=1024).command()


def test_launcher_restores_directory_and_preserves_environment_and_extra_arguments(isolated_home):
    import json
    import os
    import sys

    work = isolated_home / "runtime directory $ with spaces"
    work.mkdir()
    python = isolated_home / "selected python"
    python.write_text(
        f"#!{sys.executable}\nimport json, os, sys\n"
        "from pathlib import Path\n"
        "print('launcher stdout')\nprint('launcher stderr', file=sys.stderr)\n"
        "Path('result.json').write_text(json.dumps({'cwd':os.getcwd(), 'args':sys.argv[1:], "
        "'display':os.environ.get('DISPLAY'), 'literal':os.environ['LAUNCH_LITERAL']}))\n"
    )
    python.chmod(0o755)
    config = LaunchConfig(
        interpreter=str(python),
        working_directory=str(work),
        installation="package",
        environment=(("LAUNCH_LITERAL", "$(touch unwanted) 'quoted'"),),
    )
    script = preview(config, isolated_home)
    result = subprocess.run(
        ["/bin/sh", "-c", script, "launcher", "argument with spaces"],
        cwd=isolated_home,
        env=dict(os.environ, DISPLAY=":77"),
        capture_output=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    record = json.loads((work / "result.json").read_text())
    assert record["cwd"] == str(work)
    assert record["args"] == config.command()[1:] + ["argument with spaces"]
    assert record["display"] == ":77"
    assert record["literal"] == "$(touch unwanted) 'quoted'"
    assert result.stdout == b"launcher stdout\n"
    assert result.stderr == b"launcher stderr\n"
    assert not (work / ".pycab-launch.log").exists()
    assert not (work / "unwanted").exists()


def test_custom_buttons_remain_user_owned_when_setup_is_removed(isolated_home):
    custom = isolated_home / "my buttons.py"
    custom.write_text("# User-owned GPIO definitions\n")
    config = LaunchConfig(custom_buttons=str(custom))
    locations = install(config, home=isolated_home)
    assert str(custom) in config.command()
    assert not locations["buttons"].exists()
    remove(isolated_home)
    assert custom.read_text() == "# User-owned GPIO definitions\n"


@pytest.mark.parametrize(
    "changes",
    [
        {"connection": "base", "use_base": False},
        {"connection": "client", "ser2": True},
        {"address": "not an IP address"},
        {"environment": (("BAD NAME", "value"),)},
        {"width": 0},
    ],
)
def test_invalid_profiles_are_rejected_before_writing(isolated_home, changes):
    with pytest.raises(ValueError):
        install(replace(LaunchConfig(), **changes), home=isolated_home)
    assert not paths(isolated_home)["launcher"].exists()


@pytest.mark.parametrize("scope", ["route", "accessory", "switch", "engine", "train"])
@pytest.mark.parametrize("address", [None, 37])
def test_initial_scope_and_optional_id_round_trip_through_the_cli(scope, address):
    from pytrain_ui.qt.pycab import QtCabCli

    config = LaunchConfig(initial_scope=scope, tmcc_id=address)
    options = QtCabCli.command_parser().parse_args(config.command()[3:])
    assert options.initial_scope == scope
    assert options.tmcc_id == (address if scope in {"engine", "train"} else None)


@pytest.mark.parametrize("startup_mode,expected_id", [("remember", None), ("roster", None), ("target", 37)])
def test_startup_behavior_is_explicit_in_the_generated_command(startup_mode, expected_id):
    from pytrain_ui.qt.pycab import QtCabCli

    config = LaunchConfig(initial_scope="engine", startup_mode=startup_mode, tmcc_id=37)
    options = QtCabCli.command_parser().parse_args(config.command()[3:])
    assert options.startup_mode == startup_mode
    assert options.tmcc_id == expected_id


def test_specified_id_startup_requires_an_id():
    with pytest.raises(ValueError, match="TMCC ID"):
        LaunchConfig(initial_scope="train", startup_mode="target").command()
