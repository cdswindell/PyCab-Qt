#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""The real Deck management panel follows completed Flatpak checks."""

import pytest

from tests.ui.native_deck_support import run_native_program


# QML and Qt API names keep their framework spelling in the child program.
# noinspection SpellCheckingInspection
CHILD = r"""
from pathlib import Path
from time import monotonic
from unittest.mock import Mock, patch

from PySide6.QtCore import QCoreApplication, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtQuickControls2 import QQuickStyle
from shiboken6 import delete, isValid

from pytrain.db.component_state_store import ComponentStateStore
from pytrain.utils.flatpak_updates import FlatpakUpdate
from pytrain_ui.qt import admin_controller as module
from pytrain_ui.qt.qml_runtime import configure_qml_memory

configure_qml_memory()
QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
ComponentStateStore.build()

class Tasks:
    def __init__(self, parent):
        self.jobs = []
    def submit(self, work, completed):
        self.jobs.append((work, completed))
    def close(self):
        pass

runtime = Mock(is_server=False, is_client=True, server_version=None, echo=False,
               debug=False, is_synchronized=Mock(return_value=False))
with patch.object(module.PyTrain, "current", return_value=runtime), \
     patch.object(module, "installed_flatpak_tag", return_value="v2.17.6"), \
     patch.object(module, "BackgroundTasks", Tasks):
    admin = module.AdminController()

engine = QQmlEngine()
path = Path(module.__file__).parent / "qml" / "ManagePanel.qml"
component = QQmlComponent(engine, QUrl.fromLocalFile(str(path)))
assert not component.isError(), [error.toString() for error in component.errors()]
cab = module.QObject()
panel = component.createWithInitialProperties({"admin": admin, "cab": cab,
                                               "deckLayout": True})
assert panel is not None, [error.toString() for error in component.errors()]
window = QQuickWindow()
window.resize(1280, 800)
# The window owns its scene. Destroy it before the QML engine so native
# scene-graph cleanup cannot visit an already deleted standalone panel.
panel.setParent(window.contentItem())
panel.setParentItem(window.contentItem())
retired = []
panel.destroyed.connect(lambda: retired.append("panel"))
window.destroyed.connect(lambda: retired.append("window"))
assert panel.parent() is window.contentItem()
panel.setWidth(1280)
panel.setHeight(800)
painted = []
window.frameSwapped.connect(lambda: painted.append(True))
window.show()
window.update()

def until(predicate):
    deadline = monotonic() + 5
    while not predicate():
        assert monotonic() < deadline, "Requested Qt state was not reached"
        QCoreApplication.processEvents()

until(lambda: window.isExposed() and bool(painted))
button = panel.findChild(QQuickItem, "adminCommand-UPDATE")
assert button is not None and button.width() > 0 and button.height() > 0
assert button.property("text") == "Update Available"
assert not button.isEnabled(), "An unfinished check must not offer a local update"
assert len(admin._update_tasks.jobs) == 1
_, completed = admin._update_tasks.jobs.pop()
if scenario == "offline":
    completed(None, OSError("offline"))
else:
    latest = "v2.17.7" if scenario == "newer" else "v2.17.6"
    completed(FlatpakUpdate("v2.17.6", latest, "https://example.test/release"), None)
until(lambda: "checking" not in admin.updateStatus)
assert button.isEnabled() is (scenario == "newer")
assert button.property("text") == "Update Available"
panel.setProperty("allNodes", True)
until(button.isEnabled)
panel.setProperty("allNodes", False)
until(lambda: button.isEnabled() is (scenario == "newer"))
if scenario == "offline":
    assert "unable to check" in admin.updateStatus
elif scenario == "newer":
    assert "v2.17.7" in admin.updateStatus
else:
    assert "is current" in admin.updateStatus
panel.setVisible(False)
window.close()
admin.close()
delete(window)
assert sorted(retired) == ["panel", "window"]
assert not isValid(panel) and not isValid(window)
assert isValid(component) and isValid(engine)
delete(component)
delete(engine)
"""


@pytest.mark.qt_gui
@pytest.mark.parametrize("scenario", ["newer", "current", "offline"])
def test_deck_update_button_tracks_the_completed_flatpak_result(scenario):
    pytest.importorskip("PySide6")
    result = run_native_program(f"scenario = {scenario!r}\n" + CHILD, timeout=25)
    assert result.returncode == 0, result.stdout + result.stderr
    for message in ("TypeError:", "ReferenceError:", "Internal C++ object"):
        assert message not in result.stderr, result.stderr
