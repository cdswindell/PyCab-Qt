#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Native child watchdogs retain their original failure and captured diagnostics."""

import json
from pathlib import Path
import subprocess
from unittest.mock import Mock

import pytest

from tests.ui import native_deck_support as support


def test_native_program_owns_settings_until_child_return_and_preserves_options():
    source = """
import json
import os
from pathlib import Path
import sys
from PySide6.QtCore import QCoreApplication, QSettings
QCoreApplication.setOrganizationName("NativeProgramTests")
QCoreApplication.setApplicationName("Isolation")
settings = QSettings()
settings_root = next(parent for parent in Path(settings.fileName()).parents
                     if parent.name.startswith("pycab-native-settings-"))
print(json.dumps({"settings_root": str(settings_root), "settings_exist": settings_root.is_dir(),
                  "arguments": sys.argv[1:], "platform": os.environ["QT_QPA_PLATFORM"],
                  "backend": os.environ["QT_QUICK_BACKEND"], "option": os.environ["SCENARIO_OPTION"]}))
"""
    result = support.run_native_program(
        source,
        arguments=("first", "second"),
        environment={"QT_QPA_PLATFORM": "minimal", "SCENARIO_OPTION": "selected"},
        timeout=7,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    record = json.loads(result.stdout)
    assert record["settings_exist"], "The child must run inside its owned settings lifetime"
    assert record["arguments"] == ["first", "second"]
    assert record["platform"] == "minimal" and record["backend"] == "software"
    assert record["option"] == "selected"
    assert not Path(record["settings_root"]).exists()


@pytest.mark.parametrize(
    "output,diagnostic,expected_output,expected_diagnostic",
    [
        (b"last phase\n", b"native stack\n", "last phase\n", "native stack\n"),
        ("last phase", "native stack", "last phase", "native stack"),
        (b"partial\xff", b"stack\xfe", "partial�", "stack�"),
        (None, None, "(no captured output)", "(no captured output)"),
    ],
)
def test_native_timeout_retains_exception_identity_streams_and_diagnostics(
    monkeypatch, output, diagnostic, expected_output, expected_diagnostic
):
    failure = subprocess.TimeoutExpired("native child", 7, output=output, stderr=diagnostic)
    runner = Mock(side_effect=failure)
    monkeypatch.setattr(support.subprocess, "run", runner)
    with pytest.raises(subprocess.TimeoutExpired) as caught:
        support.run_native_program("pass", timeout=7)
    assert caught.value is failure
    assert failure.output is output and failure.stderr is diagnostic
    assert failure.timeout == 7 and runner.call_args.kwargs["timeout"] == 7
    assert failure.__notes__ == [
        "Native Qt child stdout:\n" + expected_output + "\nNative Qt child stderr:\n" + expected_diagnostic
    ]


def test_native_timeout_reporting_failure_keeps_original_timeout(monkeypatch):
    failure = subprocess.TimeoutExpired("native child", 7, output=b"partial")
    monkeypatch.setattr(failure, "add_note", Mock(side_effect=RuntimeError("report unavailable")))
    monkeypatch.setattr(support.subprocess, "run", Mock(side_effect=failure))
    with pytest.raises(subprocess.TimeoutExpired) as caught:
        support.run_native_program("pass", timeout=7)
    assert caught.value is failure and failure.output == b"partial"


@pytest.mark.parametrize("cancellation", [KeyboardInterrupt(), SystemExit(4)])
def test_native_program_preserves_cancellation(monkeypatch, cancellation):
    monkeypatch.setattr(support.subprocess, "run", Mock(side_effect=cancellation))
    with pytest.raises(type(cancellation)) as caught:
        support.run_native_program("pass", timeout=7)
    assert caught.value is cancellation
