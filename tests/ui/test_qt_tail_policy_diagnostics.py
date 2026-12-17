#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Original tab/backspace/body-hold duration samples remain explicit diagnostics."""

import hashlib
import json
from pathlib import Path

import pytest

from tests.ui.native_deck_support import run_native_program

_ARCHIVE = json.loads(Path(__file__).with_name("tail_realtime_policy_sources.json").read_text())


# The exact production PyCab profile key is required.
# noinspection SpellCheckingInspection
@pytest.mark.qt_gui
@pytest.mark.qt_performance
@pytest.mark.parametrize("profile", ["pi", "deck", "pycab"])
def test_original_native_tab_and_backspace_elapsed_policy(profile):
    record = _ARCHIVE["children"]["widget"]
    assert hashlib.sha256(record["source"].encode()).hexdigest() == record["source_sha256"]
    result = run_native_program(record["source"], environment={"COVERAGE_PROFILE": profile}, timeout=25)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "HAPTIC_COVERAGE_OK " + profile in result.stdout
    assert "TypeError:" not in result.stderr
    assert "ReferenceError:" not in result.stderr
    assert "Binding loop" not in result.stderr


@pytest.mark.qt_gui
@pytest.mark.qt_performance
@pytest.mark.parametrize("key", ["all", "asc"])
def test_original_layout_body_hold_elapsed_policy(key):
    record = _ARCHIVE["children"][key]
    assert hashlib.sha256(record["source"].encode()).hexdigest() == record["source_sha256"]
    result = run_native_program(record["source"], arguments=("1",), timeout=40)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.count("ACCESSORY_FILTERS_HOLD_OK") == 1
