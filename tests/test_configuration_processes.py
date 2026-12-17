#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Recognize actual Qt entry points without confusing unrelated processes."""

from types import SimpleNamespace
from unittest.mock import Mock

import psutil
import pytest

from pytrain_ui.qt import configuration_processes as processes


@pytest.mark.parametrize(
    "command, expected",
    [
        (["/venv/bin/pycab-qt", "-client"], "cab"),
        (["/venv/bin/pycontrols"], "controls"),
        (["python3", "-m", "pytrain_ui.qt.pycab"], "cab"),
        (["python3", "-u", "-m", "src.pytrain_ui.qt.pycab", "-layout"], "controls"),
        (["python3", "-m", "cli.pycab-qt"], "cab"),
        (["python3", "cli/pycab-qt.py"], "cab"),
        (["python3", "cli/pycontrols.py"], "controls"),
        (["python3", "-m", "pytrain_ui.qt.pycontrols"], "controls"),
        (["python3", "-m", "src.pytrain_ui.qt.pycontrols"], "controls"),
        (["python3", "-m", "src.pytrain_ui.qt.pycab", "-v"], None),
        (["pycab-qt", "-version"], None),
        (["pycontrols", "--help"], None),
        (["make_pycab"], None),
        (["python3", "-m", "src.pytrain_ui.qt.configure"], None),
        (["python3", "unrelated.py", "cli/pycab-qt.py"], None),
        (["bash", "launch_pycab.bash"], None),
        ([], None),
        (["python3"], None),
        (["python3", "-m"], None),
    ],
)
def test_recognizes_only_the_actual_running_application_entry_point(command, expected):
    assert processes.application_mode(command) == expected


def test_process_scan_skips_self_dead_missing_and_other_application(monkeypatch):
    records = [
        {"pid": 10, "cmdline": ["pycab-qt"], "status": "running"},
        {"pid": 11, "cmdline": ["pycab-qt"], "status": psutil.STATUS_ZOMBIE},
        {"pid": 12, "cmdline": None, "status": "running"},
        {"pid": 13, "cmdline": ["pycontrols"], "status": "running"},
        {"pid": 14, "cmdline": ["pycab-qt"], "status": "running"},
    ]
    # The patch target is the standard-library process-ID API.
    # noinspection SpellCheckingInspection
    monkeypatch.setattr(processes.os, "getpid", lambda: 10)
    monkeypatch.setattr(processes.psutil, "process_iter", lambda _attrs: iter(SimpleNamespace(info=r) for r in records))
    assert processes.running_application("cab") == 14
    assert processes.running_application("controls") == 13


def test_inaccessible_process_scan_does_not_break_configuration(monkeypatch):
    scan = Mock(side_effect=psutil.AccessDenied(pid=123))
    monkeypatch.setattr(processes.psutil, "process_iter", scan)
    assert processes.running_application("cab") is None
