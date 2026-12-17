#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Keyboard actions must complete the same press ownership as touchscreen keys."""

import os
from pathlib import Path
import subprocess
import sys

import pytest

from tests.ui.native_view_timing import VIEW_SETUP


# This isolated native scene deliberately uses Qt's exact API identifiers.
# noinspection SpellCheckingInspection
KEYBOARD_CHILD = (
    VIEW_SETUP
    + r'''
from pathlib import Path
import sys
from PySide6.QtCore import Qt, QUrl, QCoreApplication, QEvent
from PySide6.QtGui import QGuiApplication, QKeyEvent
from PySide6.QtQml import QQmlEngine, QQmlComponent
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from pytrain_ui.qt.emergency_stop import EmergencyStopController
app = QGuiApplication([])
engine = QQmlEngine()
stop = EmergencyStopController()
engine.rootContext().setContextProperty("emergencyStopController",stop)
component = QQmlComponent(engine)
component.setData(br"""
import QtQuick
import QtQuick.Controls
import "."
ApplicationWindow {
    id: win
    width: 480; height: 450; visible: true
    property string calls: ""
    property bool loaded: true
    function currentHold() { return loader.item }
    QtObject {
        id: backend
        function holdQuickAction(address, active) { win.calls += active ? "+" : "-" }
        function quickAction(action, address, kind) { win.calls += action }
    }
    Loader {
        id: loader
        active: win.loaded
        sourceComponent: AccessoryActionButton {
            objectName: "hold"; controller: backend; tmccId: 12
            deviceKind: "ASC2"; action: "HOLD"
            width: 180; height: 80
        }
    }
    FunctionButton {
        objectName: "plain"; x: 200; width: 180; height: 80
        onClicked: win.calls += "P"
        onReleased: win.calls += "R"
    }
    FunctionButton {
        objectName: "release"; y: 100; width: 180; height: 80
        activateOnRelease: true
        onClicked: win.calls += "C"
        onReleased: win.calls += "R"
    }
    FunctionButton {
        objectName: "repeat"; y: 200; width: 180; height: 80
        repeatWhileHeld: true; repeatInterval: 40
        onClicked: win.calls += "T"
        onReleased: win.calls += "R"
    }
}
""",QUrl.fromLocalFile(str(Path(sys.argv[1])/"keyboard-lifecycle.qml")))
window=component.create()
assert window is not None,component.errors()
assert QTest.qWaitForWindowExposed(window)
def button(name):
    return window.currentHold() if name == "hold" else window.findChild(QQuickItem,name)
def reset():
    window.setProperty("calls","")
for key in (Qt.Key_Space,Qt.Key_Return,Qt.Key_Enter):
    hold=button("hold")
    assert hold is window.currentHold() and hold.isVisible() and hold.isEnabled()
    hold.forceActiveFocus()
    assert hold.property("activeFocus")
    reset()
    QTest.keyPress(window,key)
    assert window.property("calls")=="+" and hold.property("heldAddress")==12
    auto=QKeyEvent(QEvent.KeyPress,key,Qt.NoModifier,"",True,1)
    QCoreApplication.sendEvent(window,auto)
    QCoreApplication.sendEvent(window,QKeyEvent(QEvent.KeyRelease,key,Qt.NoModifier,"",True,1))
    assert window.property("calls")=="+", "System repeats must neither retrigger nor release Hold"
    QTest.keyRelease(window,key)
    assert window.property("calls")=="+-" and hold.property("heldAddress")==0
    assert not hold.property("visualPressed")
for cancel in ("focus","disabled","hidden","destroy","halt"):
    hold=button("hold")
    assert hold is window.currentHold() and hold.isVisible() and hold.isEnabled()
    hold.forceActiveFocus()
    assert hold.property("activeFocus")
    reset()
    QTest.keyPress(window,Qt.Key_Space)
    if cancel=="focus": button("plain").forceActiveFocus()
    elif cancel=="disabled": hold.setEnabled(False)
    elif cancel=="hidden": hold.setVisible(False)
    elif cancel=="destroy": window.setProperty("loaded",False)
    else: stop.stopped.emit()
    observe_scene(window)
    assert window.property("calls")=="+-", cancel
    QTest.keyRelease(window,Qt.Key_Space)
    assert window.property("calls")=="+-", "A canceled key must release exactly once"
    if cancel=="destroy": window.setProperty("loaded",True)
    else:
        hold.setEnabled(True)
        hold.setVisible(True)
    observe_scene(window)
plain=button("plain")
plain.forceActiveFocus(); reset()
QTest.keyPress(window,Qt.Key_Return)
assert window.property("calls")=="P"
QTest.keyRelease(window,Qt.Key_Return)
assert window.property("calls")=="PR"
release=button("release")
release.forceActiveFocus(); reset()
QTest.keyPress(window,Qt.Key_Space)
assert window.property("calls")=="", "Release-activated keys retain their timing"
QTest.keyRelease(window,Qt.Key_Space)
assert window.property("calls")=="CR"
repeat=button("repeat")
repeat.forceActiveFocus(); reset()
with observed_signal(timer_at(repeat, 40, repeat=True).triggered) as ticks:
    QTest.keyPress(window,Qt.Key_Space)
    wait_count(ticks, 2)
assert len(window.property("calls"))>=3, "Only explicitly repeatable keys repeat"
stop.stopped.emit(); count=window.property("calls")
retire_button(repeat)
assert window.property("calls")==count
QTest.keyRelease(window,Qt.Key_Space)
assert window.property("calls")==count
window.close()
'''
)


@pytest.mark.qt_gui
def test_keyboard_hold_releases_and_shared_actions_preserve_activation_policy():
    qml = Path(__file__).resolve().parents[2] / "src/pytrain_ui/qt/qml"
    result = subprocess.run(
        [sys.executable, "-c", KEYBOARD_CHILD, str(qml)],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
