#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Stable maintenance releases reach the Flatpak publication trigger."""

import json
import os
from pathlib import Path
import subprocess
import sys
import textwrap

import pytest


# Workflow names and command arguments retain their public identifiers.
# noinspection SpellCheckingInspection
@pytest.mark.parametrize(
    "tag,dispatched",
    [
        ("v2.17.15", True),
        ("2.17.15.1", True),
        ("v2.17.15.12", True),
        ("2.17.15a1", False),
        ("2.17.15.1rc1", False),
        ("2.17.15.1.2", False),
    ],
)
def test_stable_release_dispatch_accepts_three_or_four_numeric_parts(tmp_path: Path, tag: str, dispatched: bool):
    workflow = Path(__file__).resolve().parents[1] / ".github/workflows/release.yml"
    step = workflow.read_text().split("      - name: Request stable Flatpak rebuild\n", 1)[1]
    script = textwrap.dedent(step.split("        run: |\n", 1)[1])
    calls = tmp_path / "calls.json"
    tool = tmp_path / "gh"
    tool.write_text(
        f"#!{sys.executable}\nimport json, os, sys\nfrom pathlib import Path\n"
        "Path(os.environ['CALLS']).write_text(json.dumps(sys.argv[1:]))\n"
    )
    tool.chmod(0o755)
    result = subprocess.run(
        ["bash", "-c", script],
        env=dict(
            os.environ,
            TAG=tag,
            GH_TOKEN="fixture",
            CALLS=str(calls),
            PATH=str(tmp_path) + os.pathsep + os.environ["PATH"],
        ),
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert calls.exists() is dispatched
    if dispatched:
        arguments = json.loads(calls.read_text())
        assert arguments[:3] == ["api", "--method", "POST"]
        assert "event_type=pycab-qt-release" in arguments
        assert "client_payload[gui_version]=" + tag.removeprefix("v") in arguments
