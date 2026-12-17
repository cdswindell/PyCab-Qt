#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Retain the original elapsed policy observations outside functional acceptance."""

import hashlib
import json
from pathlib import Path

import pytest

from tests.ui.native_deck_support import run_native_program


_ARCHIVE = json.loads(Path(__file__).with_name("input_realtime_policy_sources.json").read_text())


@pytest.mark.qt_gui
@pytest.mark.qt_performance
@pytest.mark.parametrize("device", ["mouse", "touch"])
@pytest.mark.parametrize("button_type", ["CabButton", "FunctionButton"])
def test_original_scroll_repeat_progress_and_quiet_windows(device, button_type):
    record = _ARCHIVE["children"]["SCROLL_CHILD"]
    original = record["source"]
    assert hashlib.sha256(original.encode()).hexdigest() == record["source_sha256"]
    qml = Path(__file__).parents[2] / "src/pytrain_ui/qt/qml"
    source = "import sys\nsys.argv = ['policy', " + repr(str(qml)) + ", " + repr(device) + "]\n"
    source += original.replace("CabButton {", button_type + " {")
    result = run_native_program(source, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "invalid context" not in result.stderr, result.stderr
    assert "TypeError:" not in result.stderr, result.stderr
    assert "SCROLL_BUTTONS_OK" in result.stdout


# The actual named PyCab profile is a production key.
# noinspection SpellCheckingInspection
@pytest.mark.qt_gui
@pytest.mark.qt_performance
@pytest.mark.parametrize("profile", ["pi", "deck", "pycab"])
def test_original_slider_held_repeat_cadence(profile):
    record = _ARCHIVE["children"]["SLIDER_LIFECYCLE_CHILD"]
    source = record["source"]
    assert hashlib.sha256(source.encode()).hexdigest() == record["source_sha256"]
    result = run_native_program(source, environment={"SLIDER_PROFILE": profile}, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "SLIDER_LIFECYCLE_OK " + profile in result.stdout


@pytest.mark.qt_gui
@pytest.mark.qt_performance
@pytest.mark.parametrize(
    "child,cap", [("RELATIVE_HOLD_CHILD", 60), ("RELATIVE_DELIVERY_CHILD", 40), ("FEEDBACK_REENTRY_CHILD", 40)]
)
def test_original_full_app_relative_hold_and_poll_windows(child, cap):
    record = _ARCHIVE["children"][child]
    source = record["source"]
    assert hashlib.sha256(source.encode()).hexdigest() == record["source_sha256"]
    result = run_native_program(source, timeout=cap)
    assert result.returncode == 0, result.stdout + result.stderr
    for diagnostic in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert diagnostic not in result.stderr, result.stderr
