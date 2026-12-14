"""Program names and best-effort Mac process naming preserve portable startup."""

from types import SimpleNamespace
from unittest.mock import Mock
import sys

import pytest

from pytrain_ui.qt import application_identity as module


@pytest.mark.parametrize(
    "layout,panel,expected",
    [(False, None, "PyCab"), (True, None, "PyControls"), (False, "routes", "PyRoutes"), (False, "lcs", "PyLCS")],
)
def test_each_program_has_its_own_display_name(layout, panel, expected):
    assert module.application_display_name(layout=layout, standalone_panel=panel) == expected


@pytest.mark.parametrize("platform", ["darwin", "linux", "win32"])
def test_only_mac_and_windows_startup_change_the_native_process_title(monkeypatch, platform):
    rename = Mock()
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setitem(sys.modules, "setproctitle", SimpleNamespace(setproctitle=rename))
    module.prepare_application_identity("PyControls")
    if platform in {"darwin", "win32"}:
        rename.assert_called_once_with("PyControls")
    else:
        rename.assert_not_called()


@pytest.mark.parametrize("error", [ImportError("missing"), OSError("unavailable"), RuntimeError("unavailable")])
def test_mac_naming_failure_does_not_prevent_gui_startup(monkeypatch, caplog, error):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setitem(sys.modules, "setproctitle", SimpleNamespace(setproctitle=Mock(side_effect=error)))
    module.prepare_application_identity("PyCab")
    assert "Unable to set the desktop application name to PyCab" in caplog.text


def test_missing_mac_naming_dependency_does_not_prevent_startup(monkeypatch, caplog):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setitem(sys.modules, "setproctitle", None)
    module.prepare_application_identity("PyLCS")
    assert "Unable to set the desktop application name to PyLCS" in caplog.text
