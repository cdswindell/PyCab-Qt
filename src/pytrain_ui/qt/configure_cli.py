"""Configure launchers from a terminal without starting the Qt event loop."""

import argparse
from dataclasses import replace
from pathlib import Path
import sys

from ..launch_config import (
    LaunchConfig,
    check_environment,
    install,
    load_configuration,
    paths,
    preview,
    remove,
    test_launch,
)


def argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="make_pycab",
        description=(
            "Configure a PyCab launcher using this Python interpreter and the current working directory. "
            "Run without arguments to open the GUI. CLI mode reuses saved launch choices unless --defaults is given."
        ),
        argument_default=argparse.SUPPRESS,
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--cli", action="store_true", help="use command-line mode (preview by default)")
    actions = parser.add_mutually_exclusive_group()
    for flag, action, help_text in (
        ("--preview", "preview", "print the proposed launcher without changing files"),
        ("--install", "install", "check this environment and install the launcher and selected startup entries"),
        ("--remove", "remove", "remove generated launcher files; preserve runtime data and backups"),
        ("--test-launch", "test", "check the environment and test the proposed launch without installing it"),
    ):
        actions.add_argument(flag, dest="action", action="store_const", const=action, help=help_text)
    parser.add_argument(
        "--defaults", action="store_true", help="start with defaults instead of the saved launch profile"
    )
    parser.add_argument("--installation", choices=("auto", "source", "package"), help="auto detects a source checkout")
    parser.add_argument("--interface", dest="mode", choices=("cab", "controls"), help="interface to launch")
    parser.add_argument("--connection", choices=("client", "server"), help="PyTrain operating mode")
    parser.add_argument("--address", help="PyTrain server or Base 3 IP address; omit for discovery")
    parser.add_argument("--scope", dest="initial_scope", choices=("route", "accessory", "switch", "engine", "train"))
    parser.add_argument("--startup", dest="startup_mode", choices=("remember", "roster", "target"))
    parser.add_argument("--tmcc-id", type=int, help="initial Engine/Train ID; selects target startup unless overridden")
    parser.add_argument("--windowed", action=argparse.BooleanOptionalAction, help="launch in a window")
    parser.add_argument("--width", type=int, help="optional display width override")
    parser.add_argument("--height", type=int, help="optional display height override")
    parser.add_argument("--row-height", choices=("small", "large"))
    parser.add_argument(
        "--panels", action="append", help="comma-separated controls panels; repeat for additional panes"
    )
    parser.add_argument("--first-screen", help="initial controls panel")
    parser.add_argument("--scale", type=float, help="controls scale")
    parser.add_argument("--columns", type=int, help="controls tile columns (1–4)")
    parser.add_argument("--launch-id", type=int, help="Launch Pad address")
    parser.add_argument("--track-id", type=int, help="optional track address")
    parser.add_argument(
        "--base", dest="use_base", action=argparse.BooleanOptionalAction, help="server connects to Base 3"
    )
    parser.add_argument("--ser2", action=argparse.BooleanOptionalAction, help="server connects to LCS SER2")
    parser.add_argument("--port", help="SER2 serial port")
    parser.add_argument("--baudrate", type=int, choices=(9600, 19200, 38400, 57600, 115200))
    parser.add_argument("--debug", action=argparse.BooleanOptionalAction)
    parser.add_argument("--echo", action=argparse.BooleanOptionalAction)
    parser.add_argument("--custom-buttons", help="optional custom buttons.py file")
    parser.add_argument(
        "--env", dest="environment", action="append", metavar="NAME=value", help="literal environment override"
    )
    parser.add_argument("--display-fallback", help="Linux DISPLAY fallback; an empty value disables it")
    parser.add_argument("--desktop", action=argparse.BooleanOptionalAction, help="install a Linux desktop shortcut")
    parser.add_argument("--autostart", action=argparse.BooleanOptionalAction, help="start at Linux desktop sign-in")
    return parser


def configuration(defaults: LaunchConfig, overrides: dict) -> LaunchConfig:
    """Apply explicit CLI choices to the same profile used by the GUI."""
    values = dict(overrides)
    if values.get("connection") == "server":
        values["connection"] = "base"
    if "panels" in values:
        values["panels"] = tuple(values["panels"])
    if "custom_buttons" in values and values["custom_buttons"]:
        values["custom_buttons"] = str(Path(values["custom_buttons"]).expanduser().absolute())
    if "environment" in values:
        environment = dict(defaults.environment)
        for entry in values["environment"]:
            name, separator, value = entry.partition("=")
            if not separator:
                raise ValueError("Environment overrides need NAME=value")
            environment[name] = value
        values["environment"] = tuple(environment.items())
    if "tmcc_id" in values and "startup_mode" not in values:
        values["startup_mode"] = "target"
    config = replace(defaults, **values, working_directory=str(Path.cwd()), interpreter=sys.executable)
    scope = config.initial_scope or ("train" if config.train else "engine")
    if "tmcc_id" in values and (config.mode != "cab" or scope not in {"engine", "train"}):
        raise ValueError("An initial TMCC ID requires the Cab interface and Engine or Train scope")
    if "tmcc_id" in values and config.startup_behavior != "target":
        raise ValueError("An initial TMCC ID requires target startup")
    if config.mode != "cab" or scope not in {"engine", "train"} or config.startup_behavior != "target":
        config = replace(config, tmcc_id=None)
    if config.connection != "base":
        if values.get("ser2") or values.get("use_base"):
            raise ValueError("Base 3 and LCS SER2 options require --connection server")
        config = replace(config, ser2=False)
    elif not config.use_base:
        config = replace(config, address="")
    config.validate()
    return config


def main(args: list[str] | None = None) -> int:
    parser = argument_parser()
    values = vars(parser.parse_args(args))
    values.pop("cli", None)
    action = values.pop("action", "preview")
    use_defaults = values.pop("defaults", False)
    linux = sys.platform.startswith("linux")
    desktop = values.pop("desktop", linux)
    autostart = values.pop("autostart", linux and paths()["autostart"].is_file())
    try:
        if action == "remove":
            remove(working_directory=Path.cwd())
            print("Removed generated launcher files. Runtime data and backups were preserved.")
            return 0
        if not linux and (desktop or autostart):
            raise ValueError("Desktop shortcuts and desktop autostart are available only on Linux")
        defaults = LaunchConfig() if use_defaults else load_configuration()
        config = configuration(defaults, values)
        destinations = paths(working_directory=config.directory)
        print(f"Working directory: {config.directory}\nPython: {config.interpreter}")
        if action == "preview":
            print(
                f"Desktop autostart: {'enabled' if autostart else 'disabled'}\nLauncher: {destinations['launcher']}\n"
            )
            print(preview(config), end="")
        elif action == "install":
            version = check_environment(config)
            locations = install(config, desktop=desktop, autostart=autostart)
            print(f"Launcher installed: {locations['launcher']}\nPython {version}")
            print("Desktop autostart: " + ("ENABLED" if locations["autostart"].is_file() else "DISABLED"))
        else:
            process = test_launch(config)
            print(
                f"Test launch started (PID {process.pid}).\n"
                f"Startup diagnostics: {config.directory / '.pycab-launch.log'}"
            )
        return 0
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"make_pycab: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
