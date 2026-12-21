#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Admin identifies the GUI, imported core, and connected server separately."""

import threading
from types import SimpleNamespace
import weakref
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt, Signal
from shiboken6 import isValid

from pytrain.db.component_state_store import ComponentStateStore
from pytrain_ui.qt import admin_controller as module


class StatusReader(QObject):
    ready = Signal(object)

    def __init__(self, read, parent, **_options):
        super().__init__(parent)
        self.read = read

    def refresh(self):
        self.ready.emit(self.read())

    def close(self):
        pass


@pytest.fixture
def create_admin(monkeypatch):
    app = QCoreApplication.instance() or QCoreApplication([])
    references, retired = [], []
    gui_thread = threading.get_ident()
    monkeypatch.setattr(module, "SnapshotLoader", StatusReader)
    monkeypatch.setattr(module, "QtStateChangeBridge", Mock())
    monkeypatch.setattr(module, "BackgroundTasks", Mock())
    monkeypatch.setattr(module, "is_linux", lambda: False)
    monkeypatch.setattr(module, "get_display_version", lambda: "2.17.8+")
    monkeypatch.setattr(module, "get_pytrain_version", lambda: "v2.17.6")
    monkeypatch.setattr(ComponentStateStore, "get_state", Mock(return_value=None))

    def create(*, server=False, bundle=None, remote=(2, 17, 5)):
        runtime = SimpleNamespace(is_server=server, server_version=remote, is_synchronized=lambda: False)
        monkeypatch.setattr(module.PyTrain, "current", Mock(return_value=runtime))
        monkeypatch.setattr(module, "installed_flatpak_tag", lambda: bundle)
        controller = module.AdminController(Mock())
        controller.setParent(app)
        reader = controller.findChild(StatusReader)
        assert reader is not None and reader.parent() is controller
        controller.destroyed.connect(
            lambda: retired.append(("admin", threading.get_ident())), Qt.ConnectionType.DirectConnection
        )
        reader.destroyed.connect(
            lambda: retired.append(("reader", threading.get_ident())), Qt.ConnectionType.DirectConnection
        )
        references.append(weakref.ref(controller))
        return controller, runtime

    try:
        yield create
    finally:
        for reference in references:
            retiring_controller = reference()
            if retiring_controller is not None and isValid(retiring_controller):
                try:
                    retiring_controller.close()
                finally:
                    retiring_controller.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert sorted(retired) == sorted([("admin", gui_thread), ("reader", gui_thread)] * len(references))


@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("bundle", [None, "v9.8.7"])
def test_gui_and_local_core_versions_never_use_the_bundle_version(create_admin, server, bundle):
    controller, _ = create_admin(server=server, bundle=bundle)
    assert controller.guiVersion == "PyCab-Qt 2.17.8+"
    role = "Server" if server else "Client"
    assert controller.version == f"PyTrain {role} v2.17.6"
    assert controller.serverVersion == ("PyTrain Server v2.17.6" if server else "PyTrain Server v2.17.5")
    expected = "PyCab-Qt 2.17.8+"
    if not server:
        expected = "PyTrain Client v2.17.6 · " + expected
    expected += "\n" + controller.serverVersion
    assert controller.versionSummary == expected


def test_client_keeps_remote_version_visible_when_it_is_unavailable(create_admin):
    controller, runtime = create_admin(remote=None)
    assert controller.serverVersion == "PyTrain Server version unavailable"
    runtime.server_version = (2, 17, 9)
    controller.refresh()
    assert controller.serverVersion == "PyTrain Server v2.17.9"
    assert controller.versionSummary.endswith("\nPyTrain Server v2.17.9")
    runtime.server_version = None
    controller.refresh()
    assert controller.serverVersion == "PyTrain Server version unavailable"


def test_server_reports_its_local_core_on_its_own_line(create_admin):
    controller, _ = create_admin(server=True, remote=(1, 2, 3))
    assert controller.version == "PyTrain Server v2.17.6"
    assert controller.serverVersion == "PyTrain Server v2.17.6"
    assert controller.versionSummary.splitlines() == ["PyCab-Qt 2.17.8+", "PyTrain Server v2.17.6"]


@pytest.mark.parametrize("server", [False, True])
def test_voice_version_follows_server_for_clients_and_gui_for_servers(create_admin, monkeypatch, server):
    installed_version = Mock(return_value="0.9.10")
    monkeypatch.setattr(module, "distribution_version", installed_version)
    controller, _ = create_admin(server=server)
    original = controller.versionSummary
    installed_version.assert_not_called()
    assert "MCP" not in original
    controller.setVoiceEnabled(True)
    installed_version.assert_called_once_with("pytrain-mcp")
    lines = controller.versionSummary.splitlines()
    assert lines[0] == ("PyCab-Qt 2.17.8+ · PyTrain-MCP 0.9.10" if server else original.splitlines()[0])
    assert lines[1] == (controller.serverVersion if server else controller.serverVersion + " · PyTrain-MCP 0.9.10")
    controller.setVoiceEnabled(False)
    assert controller.versionSummary == original


def test_enabled_voice_handles_missing_package_metadata(create_admin, monkeypatch):
    monkeypatch.setattr(module, "distribution_version", Mock(side_effect=module.PackageNotFoundError))
    controller, _ = create_admin()
    controller.setVoiceEnabled(True)
    assert controller.versionSummary.endswith(" · PyTrain-MCP version unavailable")
