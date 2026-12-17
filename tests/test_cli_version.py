#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""GUI version commands report imported code versions without starting a runtime."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

# Test dependencies, including pytest, are declared in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest

# The imported project identifier uses its published package spelling.
# noinspection SpellCheckingInspection
from pytrain import get_version as get_pytrain_version
from pytrain_ui import version as gui_version
from pytrain_ui.qt.pycab import QtCabCli


def checkout_version_file(root: Path) -> Path:
    source_file = root / "src/pytrain_ui/version.py"
    source_file.parent.mkdir(parents=True)
    source_file.touch()
    # Worktrees have a .git file, rather than a directory.
    (root / ".git").touch()
    (root / "pyproject.toml").touch()
    return source_file


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("2.17.6", "2.17.6"),
        ("2.17.6+g71e924334.d20261212", "2.17.6+"),
        ("2.17.6+", "2.17.6+"),
        ("3.0.0rc1", "3.0.0rc1"),
        ("3.0.0rc1+g1234567", "3.0.0rc1+"),
    ],
)
def test_display_version_marks_local_builds_without_hash_or_date(monkeypatch, raw, expected):
    monkeypatch.setattr(gui_version, "get_version", lambda: raw)
    assert gui_version.get_display_version() == expected
    assert gui_version.get_version() == raw


@pytest.mark.parametrize("flag", ["-v", "-version"])
@pytest.mark.parametrize("controls,application", [(False, "PyCab-Qt"), (True, "PyControls")])
def test_version_parser_reports_gui_and_core_before_starting_a_runtime(
    monkeypatch, capsys, flag, controls, application
):
    monkeypatch.setattr("pytrain_ui.qt.pycab.get_display_version", lambda: "7.8.9")
    monkeypatch.setattr("pytrain_ui.qt.pycab.get_pytrain_version", lambda: "v1.2.3+")
    with pytest.raises(SystemExit) as stopped:
        QtCabCli.command_parser(controls=controls).parse_args([flag])
    assert stopped.value.code == 0
    captured = capsys.readouterr()
    assert captured.out == f"{application} 7.8.9 (PyTrain v1.2.3+)\n"
    assert captured.err == ""


def test_live_checkout_version_takes_priority_over_stale_build_metadata(monkeypatch, tmp_path):
    monkeypatch.setattr("pytrain_ui.version.__file__", str(checkout_version_file(tmp_path)))
    calls = []

    def live_version(**options):
        calls.append(options)
        return "2.17.6+g1234567"

    monkeypatch.setattr("setuptools_scm.get_version", live_version)
    monkeypatch.setitem(sys.modules, "pytrain_ui._version", SimpleNamespace(version="0.1.0"))
    assert gui_version.get_version() == "2.17.6+g1234567"
    assert calls == [{"root": str(tmp_path), "version_scheme": "only-version", "fallback_version": "0.1.0"}]


def test_checkout_version_is_resolved_once_per_root_until_process_restart(monkeypatch, tmp_path):
    calls = []

    def live_version(**options):
        calls.append(options["root"])
        return "2.17.8+g1234567"

    monkeypatch.setattr("setuptools_scm.get_version", live_version)
    for name in ("first", "second"):
        root = tmp_path / name
        monkeypatch.setattr("pytrain_ui.version.__file__", str(checkout_version_file(root)))
        for _ in range(5):
            assert gui_version.get_version() == "2.17.8+g1234567"
            assert gui_version.get_display_version() == "2.17.8+"
    assert calls == [str(tmp_path / "first"), str(tmp_path / "second")]


def test_installed_version_uses_imported_build_without_git_or_distribution_lookup(monkeypatch, tmp_path):
    monkeypatch.setattr("pytrain_ui.version.__file__", str(tmp_path / "pytrain_ui/version.py"))
    monkeypatch.setitem(sys.modules, "pytrain_ui._version", SimpleNamespace(version="2.17.6"))
    assert gui_version.get_version() == "2.17.6"


# Exercise every real launcher and both aliases in a fresh process per import
# layout. Sharing imports avoids paying startup costs for the same version check.
# The child uses production module names and standard Python entry-point spellings.
# noinspection SpellCheckingInspection
VERSION_COMMAND_CHECK = r"""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
import runpy
import sys

installation = sys.argv[1]
targets = json.loads(sys.argv[2])
reports = []
for command, target in targets:
    for flag in ("-v", "-version"):
        sys.argv = [target, flag]
        output, errors = StringIO(), StringIO()
        exit_code = None
        with redirect_stdout(output), redirect_stderr(errors):
            try:
                if installation == "source":
                    runpy.run_path(target, run_name="__main__")
                else:
                    runpy.run_module(target, run_name="__main__")
            except SystemExit as stopped:
                exit_code = stopped.code
        reports.append({"command": command, "flag": flag, "exit_code": exit_code,
                        "stdout": output.getvalue(), "stderr": errors.getvalue()})
print(json.dumps(reports))
"""


# These are the exact public launcher and module names.
# noinspection SpellCheckingInspection
VERSION_COMMANDS = (
    ("pycab-qt", "pycab"),
    ("pycontrols", "pycontrols"),
    ("pyroutes-qt", "routes"),
    ("pylcs-qt", "lcs"),
    ("make_pycab", "configure"),
)


# Launcher names and cache exclusions must retain their public spellings.
# noinspection SpellCheckingInspection
@pytest.mark.parametrize("installation", ["source", "installed"])
def test_version_commands_need_no_display_or_server(tmp_path, installation):
    root = Path(__file__).resolve().parents[1]
    environment = dict(os.environ)
    for name in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM"):
        environment.pop(name, None)
    if installation == "source":
        targets = [(command, str(root / "cli" / f"{command}.py")) for command, _ in VERSION_COMMANDS]
        working_directory = root
        expected = gui_version.get_display_version()
    else:
        # Reproduce a wheel's import layout and generated version without an installation
        # into the developer's environment or reliance on unrelated distribution metadata.
        shutil.copytree(
            root / "src/pytrain_ui",
            tmp_path / "pytrain_ui",
            ignore=shutil.ignore_patterns("__pycache__", "_version.py"),
        )
        (tmp_path / "pytrain_ui/_version.py").write_text('version = "7.8.9"\n', encoding="utf-8")
        environment["PYTHONPATH"] = str(tmp_path)
        targets = [(command, f"pytrain_ui.qt.{module}") for command, module in VERSION_COMMANDS]
        working_directory = tmp_path
        expected = "7.8.9"
    result = subprocess.run(
        [sys.executable, "-c", VERSION_COMMAND_CHECK, installation, json.dumps(targets)],
        cwd=working_directory,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr
    reports = json.loads(result.stdout)
    assert [(report["command"], report["flag"]) for report in reports] == [
        (command, flag) for command, _ in VERSION_COMMANDS for flag in ("-v", "-version")
    ]
    for report in reports:
        command = report["command"]
        if command in ("pycab-qt", "pycontrols"):
            application = "PyControls" if command == "pycontrols" else "PyCab-Qt"
            expected_output = f"{application} {expected} (PyTrain {get_pytrain_version()})\n"
        else:
            expected_output = f"PyCab-Qt {expected}\n"
        assert report["exit_code"] == 0, report
        assert report["stdout"] == expected_output, report
        assert report["stderr"] == "", report
    assert result.stderr == ""
