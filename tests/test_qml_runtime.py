#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Keep the observed Qt 6.12 memory workaround scoped and user-overridable."""

import os
from types import SimpleNamespace

import pytest

from pytrain_ui.qt import qml_runtime


@pytest.mark.parametrize(
    "platform,version,expected",
    [
        ("linux", "6.12.0", "0"),
        ("linux", "6.12.1", "0"),
        ("darwin", "6.12.0", "0"),
        ("darwin", "6.12.1", "0"),
        ("linux", "6.11.3", None),
        ("linux", "6.13.0", None),
        ("darwin", "6.11.3", None),
        ("darwin", "6.13.0", None),
        ("win32", "6.12.1", None),
    ],
)
def test_memory_setting_only_applies_to_affected_platforms_and_qt(monkeypatch, platform, version, expected):
    core = pytest.importorskip("PySide6.QtCore")
    monkeypatch.delenv("QV4_GC_TIMELIMIT", raising=False)
    monkeypatch.setattr(qml_runtime, "sys", SimpleNamespace(platform=platform))
    monkeypatch.setattr(core, "qVersion", lambda: version)
    qml_runtime.configure_qml_memory()
    assert os.environ.get("QV4_GC_TIMELIMIT") == expected


@pytest.mark.parametrize("platform", ["linux", "darwin"])
@pytest.mark.parametrize("tuning", ["0", "10"])
def test_memory_setting_preserves_explicit_user_tuning(monkeypatch, platform, tuning):
    core = pytest.importorskip("PySide6.QtCore")
    monkeypatch.setattr(qml_runtime, "sys", SimpleNamespace(platform=platform))
    monkeypatch.setattr(core, "qVersion", lambda: "6.12.1")
    monkeypatch.setenv("QV4_GC_TIMELIMIT", tuning)
    qml_runtime.configure_qml_memory()
    assert os.environ["QV4_GC_TIMELIMIT"] == tuning


@pytest.mark.parametrize("platform", ["linux", "darwin"])
def test_empty_workflow_environment_uses_the_compatibility_default(monkeypatch, platform):
    core = pytest.importorskip("PySide6.QtCore")
    monkeypatch.setattr(qml_runtime, "sys", SimpleNamespace(platform=platform))
    monkeypatch.setattr(core, "qVersion", lambda: "6.12.1")
    monkeypatch.setenv("QV4_GC_TIMELIMIT", "")
    qml_runtime.configure_qml_memory()
    assert os.environ["QV4_GC_TIMELIMIT"] == "0"
