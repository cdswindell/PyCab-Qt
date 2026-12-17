#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Verify initial PyControls tab visibility across supported startup paths."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from pytrain_ui.launch_config import LaunchConfig, paths, preview
from pytrain_ui.launcher_defaults import load_gui_defaults
from pytrain_ui.qt import app, configure_cli, gui
from pytrain_ui.qt.controls_gui import QtControlsGui
from pytrain_ui.qt.pycab import QtCabCli, QtCabCommand


@pytest.mark.parametrize("show_tabs", [False, True])
def test_tab_visibility_reaches_cli_runtime_and_buttons_interface(monkeypatch, show_tabs):
    flag = "-show-tabs" if show_tabs else "-hide-tabs"
    options = QtCabCli.command_parser().parse_args(["-layout", flag])
    assert options.show_tabs is show_tabs
    command = Mock(spec=QtCabCommand, pytrain=Mock(admin_exit_requested=False))
    # Supply runtime-owned CLI state without opening network connections.
    # noinspection PyProtectedMember
    command._cli = SimpleNamespace(scope=None, tmcc_id=1, args=options)
    run = Mock(return_value=0)
    with monkeypatch.context() as cli_patch:
        cli_patch.setattr(app, "run_layout", run)
        assert QtCabCommand.send(command) == 0
        assert run.call_args.kwargs["show_tabs"] is show_tabs
    # The direct API and buttons-file API both enter the same Qt startup hook.
    monkeypatch.setattr(app, "_run", run)
    assert app.run_layout(show_tabs=show_tabs) == 0
    assert run.call_args.kwargs["layout_show_tabs"] is show_tabs
    monkeypatch.setattr(gui.PyTrain, "current", Mock(return_value=Mock()))
    interface = QtControlsGui(show_tabs=show_tabs)
    try:
        assert interface.run() == 0
        assert run.call_args.kwargs["layout_show_tabs"] is show_tabs
    finally:
        interface.close()


@pytest.mark.parametrize("show_tabs", [False, True])
def test_configured_visibility_round_trips_through_home_launcher(tmp_path: Path, show_tabs):
    home = tmp_path / "home"
    home.mkdir()
    config = LaunchConfig(mode="controls", show_tabs=show_tabs, working_directory=str(tmp_path))
    flags = ["-show-tabs" if show_tabs else "-hide-tabs"]
    overrides = vars(configure_cli.argument_parser().parse_args(flags))
    assert configure_cli.configuration(config, overrides).show_tabs is show_tabs
    assert f"'show_tabs': {show_tabs}" in config.buttons_source()
    assert QtCabCli.command_parser().parse_args(config.command()[3:]).show_tabs is show_tabs
    paths(home, tmp_path)["launcher"].write_text(preview(config, home))
    loaded = load_gui_defaults(tmp_path, home)
    assert loaded.config.show_tabs is show_tabs
    assert loaded.warnings == ()


def test_tabs_are_visible_when_no_startup_override_is_given():
    assert QtCabCli.command_parser().parse_args([]).show_tabs
    assert "show_tabs" not in vars(configure_cli.argument_parser().parse_args([]))
