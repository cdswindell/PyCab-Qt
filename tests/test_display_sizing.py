#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Automatic sizing follows the active display while explicit dimensions take precedence."""

from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from pytrain_ui.qt.app import display_dimensions
from pytrain_ui.qt.pycab import QtCabCli, QtCabCommand
from pytrain.protocol.constants import CommandScope
from pytrain_ui.launch_config import LaunchConfig
from pytrain_ui.qt import configure_cli


@pytest.mark.parametrize("fullscreen,expected", [(False, (1024, 720)), (True, (1024, 768))])
def test_linux_uses_display_geometry_and_preserves_independent_overrides(fullscreen, expected):
    screen = Mock(
        size=lambda: SimpleNamespace(width=lambda: 1024, height=lambda: 768),
        availableGeometry=lambda: SimpleNamespace(width=lambda: 1024, height=lambda: 720),
    )
    with patch("pytrain_ui.qt.app.sys.platform", "linux"):
        assert display_dimensions(screen, fullscreen=fullscreen) == expected
        assert display_dimensions(screen, width=800, fullscreen=fullscreen) == (800, expected[1])
        assert display_dimensions(screen, height=480, fullscreen=fullscreen) == (expected[0], 480)


@pytest.mark.parametrize("layout,expected", [(False, (720, 1280)), (True, (800, 480))])
def test_mac_keeps_existing_default_dimensions(layout, expected):
    with patch("pytrain_ui.qt.app.sys.platform", "darwin"):
        assert display_dimensions(Mock(), layout=layout) == expected


def test_deck_defaults_remain_independent_of_host_display():
    with patch("pytrain_ui.qt.app.sys.platform", "linux"):
        assert display_dimensions(Mock(), deck=True) == (1280, 800)


def test_ser2_runtime_receives_serial_and_base_arguments_without_client_discovery():
    options = QtCabCli.command_parser().parse_args(["-ser2", "-port", "/dev/ttyACM0", "-baudrate", "19200", "-debug"])
    cli = SimpleNamespace(args=options)
    with patch("pytrain.cli.pytrain.PyTrain") as runtime:
        runtime.current.return_value = None
        assert QtCabCommand.start_serial_runtime(cli, "192.0.2.3") is runtime.return_value
        runtime.assert_called_once_with(
            [
                "-api",
                "-headless",
                "-ser2",
                "-port",
                "/dev/ttyACM0",
                "-baudrate",
                "19200",
                "-base",
                "192.0.2.3",
                "-debug",
            ]
        )


@pytest.mark.parametrize("mode", ["cab", "controls", "deck"])
@pytest.mark.parametrize("flag,expected", [(None, None), ("-windowed", False), ("-full-screen", True)])
def test_display_mode_reaches_each_runtime_entry_point(mode, flag, expected):
    options = QtCabCli.command_parser().parse_args(
        (["-layout"] if mode == "controls" else ["-deck"] if mode == "deck" else []) + ([flag] if flag else [])
    )
    command = Mock(spec=QtCabCommand, pytrain=Mock(admin_exit_requested=False))
    # Supply constructor-owned parsed arguments without starting network services.
    # noinspection PyProtectedMember
    command._cli = SimpleNamespace(scope=CommandScope.ENGINE, tmcc_id=1, args=options)
    target = {
        "cab": "pytrain_ui.qt.pycab.run_cab",
        "controls": "pytrain_ui.qt.app.run_layout",
        "deck": "pytrain_ui.qt.app.run_deck",
    }[mode]
    with patch(target, return_value=0) as launch:
        assert QtCabCommand.send(command) == 0
    assert launch.call_args.kwargs.get("full_screen") is expected
    command.pytrain.shutdown.assert_called_once_with()


def test_runtime_parser_rejects_both_display_modes():
    with pytest.raises(SystemExit):
        QtCabCli.command_parser().parse_args(["-full-screen", "-windowed"])


@pytest.mark.parametrize("mode", ["cab", "controls", "deck"])
@pytest.mark.parametrize("full_screen", [None, False, True])
def test_launcher_preserves_automatic_and_explicit_display_modes(mode, full_screen):
    config = LaunchConfig(mode=mode, full_screen=full_screen, installation="package")
    options = QtCabCli.command_parser().parse_args(config.command()[3:])
    assert options.full_screen is (True if full_screen else None)
    assert options.windowed is (full_screen is False)
    if full_screen is None:
        assert "-full-screen" not in config.command() and "-windowed" not in config.command()
    assert f"'full_screen': {full_screen if full_screen is not None else True}" in config.buttons_source()


def test_cli_display_mode_replaces_a_saved_opposite_choice():
    full = LaunchConfig(full_screen=True, installation="package")
    window = configure_cli.configuration(full, {"windowed": True})
    assert window.windowed and window.full_screen is False
    restored = configure_cli.configuration(window, {"full_screen": True})
    assert not restored.windowed and restored.full_screen is True
    assert configure_cli.configuration(window, {"windowed": False}).full_screen is True
    assert "full_screen" not in vars(configure_cli.argument_parser().parse_args([]))
    assert configure_cli.argument_parser().parse_args(["-full-screen"]).full_screen
    with pytest.raises(ValueError, match="Choose"):
        configure_cli.configuration(full, {"windowed": True, "full_screen": True})
    with pytest.raises(ValueError, match="Choose"):
        LaunchConfig(full_screen=True, windowed=True).validate()
