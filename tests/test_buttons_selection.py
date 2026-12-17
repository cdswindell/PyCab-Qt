#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Buttons scripts observe standalone PyCab without creating another runtime."""

import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from pytrain.protocol.constants import CommandScope
from pytrain_ui import cab_selection
from pytrain_ui.launch_config import LaunchConfig
from pytrain_ui.qt.buttons_loader import CabButtonsFileLoader
from pytrain_ui.qt.pycab import QtCabCli, QtCabCommand


@pytest.fixture(autouse=True)
def selection_session():
    # Isolate the application-owned singleton between independent launch tests.
    # noinspection PyProtectedMember
    cab_selection._begin_session()
    yield
    # noinspection PyProtectedMember
    cab_selection._finish_session()


def test_buttons_script_retains_imports_and_helper_globals_for_later_callbacks(tmp_path):
    path = tmp_path / "buttons.py"
    path.write_text(
        "from pytrain_ui import cab_selection\n"
        "from pytrain.protocol.constants import CommandScope\n"
        "def engine_id(selection):\n"
        "    return selection.tmcc_id if selection.scope is CommandScope.ENGINE else None\n"
        "def changed(selection):\n"
        "    cab_selection.seen.append(engine_id(selection))\n"
        "stop = cab_selection.subscribe(changed)\n"
    )
    observed = []
    with patch.object(cab_selection, "seen", observed, create=True):
        loader = CabButtonsFileLoader(str(path), Mock())
        loader.join(timeout=5)
        assert not loader.is_alive(), "The buttons script must finish before callbacks are exercised"
        cab_selection.report_selection("ENGINE", 37)
        cab_selection.report_selection("TRAIN", 8)
    assert observed == [37, None]


def test_loader_logs_missing_files_and_script_errors_without_stopping_startup(tmp_path, caplog):
    path = tmp_path / "buttons.py"
    loader = CabButtonsFileLoader(str(path), Mock())
    loader.join(timeout=5)
    assert not loader.is_alive(), "The loader must finish before its result is checked"
    assert "not found" in caplog.text
    path.write_text("raise ValueError('bad buttons script')\n")
    loader = CabButtonsFileLoader(str(path), Mock())
    loader.join(timeout=5)
    assert not loader.is_alive(), "The loader must finish before its result is checked"
    assert "bad buttons script" in caplog.text


@pytest.mark.parametrize("flag", ["-buttons_file", "-buttons-file"])
def test_cab_parser_accepts_explicit_buttons_file(flag):
    assert QtCabCli.command_parser().parse_args([flag, "custom.py"]).buttons_file == "custom.py"
    assert QtCabCli.command_parser().parse_args([]).buttons_file is None


@pytest.mark.parametrize("mode", ["cab", "deck", "controls"])
def test_standalone_launch_loads_buttons_after_sync_and_before_gui_then_releases_callbacks(tmp_path, mode):
    path = tmp_path / "buttons.py"
    path.write_text("from pytrain_ui import cab_selection\nstop = cab_selection.subscribe(lambda selection: None)\n")
    launch_config = LaunchConfig(mode=mode, custom_buttons=str(path))
    options = QtCabCli.command_parser().parse_args(launch_config.command()[3:])
    command = Mock(spec=QtCabCommand, pytrain=Mock(admin_exit_requested=False))
    # Supply startup configuration without opening network connections.
    # noinspection PyProtectedMember
    command._cli = SimpleNamespace(args=options, scope=CommandScope.ENGINE, tmcc_id=37)
    order = []
    command.wait_for_sync.side_effect = lambda: order.append("sync")

    def load(filename, runtime):
        assert filename == str(path)
        assert runtime is command.pytrain
        order.append("buttons")
        return SimpleNamespace(join=lambda: order.append("loaded"))

    def launch(*_args, **_kwargs):
        order.append("gui")
        return 23

    with patch("pytrain_ui.qt.buttons_loader.CabButtonsFileLoader", side_effect=load):
        with (
            patch("pytrain_ui.qt.pycab.run_cab", side_effect=launch) as cab,
            patch("pytrain_ui.qt.app.run_deck", side_effect=launch) as deck,
            patch("pytrain_ui.qt.app.run_layout", side_effect=launch) as controls,
        ):
            assert QtCabCommand.send(command) == 23
            assert (cab.call_count, deck.call_count, controls.call_count) == (
                int(mode == "cab"),
                int(mode == "deck"),
                int(mode == "controls"),
            )
    assert order == ["sync", "buttons", "loaded", "gui"]
    command.pytrain.shutdown.assert_called_once_with()
    with pytest.raises(RuntimeError, match="closed"):
        cab_selection.subscribe(Mock())


@pytest.mark.parametrize("import_order", ["source", "package"])
def test_source_and_public_imports_share_the_monitor_without_path_patching(import_order):
    repository = Path(__file__).resolve().parents[1]
    imports = (
        "import src.pytrain_ui as source; import pytrain_ui as public"
        if import_order == "source"
        else "import pytrain_ui as public; import src.pytrain_ui as source"
    )
    program = (
        "import sys; original = list(sys.path); " + imports + "; "
        "assert source.cab_selection is public.cab_selection; "
        "from pytrain_ui.selection import cab_selection; "
        "assert cab_selection is source.cab_selection; assert sys.path == original"
    )
    environment = dict(os.environ)
    if import_order == "source":
        environment.pop("PYTHONPATH", None)
    else:
        environment["PYTHONPATH"] = str(repository / "src")
    subprocess.run([sys.executable, "-c", program], cwd=repository, env=environment, check=True, timeout=30)
