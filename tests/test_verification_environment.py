#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Only source-bound canonical full-run dependency pins may advance a soak."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from tests.soak.verification_environment import check_installed, verified_environment, write_requirements

SHA = "a" * 40
PYTHON = "3.13 selected runtime"


def receipt():
    return {"source_sha": SHA, "python": PYTHON, "pins": {"pyside6": "6.12.1", "pytest": "9.0.1"}}


@pytest.mark.parametrize(
    "defect",
    [
        "empty",
        "invalid-json",
        "list",
        "source",
        "python",
        "qt",
        "url-name",
        "flag-name",
        "url-version",
        "flag-version",
        "invalid-version",
        "pip",
        "own-wheel",
    ],
)
def test_invalid_or_foreign_full_environment_is_rejected(defect: str):
    value = receipt()
    if defect in {"empty", "invalid-json", "list"}:
        encoded = {"empty": "", "invalid-json": "{", "list": "[]"}[defect]
    else:
        if defect == "source":
            value["source_sha"] = "b" * 40
        elif defect == "python":
            value["python"] = "another runtime"
        elif defect == "qt":
            value["pins"]["pyside6"] = "6.12.2"
        elif defect == "url-name":
            value["pins"]["https://foreign.example/package"] = "1.0"
        elif defect == "flag-name":
            value["pins"]["--index-url"] = "1.0"
        elif defect == "url-version":
            value["pins"]["package"] = "https://foreign.example/wheel"
        elif defect == "flag-version":
            value["pins"]["package"] = "1.0 --trusted-host foreign"
        elif defect == "invalid-version":
            value["pins"]["package"] = "not-a-version"
        elif defect == "pip":
            value["pins"]["pip"] = "26.0"
        elif defect == "own-wheel":
            value["pins"]["pycab-qt-nogpio"] = "1.0"
        encoded = json.dumps(value)
    with pytest.raises((AssertionError, ValueError)):
        verified_environment(encoded, SHA, PYTHON)


def test_exact_verified_pins_are_written_and_post_install_mismatch_is_rejected(tmp_path):
    value = receipt()
    encoded = json.dumps(value)
    destination = tmp_path / "verified.txt"
    write_requirements(encoded, SHA, PYTHON, destination)
    assert destination.read_text() == "pyside6==6.12.1\npytest==9.0.1\n"
    check_installed(encoded, SHA, PYTHON, dict(value["pins"]))
    for pins in ({"pyside6": "6.12.1"}, dict(value["pins"], pytest="9.0.2"), dict(value["pins"], unexpected="1.0")):
        with pytest.raises(ValueError, match="Installed dependencies differ"):
            check_installed(encoded, SHA, PYTHON, pins)


def test_optimized_cli_rejects_foreign_qt_before_creating_requirements(tmp_path):
    value = receipt()
    value["python"] = sys.version
    value["pins"]["pyside6"] = "6.12.2"
    destination = tmp_path / "rejected.txt"
    helper = Path(__file__).resolve().parent / "soak" / "verification_environment.py"
    result = subprocess.run(
        [sys.executable, "-O", str(helper), "write", "--source-sha", SHA, "--output", str(destination)],
        env=dict(os.environ, QT_VERIFIED_ENVIRONMENT=json.dumps(value)),
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode != 0
    assert "ValueError: The verified Qt baseline" in result.stderr, result.stderr
    assert not destination.exists(), "Rejected pins must never create a requirements file"
