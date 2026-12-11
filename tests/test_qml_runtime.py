"""Keep the Linux Qt memory workaround scoped and user-overridable."""

import os

import pytest

from pytrain_ui.qt.qml_runtime import configure_qml_memory


@pytest.mark.parametrize(
    "platform,version,expected",
    [
        ("linux", "6.12.0", "0"),
        ("linux", "6.12.1", "0"),
        ("linux", "6.11.3", None),
        ("linux", "6.13.0", None),
        ("darwin", "6.12.1", None),
        ("win32", "6.12.1", None),
    ],
)
def test_memory_setting_only_applies_to_affected_linux_qt(monkeypatch, platform, version, expected):
    core = pytest.importorskip("PySide6.QtCore")
    monkeypatch.delenv("QV4_GC_TIMELIMIT", raising=False)
    monkeypatch.setattr("sys.platform", platform)
    monkeypatch.setattr(core, "qVersion", lambda: version)
    configure_qml_memory()
    assert os.environ.get("QV4_GC_TIMELIMIT") == expected


def test_memory_setting_preserves_explicit_user_tuning(monkeypatch):
    core = pytest.importorskip("PySide6.QtCore")
    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.setattr(core, "qVersion", lambda: "6.12.1")
    monkeypatch.setenv("QV4_GC_TIMELIMIT", "10")
    configure_qml_memory()
    assert os.environ["QV4_GC_TIMELIMIT"] == "10"


def test_empty_workflow_environment_uses_the_compatibility_default(monkeypatch):
    core = pytest.importorskip("PySide6.QtCore")
    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.setattr(core, "qVersion", lambda: "6.12.1")
    monkeypatch.setenv("QV4_GC_TIMELIMIT", "")
    configure_qml_memory()
    assert os.environ["QV4_GC_TIMELIMIT"] == "0"
