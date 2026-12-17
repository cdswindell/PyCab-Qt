#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Original full Layout duration samples remain explicit scheduler diagnostics."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from time import monotonic

import pytest
from tests.ui.native_liveness_support import (
    NATIVE_PROCESS_WATCHDOG_SECONDS,
    record_native_elapsed,
)

_ARCHIVE = json.loads(Path(__file__).with_name("layout_realtime_policy_sources.json").read_text())


@pytest.mark.qt_gui
@pytest.mark.qt_performance
@pytest.mark.parametrize(
    "child,arguments",
    [
        ("LAYOUT_CHILD", ("1",)),
        ("LAYOUT_CHILD", ("2",)),
        ("LAYOUT_CHILD", ("1", "fullscreen")),
        ("LAYOUT_DETAIL_HELD_CHILD", ("1",)),
    ],
)
def test_original_layout_duration_policy_and_held_sample(child, arguments, request):
    record = _ARCHIVE["children"][child]
    source = record["source"]
    assert hashlib.sha256(source.encode()).hexdigest() == record["sha256"]
    started = monotonic()
    try:
        result = subprocess.run(
            [sys.executable, "-c", source, *arguments],
            env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
            capture_output=True,
            text=True,
            timeout=NATIVE_PROCESS_WATCHDOG_SECONDS,
            check=False,
        )
    finally:
        record_native_elapsed(request.node.user_properties, started, reference_seconds=35)
    assert result.returncode == 0, result.stdout + result.stderr
    if child == "LAYOUT_DETAIL_HELD_CHILD":
        assert "DETAIL_PUBLISHED_WITHOUT_VIEW configured:loader" in result.stdout
        assert "CURRENT_DETAIL_VIEW_READY" in result.stdout
    else:
        assert "LAYOUT_NATIVE_OK" in result.stdout
