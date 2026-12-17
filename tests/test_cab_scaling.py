#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Scale settings reach every cab entry point without creating a native application."""

from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from pytrain.protocol.constants import CommandScope
from pytrain_ui.launch_config import LaunchConfig
from pytrain_ui.qt import QtCabGui, app
from pytrain_ui.qt.pycab import QtCabCli, QtCabCommand


@pytest.mark.parametrize("deck", [False, True])
@pytest.mark.parametrize("scale", [0.8, 1.0, 1.25])
def test_cab_scale_reaches_regular_and_automatic_deck_hosts(monkeypatch, deck, scale):
    launch = Mock(return_value=23)
    monkeypatch.setattr(app, "_run", launch)
    monkeypatch.setattr("pytrain.utils.host_info.is_steam_deck", lambda: deck)
    assert app.run_cab(CommandScope.ENGINE, 1, [], scale_by=scale) == 23
    assert launch.call_args.kwargs.get("cab_scale_by", 1.0) == scale
    assert launch.call_args.kwargs.get("deck", False) is deck


@pytest.mark.parametrize("scale", [0.8, 1.0, 1.25])
def test_explicit_deck_scale_reaches_bootstrap(monkeypatch, scale):
    launch = Mock(return_value=0)
    monkeypatch.setattr(app, "_run", launch)
    assert app.run_deck(CommandScope.ENGINE, 1, [], scale_by=scale) == 0
    assert launch.call_args.kwargs.get("cab_scale_by", 1.0) == scale


@pytest.mark.parametrize("launch", [app.run_cab, app.run_deck])
@pytest.mark.parametrize("scale", [0, -1, float("nan"), float("inf")])
def test_invalid_cab_scale_is_rejected_before_bootstrap(monkeypatch, launch, scale):
    bootstrap = Mock()
    monkeypatch.setattr(app, "_run", bootstrap)
    with pytest.raises(ValueError, match="finite and positive"):
        launch(CommandScope.ENGINE, 1, [], scale_by=scale)
    bootstrap.assert_not_called()


@pytest.mark.parametrize("deck", [False, True])
def test_command_dispatch_preserves_requested_cab_scale(deck):
    options = QtCabCli.command_parser().parse_args([*(["-deck"] if deck else []), "-scale-by", "1.25"])
    command = Mock(spec=QtCabCommand, pytrain=Mock(admin_exit_requested=False))
    # Supply constructor-owned state without starting network discovery.
    # noinspection PyProtectedMember
    command._cli = SimpleNamespace(scope=CommandScope.ENGINE, tmcc_id=1, args=options)
    target = "pytrain_ui.qt.app.run_deck" if deck else "pytrain_ui.qt.pycab.run_cab"
    with patch(target, return_value=0) as launch:
        assert QtCabCommand.send(command) == 0
    assert launch.call_args.kwargs["scale_by"] == 1.25
    command.pytrain.shutdown.assert_called_once_with()


@pytest.mark.parametrize("scale", [0, -1, float("nan"), float("inf")])
def test_buttons_interface_rejects_invalid_scale_before_runtime_registration(monkeypatch, scale):
    runtime = Mock()
    monkeypatch.setattr("pytrain_ui.qt.gui.PyTrain.current", lambda: runtime)
    with pytest.raises(ValueError, match="finite and positive"):
        QtCabGui(scale_by=scale)
    runtime.register_startup_gui.assert_not_called()


@pytest.mark.parametrize("deck", [False, True])
def test_buttons_interface_forwards_scale(monkeypatch, deck):
    runtime = Mock()
    monkeypatch.setattr("pytrain_ui.qt.gui.PyTrain.current", lambda: runtime)
    launch = Mock(return_value=0)
    monkeypatch.setattr(app, "_run", launch)
    gui = QtCabGui(deck=deck, scale_by=1.25)
    assert gui.run() == 0
    assert launch.call_args.kwargs["cab_scale_by"] == 1.25
    assert launch.call_args.kwargs["deck"] is deck


@pytest.mark.parametrize("mode", ["cab", "controls", "deck"])
@pytest.mark.parametrize("scale", [1.0, 1.25])
def test_generated_launchers_and_buttons_preserve_scale(mode, scale):
    config = LaunchConfig(mode=mode, scale=scale, installation="package")
    arguments = config.command()[3:]
    assert arguments.count("-scale-by") == 1
    options = QtCabCli.command_parser().parse_args(arguments)
    assert options.scale_by == scale
    assert f"'scale_by': {scale}" in config.buttons_source()


def test_automatic_deck_scaling_preserves_startup_options(monkeypatch):
    launch = Mock(return_value=0)
    monkeypatch.setattr(app, "_run", launch)
    monkeypatch.setattr("pytrain.utils.host_info.is_steam_deck", lambda: True)
    assert app.run_cab(CommandScope.TRAIN, 41, [], scale_by=1.25, initial_scope="train", startup_mode="target") == 0
    assert launch.call_args.kwargs["cab_scale_by"] == 1.25
    assert launch.call_args.kwargs["initial_scope"] == "train"
    assert launch.call_args.kwargs["startup_mode"] == "target"
