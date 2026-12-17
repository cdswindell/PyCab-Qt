#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""On-screen actions acknowledge accepted pointer input across navigation and editors."""

import pytest

from tests.ui.native_deck_support import run_native_program

from tests.ui.native_view_timing import VIEW_SETUP


# The native scenario retains exact public Qt and QML identifiers.
# noinspection SpellCheckingInspection
WIDGET_COVERAGE = (
    VIEW_SETUP
    + r'''
import json
import os
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, Qt, QUrl, Slot, QEvent
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from tests.ui.native_deck_support import wait_for_native_target, wait_for_native_layout, wait_until

QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
app.styleHints().setMousePressAndHoldInterval(120)

class Feedback(QObject):
    def __init__(self):
        super().__init__()
        self.calls = 0

    @Slot()
    def press(self):
        self.calls += 1

feedback = Feedback()
engine = QQmlEngine()
engine.rootContext().setContextProperty("hapticFeedback", feedback)
profile = os.environ["COVERAGE_PROFILE"]
width, height = {"pi": (720, 1280), "deck": (639, 800), "pycab": (800, 1280)}[profile]
component = QQmlComponent(engine)
component.setData(r"""
import QtQuick
import QtQuick.Controls
import "."
ApplicationWindow {
    id: window
    visible: true
    property int actions: 0
    property bool backVisible: true
    CabButton {
        objectName: "add"; x: 20; y: 20; width: 140; height: 70; text: "Add…"
        onClicked: { window.actions++; visible = false }
    }
    CabButton {
        objectName: "back"; x: 180; y: 20; width: 140; height: 70; text: "Back"
        visible: window.backVisible
        onClicked: { window.actions++; window.backVisible = false }
    }
    Loader {
        id: lcsLoader; x: 340; y: 20
        sourceComponent: CabButton {
            objectName: "lcs"; width: 140; height: 70; text: "LCS…"
            onClicked: { window.actions++; lcsLoader.active = false }
        }
    }
    Loader {
        id: nativeLoader; x: 20; y: 110
        sourceComponent: Button {
            objectName: "native"; width: 140; height: 70; text: "Close"
            ButtonHaptics {}
            onClicked: { window.actions++; nativeLoader.active = false }
        }
    }
    FeedbackCheckBox {
        objectName: "checkbox"; x: 180; y: 110; width: 140; height: 70; text: "Option"
        onClicked: window.actions++
    }
    FeedbackComboBox {
        id: combo; objectName: "combo"; x: 340; y: 110; width: 200; height: 70
        model: ["Alpha", "Beta"]
        onActivated: window.actions++
    }
    QtObject {
        id: rowPreferences
        property string preferredSize: "small"
        property bool pending: false
        property string changeStatus: ""
        function requestPreferredSize(size, owner) { preferredSize = size }
    }
    RosterRowHeightControl {
        x: 20; y: 210; objectPrefix: "coverage"; preferences: rowPreferences
    }
    TextField { id: nativeEntry; x: 20; y: 280; width: 220; text: "ABC" }
    RosterBackspaceButton {
        objectName: "backspace"; x: 260; y: 280; width: 100; height: 70; field: nativeEntry
    }
    CabPageTab {
        objectName: "tab"; x: 380; y: 280; width: 160; height: 70; text: "Tab"
        onClicked: window.actions++
    }
    Rectangle {
        id: row; x: 20; y: 380; width: 220; height: 70
        ControlTapHandler { hapticsEnabled: true; acceptsTap: position => position.x < 100 }
        CabButton {
            objectName: "nested"; x: 110; width: 110; height: 70; text: "Nested"
            onClicked: window.actions++
        }
    }
    SearchKeyboard { id: keyboard }
    TmccKeypad { id: keypad; onSubmitted: { window.actions++; close() } }
}
""".encode(), QUrl.fromLocalFile(str(Path("src/pytrain_ui/qt/qml/CoverageProbe.qml").resolve())))
assert component.isReady(), [error.toString() for error in component.errors()]
window = component.create()
assert window is not None
window.setWidth(width)
window.setHeight(height)
wait_for_native_layout(window, lambda: [window.contentItem()])
device = QTest.createTouchDevice()

def value(expression, scope=None):
    target = window if scope is None else scope
    query = QQmlExpression(QQmlEngine.contextForObject(target), target, expression)
    result = query.evaluate()
    assert not query.hasError(), query.error().toString()
    return result[0] if isinstance(result, tuple) else result

def named(name):
    pending = [window.contentItem()]
    while pending:
        item = pending.pop()
        if item.objectName() == name and item.isVisible():
            return item
        pending.extend(item.childItems())
    raise AssertionError(name)

def point(item):
    target, _position = wait_for_native_target(window, lambda: item)
    return target.mapToScene(target.boundingRect().center()).toPoint()

class PointerEvents(QObject):
    def __init__(self):
        super().__init__(window)
        self.receipts = {}
    def eventFilter(self, watched, event):
        if watched is window:
            kind = event.type()
            self.receipts[kind] = self.receipts.get(kind, 0) + 1
        return False

pointer_events = PointerEvents()
window.installEventFilter(pointer_events)

def event(action, position, touch):
    mouse = {"press": QEvent.Type.MouseButtonPress, "move": QEvent.Type.MouseMove,
             "release": QEvent.Type.MouseButtonRelease}
    touches = {"press": QEvent.Type.TouchBegin, "move": QEvent.Type.TouchUpdate,
               "release": QEvent.Type.TouchEnd}
    kind = (touches if touch else mouse)[action]
    before = pointer_events.receipts.get(kind, 0)
    if touch:
        getattr(QTest.touchEvent(window, device), action)(0, position, window).commit()
    elif action == "move":
        QTest.mouseMove(window, position)
    else:
        getattr(QTest, "mouse" + action.title())(window, Qt.LeftButton, pos=position)
    wait_until(lambda: pointer_events.receipts.get(kind, 0) > before,
               "This pointer operation must reach its actual window")

def popup_phase(resolve_popup, phase, action):
    owner = resolve_popup()
    assert owner is not None
    signal = getattr(owner, phase)
    receipts, issued = [], [False]
    def observed():
        if issued[0]:
            receipts.append(True)
    signal.connect(observed)
    try:
        issued[0] = True
        action()
        wait_until(lambda: bool(receipts) and resolve_popup() is owner,
                   "This current popup must report its " + phase + " phase")
    except BaseException as primary:
        try:
            assert signal.disconnect(observed) is not False
        except BaseException as cleanup:
            primary.add_note("Haptic popup cleanup failed: " + type(cleanup).__name__)
        raise
    else:
        assert signal.disconnect(observed) is not False

def popup_key(popup, label):
    source = (
        "(function visit(item){if(item.text===" + json.dumps(label)
        + " && item.clicked!==undefined && item.visible)return item;"
        "for(var i=0;i<item.children.length;i++){var found=visit(item.children[i]);"
        "if(found)return found;}return null;})(" + popup + ".contentItem)"
    )
    item = wait_for_native_target(window, lambda: value(source))[0]
    return point(item)

# Accepted navigation must acknowledge before hiding or destroying its source.
for touch, name in ((False, "add"), (True, "lcs"), (True, "back")):
    position = point(named(name))
    before = feedback.calls
    event("press", position, touch)
    assert feedback.calls == before + 1, (name, profile)
    event("release", position, touch)
    assert feedback.calls == before + 1
position = point(named("native"))
before = feedback.calls
event("press", position, False)
assert feedback.calls == before
event("release", position, False)
assert feedback.calls == before + 1, "A native accepted action must survive its source being destroyed"

for touch in (False, True):
    check = named("checkbox")
    position = point(check)
    before = feedback.calls
    event("press", position, touch)
    assert feedback.calls == before
    event("release", position, touch)
    assert feedback.calls == before + 1
    check.setEnabled(False)
    event("press", position, touch)
    event("release", position, touch)
    assert feedback.calls == before + 1
    check.setEnabled(True)
    before = feedback.calls
    event("press", position, touch)
    outside = position + QPoint(180, 0)
    event("move", outside, touch)
    event("release", outside, touch)
    assert feedback.calls == before, "Canceled native clicks must not pulse"

# Both default and custom ComboBox delegates keep one pulse for opening and one for selection.
for name in ("combo", "coverageRowHeightPicker"):
    picker = named(name)
    position = point(picker)
    before = feedback.calls
    popup_phase(lambda: value("popup", picker), "opened",
                lambda: (event("press", position, False), event("release", position, False)))
    assert feedback.calls == before + 1, (name, "open", profile)
    assert value("popup.visible", picker)
    option = wait_for_native_target(window, lambda: value("popup.contentItem.itemAtIndex(1)", picker))[0]
    position = point(option)
    popup_phase(lambda: value("popup", picker), "closed",
                lambda: (event("press", position, True), event("release", position, True)))
    assert picker.property("currentIndex") == 1
    assert feedback.calls == before + 2, (name, "selection", profile, before, feedback.calls)

# Observing a native tab must not add a hold action or suppress its normal release click.
tab = named("tab")
position = point(tab)
before, actions = feedback.calls, window.property("actions")
haptics = [child for child in tab.children() if child.metaObject().className().startswith("ButtonHaptics")]
assert len(haptics) == 1 and haptics[0].property("holdEnabled") is False
assert value("heldAction.target === null", haptics[0]) is True
event("press", position, False)
event_fence()
assert feedback.calls == before
event("release", position, False)
assert feedback.calls == before + 1 and window.property("actions") == actions + 1

position = point(named("backspace"))
before = feedback.calls
with observed_signal(named("backspace").pressAndHold) as held:
    event("press", position, True)
    held.wait()
assert value("nativeEntry.text") == ""
assert feedback.calls == before + 1
event("release", position, True)
assert feedback.calls == before + 1

position = point(named("nested"))
before = feedback.calls
event("press", position, True)
event("release", position, True)
assert feedback.calls == before + 1, "A nested key must not also acknowledge through its row"

for popup, opening, key in (
    ("keyboard", "keyboard.openWithText('')", "a"),
    ("keypad", "keypad.openFor('')", "4"),
):
    for touch in (False, True):
        popup_phase(lambda: value(popup), "opened", lambda: value(opening))
        position = popup_key(popup, key)
        before = feedback.calls
        event("press", position, touch)
        assert feedback.calls == before
        event("release", position, touch)
        assert feedback.calls == before + 1, (popup, touch, profile)
        assert value(popup + ".entryText") == key
        position = popup_key(popup, "×")
        before = feedback.calls
        popup_phase(lambda: value(popup), "closed",
                    lambda: (event("press", position, touch), event("release", position, touch)))
        assert not value(popup + ".visible")
        assert feedback.calls == before + 1, (popup, "close", profile)
before = feedback.calls
tab.forceActiveFocus()
QTest.keyClick(window, Qt.Key_Space)
tab.clicked.emit()
value("combo.popup.open();combo.popup.close()")
wait_for_native_layout(window, lambda: [window.contentItem()])
assert feedback.calls == before, "Keyboard and programmatic actions must remain silent"
window.close()
print("HAPTIC_COVERAGE_OK", profile)
'''
)


# This real application scenario uses public controls and an output-only fake.
# noinspection SpellCheckingInspection
ROSTER_COVERAGE = r"""
from unittest.mock import patch

from PySide6.QtCore import QPointF, QSettings, QTemporaryDir, Qt
from PySide6.QtQml import QQmlEngine
from PySide6.QtTest import QTest
from pytrain_ui.qt import haptics as haptics_module
from tests.ui.native_deck_support import populate_deck_store, run_deck_checks, wait_for_native_target, wait_until
from shiboken6 import isValid

class Output:
    available = True

    def __init__(self):
        self.calls = 0
        self.callback = None

    def press(self):
        self.calls += 1

    def close(self):
        pass

    def set_availability_callback(self, callback):
        self.callback = callback

    def set_available(self, available):
        self.available = available
        if self.callback:
            self.callback()

output = Output()
feedback_clock = [0.0]
temporary = QTemporaryDir()
settings = QSettings(temporary.path() + "/feedback.ini", QSettings.Format.IniFormat)
original_feedback = haptics_module.HapticFeedback

def create_feedback(*args, **kwargs):
    kwargs.update(headless=False, output_factory=lambda: output, clock=lambda: feedback_clock[0])
    return original_feedback(settings, *args, **kwargs)

def descendants(item):
    yield item
    for child in item.childItems():
        yield from descendants(child)

def checks(_app, window, deck):
    pane = deck.left
    pane.workspace.setProperty("deckPane", False)
    feedback = QQmlEngine.contextForObject(window).contextProperty("hapticFeedback")

    def find(predicate, owner=None):
        def resolve():
            if pane.workspace.property("activeScope") != "ACCESSORY":
                return None
            roots = [pane.workspace]
            popup = pane.evaluate("window.controllerLcs")
            if popup is not None and popup.property("visible"):
                content = popup.property("contentItem")
                if content is not None:
                    roots.append(content)
            if owner is not None:
                if not any(item is owner for root in roots for item in descendants(root)):
                    return None
                roots = [owner]
            return next((item for root in roots for item in descendants(root)
                         if item.isVisible() and predicate(item)), None)
        return wait_for_native_target(window, resolve)[0]

    def tap(item, expected=1):
        target = wait_for_native_target(window, lambda: item)[0]
        position = target.mapToScene(QPointF(target.width()/2, target.height()/2)).toPoint()
        target_name = target.objectName()
        before = output.calls
        clicked, destroyed, input_started = [], [], [False]
        def accepted():
            if input_started[0]:
                clicked.append(True)
        def retired():
            destroyed.append(True)
        target.clicked.connect(accepted)
        target.destroyed.connect(retired)
        def disconnect():
            if not isValid(target):
                assert destroyed, "A retired input source must have its actual destruction receipt"
                return
            errors = []
            for signal, callback in ((target.clicked, accepted), (target.destroyed, retired)):
                try:
                    assert signal.disconnect(callback) is not False, "The source observation must disconnect"
                except BaseException as error:
                    errors.append(error)
            if errors:
                raise errors[0]
        try:
            feedback_clock[0] += original_feedback.MIN_PRESS_INTERVAL + 0.001
            input_started[0] = True
            QTest.mouseClick(window, Qt.LeftButton, pos=position)
            wait_until(lambda: len(clicked) == 1, "This originating control must accept its one native click")
            assert output.calls == before + expected, (target_name, before, output.calls, expected)
        except BaseException as primary:
            try:
                disconnect()
            except BaseException as cleanup:
                primary.add_note("Haptic source cleanup failed: " + type(cleanup).__name__)
            raise
        else:
            disconnect()

    def show_roster():
        pane.evaluate('window.changeScope("ACCESSORY",false);'
                      'window.accessoryOperatingVisible=false;window.stateInfoVisible=false')
        wait_until(lambda: pane.workspace.property("activeScope") == "ACCESSORY"
                   and not pane.workspace.property("accessoryOperatingVisible")
                   and not pane.workspace.property("stateInfoVisible")
                   and pane.evaluate("window.controllerRoster") is not None,
                   "The originating pane must acknowledge its accessory catalog")

    def set_available(available):
        before = feedback.available
        reports, issued = [], [False]
        def reported():
            if issued[0]:
                reports.append(feedback.available)
        feedback.availabilityChanged.connect(reported)
        try:
            issued[0] = True
            output.set_available(available)
            if before != available:
                wait_until(lambda: available in reports,
                           "The current feedback owner must publish its requested availability")
            assert feedback.available == available
        except BaseException as primary:
            try:
                assert feedback.availabilityChanged.disconnect(reported) is not False
            except BaseException as cleanup:
                primary.add_note("Haptic availability cleanup failed: " + type(cleanup).__name__)
            raise
        else:
            assert feedback.availabilityChanged.disconnect(reported) is not False

    for profile, width, height in (("pi",720,1280),("deck",639,800),("pycab",800,1280)):
        pane.workspace.setProperty("previewProfile", profile)
        pane.workspace.setProperty("previewWidth", width)
        pane.workspace.setProperty("previewHeight", height)
        show_roster()
        tap(find(lambda item: item.property("text") == "Add…" and item.property("enabled")))
        tap(find(lambda item: item.objectName() == "closeStateInfoButton"))
        tap(find(lambda item: item.objectName() == "accessoryLcsButton"))
        footer = find(lambda item: item.objectName() == "lcsConfigurationFooter")
        tap(find(lambda item: item.property("text") == "My Modules", footer))
        tap(find(lambda item: item.property("text") == "Back", footer))
        tap(find(lambda item: item.property("text") == "Cancel", footer))
        assert not footer.isVisible()
        feedback.setEnabled(False)
        show_roster()
        tap(find(lambda item: item.objectName() == "accessoryLcsButton"), expected=0)
        footer = find(lambda item: item.objectName() == "lcsConfigurationFooter")
        tap(find(lambda item: item.property("text") == "Cancel", footer), expected=0)
        feedback.setEnabled(True)
        set_available(False)
        assert not feedback.available
        show_roster()
        tap(find(lambda item: item.objectName() == "accessoryLcsButton"), expected=0)
        footer = find(lambda item: item.objectName() == "lcsConfigurationFooter")
        tap(find(lambda item: item.property("text") == "Cancel", footer), expected=0)
        set_available(True)
        assert feedback.available

populate_deck_store()
with patch.object(haptics_module, "HapticFeedback", side_effect=create_feedback):
    run_deck_checks(checks)
print("ROSTER_HAPTIC_COVERAGE_OK")
"""


# Exact application profile identifiers are part of the native API.
# noinspection SpellCheckingInspection
@pytest.mark.qt_gui
@pytest.mark.parametrize("profile", ["pi", "deck", "pycab"])
def test_all_button_families_acknowledge_only_accepted_pointer_actions(profile: str) -> None:
    pytest.importorskip("PySide6")
    result = run_native_program(WIDGET_COVERAGE, environment={"COVERAGE_PROFILE": profile}, timeout=25)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "HAPTIC_COVERAGE_OK " + profile in result.stdout
    assert "TypeError:" not in result.stderr
    assert "ReferenceError:" not in result.stderr
    assert "Binding loop" not in result.stderr


@pytest.mark.qt_gui
def test_real_roster_add_lcs_and_back_respect_feedback_settings_and_support() -> None:
    pytest.importorskip("PySide6")
    result = run_native_program(ROSTER_COVERAGE, timeout=40)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ROSTER_HAPTIC_COVERAGE_OK" in result.stdout
    assert "TypeError:" not in result.stderr
    assert "ReferenceError:" not in result.stderr
