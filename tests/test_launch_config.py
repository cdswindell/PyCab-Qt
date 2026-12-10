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
def test_buttons_registers_the_selected_gui(mode):
    config = LaunchConfig(mode=mode, buttons=True, train=True)
    source = config.buttons_source()
    compile(source, "buttons.py", "exec")
    assert "QtControlsGui" in source if mode == "controls" else "QtCabGui" in source
    assert "CommandScope.TRAIN" in source if mode != "controls" else "screen_components" in source
    assert "-buttons" in config.command(Path("buttons.py"))


def test_launcher_preserves_literal_arguments(isolated_home):
    profile = isolated_home / "profile $(touch unwanted).json"
    profile.write_text("{}")
    config = LaunchConfig(mode="deck", profile=str(profile))
    source = preview(config, isolated_home)
    syntax = subprocess.run(["/bin/sh", "-n"], input=source, text=True, capture_output=True, check=False)
    assert syntax.returncode == 0, syntax.stderr
    command = source.split("exec ", 1)[1].removesuffix(' "$@"\n')
    assert shlex.split(command) == config.command()


def test_install_backs_up_and_remove_preserves_foreign_files(isolated_home):
    config = LaunchConfig(buttons=True)
    locations = install(config, autostart=True, home=isolated_home)
    original = locations["launcher"].read_text()
    install(replace(config, tmcc_id=12), autostart=True, home=isolated_home)
    backups = list(locations["launcher"].parent.glob("launch.sh.bak.*"))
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
