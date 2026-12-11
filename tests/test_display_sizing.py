"""Automatic sizing follows the active display while explicit dimensions take precedence."""

from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from pytrain_ui.qt.app import display_dimensions
from pytrain_ui.qt.pycab import QtCabCli, QtCabCommand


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
