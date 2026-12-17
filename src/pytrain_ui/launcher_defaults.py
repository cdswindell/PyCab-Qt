#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Recover GUI defaults from a home launcher without evaluating shell or Python code."""

from dataclasses import dataclass, replace
import ipaddress
import math
from pathlib import Path
import re
import shlex
import shutil

from .launch_config import LaunchConfig, load_configuration, paths, validate_tmcc_id


@dataclass(frozen=True)
class LauncherDefaults:
    config: LaunchConfig
    launcher: Path | None = None
    warnings: tuple[str, ...] = ()
    desktop: bool | None = None
    autostart: bool | None = None


# Translate runtime switches to the existing configuration parser, which validates
# each independent option. One malformed option must not discard later options.
VALUE_OPTIONS = {
    "scope": "-scope",
    "initial-scope": "-scope",
    "startup": "-startup",
    "row-height": "-row-height",
    "scale-by": "-scale",
    "scale_by": "-scale",
    "width": "-width",
    "height": "-height",
    "columns": "-columns",
    "panels": "-panels",
    "first-screen": "-first-screen",
    "launch-id": "-launch-id",
    "track-id": "-track-id",
    "port": "-port",
    "baudrate": "-baudrate",
    "buttons_file": "-custom-buttons",
    "buttons-file": "-custom-buttons",
    "buttons": "-custom-buttons",
}
MODULES = {
    "pytrain_ui.qt.pycab",
    "src.pytrain_ui.qt.pycab",
    "cli.pycab",
    "cli.pycab-qt",
    "pytrain_ui.qt.pycontrols",
    "src.pytrain_ui.qt.pycontrols",
    "cli.pycontrols",
}
SCRIPTS = {"pycab", "pycab.py", "pycab-qt", "pycab-qt.py", "pycontrols", "pycontrols.py"}


def _tokens(line, warnings, number):
    lexer = shlex.shlex(line, posix=True, punctuation_chars=";&|")
    lexer.whitespace_split = True
    result = []
    try:
        result.extend(lexer)
    except ValueError as exc:
        warnings.append(f"Line {number}: {exc}; recovered the preceding complete values.")
    return result


def _path(value, directory, home):
    # Only this documented home variable is expanded. No shell substitution runs.
    value = value.replace("${HOME}", str(home)).replace("$HOME", str(home))
    if value == "~" or value.startswith("~/"):
        value = str(home) + value[1:]
    path = Path(value)
    return path if path.is_absolute() else directory / path


def _command(tokens):
    values = list(tokens)
    if values and values[0] == "exec":
        values.pop(0)
    if not values:
        return None
    executable = values.pop(0)
    name = Path(executable).name
    if name.startswith(("python", "pypy")) or "/bin/python" in executable:
        while values and values[0] in {"-u", "-B", "-E", "-I", "-s", "-S"}:
            values.pop(0)
        if values[:1] == ["-m"] and len(values) > 1 and values[1] in MODULES:
            entry = values[1]
            return executable, entry, values[2:]
        if values[:1] == ["-c"] and len(values) > 1 and "from pytrain import main" in values[1]:
            return executable, "buttons", values[2:]
        if values and Path(values[0]).name in SCRIPTS:
            return executable, values[0], values[1:]
    elif name in SCRIPTS:
        return None, executable, values
    return None


def _arguments(arguments, warnings):
    from .qt.configure_cli import argument_parser

    parser = argument_parser()

    def invalid(message):
        raise ValueError(message)

    parser.error = invalid
    values = {}
    index = 0
    while index < len(arguments):
        token = arguments[index]
        index += 1
        if token in {"$@", "$*", ";", "&&", "||", ">", ">>", "2>&1"}:
            break
        key, equals, inline = token.lstrip("-").partition("=")
        if token.startswith("-") and key in VALUE_OPTIONS:
            if equals:
                value = inline
            elif index < len(arguments) and not arguments[index].startswith("-"):
                value = arguments[index]
                index += 1
            else:
                warnings.append(f"{token}: missing value; kept the default.")
                continue
            try:
                parsed = vars(parser.parse_args([VALUE_OPTIONS[key], value]))
                if "panels" in parsed:
                    values.setdefault("panels", []).extend(parsed.pop("panels"))
                values.update(parsed)
            except ValueError as exc:
                warnings.append(f"{token}: {exc}; kept the default.")
        elif key in {"base", "server"} and token.startswith("-"):
            address = inline if equals else ""
            if not equals and index < len(arguments) and not arguments[index].startswith("-"):
                address = arguments[index]
                index += 1
            try:
                if address:
                    ipaddress.ip_address(address)
                values.update(connection="base" if key == "base" else "client", address=address)
            except ValueError:
                values.update(connection="base" if key == "base" else "client", address="")
                warnings.append(f"{token}: invalid IP; using auto-discovery.")
        elif key == "client" and token.startswith("-"):
            values.update(connection="client", address="")
        elif key in {"layout", "deck"} and token.startswith("-"):
            values["mode"] = "controls" if key == "layout" else "deck"
        elif key == "train" and token.startswith("-"):
            values.update(train=True)
        elif key in {"windowed", "full-screen", "full_screen"} and token.startswith("-"):
            values.update(windowed=key == "windowed", full_screen=key != "windowed")
        elif key in {"echo", "debug", "ser2"} and token.startswith("-"):
            values[key] = True
            if key == "ser2":
                values["connection"] = "base"
        elif key in {"show-tabs", "hide-tabs"} and token.startswith("-"):
            values["show_tabs"] = key == "show-tabs"
        elif key == "headless" and token.startswith("-"):
            continue
        elif not token.startswith("-") and token.isdecimal():
            values["tmcc_id"] = int(token)
        else:
            warnings.append(f"Unrecognized launcher option {token!r}; kept other readable settings.")
            if token.startswith("-") and index < len(arguments) and not arguments[index].startswith("-"):
                index += 1
    return values


def _load_gui_defaults(directory=None, home=None):
    """Use readable launcher settings first; return recoverable problems for Preview."""
    directory, home = Path(directory or Path.cwd()), Path(home or Path.home())
    warnings = []
    try:
        fallback = load_configuration(directory)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        fallback = LaunchConfig(working_directory=str(directory))
        warnings.append(f"Could not load the saved profile: {exc}")
    locations = paths(home, directory)
    launcher = locations["launcher"]
    if not launcher.is_file():
        return LauncherDefaults(fallback, warnings=tuple(warnings))
    try:
        source = launcher.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        return LauncherDefaults(fallback, launcher, (f"Could not read launcher: {exc}",))
    values, environment = {}, {}
    found = False
    display_fallback = False
    for number, line in enumerate(source.replace(chr(92) + chr(10), "").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("if "):
            display_fallback = "WAYLAND_DISPLAY" in line and "DISPLAY" in line
            if not display_fallback:
                warnings.append(f"Line {number}: conditional shell logic was not evaluated.")
            continue
        if line in {"fi", "then", "else"}:
            display_fallback = False
            continue
        tokens = _tokens(line, warnings, number)
        if not tokens:
            continue
        if tokens[0] == "cd":
            offset = 2 if tokens[1:2] == ["--"] else 1
            if len(tokens) > offset:
                target = _path(tokens[offset], directory, home)
                if target.is_dir():
                    directory = target
                    values["working_directory"] = str(target)
                    try:
                        fallback = load_configuration(target)
                    except (OSError, ValueError, KeyError, TypeError) as exc:
                        warnings.append(f"Could not read the launcher's saved profile: {exc}")
                else:
                    warnings.append(f"Line {number}: working directory unavailable; using {directory}.")
            else:
                warnings.append(f"Line {number}: missing working directory.")
            continue
        if tokens[0] == "export":
            for entry in tokens[1:]:
                name, separator, value = entry.partition("=")
                if separator and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
                    if name == "DISPLAY" and display_fallback:
                        values["display_fallback"] = value
                    else:
                        environment[name] = value
                else:
                    warnings.append(f"Line {number}: unsupported environment assignment.")
            continue
        command = _command(tokens)
        if command is None:
            warnings.append(f"Line {number}: unsupported shell statement was not evaluated.")
            continue
        if found:
            warnings.append(f"Line {number}: additional launch command ignored; using the first one.")
            continue
        found = True
        python, entry, arguments = command
        if python:
            resolved = _path(python, directory, home) if "/" in python else Path(shutil.which(python) or "")
            if resolved.is_file() and resolved.stat().st_mode & 0o111:
                values["interpreter"] = str(resolved)
            else:
                warnings.append("Launcher Python is unavailable; using the current interpreter.")
        else:
            warnings.append("Command-script interpreter was not specified; using the current interpreter.")
        values.update(connection="client", address="", echo=False, debug=False, ser2=False)
        if entry != "buttons":
            values.update(
                mode="controls" if "pycontrols" in entry else "cab",
                tmcc_id=None,
                initial_scope="",
                startup_mode="",
                train=False,
                width=None,
                height=None,
                windowed=False,
                full_screen=None,
                custom_buttons="",
            )
        if entry == "buttons":
            warnings.append("Custom Python GUI settings cannot all be inferred; retained saved profile defaults.")
        values.update(_arguments(arguments, warnings))
    if not found:
        warnings.append("No supported PyCab/PyControls launch command found; retained saved defaults.")
    if found:
        values["environment"] = tuple(environment.items())
        values.setdefault("display_fallback", "")
    for key in ("custom_buttons", "profile"):
        if values.get(key):
            values[key] = str(_path(values[key], directory, home))
    if "panels" in values:
        from .qt.layout_config import panel_choices

        valid = []
        for pane in values["panels"]:
            try:
                valid.append(",".join(panel_choices(pane)))
            except ValueError as exc:
                warnings.append(f"Invalid panel assignment: {exc}")
        if valid:
            values["panels"] = tuple(valid[:4])
        else:
            values.pop("panels")
        if len(valid) > 4:
            warnings.append("Only the first four panels were loaded.")
    for key in ("width", "height", "scale", "columns", "launch_id", "track_id", "tmcc_id"):
        if values.get(key) is None:
            continue
        try:
            value = values[key]
            if key in {"tmcc_id", "launch_id", "track_id"}:
                scope = values.get("initial_scope") or ("train" if values.get("train") else "engine")
                validate_tmcc_id(value, scope if key == "tmcc_id" else "accessory")
            elif not math.isfinite(value) or value <= 0 or key == "columns" and value > 4:
                raise ValueError(f"Invalid {key}")
        except ValueError as exc:
            values.pop(key)
            warnings.append(f"{exc}; kept the default.")
    if values.get("debug") and not values.get("echo", fallback.echo):
        values["echo"] = True
        warnings.append("Enabled Echo to retain Debug logging in the configuration GUI.")
    if values.get("tmcc_id") is not None and "startup_mode" not in values:
        values["startup_mode"] = "target"
    config = replace(fallback, **values)
    return LauncherDefaults(
        config, launcher, tuple(warnings), locations["desktop"].is_file(), locations["autostart"].is_file()
    )


def load_gui_defaults(directory=None, home=None):
    """Keep malformed launcher contents from preventing the configurator from opening."""
    try:
        return _load_gui_defaults(directory, home)
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        directory = Path(directory or Path.cwd())
        try:
            fallback = load_configuration(directory)
        except (OSError, ValueError, TypeError, KeyError):
            fallback = LaunchConfig(working_directory=str(directory))
        return LauncherDefaults(
            fallback,
            paths(home, directory)["launcher"],
            (f"Could not fully parse the launcher: {exc}; using saved or standard defaults.",),
        )
