#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Shared connection and runtime lifecycle for standalone Qt utility panels."""

from __future__ import annotations

import sys
from argparse import ArgumentParser

from pytrain.cli import CliBase
from pytrain.protocol.constants import CommandScope
from pytrain.utils.argument_parser import PyTrainArgumentParser

from ..version import get_display_version

from .pycab import QtCabCommand, _positive_dimension, _positive_scale


class StandalonePanelCli(CliBase):
    """Open a Routes or LCS window after normal PyTrain runtime synchronization."""

    @classmethod
    def command_parser(cls) -> ArgumentParser:
        parser = PyTrainArgumentParser(add_help=False)
        parser.add_argument("-width", type=_positive_dimension, help="Optional window width; otherwise use the display")
        parser.add_argument(
            "-height", type=_positive_dimension, help="Optional window height; otherwise use the display"
        )
        parser.add_argument(
            "-scale-by", "-scale_by", type=_positive_scale, default=1.0, help="Scale fonts and controls"
        )
        parser.add_argument(
            "-row-height", choices=("small", "large"), help="Roster row height; otherwise use the saved choice"
        )
        presentation = parser.add_mutually_exclusive_group()
        presentation.add_argument("-full-screen", "-full_screen", dest="full_screen", action="store_const", const=True)
        presentation.add_argument("-windowed", dest="full_screen", action="store_const", const=False)
        parser.set_defaults(full_screen=None)
        parser.add_argument("-ser2", action="store_true", help="Connect directly to LCS SER2 (Server mode)")
        parser.add_argument("-debug", action="store_true", help="Enable debug logging")
        parser.add_argument("-echo", action="store_true", help="Echo received TMCC/PDI commands to console")
        parser = PyTrainArgumentParser(
            "Standalone Qt Routes/LCS options", parents=[parser, cls.cli_parser()], conflict_handler="resolve"
        )
        parser.add_argument(
            "-v",
            "-version",
            action="version",
            version=f"PyCab-Qt {get_display_version()}",
            help="Show PyCab-Qt version and exit",
        )
        parser.add_argument("-help", action="help", help="Show this help message and exit")
        parser.add_argument("-base", nargs="?", const="", help="Base 3 IP address; omit the address for discovery")
        return parser

    def __init__(self, panel: str, cmd_line: list[str] | None = None, do_fire: bool = True) -> None:
        if panel not in ("routes", "lcs"):
            raise ValueError("The standalone panel must be routes or lcs")
        self._panel = panel
        parser = self.command_parser()
        parser.prog = "pyroutes-qt" if panel == "routes" else "pylcs-qt"
        super().__init__(arg_parser=parser, cmd_line=cmd_line, do_fire=do_fire)
        if (self._args.ser2 or self._args.base is not None) and (self._args.client or self._args.server):
            raise ValueError("Base 3/SER2 Server options cannot be combined with PyTrain Client options")
        self._args.standalone_panel = panel
        command = QtCabCommand(self)
        self._command = command
        if self.do_fire:
            command.fire(baudrate=self._baudrate, port=self._port, server=self._server)

    @property
    def panel(self) -> str:
        return self._panel

    @property
    def scope(self) -> CommandScope:
        return CommandScope.SYSTEM


def main_for_panel(panel: str, args: list[str] | None = None) -> int:
    try:
        StandalonePanelCli(panel, cmd_line=sys.argv[1:] if args is None else args)
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        command = "pyroutes-qt" if panel == "routes" else "pylcs-qt"
        raise SystemExit(f"{command}: error: {exc}\n") from exc
