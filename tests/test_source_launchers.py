#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Python source entry points preserve arguments and application exit codes."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


@pytest.fixture
def source_checkout(tmp_path: Path) -> Path:
    checkout = tmp_path / "environment with spaces" / "source checkout"
    (checkout / "cli").mkdir(parents=True)
    (checkout / "cli/__init__.py").touch()
    launchers = Path(__file__).resolve().parents[1] / "cli"
    package = checkout / "src/pytrain_ui/qt"
    package.mkdir(parents=True)
    (package.parent / "__init__.py").touch()
    (package / "__init__.py").touch()
    for command, module in (
        ("pycab-qt", "pycab"),
        ("pycontrols", "pycontrols"),
        ("make_pycab", "configure"),
        ("pyroutes-qt", "routes"),
        ("pylcs-qt", "lcs"),
    ):
        shutil.copy2(launchers / f"{command}.py", checkout / "cli" / f"{command}.py")
        (package / f"{module}.py").write_text(
            "import json, os, sys\n"
            "def main():\n"
            "    print(json.dumps({'module': __name__, 'arguments': sys.argv[1:], "
            "'python': sys.executable, 'search_path': sys.path}))\n"
            "    return int(os.environ.get('PYCAB_TEST_EXIT_STATUS', '0'))\n",
            encoding="utf-8",
        )
    return checkout


def launch(checkout: Path, command: str, tmp_path: Path, environment: dict[str, str]):
    working_directory = tmp_path / "unrelated working directory"
    working_directory.mkdir()
    # A package in the working directory must not hide the checkout's source.
    shadow = working_directory / "pytrain_ui"
    shadow.mkdir()
    (shadow / "__init__.py").write_text("raise AssertionError('Wrong source package')\n", encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(checkout / "cli" / f"{command}.py"), "argument with spaces", 'quoted "value"', "-client"],
        cwd=checkout,
        env=dict(environment, PYTHONPATH=str(working_directory)),
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )


def launcher_environment() -> dict[str, str]:
    environment = dict(os.environ)
    environment.pop("PYCAB_TEST_EXIT_STATUS", None)
    return environment


@pytest.mark.parametrize(
    "command,module",
    [
        ("pycab-qt", "pycab"),
        ("pycontrols", "pycontrols"),
        ("make_pycab", "configure"),
        ("pyroutes-qt", "routes"),
        ("pylcs-qt", "lcs"),
    ],
)
def test_python_source_launcher_uses_checkout_and_preserves_arguments(
    source_checkout: Path, tmp_path: Path, command: str, module: str
) -> None:
    result = launch(source_checkout, command, tmp_path, launcher_environment())

    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["module"] == f"src.pytrain_ui.qt.{module}"
    assert str(source_checkout / "src") not in data["search_path"]
    assert data["arguments"] == ["argument with spaces", 'quoted "value"', "-client"]
    assert data["python"] == sys.executable


@pytest.mark.parametrize("command", ["pycab-qt", "pycontrols", "make_pycab", "pyroutes-qt", "pylcs-qt"])
def test_python_source_launcher_preserves_application_exit_status(
    source_checkout: Path, tmp_path: Path, command: str
) -> None:
    environment = dict(launcher_environment(), PYCAB_TEST_EXIT_STATUS="23")

    result = launch(source_checkout, command, tmp_path, environment)

    assert result.returncode == 23, result.stderr


@pytest.mark.parametrize("command", ["pycab-qt", "pycontrols", "make_pycab", "pyroutes-qt", "pylcs-qt"])
def test_importing_source_launcher_does_not_start_gui_or_change_search_path(
    source_checkout: Path, tmp_path: Path, command: str
) -> None:
    # The embedded program names a standard-library module.
    # noinspection SpellCheckingInspection
    program = (
        "import runpy, sys\n"
        "before = list(sys.path)\n"
        "runpy.run_path(sys.argv[1], run_name='source_launcher_import')\n"
        "assert sys.path == before\n"
        "assert 'pytrain_ui' not in sys.modules\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", program, str(source_checkout / "cli" / f"{command}.py")],
        cwd=tmp_path,
        env=launcher_environment(),
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
