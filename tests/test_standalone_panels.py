#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Standalone Qt tools retain connection choices, launch options, and cleanup."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import tomllib

import pytest

from pytrain.protocol.constants import CommandScope
from pytrain_ui import updates
from pytrain_ui.qt import app, lcs, routes, standalone
from pytrain_ui.qt.pycab import QtCabCommand
from pytrain_ui.qt.standalone import StandalonePanelCli


@pytest.mark.parametrize("panel", ["routes", "lcs"])
@pytest.mark.parametrize("connection", [[], ["-client"], ["-server", "192.0.2.4"], ["-base"], ["-base", "192.0.2.5"]])
def test_standalone_cli_preserves_runtime_connection_and_presentation(panel, connection):
    with patch.object(standalone, "QtCabCommand") as command:
        cli = StandalonePanelCli(
            panel,
            [
                *connection,
                "-width",
                "800",
                "-height",
                "480",
                "-scale_by",
                "1.25",
                "-row-height",
                "large",
                "-debug",
                "-echo",
            ],
        )
    command.assert_called_once_with(cli)
    command.return_value.fire.assert_called_once()
    assert cli.scope is CommandScope.SYSTEM
    assert cli.panel == panel
    assert cli.args.standalone_panel == panel
    assert (cli.args.width, cli.args.height, cli.args.scale_by, cli.args.row_height) == (800, 480, 1.25, "large")
    assert cli.args.debug and cli.args.echo
    assert cli.args.client == ("-client" in connection)
    assert cli.args.server == (connection[1] if "-server" in connection else None)
    expected_base = (connection[1] if len(connection) > 1 else "") if "-base" in connection else None
    assert cli.args.base == expected_base
    assert cli.args.full_screen is None


@pytest.mark.parametrize("flags", [["-base", "-client"], ["-ser2", "-server", "192.0.2.1"]])
def test_standalone_rejects_conflicting_roles_before_starting_runtime(flags):
    with patch.object(standalone, "QtCabCommand") as command, pytest.raises(ValueError, match="cannot be combined"):
        StandalonePanelCli("routes", flags)
    command.assert_not_called()


@pytest.mark.parametrize("flag,value", [("-width", "0"), ("-height", "-2"), ("-scale-by", "nan"), ("-scale-by", "0")])
def test_standalone_parser_rejects_invalid_geometry(flag, value):
    with pytest.raises(SystemExit):
        StandalonePanelCli.command_parser().parse_args([flag, value])


@pytest.mark.parametrize("flags,expected", [([], None), (["-windowed"], False), (["-full-screen"], True)])
def test_standalone_parser_retains_automatic_or_explicit_fullscreen(flags, expected):
    assert StandalonePanelCli.command_parser().parse_args(flags).full_screen is expected


@pytest.mark.parametrize("panel", ["routes", "lcs"])
@pytest.mark.parametrize("failure", [False, True])
def test_standalone_dispatch_waits_for_sync_and_shuts_down_on_success_or_failure(panel, failure):
    options = StandalonePanelCli.command_parser().parse_args(["-width", "800", "-height", "480", "-windowed"])
    options.standalone_panel = panel
    command = Mock(spec=QtCabCommand, pytrain=Mock(admin_exit_requested=False))
    # Supply parsed startup state without constructing a network runtime.
    # noinspection PyProtectedMember
    command._cli = SimpleNamespace(args=options)
    with patch.object(
        app, "run_standalone", side_effect=RuntimeError("GUI failed") if failure else None, return_value=23
    ) as run:
        if failure:
            with pytest.raises(RuntimeError, match="GUI failed"):
                QtCabCommand.send(command)
        else:
            assert QtCabCommand.send(command) == 23
    command.wait_for_sync.assert_called_once_with()
    command.pytrain.shutdown.assert_called_once_with()
    run.assert_called_once_with(panel, width=800, height=480, full_screen=False, row_height=None, scale_by=1.0)


@pytest.mark.parametrize("module,panel", [(routes, "routes"), (lcs, "lcs")])
def test_standalone_module_entrypoint_preserves_arguments(module, panel):
    with patch.object(module, "main_for_panel", return_value=17) as launch:
        assert module.main(["-client", "-debug"]) == 17
    launch.assert_called_once_with(panel, ["-client", "-debug"])


@pytest.mark.parametrize("panel", ["routes", "lcs"])
def test_standalone_app_selects_dedicated_window_without_remembering_engine(panel, monkeypatch):
    run = Mock(return_value=0)
    # Replace the bootstrap seam so validation never constructs a native application.
    monkeypatch.setitem(vars(app), "_run", run)
    assert app.run_standalone(panel, width=800, height=480, scale_by=1.25) == 0
    assert run.call_args.kwargs == {
        "width": 800,
        "height": 480,
        "full_screen": None,
        "explicit_target": True,
        "row_height": None,
        "standalone_panel": panel,
        "standalone_scale_by": 1.25,
    }


def test_standalone_console_scripts_preserve_legacy_command_ownership():
    project = tomllib.loads((Path(__file__).resolve().parents[1] / "pyproject.toml").read_text())
    scripts = project["project"]["scripts"]
    assert scripts["pyroutes-qt"] == "pytrain_ui.qt.routes:main"
    assert scripts["pylcs-qt"] == "pytrain_ui.qt.lcs:main"
    assert "pyroutes" not in scripts and "lcs" not in scripts and "pylcs" not in scripts


@pytest.mark.parametrize("panel", ["routes", "lcs"])
def test_serial_runtime_uses_the_utility_connection_options(panel):
    with patch.object(standalone, "QtCabCommand"):
        cli = StandalonePanelCli(panel, ["-ser2", "-port", "/dev/ttyACM0", "-baudrate", "19200", "-debug", "-echo"])
    with patch("pytrain.cli.pytrain.PyTrain") as runtime:
        runtime.current.return_value = None
        assert QtCabCommand.start_serial_runtime(cli, None) is runtime.return_value
    runtime.assert_called_once_with(
        ["-api", "-headless", "-ser2", "-port", "/dev/ttyACM0", "-baudrate", "19200", "-debug", "-echo"]
    )


@pytest.mark.parametrize("command", ["pyroutes-qt", "pylcs-qt"])
@pytest.mark.parametrize("source", [False, True])
def test_standalone_restart_registration_retains_original_application(command, source, monkeypatch):
    invocation = (
        ["python", "-m", f"cli.{command}", "-client", "-debug"]
        if source
        else ["python", f"/venv/bin/{command}", "-client"]
    )
    monkeypatch.setattr(standalone.sys, "orig_argv", invocation)
    runtime = Mock()
    with (
        patch.object(updates, "installed_flatpak_tag", return_value=None),
        patch.object(updates, "self_update_disabled", return_value=False),
    ):
        updates.register_runtime_updates(runtime)
    runtime.set_gui_restart_command.assert_called_once_with([standalone.sys.executable, *invocation[1:]])
    runtime.set_gui_update_handler.assert_called_once_with(updates.update_native_gui)
