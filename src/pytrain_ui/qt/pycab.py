#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Standalone Qt cab launcher using the existing PyTrain runtime lifecycle."""

from __future__ import annotations

import sys
from math import isfinite
from argparse import ArgumentParser, ArgumentTypeError

from pytrain import get_version as get_pytrain_version
from pytrain.cli import CliBase
from pytrain.protocol.command_base import CommandBase
from pytrain.protocol.constants import DEFAULT_BAUDRATE, DEFAULT_PORT, CommandScope
from pytrain.utils.argument_parser import PyTrainArgumentParser
from pytrain.utils.ip_tools import find_base_address

from ..selection import cab_selection
from ..updates import register_runtime_updates
from ..version import get_display_version

from .app import run_cab


def _positive_dimension(value: str) -> int:
    dimension = int(value)
    if dimension <= 0:
        raise ArgumentTypeError("Window dimensions must be greater than zero")
    return dimension


def _positive_scale(value: str) -> float:
    scale = float(value)
    if not isfinite(scale) or scale <= 0:
        raise ArgumentTypeError("The control scale must be finite and positive")
    return scale


def _layout_panels(value: str) -> tuple[str, ...]:
    from .layout_config import panel_choices

    try:
        return panel_choices(value)
    except ValueError as exc:
        raise ArgumentTypeError(str(exc)) from exc


def _first_screen(value: str) -> str:
    from .layout_config import first_panel

    try:
        return first_panel(value)
    except ValueError as exc:
        raise ArgumentTypeError(str(exc)) from exc


class QtCabCommand(CommandBase):
    def __init__(self, cli: "QtCabCli") -> None:
        self._cli = cli
        base = cli.args.base
        if base == "" and not cli.args.client and not cli.args.server:
            base = find_base_address()
            if base is None:
                raise RuntimeError("pycab could not find a Lionel Base on the local network")

        # CommandBase can start Base 3/client runtimes, but does not expose SER2.
        # Create that runtime explicitly, then attach through its normal lifecycle.
        serial_runtime = self.start_serial_runtime(cli, base)
        try:
            super().__init__(
                None,
                None,
                1,
                scope=cli.scope,
                server=cli.args.server if "server" in cli.args else None,
                client=cli.args.client if "client" in cli.args else False,
                base=base,
                cache_sync=True,
                debug=getattr(cli.args, "debug", False),
                echo=getattr(cli.args, "echo", False),
                gui_admin_close=self._close_for_admin_action,
                gui_owns_admin_lifecycle=True,
            )
        except BaseException:
            if serial_runtime is not None:
                try:
                    serial_runtime.shutdown()
                except Exception:
                    import logging

                    logging.getLogger(__name__).exception("SER2 cleanup failed; preserving the startup error")
            raise
        if serial_runtime is not None and not self.is_synchronized():
            from pytrain.db.state_watcher import StateWatcher

            assert self.pytrain is not None
            self._sync_state = self.pytrain.store.get_state(CommandScope.SYNC, 99)
            assert self._sync_state is not None
            self._sync_watcher = StateWatcher(self._sync_state, self._sync_complete)
            if self.is_synchronized():
                self._sc.set()
        if self.pytrain is not None:
            register_runtime_updates(self.pytrain)
        self._command = self._build_command()

    @staticmethod
    def start_serial_runtime(cli, base):
        if getattr(cli.args, "ser2", False) is not True:
            return None
        from pytrain.cli.pytrain import PyTrain

        if PyTrain.current(raise_exception=False) is not None:
            return None
        runtime_args = ["-api", "-headless", "-ser2", "-port", cli.args.port, "-baudrate", str(cli.args.baudrate)]
        if base:
            runtime_args.extend(["-base", base])
        for flag in ("debug", "echo"):
            if getattr(cli.args, flag, False):
                runtime_args.append(f"-{flag}")
        return PyTrain(runtime_args)

    def _close_for_admin_action(self) -> None:
        from PySide6.QtCore import QCoreApplication, QMetaObject, Qt

        self._sc.set()
        app = QCoreApplication.instance()
        if app is not None:
            QMetaObject.invokeMethod(app, "quit", Qt.ConnectionType.QueuedConnection)

    def send(
        self,
        repeat: int = None,
        delay: float = None,
        duration: float = None,
        interval: int = None,
        shutdown: bool = False,
        baudrate: int = DEFAULT_BAUDRATE,
        port: str = DEFAULT_PORT,
        server: str = None,
    ):
        try:
            self.wait_for_sync()
            if self.pytrain is not None and self.pytrain.admin_exit_requested:
                return 0
            options = getattr(self._cli, "args", None)
            cab_selection._begin_session()
            buttons_file = getattr(options, "buttons_file", None)
            if isinstance(buttons_file, str) and buttons_file:
                from .buttons_loader import CabButtonsFileLoader

                # State is synchronized; the script registers observers before Qt starts.
                CabButtonsFileLoader(buttons_file, self.pytrain).join()
                if self.pytrain is not None and self.pytrain.admin_exit_requested:
                    return 0
            standalone_panel = getattr(options, "standalone_panel", None)
            if isinstance(standalone_panel, str):
                from .app import run_standalone

                return run_standalone(
                    standalone_panel,
                    width=options.width,
                    height=options.height,
                    full_screen=options.full_screen,
                    row_height=options.row_height,
                    scale_by=options.scale_by,
                )
            full_screen = getattr(options, "full_screen", None)
            if not isinstance(full_screen, bool):
                full_screen = False if getattr(options, "windowed", False) else None
            if getattr(options, "layout", False) is True:
                from .app import run_layout

                return run_layout(
                    options.panels,
                    width=options.width,
                    height=options.height,
                    full_screen=full_screen,
                    launch_id=options.launch_id,
                    track_id=options.track_id,
                    first_screen=options.first_screen,
                    scale_by=options.scale_by,
                    columns=options.columns,
                    show_tabs=options.show_tabs,
                )
            row_height = getattr(options, "row_height", None)
            row_options = {"row_height": row_height} if isinstance(row_height, str) else {}
            scale_by = getattr(options, "scale_by", 1.0)
            scale_options = {"scale_by": scale_by} if scale_by != 1.0 else {}
            window_options = {"full_screen": full_screen} if full_screen is not None else {}
            if getattr(options, "deck", False) is True:
                from .app import run_deck

                return run_deck(
                    self._cli.scope,
                    self._cli.tmcc_id,
                    [],
                    width=options.width or 1280,
                    height=options.height or 800,
                    controller_profile=options.controller_profile,
                    **(
                        {"voice_config": options.voice_config}
                        if isinstance(getattr(options, "voice_config", None), str)
                        else {}
                    ),
                    **row_options,
                    **window_options,
                    **scale_options,
                )
            dimensions = {
                key: value for key in ("width", "height") if isinstance(value := getattr(options, key, None), int)
            }
            initial_scope = getattr(options, "initial_scope", None)
            startup = {"initial_scope": initial_scope} if isinstance(initial_scope, str) else {}
            startup_mode = getattr(options, "startup_mode", None)
            if isinstance(startup_mode, str):
                startup["startup_mode"] = startup_mode
            return run_cab(
                self._cli.scope,
                self._cli.tmcc_id,
                [],
                **dimensions,
                **row_options,
                **window_options,
                **scale_options,
                **startup,
                **(
                    {"voice_config": options.voice_config}
                    if isinstance(getattr(options, "voice_config", None), str)
                    else {}
                ),
            )
        finally:
            cab_selection._finish_session()
            if self.pytrain is not None:
                watcher = getattr(self, "_sync_watcher", None)
                if watcher is not None:
                    watcher.shutdown()
                self.pytrain.shutdown()
                if self.pytrain.admin_exit_requested:
                    self.pytrain.perform_gui_admin_action()

    def _build_command(self) -> bytes | None:
        return None

    def _command_prefix(self) -> bytes | None:
        return None

    def _encode_address(self, command_op: int) -> bytes | None:
        return None


class QtCabCli(CliBase):
    @classmethod
    def command_parser(cls, *, controls: bool = False) -> ArgumentParser:
        parser = PyTrainArgumentParser(add_help=False)
        parser.add_argument(
            "-startup",
            "--startup",
            dest="startup_mode",
            choices=("remember", "roster", "target"),
            help="Remember the selected scope's last target, open its roster, or open a specified ID",
        )
        parser.add_argument(
            "-scope",
            "--initial-scope",
            dest="initial_scope",
            type=str.lower,
            choices=("route", "accessory", "switch", "engine", "train"),
            help="Initial Cab scope; an omitted or unavailable engine/train ID opens its roster",
        )
        parser.add_argument(
            "tmcc_id",
            nargs="?",
            type=int,
            default=None,
            help="Optional initial engine/train TMCC ID; target can be changed in the UI",
        )
        parser.add_argument(
            "-train",
            action="store_true",
            help="Start on a train instead of an engine",
        )
        parser.add_argument("-layout", "--layout", action="store_true", help="Open the layout control panels")
        parser.add_argument(
            "-panels",
            "--panels",
            action="append",
            type=_layout_panels,
            help="Comma-separated choices for one pane; repeat for more panes",
        )
        parser.add_argument(
            "-scale-by",
            "--scale-by",
            "-scale_by",
            type=_positive_scale,
            default=1.0,
            help="Interface scale; values above 1 enlarge controls (default: 1.0)",
        )
        parser.add_argument(
            "-columns",
            "--columns",
            type=int,
            choices=range(1, 5),
            help="Preferred tile columns (default: saved local choice)",
        )
        parser.add_argument(
            "-first-screen", "--first-screen", type=_first_screen, help="Initial panel in the first layout pane"
        )
        if not controls:
            parser.add_argument(
                "-row-height",
                "--row-height",
                choices=("small", "large"),
                help="PyCab roster/LCS row height (small/large)",
            )
        else:
            parser.set_defaults(row_height=None)
        tabs = parser.add_mutually_exclusive_group()
        tabs.add_argument(
            "-show-tabs",
            "--show-tabs",
            dest="show_tabs",
            action="store_true",
            default=True,
            help="show PyControls filter tabs (default)",
        )
        tabs.add_argument(
            "-hide-tabs",
            "--hide-tabs",
            dest="show_tabs",
            action="store_false",
            help="hide PyControls filter tabs; keep Options beside Road #",
        )
        presentation = parser.add_mutually_exclusive_group()
        presentation.add_argument("-windowed", "--windowed", action="store_true", help="Open in a window")
        presentation.add_argument(
            "-full-screen",
            "--full-screen",
            "-full_screen",
            dest="full_screen",
            action="store_const",
            const=True,
            help="Use the entire display",
        )
        parser.add_argument(
            "-launch-id", "--launch-id", type=int, choices=range(1, 100), default=39, help="Launch Pad engine address"
        )
        parser.add_argument(
            "-track-id", "--track-id", type=int, choices=range(1, 100), help="Optional Launch Pad track-power accessory"
        )
        parser.add_argument("-voice", "--voice", action="store_true", help="Enable optional local Mac voice")
        parser.add_argument(
            "-voice-config", "--voice-config", help="Explicit local voice JSON configuration for the Mac cab or -deck"
        )
        parser.add_argument("-deck", "--deck", action="store_true", help="Open the two-pane Steam Deck Qt interface")
        parser.add_argument(
            "-width",
            "--width",
            type=_positive_dimension,
            default=None,
            help="Optional width; otherwise use the display",
        )
        parser.add_argument(
            "-height",
            "--height",
            type=_positive_dimension,
            default=None,
            help="Optional height; otherwise use the display",
        )
        parser.add_argument(
            "-controller-profile", "--controller-profile", help="Steam Deck controller profile JSON file"
        )
        parser.add_argument("-ser2", action="store_true", help="Connect directly to LCS SER2 (Server mode)")
        parser.add_argument(
            "-buttons_file",
            "-buttons-file",
            metavar="PATH",
            help="Load a custom buttons.py through PyTrain after state synchronization",
        )
        parser.add_argument("-debug", action="store_true", help="Enable debug logging")
        parser.add_argument("-echo", action="store_true", help="Echo received TMCC/PDI commands to console")
        parser = PyTrainArgumentParser("Qt cab options", parents=[parser, cls.cli_parser()], conflict_handler="resolve")
        parser.add_argument(
            "-v",
            "-version",
            action="version",
            version=f"{'PyControls' if controls else 'PyCab-Qt'} {get_display_version()} "
            f"(PyTrain {get_pytrain_version()})",
            help="Show application and PyTrain versions and exit",
        )
        parser.add_argument("-help", action="help", help="Show this help message and exit")
        parser.add_argument(
            "-base",
            nargs="?",
            const="",
            help="IP address of the Lionel Base 3 (discovered on the local network if omitted)",
        )
        return parser

    @staticmethod
    def validate_options(options):
        if (options.ser2 or options.base is not None) and (options.client or options.server):
            raise ValueError("Base 3/SER2 Server options cannot be combined with PyTrain Client options")
        if options.layout and options.row_height is not None:
            raise ValueError("PyControls uses compact rows; remove -row-height and use -scale-by for sizing")
        if options.voice_config and (options.layout or (not options.deck and sys.platform != "darwin")):
            raise ValueError("Voice configuration requires the Mac cab or -deck")
        if options.layout and options.deck:
            raise ValueError("-layout and -deck cannot be combined")
        if options.startup_mode is not None and options.initial_scope is None:
            options.initial_scope = "train" if options.train else "engine"
        if options.startup_mode == "target" and options.tmcc_id is None:
            raise ValueError("A specified-ID startup needs a TMCC ID")
        if options.initial_scope and (options.layout or options.deck):
            raise ValueError("Initial scope is available for the single Cab interface")

    def __init__(self, arg_parser: ArgumentParser = None, cmd_line: list[str] = None, do_fire: bool = True) -> None:
        super().__init__(arg_parser, cmd_line, do_fire)
        self.validate_options(self._args)
        self._scope = (
            CommandScope.TRAIN
            if self._args.initial_scope == "train" or (self._args.train and self._args.initial_scope is None)
            else CommandScope.ENGINE
        )
        self._tmcc_id = self._args.tmcc_id
        if self._tmcc_id is None and self._args.initial_scope is None:
            self._tmcc_id = 1
        cmd = QtCabCommand(self)
        if self.do_fire:
            cmd.fire(baudrate=self._baudrate, port=self._port, server=self._server)
        self._command = cmd

    @property
    def scope(self) -> CommandScope:
        return self._scope

    @property
    def tmcc_id(self) -> int | None:
        return self._tmcc_id


def main(args: list[str] | None = None) -> int:
    if args is None:
        args = sys.argv[1:]
    try:
        if ("-voice" in args or "--voice" in args) and not any(
            option in args for option in ("-h", "--help", "-help", "-v", "-version", "--version")
        ):
            # Validate all options before downloading or building optional assets.
            options = QtCabCli.command_parser().parse_args(args)
            QtCabCli.validate_options(options)
            from .voice_bootstrap import launch_voice

            return launch_voice(args)
        QtCabCli(cmd_line=args)
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        sys.exit(f"{__file__}: error: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
