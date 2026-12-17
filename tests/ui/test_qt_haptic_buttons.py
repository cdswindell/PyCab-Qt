#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Native pointer feedback preserves shared button gestures and physical input."""

import os
from pathlib import Path
import subprocess
import sys
from typing import NoReturn

import pytest

from tests.ui.test_qt_deck import DECK_CHILD, SEQUENTIAL_DOUBLE_TAP
from tests.ui.native_deck_support import run_native_program


# Original real-time policy/latency integration stays explicit and separately measured.
# noinspection SpellCheckingInspection
HAPTIC_POLICY_DIAGNOSTIC_CHILD = r'''
from pathlib import Path
from PySide6.QtCore import QObject, QPoint, QSettings, QTemporaryDir, Qt, QUrl
from PySide6.QtGui import QGuiApplication, QInputDevice
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtTest import QTest
from PySide6.QtQuickControls2 import QQuickStyle
from pytrain_ui.qt.haptics import HapticFeedback

QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
class Output:
    available = True
    def __init__(self): self.calls = 0
    def press(self): self.calls += 1
    def close(self): pass
output = Output()
temporary = QTemporaryDir()
settings = QSettings(temporary.path() + "/haptics.ini", QSettings.Format.IniFormat)
feedback = HapticFeedback(settings, output_factory=lambda: output)
feedback.setEnabled(True)
engine = QQmlEngine()
engine.rootContext().setContextProperty('hapticFeedback', feedback)
component = QQmlComponent(engine)
component.setData(b"""
import QtQuick
import QtQuick.Controls
ApplicationWindow {
    width: 480; height: 500; visible: true
    property int commands: 0
    FunctionButton { objectName: "function"; width: 130; height: 70; onClicked: commands++ }
    CabButton { objectName: "cab"; x: 150; width: 130; height: 70; onClicked: commands++ }
    CabPageTab { objectName: "tab"; x: 300; width: 130; height: 70; onClicked: commands++ }
    FunctionButton { objectName: "repeat"; y: 90; width: 130; height: 70
        repeatWhileHeld: true; repeatInterval: 100; onClicked: commands++ }
    FunctionButton { objectName: "hold"; x: 150; y: 90; width: 130; height: 70
        deferForHold: true; holdThreshold: 150; onHeld: commands += 100 }
    RosterSetButton { objectName: "set"; x: 300; y: 90; width: 130; height: 70
        entryText: "1"; onClicked: commands++ }
    FunctionButton { objectName: "disabled"; y: 180; width: 130; height: 70; enabled: false }
    FunctionButton { objectName: "double"; x: 150; y: 180; width: 130; height: 70
        distinguishDoubleClick: true; onDoubleClicked: commands += 10 }
    Rectangle { objectName: "row"; x: 300; y: 180; width: 130; height: 70
        ControlTapHandler { hapticsEnabled: true; acceptsTap: position => position.x < 80
            onTappedTwice: commands += 10 }
        FunctionButton { objectName: "nested"; x: 85; width: 45; height: 70; onClicked: commands++ } }
    Flickable { y: 270; width: parent.width; height: 200; contentHeight: 700; clip: true
        FunctionButton { objectName: "scroll"; y: 30; width: 160; height: 70; onClicked: commands += 1000 } }
}
""", QUrl.fromLocalFile(str(Path('src/pytrain_ui/qt/qml/HapticProbe.qml').resolve())))
assert not component.isError(), component.errors()
window = component.create()
assert window is not None, component.errors()
QTest.qWait(100)
def point(name):
    control = window.findChild(QObject, name)
    return control, control.mapToScene(control.boundingRect().center()).toPoint()
def press(name, touch=False, immediate=True):
    control, center = point(name)
    before = output.calls
    if touch:
        QTest.touchEvent(window, device).press(0, center, window).commit()
    else:
        QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, center)
    QTest.qWait(40)
    assert output.calls == before + int(immediate), (name, touch, before, output.calls)
    return control, center
def release(center, touch=False, pulse=False):
    before = output.calls
    if touch:
        QTest.touchEvent(window, device).release(0, center, window).commit()
    else:
        QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, center)
    QTest.qWait(40)
    assert output.calls == before + int(pulse), "Feedback must follow the accepted activation policy"
device = QTest.createTouchDevice(QInputDevice.DeviceType.TouchScreen)
for touch in (False, True):
    for name in ('function','cab','tab','set'):
        commands = window.property('commands')
        immediate = name in ('function','cab')
        _, center = press(name, touch, immediate=immediate)
        release(center, touch, pulse=not immediate)
        assert window.property('commands') == commands + 1, (name, touch)
    commands = window.property('commands')
    _, center = press('repeat', touch)
    pulses = output.calls
    QTest.qWait(350)
    assert window.property('commands') >= commands + 3
    assert output.calls == pulses, "Held repeats must not buzz continuously"
    release(center, touch)
    commands = window.property('commands')
    _, center = press('hold', touch, immediate=False)
    pulses = output.calls
    QTest.qWait(220)
    assert output.calls == pulses + 1, "An accepted hold must acknowledge once"
    release(center, touch)
    assert window.property('commands') == commands + 100
    commands = window.property('commands')
    for _ in range(2):
        _, center = press('double', touch, immediate=False)
        release(center, touch, pulse=True)
    QTest.qWait(410)
    assert window.property('commands') == commands + 10
before = output.calls
commands = window.property('commands')
with feedback.suppressed():
    _, center = press('hold', immediate=False)
QTest.qWait(220)
release(center)
assert window.property('commands') == commands + 100
assert output.calls == before, "A controller-generated hold must remain silent after its press event returns"
before = output.calls
_, disabled = point('disabled')
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, disabled)
control, center = point('function')
QTest.mouseClick(window, Qt.RightButton, Qt.NoModifier, center)
control.forceActiveFocus()
QTest.keyClick(window, Qt.Key_Space)
QTest.qWait(50)
assert output.calls == before, "Disabled, secondary-button, and keyboard input must be silent"
control.clicked.emit()
QTest.qWait(50)
assert output.calls == before, "Controller/programmatic activation must be silent"
commands = window.property('commands')
_, center = press('scroll', immediate=False)
pulses = output.calls
for distance in (20,40,70,100):
    QTest.mouseMove(window, center - QPoint(0,distance), 20)
release(center - QPoint(0,100))
assert window.property('commands') == commands, "Adding haptics must preserve scroll cancellation"
assert output.calls == pulses
before = output.calls
_, row_center = point('row')
row_center -= QPoint(40, 0)
QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, row_center)
QTest.qWait(40)
assert output.calls == before, "Rows acknowledge accepted taps, not scroll starts"
QTest.mouseMove(window, row_center - QPoint(0,80), 40)
QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, row_center - QPoint(0,80))
QTest.qWait(50)
assert output.calls == before, "Canceled roster drags must stay silent"
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, row_center)
QTest.qWait(50)
assert output.calls == before + 1, "Accepted roster taps must pulse immediately"
_, center = press('nested')
release(center)
assert output.calls == before + 2, "Nested buttons must not also pulse through the row"
pulses = output.calls
feedback.setEnabled(False)
_, center = point('function')
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, center)
assert output.calls == pulses
feedback.close()
window.close()
'''


# Public QML and Qt API names retain their framework spelling inside the scenario.
# noinspection SpellCheckingInspection
HAPTIC_BUTTON_CHILD = r'''
from pathlib import Path
from tests.ui.native_accessory_timing import (observe_scene, observed_signal, classifier,
                                            pointer_handler, timer_at, objects)
from tests.ui.native_pointer_timing import pointer_event, unprocessed_turn, classifier_clock
from tests.ui.native_deck_support import wait_until
from PySide6.QtCore import QPointF
from PySide6.QtCore import QObject, QPoint, QSettings, QTemporaryDir, Qt, QUrl
from PySide6.QtGui import QGuiApplication, QInputDevice
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtTest import QTest
from PySide6.QtQuickControls2 import QQuickStyle
from pytrain_ui.qt.haptics import HapticFeedback

QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
class Output:
    available = True
    def __init__(self): self.calls = 0
    def press(self): self.calls += 1
    def close(self): pass
output = Output()
temporary = QTemporaryDir()
settings = QSettings(temporary.path() + "/haptics.ini", QSettings.Format.IniFormat)
feedback_clock = [100.0]
feedback = HapticFeedback(settings, output_factory=lambda: output, clock=lambda: feedback_clock[0])
feedback.setEnabled(True)
engine = QQmlEngine()
engine.rootContext().setContextProperty('hapticFeedback', feedback)
component = QQmlComponent(engine)
component.setData(b"""
import QtQuick
import QtQuick.Controls
ApplicationWindow {
    width: 480; height: 500; visible: true
    property int commands: 0
    FunctionButton { objectName: "function"; width: 130; height: 70; onClicked: commands++ }
    CabButton { objectName: "cab"; x: 150; width: 130; height: 70; onClicked: commands++ }
    CabPageTab { objectName: "tab"; x: 300; width: 130; height: 70; onClicked: commands++ }
    FunctionButton { objectName: "repeat"; y: 90; width: 130; height: 70
        repeatWhileHeld: true; repeatInterval: 100; onClicked: commands++ }
    FunctionButton { objectName: "hold"; x: 150; y: 90; width: 130; height: 70
        deferForHold: true; holdThreshold: 150; onHeld: commands += 100 }
    RosterSetButton { objectName: "set"; x: 300; y: 90; width: 130; height: 70
        entryText: "1"; onClicked: commands++ }
    FunctionButton { objectName: "disabled"; y: 180; width: 130; height: 70; enabled: false }
    FunctionButton { objectName: "double"; x: 150; y: 180; width: 130; height: 70
        distinguishDoubleClick: true; onDoubleClicked: commands += 10 }
    Rectangle { objectName: "row"; x: 300; y: 180; width: 130; height: 70
        ControlTapHandler { hapticsEnabled: true; acceptsTap: position => position.x < 80
            onTappedTwice: commands += 10 }
        FunctionButton { objectName: "nested"; x: 85; width: 45; height: 70; onClicked: commands++ } }
    Flickable { y: 270; width: parent.width; height: 200; contentHeight: 700; clip: true
        FunctionButton { objectName: "scroll"; y: 30; width: 160; height: 70; onClicked: commands += 1000 } }
}
""", QUrl.fromLocalFile(str(Path('src/pytrain_ui/qt/qml/HapticProbe.qml').resolve())))
assert not component.isError(), component.errors()
window = component.create()
assert window is not None, component.errors()
observe_scene(window)
def point(name):
    control = window.findChild(QObject, name)
    return control, control.mapToScene(control.boundingRect().center()).toPoint()
def press(name, touch=False, immediate=True):
    control, center = point(name)
    before = output.calls
    feedback_clock[0] += HapticFeedback.MIN_PRESS_INTERVAL + 0.001
    pointer_event(window, QPointF(center), 'press', device=device if touch else None)
    if control.metaObject().indexOfProperty('pressed') >= 0:
        assert control.property('pressed'), 'The actual current input must be depressed'
    assert output.calls == before + int(immediate), (name, touch, before, output.calls)
    return control, center
def release(center, touch=False, pulse=False):
    before = output.calls
    pointer_event(window, QPointF(center), 'release', device=device if touch else None)
    assert output.calls == before + int(pulse), "Feedback must follow the accepted activation policy"
device = QTest.createTouchDevice(QInputDevice.DeviceType.TouchScreen)
for touch in (False, True):
    for name in ('function','cab','tab','set'):
        commands = window.property('commands')
        immediate = name in ('function','cab')
        _, center = press(name, touch, immediate=immediate)
        release(center, touch, pulse=not immediate)
        assert window.property('commands') == commands + 1, (name, touch)
    commands = window.property('commands')
    repeated, _center = point('repeat')
    with observed_signal(timer_at(repeated, 100, repeat=True).triggered) as ticks:
        _, center = press('repeat', touch)
        pulses = output.calls
        wait_until(lambda: len(ticks.events) >= 2, 'The actual selected repeat timer must deliver two callbacks')
    assert window.property('commands') >= commands + 3
    assert output.calls == pulses, "Held repeats must not buzz continuously"
    release(center, touch)
    commands = window.property('commands')
    hold_control, _center = point('hold')
    assert hold_control.property('holdThreshold') == 150
    with observed_signal(hold_control.held) as held:
        _, center = press('hold', touch, immediate=False)
        pulses = output.calls
        held.wait()
    assert output.calls == pulses + 1, "An accepted hold must acknowledge once"
    release(center, touch)
    assert window.property('commands') == commands + 100
    commands = window.property('commands')
    double, _center = point('double')
    timer = classifier(double)
    with observed_signal(double.doubleClicked) as doubled, classifier_clock(timer) as set_time:
        no_turn = unprocessed_turn()
        for logical_time in (10000, 10100):
            set_time(logical_time)
            _, center = press('double', touch, immediate=False)
            assert no_turn()
            release(center, touch, pulse=True)
            assert no_turn()
            if logical_time == 10000:
                assert timer.property('firstTapTime') == 10000, 'The actual classifier must capture the injected clock'
        assert doubled.events == ((),)
        assert not timer.property('running')
    assert not timer.property('running'), 'The completed double must retire its timeout source'
    assert window.property('commands') == commands + 10
before = output.calls
commands = window.property('commands')
hold_control, _center = point('hold')
with observed_signal(hold_control.held) as held:
    with feedback.suppressed():
        _, center = press('hold', immediate=False)
    held.wait()
release(center)
assert window.property('commands') == commands + 100
assert output.calls == before, "A controller-generated hold must remain silent after its press event returns"
before = output.calls
_, disabled = point('disabled')
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, disabled)
control, center = point('function')
QTest.mouseClick(window, Qt.RightButton, Qt.NoModifier, center)
control.forceActiveFocus()
QTest.keyClick(window, Qt.Key_Space)
observe_scene(window)
assert output.calls == before, "Disabled, secondary-button, and keyboard input must be silent"
control.clicked.emit()
observe_scene(window)
assert output.calls == before, "Controller/programmatic activation must be silent"
commands = window.property('commands')
scroll_control, _center = point('scroll')
mouse_handlers = [child for child in objects(scroll_control)
                  if child.metaObject().indexOfProperty('longPressThreshold') >= 0
                  and child.property('enabled')
                  and (getattr(child.property('acceptedDevices'), 'value', child.property('acceptedDevices'))
                       & QInputDevice.DeviceType.Mouse.value)]
assert len(mouse_handlers) == 1
with observed_signal(mouse_handlers[0].canceled) as canceled:
    _, center = press('scroll', immediate=False)
    pulses = output.calls
    no_turn = unprocessed_turn()
    for distance in (20,40,70,100):
        pointer_event(window, QPointF(center - QPoint(0,distance)), 'move')
        assert no_turn(), 'The native drag sequence must precede a scroll-settle deadline'
    release(center - QPoint(0,100))
    assert canceled.events, 'The original scroll control must acknowledge cancellation'
    assert not scroll_control.property('pressed')
assert window.property('commands') == commands, "Adding haptics must preserve scroll cancellation"
assert output.calls == pulses
before = output.calls
_, row_center = point('row')
row_center -= QPoint(40, 0)
row, _center = point('row')
row_handler, _double = pointer_handler(row)
with observed_signal(row_handler.canceled) as canceled:
    no_turn = unprocessed_turn()
    pointer_event(window, QPointF(row_center), 'press')
    assert row_handler.property('pressed')
    assert output.calls == before, "Rows acknowledge accepted taps, not scroll starts"
    pointer_event(window, QPointF(row_center - QPoint(0,80)), 'move')
    pointer_event(window, QPointF(row_center - QPoint(0,80)), 'release')
    assert no_turn(), 'The canceled row drag must not dispatch a hold deadline'
    assert canceled.events and not row_handler.property('pressed')
observe_scene(window)
assert output.calls == before, "Canceled roster drags must stay silent"
feedback_clock[0] += HapticFeedback.MIN_PRESS_INTERVAL + 0.001
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, row_center)
observe_scene(window)
assert output.calls == before + 1, "Accepted roster taps must pulse immediately"
_, center = press('nested')
release(center)
assert output.calls == before + 2, "Nested buttons must not also pulse through the row"
pulses = output.calls
feedback.setEnabled(False)
_, center = point('function')
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, center)
assert output.calls == pulses
feedback.close()
window.close()
'''


@pytest.mark.qt_gui
def test_pointer_haptics_preserve_commands_holds_repeats_and_scroll_cancellation():
    root = Path(__file__).resolve().parents[2]
    environment = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software")
    result = subprocess.run(
        [sys.executable, "-c", HAPTIC_BUTTON_CHILD],
        cwd=root,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ReferenceError" not in result.stderr
    assert "Binding loop" not in result.stderr


@pytest.mark.qt_gui
@pytest.mark.qt_performance
def test_real_pointer_haptic_policy_and_latency_diagnostic():
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run(
        [sys.executable, "-c", HAPTIC_POLICY_DIAGNOSTIC_CHILD],
        cwd=root,
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ReferenceError" not in result.stderr
    assert "Binding loop" not in result.stderr


# These real roster components retain their Qt API and command names.
# noinspection SpellCheckingInspection
ROSTER_HAPTIC_CHILD = (
    DECK_CHILD[: DECK_CHILD.index("def factory(argv):")]
    + SEQUENTIAL_DOUBLE_TAP
    + r"""
import os
import faulthandler
faulthandler.enable()
from tests.ui.native_deck_support import when_native_ready, wait_for_native_target as ready_accessory_target
from tests.ui.accessory_haptic_sequence import accessory_haptic_sequence, AccessoryResponseReceipt
from tests.ui.native_accessory_timing import observe_scene, observed_signal
from tests.ui.native_pointer_timing import pointer_event
import json
from types import SimpleNamespace
completed = []
from PySide6.QtCore import QSettings, QTemporaryDir
from pytrain_ui.qt import haptics as haptics_module
original_feedback = haptics_module.HapticFeedback
class Output:
    available = True
    def __init__(self): self.calls = 0; self.callback = None
    def set_availability_callback(self, callback): self.callback = callback
    def set_available(self, available):
        self.available = available
        if self.callback: self.callback()
    def press(self): self.calls += 1
    def close(self): pass
output = Output()
feedback_offset = [0.0]
def feedback_time():
    return monotonic() + feedback_offset[0]
def advance_feedback():
    feedback_offset[0] += original_feedback.MIN_PRESS_INTERVAL + 0.001
temporary = QTemporaryDir()
settings = QSettings(temporary.path() + '/haptics.ini', QSettings.Format.IniFormat)
def create_feedback(*args, **kwargs):
    kwargs.update(headless=False, output_factory=lambda: output, clock=feedback_time)
    return original_feedback(settings, *args, **kwargs)
haptics_module.HapticFeedback = create_feedback

def descendants(item):
    yield item
    for child in item.childItems(): yield from descendants(child)

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        print("HAPTIC_CHECKS_STARTED", os.environ["HAPTIC_CASE"], flush=True)
        try:
            from PySide6.QtQml import QQmlEngine
            window = next(w for w in app.allWindows() if w.property("leftPane") is not None)
            deck = QQmlEngine.contextForObject(window).contextProperty('deckController')
            deck._timer.stop()
            pane = deck.right
            def variant(value):
                return value.toVariant() if hasattr(value, 'toVariant') else value
            def row_owner(row):
                owner = row.parentItem()
                while owner is not None:
                    if owner.metaObject().indexOfProperty('rosterRows') >= 0:
                        return owner
                    owner = owner.parentItem()
                return None
            def current_row(row):
                workspace = pane.workspace
                scope_name = workspace.property('activeScope')
                owner = row_owner(row)
                if (owner is None or not owner.isVisible()
                        or row.objectName() not in ('engineRosterRow', 'operationsRosterRow')):
                    return False
                ancestor = owner
                while ancestor is not None and ancestor is not workspace:
                    ancestor = ancestor.parentItem()
                if ancestor is not workspace:
                    return False
                data = variant(row.property('rowData'))
                displayed = variant(owner.property('rosterRows'))
                if not isinstance(data, dict) or not isinstance(displayed, list) or data not in displayed:
                    return False
                if row.objectName() == 'engineRosterRow':
                    controller = pane.controllers['engineCatalogController']
                    if (scope_name not in ('ENGINE', 'TRAIN') or owner.property('scope') != scope_name
                            or owner.property('catalog') is not controller):
                        return False
                    rows = controller.engines if scope_name == 'ENGINE' else controller.trains
                else:
                    if scope_name not in ('SWITCH', 'ROUTE'):
                        return False
                    controller = pane.controllers['routeOpsController' if scope_name == 'ROUTE'
                                                  else 'switchOpsController']
                    if owner.property('controller') is not controller:
                        return False
                    rows = controller.rows
                return data in rows
            def visible_named(name):
                workspace = pane.workspace
                def find():
                    if pane.workspace is not workspace:
                        return None
                    return next((item for item in descendants(workspace)
                                 if item.isVisible() and item.objectName() == name
                                 and (name not in ('engineRosterRow', 'operationsRosterRow')
                                      or current_row(item))), None)
                wait_until(lambda: find() is not None, "The current published roster/control must bind: " + name)
                if name in ('engineRosterRow', 'operationsRosterRow'):
                    item, _point = ready_accessory_target(window, find)
                    assert item is find(), 'Native input must retain this current published row'
                    return item
                observe_scene(window)
                return find()
            touch = os.environ['HAPTIC_CASE'] == 'roster-touch'
            device = QTest.createTouchDevice()
            def tap(item):
                position = item.mapToScene(QPointF(24, item.height()/2))
                advance_feedback()
                if item.objectName() == 'engineRosterRow':
                    owner = row_owner(item)
                    assert current_row(item)
                    with observed_signal(owner.engineSelected) as selected:
                        pointer_event(window, position, 'press', device=device if touch else None)
                        pointer_event(window, position, 'release', device=device if touch else None)
                        selected.wait()
                elif item.metaObject().indexOfSignal('clicked()') >= 0:
                    with observed_signal(item.clicked) as clicked:
                        pointer_event(window, position, 'press', device=device if touch else None)
                        pointer_event(window, position, 'release', device=device if touch else None)
                        clicked.wait()
                else:
                    # The accessory path has its separately owned originating response receipt.
                    pointer_event(window, position, 'press', device=device if touch else None)
                    pointer_event(window, position, 'release', device=device if touch else None)
                observe_scene(window)
            def accessory_row_target():
                workspace = pane.workspace
                if workspace.property('activeScope') != 'ACCESSORY' or workspace.property('accessoryOperatingVisible'):
                    return None
                view = workspace.findChild(QObject, 'accessoryRoster')
                if view is None or not view.isVisible():
                    return None
                keys = {row['key'] for row in pane.controllers['accessoryCatalogController'].rows}
                if 'acc:12' not in keys:
                    return None
                return next((item for item in descendants(view)
                             if item.isVisible() and item.objectName() == 'accessoryRosterRow-acc:12'), None)
            def current_accessory_row():
                row, _point = ready_accessory_target(window, accessory_row_target)
                assert row is accessory_row_target(), "Native readiness substituted a stale or other-pane accessory row"
                return row
            def scope(name):
                workspace = pane.workspace
                pane.evaluate('window.changeScope("' + name + '",false); window.engineCatalogVisible=true')
                wait_until(lambda: pane.workspace is workspace and workspace.property('activeScope') == name,
                           'The requested scope must bind on this same workspace')
                observe_scene(window)
            if os.environ['HAPTIC_CASE'].startswith('roster-'):
                for profile, width, height in (('pi',720,1280),('pycab',800,1280),('deck',639,800)):
                    pane.workspace.setProperty('deckPane',False)
                    pane.workspace.setProperty('previewWidth',width)
                    pane.workspace.setProperty('previewHeight',height)
                    pane.workspace.setProperty('previewProfile',profile)
                    scope('ENGINE')
                    row = visible_named('engineRosterRow')
                    before = output.calls
                    tap(row)
                    assert output.calls == before + 1, ('Engine selection',profile,output.calls,before)
                    assert not pane.workspace.property('engineCatalogVisible')
                    scope('TRAIN')
                    before = output.calls
                    tap(visible_named('engineRosterRow'))
                    assert output.calls == before + 1, ('Train selection',profile)
                    for name, method in (('ROUTE','fireRoute'),('SWITCH','toggleSwitch')):
                        scope(name)
                        row = visible_named('operationsRosterRow')
                        if name == 'ROUTE':
                            assert any(item.isVisible() and item.property('text') == 'Align'
                                       for item in descendants(row)), profile
                        controller = pane.controllers['routeOpsController' if name=='ROUTE' else 'switchOpsController']
                        before = output.calls
                        # Admit the actual current row before the uninterrupted pointer sequence.
                        workspace = pane.workspace
                        def current_ops_row():
                            if pane.workspace is not workspace or workspace.property('activeScope') != name:
                                return None
                            controller_name = 'routeOpsController' if name=='ROUTE' else 'switchOpsController'
                            if pane.controllers[controller_name] is not controller:
                                return None
                            return next((item for item in descendants(workspace)
                                         if item.isVisible() and item.objectName() == 'operationsRosterRow'), None)
                        row, _point = ready_accessory_target(window, current_ops_row)
                        handlers = [child for child in row.children()
                                    if child.metaObject().indexOfProperty('tapWindow') >= 0]
                        assert len(handlers) == 1
                        handler = handlers[0]
                        timers = [child for child in handler.children()
                                  if child.metaObject().indexOfProperty('firstTapTime') >= 0]
                        assert len(timers) == 1
                        timer = timers[0]
                        position = row.mapToScene(QPointF(24, row.height()/2))
                        with patch.object(controller,method) as action:
                            sequential_double_tap(window, row, handler, timer, handler.tappedTwice,
                                                  (position, position),
                                                  current=current_ops_row,
                                                  device=device if touch else None, before_press=advance_feedback)
                            action.assert_called_once_with(12)
                        assert output.calls == before + 2, (name,profile,output.calls,before)
                    scope('ACCESSORY')
                    expected_key = 'acc:12'
                    controller = pane.controllers['accessoryCatalogController']
                    def published_version():
                        row = next((entry for entry in controller.rows if entry['key'] == expected_key), None)
                        return (id(pane.workspace), json.dumps(row, sort_keys=True)) if row is not None else None
                    def publication():
                        wait_until(lambda: published_version() is not None, "Current accessory data must be published")
                        return published_version()
                    def displayed_version():
                        state = pane.evaluate('JSON.stringify({scope:window.activeScope, '
                                              'operating:window.accessoryOperatingVisible, '
                                              'same:window.controllerRoster.controller '
                                              '=== window.accessoryCatalogController, '
                                              'rows:window.controllerRoster.rosterRows, '
                                              'model:window.controllerRoster.inputRoster.model})')
                        if not state:
                            return None
                        state = json.loads(state)
                        if state['scope'] != 'ACCESSORY' or state['operating'] or not state['same']:
                            return None
                        row = next((entry for entry in state['rows'] if entry['key'] == expected_key), None)
                        model_row = next((entry for entry in state['model'] if entry['key'] == expected_key), None)
                        if row is None or row != model_row:
                            return None
                        return id(pane.workspace), json.dumps(row, sort_keys=True)
                    def acknowledge_pane(version):
                        wait_until(lambda: published_version() == version and displayed_version() == version,
                                   "The intended accessory pane must receive the current published version")
                        return displayed_version()
                    def display_target(version):
                        row = current_accessory_row()
                        assert row.objectName() == 'accessoryRosterRow-' + expected_key
                        data = row.property('modelData')
                        if hasattr(data, 'toVariant'):
                            data = data.toVariant()
                        assert (id(pane.workspace), json.dumps(data, sort_keys=True)) == version, \
                            "The native accessory delegate must bind the current published row"
                        assert published_version() == displayed_version() == version
                        return row
                    current_receipt = []
                    def subscribe_response(version):
                        roster = pane.workspace.property('controllerRoster')
                        receipt = AccessoryResponseReceipt(id(pane.workspace), version, expected_key)
                        current_receipt.append(receipt)
                        def received(key):
                            if roster is pane.workspace.property('controllerRoster'):
                                receipt.observe(id(pane.workspace), published_version(), key)
                        roster.accessoryRequested.connect(received)
                        return lambda: roster.accessoryRequested.disconnect(received)
                    before = output.calls
                    def input_once(row):
                        current_receipt[0].begin_input()
                        tap(row)
                    def response(version):
                        wait_until(lambda: current_receipt[0].complete,
                                   "The originating accessory roster must respond to this input")
                        return current_receipt[0].complete
                    accessory_haptic_sequence(publication=publication, acknowledge_pane=acknowledge_pane,
                                             display_target=display_target, subscribe_response=subscribe_response,
                                             click=input_once, response=response)
                    assert output.calls == before + 1, ('Accessory roster',profile,output.calls,before)
            elif os.environ['HAPTIC_CASE'] == 'availability':
                feedback = QQmlEngine.contextForObject(window).contextProperty('hapticFeedback')
                def set_available(available):
                    previous = feedback.available
                    with observed_signal(feedback.availabilityChanged) as changed:
                        output.set_available(available)
                        if previous != available:
                            changed.wait()
                    observe_scene(window)
                for profile, width, height in (('pi',720,1280),('pycab',800,1280),('deck',639,800)):
                    pane.workspace.setProperty('deckPane',False)
                    pane.workspace.setProperty('previewWidth',width)
                    pane.workspace.setProperty('previewHeight',height)
                    pane.workspace.setProperty('previewProfile',profile)
                    pane.evaluate('window.manageVisible=true')
                    feedback.setEnabled(True)
                    set_available(True)
                    heading = visible_named('managePyTrainFeedbackSection')
                    toggle = visible_named('buttonHapticsSetting')
                    scroll = visible_named('managePyTrainScroll')
                    flickable = scroll.property('contentItem')

                    def tap_setting():
                        center = toggle.mapToItem(flickable,QPointF(0,toggle.height()/2)).y()
                        target = float(flickable.property('contentY')) + center - flickable.height()/2
                        maximum = max(0,float(flickable.property('contentHeight'))-flickable.height())
                        flickable.setProperty('contentY',max(0,min(maximum,target)))
                        observe_scene(window)
                        def current_toggle():
                            return next((item for item in descendants(pane.workspace)
                                         if item.isVisible() and item.objectName() == 'buttonHapticsSetting'), None)
                        current, _point = ready_accessory_target(window, current_toggle)
                        assert current is toggle, 'The visible setting must still belong to this panel'
                        tap(toggle)

                    assert feedback.available and toggle.property('selected'), profile
                    tap_setting()
                    assert not feedback.enabled and not toggle.property('selected'), profile
                    assert toggle.isVisible() and toggle.isEnabled(), profile
                    assert not settings.value('cab/button_haptics',type=bool), profile
                    set_available(False)
                    assert not heading.isVisible() and not toggle.isVisible(), profile
                    assert not feedback.enabled, profile
                    set_available(True)
                    assert heading.isVisible() and toggle.isVisible() and toggle.isEnabled(), profile
                    assert not toggle.property('selected'), profile
                    tap_setting()
                    assert feedback.enabled and toggle.property('selected'), profile
                    assert settings.value('cab/button_haptics',type=bool), profile
                    set_available(False)
                    assert not heading.isVisible() and not toggle.isVisible(), profile
                    assert feedback.enabled, profile
                    set_available(True)
                    assert heading.isVisible() and toggle.isVisible() and toggle.property('selected'), profile
                    pane.evaluate('window.manageVisible=false')
            else:
                scope('ROUTE')
                tools = visible_named('deckRouteRosterSearchSortKey')
                add = visible_named('rosterAddButton')
                assert tools.isEnabled() and add.isEnabled()
                view = row_owner(tools)
                assert view is not None and view.property('controller') is pane.controllers['routeOpsController']
                builder = view.findChild(QObject, 'routeBuilder')
                assert builder is not None and not builder.property('visible')
                for open_builder in ('openAddRoute()', 'editRoute(12)'):
                    with observed_signal(builder.opened) as opened:
                        pane.evaluate('routeOpsView.' + open_builder)
                        opened.wait()
                    observe_scene(window)
                    assert not add.isEnabled() and not tools.isEnabled(), open_builder
                    pane.evaluate('routeOpsView.openSearchSort()')
                    assert not pane.evaluate('routeOpsView.searchSortOpen')
                    with observed_signal(builder.closed) as closed:
                        pane.evaluate('routeOpsView.discardRouteBuilder()')
                        closed.wait()
                    observe_scene(window)
                    assert tools.isEnabled() and add.isEnabled()
                pane.evaluate('routeOpsView.openSearchSort()')
                assert pane.evaluate('routeOpsView.searchSortOpen')
            completed.append(True)
            print("HAPTIC_CHECKS_COMPLETED", os.environ["HAPTIC_CASE"], flush=True)
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            app.quit()
    when_native_ready(app, checks,
                      window_query=lambda: next((w for w in app.allWindows()
                                                 if w.property("leftPane") is not None), None),
                      on_failure=failures.append)
    return app
"""
    # This scenario seeds a Base accessory, not personal configured accessories.
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :]
    .replace(
        'with patch("PySide6.QtGui.QGuiApplication"',
        'with patch("pytrain.accessories.configured_accessory.ConfiguredAccessorySet.from_file", '
        "return_value=SimpleNamespace(configured_all=lambda: [])), "
        'patch("PySide6.QtGui.QGuiApplication"',
    )
    .replace(
        "assert result == 0",
        'assert result == 0\nassert completed == [True], "Haptic native checks did not complete"',
    )
)


@pytest.mark.qt_gui
@pytest.mark.parametrize("case", ["roster-mouse", "roster-touch", "route-edit", "availability"])
def test_roster_feedback_and_route_editor_button_availability(case):
    try:
        result = run_native_program(
            ROSTER_HAPTIC_CHILD, environment={"HAPTIC_CASE": case}, timeout=30, periodic_tracebacks=True
        )
    except subprocess.TimeoutExpired as error:
        _fail_roster_timeout(error)
    # The NoReturn watchdog reports the captured timeout before leaving this branch.
    # noinspection PyUnboundLocalVariable
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ReferenceError" not in result.stderr
    assert "Binding loop" not in result.stderr


@pytest.mark.qt_gui
def test_accessory_haptic_input_requires_an_actual_current_delegate_receipt():
    anchor = (
        "from tests.ui.native_deck_support import when_native_ready, wait_for_native_target as ready_accessory_target"
    )
    assert ROSTER_HAPTIC_CHILD.count(anchor) == 1
    source = ROSTER_HAPTIC_CHILD.replace(
        anchor,
        anchor
        + "\n"
        + r"""
_original_ready_accessory_target = ready_accessory_target
def withhold_accessory_target(window, resolve):
    observed = []
    def withheld():
        if resolve() is not None and not observed:
            observed.append(True)
            print("WITHHELD_REAL_ACCESSORY_DELEGATE", flush=True)
        return None
    return _original_ready_accessory_target(window, withheld)
ready_accessory_target = withhold_accessory_target
""",
    )
    try:
        result = run_native_program(
            source, environment={"HAPTIC_CASE": "roster-mouse"}, timeout=30, periodic_tracebacks=True
        )
    except subprocess.TimeoutExpired as error:
        _fail_roster_timeout(error)
    # The NoReturn watchdog reports the captured timeout before leaving this branch.
    # noinspection PyUnboundLocalVariable
    assert result.returncode == 1, result.stdout + result.stderr
    assert "WITHHELD_REAL_ACCESSORY_DELEGATE" in result.stdout
    assert "Native pointer target did not acquire positive visible hit geometry" in result.stderr
    assert "HAPTIC_CHECKS_COMPLETED" not in result.stdout


@pytest.mark.qt_gui
def test_accessory_haptic_sequence_rejects_noop_input_after_real_display_ready():
    anchor = "click=input_once, response=response)"
    assert ROSTER_HAPTIC_CHILD.count(anchor) == 1
    source = ROSTER_HAPTIC_CHILD.replace(
        anchor, "click=lambda row: print('WITHHELD_ACCESSORY_INPUT', flush=True), response=response)"
    )
    try:
        result = run_native_program(
            source, environment={"HAPTIC_CASE": "roster-mouse"}, timeout=30, periodic_tracebacks=True
        )
    except subprocess.TimeoutExpired as error:
        _fail_roster_timeout(error)
    # The NoReturn watchdog reports the captured timeout before leaving this branch.
    # noinspection PyUnboundLocalVariable
    assert result.returncode == 1, result.stdout + result.stderr
    assert "WITHHELD_ACCESSORY_INPUT" in result.stdout
    assert "The originating accessory roster must respond to this input" in result.stderr
    assert "HAPTIC_CHECKS_COMPLETED" not in result.stdout


def _fail_roster_timeout(error) -> NoReturn:
    def text(value):
        return value.decode(errors="replace") if isinstance(value, bytes) else value or ""

    pytest.fail(
        f"Haptic native watchdog expired after {error.timeout}s\n{text(error.stdout)}\n{text(error.stderr)}",
        pytrace=False,
    )


def test_roster_haptic_watchdog_preserves_partial_child_output(monkeypatch):
    def expire(*_args, **_kwargs):
        raise subprocess.TimeoutExpired("native child", 30, output=b"menu phase", stderr=b"native stack")

    monkeypatch.setattr(subprocess, "run", expire)
    with pytest.raises(pytest.fail.Exception, match="menu phase\n.*native stack"):
        test_roster_feedback_and_route_editor_button_availability("menu-options")


@pytest.mark.qt_gui
def test_roster_haptic_checks_cannot_be_skipped_by_a_successful_quit():
    source = ROSTER_HAPTIC_CHILD.replace("when_native_ready(app, checks,", "when_native_ready(app, lambda: app.quit(),")
    result = run_native_program(source, environment={"HAPTIC_CASE": "route-edit"}, timeout=30, periodic_tracebacks=True)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "Haptic native checks did not complete" in result.stderr
    assert "HAPTIC_CHECKS_COMPLETED" not in result.stdout


@pytest.fixture
def sequential_gesture(monkeypatch):
    """Execute the exact embedded helper against an event-delivery ledger."""
    from types import SimpleNamespace
    from unittest.mock import Mock

    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6 import QtCore, QtGui, QtQml, QtTest

    namespace = {"QPointF": QPointF, "Qt": Qt}
    exec(SEQUENTIAL_DOUBLE_TAP, namespace)
    ledger = SimpleNamespace(
        events=[],
        clocks=[],
        queued=[],
        receipts=[],
        current=True,
        pressed=False,
        fail=None,
        disconnect=False,
        restore=False,
        before=[],
    )
    timer = Mock()
    original_clock = object()
    timer.property.side_effect = lambda name: {"interval": 400, "running": False, "timeSource": original_clock}[name]

    def restore(name, value):
        ledger.restore = (name, value) == ("timeSource", original_clock)
        return True

    timer.setProperty.side_effect = restore
    signal = Mock()
    signal.connect.side_effect = lambda callback: ledger.receipts.append(callback)

    def disconnect(callback):
        ledger.disconnect = callback is ledger.receipts[0]
        return True

    signal.disconnect.side_effect = disconnect
    item = Mock()
    item.property.side_effect = lambda name: ledger.pressed if name == "pressed" else None
    window = Mock()
    window.mapToGlobal.side_effect = lambda point: QPoint(point)

    def deliver(pressed):
        ledger.events.append(pressed)
        ledger.pressed = pressed
        if ledger.fail is not None:
            raise ledger.fail
        if len(ledger.events) == 4:
            ledger.receipts[0]()

    def expression(_context, _timer, source):
        ledger.clocks.append(source)
        return SimpleNamespace(
            evaluate=lambda: None, hasError=lambda: False, error=lambda: SimpleNamespace(toString=lambda: "")
        )

    monkeypatch.setattr(QtQml, "QQmlExpression", expression)
    monkeypatch.setattr(QtQml.QQmlEngine, "contextForObject", lambda target: None)
    monkeypatch.setattr(QtCore.QTimer, "singleShot", lambda interval, callback: ledger.queued.append(callback))
    monkeypatch.setattr(QtGui, "QMouseEvent", lambda kind, *_args: kind)
    monkeypatch.setattr(
        QtCore.QCoreApplication, "sendEvent", lambda _window, kind: deliver(kind == QtCore.QEvent.Type.MouseButtonPress)
    )

    class Sequence:
        def __init__(self):
            self.pressed = False

        def press(self, *_args):
            self.pressed = True

        def release(self, *_args):
            self.pressed = False

        def commit(self, process_events):
            assert process_events is False
            deliver(self.pressed)

    def touch_event(_window, _device, auto_commit):
        assert auto_commit is False
        return Sequence()

    monkeypatch.setattr(QtTest.QTest, "touchEvent", touch_event)

    def run(*, touch=False):
        namespace["sequential_double_tap"](
            window,
            item,
            item,
            timer,
            signal,
            (QPointF(10, 20), QPointF(20, 20)),
            current=lambda: item if ledger.current else None,
            device=object() if touch else None,
            before_press=lambda: ledger.before.append(True),
        )

    return run, ledger, timer, signal


@pytest.mark.parametrize("touch", [False, True])
def test_sequential_double_gesture_delivers_four_events_without_pumping(sequential_gesture, touch):
    run, ledger, _timer, _signal = sequential_gesture
    run(touch=touch)
    assert ledger.events == [True, False, True, False]
    assert ledger.clocks == ["timeSource = () => 10000", "timeSource = () => 10100"]
    assert ledger.before == [True, True]
    assert ledger.disconnect and ledger.restore
    assert len(ledger.queued) == 1


@pytest.mark.parametrize("failure", [AssertionError("input failed"), KeyboardInterrupt(), SystemExit(7)])
def test_sequential_double_gesture_preserves_primary_and_attempts_both_cleanups(sequential_gesture, failure):
    from unittest.mock import Mock

    run, ledger, timer, signal = sequential_gesture
    ledger.fail = failure
    signal.disconnect = Mock(side_effect=RuntimeError("disconnect failed"))
    with pytest.raises(type(failure)) as caught:
        run()
    assert caught.value is failure
    timer.setProperty.assert_called_once()
    assert ledger.restore


@pytest.mark.parametrize("failure", [KeyboardInterrupt(), SystemExit(9)])
def test_sequential_double_gesture_cleanup_cancellation_wins_over_ordinary_error(sequential_gesture, failure):
    from unittest.mock import Mock

    run, _ledger, timer, signal = sequential_gesture
    signal.disconnect = Mock(side_effect=ValueError("disconnect failed"))
    timer.setProperty = Mock(side_effect=failure)
    with pytest.raises(type(failure)) as caught:
        run()
    assert caught.value is failure
    signal.disconnect.assert_called_once()
    timer.setProperty.assert_called_once()


def test_sequential_double_gesture_rejects_missing_current_target(sequential_gesture):
    run, ledger, _timer, signal = sequential_gesture
    ledger.current = False
    with pytest.raises(AssertionError, match="current target"):
        run()
    assert ledger.events == []
    signal.connect.assert_not_called()


def test_sequential_double_gesture_rejects_pumped_work(sequential_gesture, monkeypatch):
    from PySide6 import QtCore

    run, ledger, _timer, _signal = sequential_gesture
    monkeypatch.setattr(QtCore.QTimer, "singleShot", lambda _interval, callback: callback())
    with pytest.raises(AssertionError, match="event pump"):
        run()
    assert ledger.disconnect and ledger.restore


def test_sequential_double_gesture_rejects_missing_double_receipt(sequential_gesture):
    run, ledger, _timer, signal = sequential_gesture
    signal.connect.side_effect = lambda callback: ledger.receipts.append(lambda: None)
    with pytest.raises(AssertionError, match="Exactly one double"):
        run()
    assert ledger.restore


@pytest.mark.parametrize("property_name,value", [("interval", 401), ("running", True)])
def test_sequential_double_gesture_rejects_changed_policy_or_pending_tap(sequential_gesture, property_name, value):
    run, ledger, timer, signal = sequential_gesture
    original = timer.property.side_effect
    timer.property.side_effect = lambda name: value if name == property_name else original(name)
    with pytest.raises(AssertionError):
        run()
    assert ledger.events == []
    signal.connect.assert_not_called()


def test_sequential_double_gesture_rejects_duplicate_double_receipt(sequential_gesture):
    run, ledger, _timer, signal = sequential_gesture

    def connected(callback):
        ledger.receipts.append(lambda: (callback(), callback()))

    signal.connect.side_effect = connected
    with pytest.raises(AssertionError, match="Exactly one double"):
        run()
    assert ledger.restore


def test_sequential_double_gesture_restores_clock_when_queue_registration_fails(sequential_gesture, monkeypatch):
    from unittest.mock import Mock

    from PySide6 import QtCore

    run, ledger, _timer, _signal = sequential_gesture
    failure = ValueError("queue setup failed")
    monkeypatch.setattr(QtCore.QTimer, "singleShot", Mock(side_effect=failure))
    with pytest.raises(ValueError) as caught:
        run()
    assert caught.value is failure
    assert ledger.disconnect and ledger.restore


def test_sequential_double_gesture_rejects_target_replacement_between_releases(sequential_gesture):
    run, ledger, _timer, _signal = sequential_gesture

    class ReplacedEvents(list):
        def append(self, pressed):
            super().append(pressed)
            if len(self) == 2:
                ledger.current = False

    ledger.events = ReplacedEvents()
    with pytest.raises(AssertionError, match="target was replaced"):
        run()
    assert ledger.events == [True, False]
    assert ledger.disconnect and ledger.restore


@pytest.mark.parametrize("note_error", [RuntimeError("note failed"), KeyboardInterrupt(), SystemExit(8)])
def test_sequential_double_gesture_keeps_primary_when_secondary_note_fails(sequential_gesture, note_error, monkeypatch):
    from unittest.mock import Mock

    run, ledger, timer, signal = sequential_gesture
    primary = AssertionError("input failed")
    monkeypatch.setattr(primary, "add_note", Mock(side_effect=note_error))
    ledger.fail = primary
    signal.disconnect = Mock(side_effect=ValueError("disconnect failed"))
    with pytest.raises(AssertionError) as caught:
        run()
    assert caught.value is primary
    timer.setProperty.assert_called_once()
    assert ledger.restore


def test_sequential_double_gesture_requires_cleanup_acknowledgement(sequential_gesture):
    from unittest.mock import Mock

    run, ledger, _timer, signal = sequential_gesture
    signal.disconnect = Mock(return_value=False)
    with pytest.raises(AssertionError, match="cleanup was not acknowledged"):
        run()
    assert ledger.restore


@pytest.mark.parametrize("failure", [KeyboardInterrupt(), SystemExit(9)])
@pytest.mark.parametrize("stage", ["disconnect", "restore"])
def test_sequential_double_gesture_cleanup_cancellation_overrides_ordinary_primary(sequential_gesture, failure, stage):
    from unittest.mock import Mock

    run, ledger, timer, signal = sequential_gesture
    ledger.fail = AssertionError("ordinary input failure")
    if stage == "disconnect":
        # PyCharm does not expand both parametrized cleanup stages; this injection is intentional.
        # noinspection PyUnreachableCode
        signal.disconnect = Mock(side_effect=failure)
    else:
        timer.setProperty = Mock(side_effect=failure)
    with pytest.raises(type(failure)) as caught:
        run()
    assert caught.value is failure
    signal.disconnect.assert_called_once()
    timer.setProperty.assert_called_once()


@pytest.mark.parametrize("primary", [KeyboardInterrupt(), SystemExit(7)])
def test_sequential_double_gesture_active_cancellation_precedes_cleanup_cancellation(sequential_gesture, primary):
    from unittest.mock import Mock

    run, ledger, timer, signal = sequential_gesture
    ledger.fail = primary
    signal.disconnect = Mock(side_effect=KeyboardInterrupt("cleanup cancellation"))
    with pytest.raises(type(primary)) as caught:
        run()
    assert caught.value is primary
    signal.disconnect.assert_called_once()
    timer.setProperty.assert_called_once()
