#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Verify Deck launch selection without starting a client or contacting hardware."""

from __future__ import annotations

import importlib.util
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt.pycab import QtCabCli, QtCabCommand


@pytest.mark.parametrize("deck_args", [[], ["--deck"]])
def test_cab_parser_accepts_debug_for_cab_and_deck(deck_args: list[str]) -> None:
    parser = QtCabCli.command_parser()
    assert parser.parse_args(deck_args).debug is False
    options = parser.parse_args([*deck_args, "-debug", "-echo"])
    assert options.debug is True
    assert options.echo is True


def test_deck_parser_preserves_profile_and_dimensions() -> None:
    options = QtCabCli.command_parser().parse_args(
        ["--deck", "--width", "1440", "--height", "900", "--controller-profile", "/profiles/My Deck.json"]
    )
    assert options.deck is True
    assert (options.width, options.height) == (1440, 900)
    assert options.controller_profile == "/profiles/My Deck.json"
    defaults = QtCabCli.command_parser().parse_args([])
    assert defaults.deck is False
    assert (defaults.width, defaults.height) == (None, None)


@pytest.mark.parametrize("flag", ["--width", "--height"])
@pytest.mark.parametrize("value", ["0", "-1", "1.5", "bad"])
def test_deck_parser_rejects_invalid_dimensions(flag: str, value: str) -> None:
    with pytest.raises((SystemExit, ValueError)):
        QtCabCli.command_parser().parse_args([flag, value])


@pytest.mark.skipif(importlib.util.find_spec("PySide6") is None, reason="Requires the optional Qt presentation")
@pytest.mark.parametrize("deck", [False, True])
@pytest.mark.parametrize("row_height", [None, "large"])
def test_launch_command_forwards_deck_options_and_shuts_down(deck: bool, row_height: str | None) -> None:
    options = SimpleNamespace(
        deck=deck, width=1440, height=900, controller_profile="/profiles/My Deck.json", row_height=row_height
    )
    command = Mock(spec=QtCabCommand, pytrain=Mock(admin_exit_requested=False))
    # Supply constructor-owned CLI state without starting networking.
    # noinspection PyProtectedMember
    command._cli = SimpleNamespace(scope=CommandScope.TRAIN, tmcc_id=7, args=options)
    with (
        patch("pytrain_ui.qt.app.run_deck", return_value=23) as run_deck,
        patch("pytrain_ui.qt.pycab.run_cab", return_value=23) as run_cab,
    ):
        assert QtCabCommand.send(command) == 23
    command.wait_for_sync.assert_called_once_with()
    command.pytrain.shutdown.assert_called_once_with()
    row_options = {} if row_height is None else {"row_height": row_height}
    if deck:
        run_deck.assert_called_once_with(
            CommandScope.TRAIN,
            7,
            [],
            width=1440,
            height=900,
            controller_profile="/profiles/My Deck.json",
            **row_options,
        )
        run_cab.assert_not_called()
    else:
        run_cab.assert_called_once_with(CommandScope.TRAIN, 7, [], width=1440, height=900, **row_options)
        run_deck.assert_not_called()


@pytest.mark.parametrize("flag", ["-row-height", "--row-height"])
@pytest.mark.parametrize("row_height", ["small", "large"])
def test_parser_accepts_simple_row_height_choices(flag: str, row_height: str) -> None:
    options = QtCabCli.command_parser().parse_args([flag, row_height])
    assert options.row_height == row_height
    assert QtCabCli.command_parser().parse_args([]).row_height is None


@pytest.mark.parametrize("row_height", ["medium", "extra-large", "104", ""])
def test_parser_rejects_unknown_row_heights(row_height: str) -> None:
    with pytest.raises(SystemExit):
        QtCabCli.command_parser().parse_args(["-row-height", row_height])


def test_layout_launch_has_no_row_height_override() -> None:
    options = QtCabCli.command_parser().parse_args(["-layout"])
    command = Mock(spec=QtCabCommand, pytrain=Mock(admin_exit_requested=False))
    # Supply constructor-owned CLI state without starting networking.
    # noinspection PyProtectedMember
    command._cli = SimpleNamespace(scope=CommandScope.ENGINE, tmcc_id=1, args=options)
    with patch("pytrain_ui.qt.app.run_layout", return_value=0) as run_layout:
        assert QtCabCommand.send(command) == 0
    assert "row_height" not in run_layout.call_args.kwargs
    assert run_layout.call_args.kwargs["scale_by"] == 1.0
    command.pytrain.shutdown.assert_called_once_with()
