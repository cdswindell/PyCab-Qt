#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Recognize running Qt applications without matching arbitrary command arguments."""

import os
from pathlib import Path

import psutil


CAB_ENTRIES = {"pycab", "pycab-qt", "pycab.py", "pycab-qt.py"}
CONTROL_ENTRIES = {"pycontrols", "pycontrols.py"}
CAB_MODULES = {"pytrain_ui.qt.pycab", "src.pytrain_ui.qt.pycab", "cli.pycab", "cli.pycab-qt"}
CONTROL_MODULES = {"pytrain_ui.qt.pycontrols", "src.pytrain_ui.qt.pycontrols", "cli.pycontrols"}


def application_mode(command):
    """Identify the actual command entry point, excluding version/help invocations."""
    if not command:
        return None
    entry = Path(command[0]).name.lower()
    arguments = list(command[1:])
    if entry.startswith(("python", "pypy")):
        while arguments and arguments[0] in {"-u", "-B", "-E", "-I", "-s", "-S"}:
            arguments.pop(0)
        if not arguments:
            return None
        if arguments[0] == "-m" and len(arguments) > 1:
            entry = arguments[1]
            arguments = arguments[2:]
            mode = "cab" if entry in CAB_MODULES else "controls" if entry in CONTROL_MODULES else None
        else:
            entry = Path(arguments.pop(0)).name.lower()
            mode = "cab" if entry in CAB_ENTRIES else "controls" if entry in CONTROL_ENTRIES else None
    else:
        mode = "cab" if entry in CAB_ENTRIES else "controls" if entry in CONTROL_ENTRIES else None
    if any(arg in {"-v", "-version", "--version", "-h", "-help", "--help"} for arg in arguments):
        return None
    if mode == "cab" and any(arg in {"-layout", "--layout"} for arg in arguments):
        return "controls"
    return mode


def running_application(mode):
    """Return a matching live application PID, ignoring inaccessible or exited processes."""
    try:
        for process in psutil.process_iter(["pid", "cmdline", "status"]):
            try:
                info = process.info
                if info["pid"] == os.getpid() or info["status"] in {psutil.STATUS_ZOMBIE, psutil.STATUS_DEAD}:
                    continue
                if application_mode(info["cmdline"]) == mode:
                    return info["pid"]
            except (psutil.Error, OSError):
                continue
    except (psutil.Error, OSError):
        pass
    return None
