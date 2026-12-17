#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""PyControls has one compact layout; PyCab retains its row-size setting."""

from unittest.mock import Mock

import pytest

from pytrain_ui.launch_config import LaunchConfig
from pytrain_ui.qt import app, gui, configure_cli, pycab, pycontrols
from pytrain_ui.qt.controls_gui import QtControlsGui
from pytrain_ui.qt.pycab import QtCabCli


def test_layout_function_and_buttons_interface_always_use_compact_rows(monkeypatch):
    run = Mock(return_value=0)
    runtime = Mock()
    monkeypatch.setattr(app, "_run", run)
    monkeypatch.setattr(gui.PyTrain, "current", Mock(return_value=runtime))
    assert app.run_layout() == 0
    assert run.call_args.kwargs["row_height"] == "small"
    controls = QtControlsGui()
    try:
        assert controls.run() == 0
        assert run.call_args.kwargs["row_height"] == "small"
        assert run.call_args.kwargs["layout_panels"]
    finally:
        controls.close()


@pytest.mark.parametrize("row_height", ["small", "large"])
def test_controls_ignores_saved_cab_size_and_generates_no_override(row_height):
    config = LaunchConfig(mode="controls", row_height=row_height)
    assert "-row-height" not in config.command()
    assert "row_height" not in config.buttons_source()
    assert QtCabCli.command_parser().parse_args(config.command()[3:]).row_height is None
    cab = LaunchConfig(mode="cab", row_height=row_height)
    assert QtCabCli.command_parser().parse_args(cab.command()[3:]).row_height == row_height


@pytest.mark.parametrize("row_height", ["small", "large"])
def test_controls_api_does_not_accept_row_size_overrides(row_height):
    # Deliberately pass the removed public keyword to verify rejection.
    with pytest.raises(TypeError, match="row_height"):
        # noinspection PyArgumentList
        app.run_layout(row_height=row_height)
    with pytest.raises(TypeError, match="row_height"):
        # noinspection PyArgumentList
        QtControlsGui(row_height=row_height)


@pytest.mark.parametrize("flag", ["-row-height", "--row-height"])
def test_controls_cli_rejects_row_size_before_launch(monkeypatch, flag):
    launch = Mock()
    monkeypatch.setattr(pycontrols, "cab_main", launch)
    with pytest.raises(SystemExit) as error:
        pycontrols.main([flag, "large"])
    assert error.value.code == 2
    launch.assert_not_called()
    assert "-row-height" not in QtCabCli.command_parser(controls=True).format_help()


def test_shared_layout_cli_and_configurator_reject_row_size_before_runtime(monkeypatch):
    command = Mock()
    monkeypatch.setattr(pycab, "QtCabCommand", command)
    with pytest.raises(ValueError, match="compact rows"):
        QtCabCli(cmd_line=["-layout", "-row-height", "large"], do_fire=False)
    command.assert_not_called()
    with pytest.raises(ValueError, match="compact rows"):
        configure_cli.configuration(LaunchConfig(mode="controls"), {"row_height": "large"})
