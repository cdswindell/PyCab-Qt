#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Exercise maintenance scope selection in the real management panel."""

import os
import subprocess
import sys

import pytest

from tests.ui.native_view_timing import VIEW_SETUP


# Embedded Qt property and object names retain their public API spelling.
# noinspection SpellCheckingInspection
SCOPE_CHILD = (
    VIEW_SETUP
    + r"""
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtCore import Qt, QUrl, Slot, QThread
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from shiboken6 import delete, isValid

from tests.ui.native_deck_support import wait_until

from pytrain.db.component_state_store import ComponentStateStore
from pytrain_ui.qt import admin_controller as module
from pytrain_ui.qt.qml_runtime import configure_qml_memory

configure_qml_memory()
QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
store = ComponentStateStore.build()
status_publications = []
OriginalAdmin = module.AdminController

class ObservedAdmin(OriginalAdmin):
    @Slot(object)
    def _apply_status(self, reading):
        assert QThread.currentThread() == self.thread()
        super()._apply_status(reading)
        assert not self._closed and self._reading == reading
        status_publications.append((id(self), tuple(reading)))

server = sys.argv[1] == "server"
presentation = sys.argv[2]
runtime = SimpleNamespace(is_server=server, server_version=(2, 17, 5), echo=False, debug=False,
                          is_synchronized=lambda: False)
with patch.object(module.PyTrain, "current", return_value=runtime), \
     patch.object(module, "check_flatpak_update", return_value=SimpleNamespace(available=False)), \
     patch.object(module, "get_pytrain_version", return_value="v2.17.6"), \
     patch.object(module, "get_display_version", return_value="2.17.8+"), \
     patch.object(module, "installed_flatpak_tag", return_value="v9.8.7" if presentation == "deck" else None):
    with patch.object(module, "check_gui_update", return_value="This device: PyCab is current"):
        admin = ObservedAdmin()

engine = QQmlEngine()
path = Path(module.__file__).parent / "qml" / "ManagePanel.qml"
component = QQmlComponent(engine, QUrl.fromLocalFile(str(path)))
assert not component.isError(), [error.toString() for error in component.errors()]
cab = module.QObject()
panel = component.createWithInitialProperties({"admin": admin, "cab": cab,
    "layoutMode": presentation == "controls", "deckLayout": presentation == "deck"})
assert panel is not None, [error.toString() for error in component.errors()]
window = QQuickWindow()
width, height = (1280, 800) if presentation == "deck" else (800, 1280)
window.resize(width, height)
# The window owns its scene. Destroy it before the QML engine so native
# scene-graph cleanup cannot visit an already deleted standalone panel.
panel.setParent(window.contentItem())
panel.setParentItem(window.contentItem())
retired = []
panel.destroyed.connect(lambda: retired.append("panel"))
window.destroyed.connect(lambda: retired.append("window"))
assert panel.parent() is window.contentItem()
panel.setWidth(width)
panel.setHeight(height)
window.show()
wait_until(lambda: window.isExposed(), "Management window was not exposed")
expected_server = "PyTrain Server v2.17.6" if server else "PyTrain Server v2.17.5"
wait_until(lambda: any(owner == id(admin) for owner, _reading in status_publications),
           "The current status producer was not applied on its owning GUI thread")
observe_scene(window)
assert admin.serverVersion == expected_server, "Server version was not published"
layout = presentation == "controls"
version_label = panel.findChild(QQuickItem, "layoutAdminVersion" if layout else "managePyTrainVersion")
expected = "PyCab-Qt 2.17.8+"
if not server:
    expected = "PyTrain Client v2.17.6 · " + expected
expected += "\n" + expected_server
assert version_label.property("text") == expected
observe_scene(window)
assert version_label.property("lineCount") == 2, "Version header did not form two lines"
assert version_label.isVisible()
assert version_label.width() > 0 and version_label.height() > 0
assert version_label.property("truncated") is False
assert version_label.y() >= 0 and version_label.y() + version_label.height() <= panel.height()

local_scope = panel.findChild(QQuickItem, "managePyTrainScopeLocal")
all_scope = panel.findChild(QQuickItem, "managePyTrainScopeAll")
update = panel.findChild(QQuickItem, "layoutAdminUPDATE" if layout else "adminCommand-UPDATE")
assert update.property("text") == ("Update Available" if presentation == "deck" else "Update PyCab")
if presentation != "deck" or server:
    assert update.isEnabled(), "Source updates and fleet updates must remain available"
assert local_scope.isEnabled() is (not server)
assert all_scope.isEnabled() is (not server)
assert all_scope.property("selected") is server
assert local_scope.property("selected") is (not server)

for button, expected in ((all_scope, True), (local_scope, server)):
    point = button.mapToScene(button.boundingRect().center()).toPoint()
    QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point)
    observe_scene(window)
    assert panel.property("allNodes") is expected
    assert all_scope.property("selected") is expected
    assert local_scope.property("selected") is (not expected)

panel.setVisible(False)
panel.setVisible(True)
observe_scene(window)
assert panel.property("allNodes") is server
# Retire QML while its controller is still alive, matching application teardown.
panel.setVisible(False)
window.close()
delete(window)
assert sorted(retired) == ["panel", "window"]
assert not isValid(panel) and not isValid(window)
assert isValid(component) and isValid(engine)
delete(component)
delete(engine)
admin.close()
"""
)


@pytest.mark.qt_gui
@pytest.mark.qt_smoke
@pytest.mark.parametrize("role", ["server", "client"])
@pytest.mark.parametrize("presentation", ["pi", "deck", "controls"])
def test_management_versions_and_scope_match_runtime_role(role, presentation):
    result = subprocess.run(
        [sys.executable, "-c", SCOPE_CHILD, role, presentation],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "ComponentStateStore not built"):
        assert error not in result.stderr, result.stderr
