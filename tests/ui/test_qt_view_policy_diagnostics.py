#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Original elapsed hold/clear/repeat observations retained as policy diagnostics."""

import hashlib
import json
from pathlib import Path

import pytest

from tests.ui.native_deck_support import run_native_program


_ARCHIVE = json.loads(Path(__file__).with_name("view_realtime_policy_sources.json").read_text())
# The PyCab profile and archived production identifiers retain their API spelling.
# noinspection SpellCheckingInspection
_CASES = [("test_qt_action_button_skins.py", (profile,), 20) for profile in ("pi", "deck", "pycab")]
_CASES += [("test_qt_search_keyboard.py", (width,), 20) for width in ("639", "720")]
_CASES += [("test_qt_roster_search.py", (maximum,), 15) for maximum in ("98", "9999")]
_CASES += [("test_qt_keyboard_lifecycle.py", (), 20)]


@pytest.mark.qt_gui
@pytest.mark.qt_performance
@pytest.mark.parametrize("name,arguments,cap", _CASES)
def test_original_view_hold_clear_and_repeat_policy_windows(name, arguments, cap):
    record = _ARCHIVE["children"][name]
    source = record["source"]
    assert hashlib.sha256(source.encode()).hexdigest() == record["source_sha256"]
    qml = Path(__file__).parents[2] / "src/pytrain_ui/qt/qml"
    result = run_native_program(source, arguments=(str(qml), *arguments), timeout=cap)
    assert result.returncode == 0, result.stdout + result.stderr
    for diagnostic in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert diagnostic not in result.stderr, result.stderr
