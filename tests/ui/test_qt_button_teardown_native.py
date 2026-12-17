#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Destroy pressed controls without losing command cleanup or invoking disposed helpers."""

import os
from pathlib import Path
import subprocess
import sys

import pytest

from tests.ui.native_view_timing import VIEW_SETUP


# Embedded Qt API and component names retain their framework spelling.
# noinspection SpellCheckingInspection
DESTRUCTION_CHILD = (
    VIEW_SETUP
    + r"""
from pathlib import Path
import sys
from PySide6.QtCore import QCoreApplication, QEvent, Qt, QUrl, qInstallMessageHandler
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

warnings = []
qInstallMessageHandler(lambda _kind, _context, message: warnings.append(message) if '.qml' in message else None)
QQuickStyle.setStyle('Basic')
app = QGuiApplication([])
engine = QQmlEngine()
component = QQmlComponent(engine)
component.setData(
    b'import QtQuick\n'
    b'import QtQuick.Controls\n'
    b'ApplicationWindow { id: win; width: 300; height: 180; visible: true\n'
    b' property int count: 0; property int activations: 0; property int cancellations: 0\n'
    b' Repeater { model: win.count; delegate: FunctionButton { objectName: "destroyedButton"\n'
    b'  width: 180; height: 70; text: "Test"\n'
    b'  onClicked: win.activations++; onPressCanceled: win.cancellations++\n'
    b' } }\n'
    b'}',
    QUrl.fromLocalFile(str(Path(sys.argv[1]) / 'ButtonTeardownProbe.qml')),
)
assert not component.isError(), [error.toString() for error in component.errors()]
window = component.create()
assert window is not None, [error.toString() for error in component.errors()]
observe_scene(window)
def descendants(item):
    yield item
    for child in item.childItems():
        yield from descendants(child)
for index in range(30):
    window.setProperty('count', 1)
    observe_scene(window)
    button = next((item for item in descendants(window.contentItem())
                   if item.objectName() == 'destroyedButton'), None)
    assert button is not None
    point = button.mapToScene(button.boundingRect().center()).toPoint()
    QTest.mousePress(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point)
    assert button.property('commandPressed')
    assert window.property('activations') == index + 1
    # Reproduce both ordinary removal and the child-first disposal seen during layout teardown.
    if index % 3:
        prefix = 'ButtonHaptics' if index % 3 == 1 else 'ScrollPressGuard'
        helper = next(child for child in button.children() if child.metaObject().className().startswith(prefix))
        helper.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        button.setVisible(False)
        app.processEvents()
        assert window.property('cancellations') == index + 1
    def remove_current():
        window.setProperty('count', 0)
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    retire_owner(button, remove_current)
    QTest.mouseRelease(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point)
    event_fence()
    assert window.property('cancellations') == index + 1, 'Destroying a pressed key must cancel exactly once'
    assert window.property('activations') == index + 1, 'A late release must not activate a removed key'
window.close()
window.deleteLater()
QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
app.processEvents()
assert not warnings, '\n'.join(warnings)
"""
)


@pytest.mark.qt_gui
@pytest.mark.qt_smoke
def test_removing_pressed_buttons_preserves_cleanup_without_qml_errors():
    qml = Path(__file__).resolve().parents[2] / "src/pytrain_ui/qt/qml"
    result = subprocess.run(
        [sys.executable, "-c", DESTRUCTION_CHILD, str(qml)],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr
