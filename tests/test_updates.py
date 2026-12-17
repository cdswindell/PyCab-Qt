#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Native updates target one GUI variant and do not restart after failures."""

from importlib import metadata
from unittest.mock import Mock, call

# Test dependencies, including pytest, are declared in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest

from pytrain_ui import updates


@pytest.mark.parametrize(
    "package,core_package",
    [("pycab-qt", "pytrain-ogr"), ("pycab-qt-nogpio", "pytrain-ogr-nogpio")],
)
def test_installed_update_explicitly_upgrades_matching_gui_and_core(monkeypatch, tmp_path, package, core_package):
    # Patch Python's module path to simulate an installed package or a checkout.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(updates, "__file__", str(tmp_path / "site-packages/pytrain_ui/updates.py"))

    def version(name):
        if name != package:
            raise metadata.PackageNotFoundError(name)
        return "0.1.0"

    monkeypatch.setattr(updates.metadata, "version", version)
    run = Mock()
    monkeypatch.setattr(updates.subprocess, "run", run)
    assert package in updates.update_native_gui()
    # PyTrain must be a direct upgrade target even when its installed version satisfies PyCab.
    run.assert_called_once_with(
        [updates.sys.executable, "-m", "pip", "install", "--upgrade", package, core_package], check=True
    )


@pytest.mark.parametrize(
    "package,requirements",
    [
        ("pytrain-ogr", "requirements.txt"),
        ("pytrain-ogr-nogpio", "requirements-nogpio.txt"),
    ],
)
def test_source_update_refreshes_matching_dependencies_from_its_own_repository(
    monkeypatch, tmp_path, package, requirements
):
    (tmp_path / ".git").mkdir()
    (tmp_path / "pyproject.toml").touch()
    # Patch Python's module path to simulate an installed package or a checkout.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(updates, "__file__", str(tmp_path / "src/pytrain_ui/updates.py"))
    # Patch the imported dependency where the updater uses it.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(updates, "installed_package", lambda: package)
    run = Mock()
    monkeypatch.setattr(updates.subprocess, "run", run)
    assert "required dependencies" in updates.update_native_gui()
    assert run.call_args_list == [
        call(["git", "-C", str(tmp_path), "pull", "--ff-only"], check=True),
        call(
            [updates.sys.executable, "-m", "pip", "install", "-r", str(tmp_path / requirements)],
            cwd=tmp_path,
            check=True,
        ),
    ]


@pytest.mark.parametrize("pi", [False, True])
def test_source_core_checkout_uses_platform_requirements(monkeypatch, tmp_path, pi):
    (tmp_path / ".git").mkdir()
    (tmp_path / "pyproject.toml").touch()
    # Patch Python's module path to simulate an installed package or a checkout.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(updates, "__file__", str(tmp_path / "src/pytrain_ui/updates.py"))
    # Patch the imported dependency where the updater uses it.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(updates, "installed_package", lambda: None)
    # Patch the imported dependency where the updater uses it.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(updates, "is_linux", lambda: pi)
    host = Mock(is_pi=pi)
    # Patch the imported dependency where the updater uses it.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(updates, "HostInfo", lambda: host)
    run = Mock()
    monkeypatch.setattr(updates.subprocess, "run", run)
    updates.update_native_gui()
    requirements = "requirements.txt" if pi else "requirements-nogpio.txt"
    assert run.call_args == call(
        [updates.sys.executable, "-m", "pip", "install", "-r", str(tmp_path / requirements)], cwd=tmp_path, check=True
    )


@pytest.mark.parametrize("failure_step", [0, 1])
def test_failed_source_update_stops_at_the_failed_step(monkeypatch, tmp_path, failure_step):
    (tmp_path / ".git").mkdir()
    (tmp_path / "pyproject.toml").touch()
    # Patch Python's module path to simulate an installed package or a checkout.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(updates, "__file__", str(tmp_path / "src/pytrain_ui/updates.py"))
    # Patch the imported dependency where the updater uses it.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(updates, "installed_package", lambda: "pytrain-ogr-nogpio")
    failure = updates.subprocess.CalledProcessError(1, "git" if failure_step == 0 else "pip")
    run = Mock(side_effect=[None] * failure_step + [failure])
    monkeypatch.setattr(updates.subprocess, "run", run)
    with pytest.raises(updates.subprocess.CalledProcessError):
        updates.update_native_gui()
    assert run.call_count == failure_step + 1


@pytest.mark.parametrize(
    "counts,expected",
    [("0 0", "is current"), ("3 0", "is current"), ("0 2", "update available"), ("1 2", "branches have diverged")],
)
def test_source_check_compares_upstream_without_merging(monkeypatch, tmp_path, counts, expected):
    responses = ["master", "origin", "refs/heads/master", "", counts]
    run = Mock(side_effect=[Mock(stdout=value) for value in responses])
    monkeypatch.setattr(updates.subprocess, "run", run)
    assert expected in updates.check_source_update(tmp_path)
    commands = [entry.args[0][3:] for entry in run.call_args_list]
    assert ["fetch", "--quiet", "--no-tags", "origin", "refs/heads/master"] in commands
    assert all("pull" not in command and "merge" not in command for command in commands)
    assert all(entry.kwargs["timeout"] == 15 for entry in run.call_args_list)


@pytest.mark.parametrize(
    "installed,expected", [("2.17.0", "update available"), ("2.18.0", "is current"), ("2.19.0.dev1", "is current")]
)
def test_package_check_filters_prereleases_yanked_and_incompatible_files(monkeypatch, installed, expected):
    import io
    import json

    files = [
        {"filename": "pycab_qt-2.18.0-py3-none-any.whl"},
        {"filename": "pycab_qt-2.19.0rc1-py3-none-any.whl"},
        {"filename": "pycab_qt-2.20.0-py3-none-any.whl", "yanked": True},
        {"filename": "pycab_qt-2.21.0-py3-none-any.whl", "requires-python": ">=99"},
        {"filename": "pycab_qt-2.22.0-cp39-cp39-win32.whl"},
        {"filename": "malformed.txt"},
    ]
    monkeypatch.setattr(updates, "installed_gui", lambda: ("pycab-qt", installed))
    request = Mock(return_value=io.StringIO(json.dumps({"files": files})))
    # Patch the imported dependency where the updater uses it.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(updates, "urlopen", request)
    assert expected in updates.check_package_update()
    assert request.call_args.args[0].full_url == "https://pypi.org/simple/pycab-qt/"
    assert request.call_args.kwargs["timeout"] == 8


def test_failed_check_is_unknown_instead_of_current(monkeypatch):
    # Patch the imported dependency where the updater uses it.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(updates, "installed_flatpak_tag", lambda: None)
    # Patch the imported dependency where the updater uses it.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(updates, "self_update_disabled", lambda: False)
    monkeypatch.setattr(updates, "source_root", lambda: None)
    monkeypatch.setattr(updates, "check_package_update", Mock(side_effect=OSError("offline")))
    assert "unable to check" in updates.check_gui_update()


@pytest.mark.parametrize("available", [False, True])
def test_flatpak_check_uses_host_release_mechanism(monkeypatch, available):
    # Patch the imported dependency where the updater uses it.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(updates, "installed_flatpak_tag", lambda: "2.17.0")
    check = Mock(return_value=Mock(available=available, available_tag="2.18.0"))
    # Patch the imported dependency where the updater uses it.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(updates, "check_flatpak_update", check)
    assert ("update available" if available else "is current") in updates.check_gui_update()
    check.assert_called_once_with("2.17.0")
