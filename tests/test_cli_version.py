"""GUI version commands report imported code versions without starting a runtime."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

# Test dependencies, including pytest, are declared in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest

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


@pytest.mark.parametrize(
    "command,module",
    [
        ("pycab-qt", "pycab"),
        ("pycontrols", "pycontrols"),
        ("pyroutes-qt", "routes"),
        ("pylcs-qt", "lcs"),
        ("make_pycab", "configure"),
    ],
)
@pytest.mark.parametrize("flag", ["-v", "-version"])
@pytest.mark.parametrize("installation", ["source", "installed"])
def test_version_command_needs_no_display_or_server(tmp_path, command, module, flag, installation):
    root = Path(__file__).resolve().parents[1]
    environment = dict(os.environ)
    for name in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM"):
        environment.pop(name, None)
    if installation == "source":
        arguments = [sys.executable, str(root / "cli" / f"{command}.py"), flag]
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
        arguments = [sys.executable, "-m", f"pytrain_ui.qt.{module}", flag]
        working_directory = tmp_path
        expected = "7.8.9"
    result = subprocess.run(
        arguments,
        cwd=working_directory,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr
    if command in ("pycab-qt", "pycontrols"):
        application = "PyControls" if command == "pycontrols" else "PyCab-Qt"
        assert result.stdout == f"{application} {expected} (PyTrain {get_pytrain_version()})\n"
    else:
        assert result.stdout == f"PyCab-Qt {expected}\n"
    assert result.stderr == ""
