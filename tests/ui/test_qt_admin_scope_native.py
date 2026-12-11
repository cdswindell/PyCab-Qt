"""Exercise maintenance scope selection in the real management panel."""

import os
import subprocess
import sys

import pytest


# Embedded Qt property and object names retain their public API spelling.
# noinspection SpellCheckingInspection
SCOPE_CHILD = r"""
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from shiboken6 import delete

from pytrain.db.component_state_store import ComponentStateStore
from pytrain_ui.qt import admin_controller as module
from pytrain_ui.qt.qml_runtime import configure_qml_memory

configure_qml_memory()
QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
store = ComponentStateStore.build()
server = sys.argv[1] == "server"
runtime = SimpleNamespace(is_server=server, server_version=None, echo=False, debug=False,
                          is_synchronized=lambda: False)
with patch.object(module.PyTrain, "current", return_value=runtime):
    with patch.object(module, "check_gui_update", return_value="This device: PyCab is current"):
        admin = module.AdminController()

engine = QQmlEngine()
path = Path(module.__file__).parent / "qml" / "ManagePanel.qml"
component = QQmlComponent(engine, QUrl.fromLocalFile(str(path)))
assert not component.isError(), [error.toString() for error in component.errors()]
cab = module.QObject()
panel = component.createWithInitialProperties({"admin": admin, "cab": cab})
assert panel is not None, [error.toString() for error in component.errors()]
window = QQuickWindow()
window.resize(800, 1280)
panel.setParentItem(window.contentItem())
panel.setWidth(800)
panel.setHeight(1280)
window.show()
QTest.qWait(100)

local_scope = panel.findChild(QQuickItem, "managePyTrainScopeLocal")
all_scope = panel.findChild(QQuickItem, "managePyTrainScopeAll")
update = panel.findChild(QQuickItem, "adminCommand-UPDATE")
assert update.property("text") == "Update PyCab"
assert update.isEnabled(), "Update must remain available without an availability check"
assert local_scope.isEnabled() is (not server)
assert all_scope.isEnabled() is (not server)
assert all_scope.property("selected") is server
assert local_scope.property("selected") is (not server)

for button, expected in ((all_scope, True), (local_scope, server)):
    point = button.mapToScene(button.boundingRect().center()).toPoint()
    QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point)
    QTest.qWait(30)
    assert panel.property("allNodes") is expected
    assert all_scope.property("selected") is expected
    assert local_scope.property("selected") is (not expected)

panel.setVisible(False)
panel.setVisible(True)
QTest.qWait(30)
assert panel.property("allNodes") is server
# Retire QML while its controller is still alive, matching application teardown.
panel.setVisible(False)
window.close()
delete(panel)
delete(component)
delete(engine)
admin.close()
delete(window)
"""


@pytest.mark.qt_gui
@pytest.mark.qt_smoke
@pytest.mark.parametrize("role", ["server", "client"])
def test_management_scope_matches_runtime_role_and_update_stays_available(role):
    result = subprocess.run(
        [sys.executable, "-c", SCOPE_CHILD, role],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "ComponentStateStore not built"):
        assert error not in result.stderr, result.stderr
