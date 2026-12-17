#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Dialog action skins share feedback without changing their native button contracts."""

import importlib.util
import os
from pathlib import Path
import subprocess
import sys

import pytest

from tests.ui.periodic_tracebacks import traceback_program

from tests.ui.native_view_timing import VIEW_SETUP


# The native scenario uses exact Qt API names and existing QML component identifiers.
# noinspection SpellCheckingInspection
ACTION_SKINS_CHILD = (
    VIEW_SETUP
    + r'''
import json
import sys
import faulthandler
from time import monotonic as diagnostic_clock

diagnostic_started = diagnostic_clock()

def phase(name, *details):
    print("NATIVE_PHASE", round(diagnostic_clock() - diagnostic_started, 3), name, *details,
          file=sys.stderr, flush=True)

faulthandler.enable()
phase("child-enter")
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, Qt, QUrl, Slot
from PySide6.QtGui import QGuiApplication, QInputDevice
from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

phase("qt-imports-complete")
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
profile = sys.argv[2]
width, height = {"pi": (720, 1280), "deck": (639, 800), "pycab": (800, 1280)}[profile]
source = r"""
import QtQuick
import QtQuick.Controls
import "."
ApplicationWindow {
    id: window
    visible: true
    property int actions: 0
    property int submissions: 0
    property int underlyingClicks: 0
    property int scrollActions: 0
    MouseArea { anchors.fill: parent; onClicked: window.underlyingClicks++ }
    StateValueDialog.EditorButton {
        objectName: "state"; x: 20; y: 20; width: 240; height: 72; text: "Set"
        onClicked: window.actions++
    }
    SpeedLimitDialog.EditorButton {
        objectName: "speed"; x: 20; y: 120; width: 240; height: 72; text: "Limit"
        onClicked: window.actions++
    }
    StateInfoView.InfoButton {
        objectName: "info"; x: 20; y: 220; width: 240; height: 72; text: "Info"; font.pixelSize: 20
        onClicked: window.actions++
    }
    CabDialogPanel.DialogButton {
        objectName: "dialog"; x: 20; y: 320; width: 240; height: 72; text: "Actions"; navigates: true
        onClicked: window.actions++
    }
    BellHornPopup.OptionButton {
        objectName: "bell"; x: 20; y: 420; width: 240; height: 72; text: "Bell"
        buttonHeight: 72; faceWidth: 240
        onClicked: window.actions++
    }
    TmccKeypad.KeyButton {
        objectName: "tmcc"; x: 20; y: 520; width: 240; height: 72; text: "1"; beveled: true
        onClicked: window.actions++
    }
    SearchKeyboard.KeyboardKey {
        objectName: "search"; x: 20; y: 620; width: 240; height: 72; text: "Search"
        onClicked: window.actions++
    }
    Flickable {
        id: scroller; objectName: "scroller"
        x: 300; y: 20; width: parent.width - 320; height: 320
        contentHeight: 900; clip: true
        CabDialogPanel.DialogButton {
            objectName: "scrollAction"; x: 10; y: 120; width: scroller.width - 20; height: 90
            text: "Scroll action"; onClicked: window.scrollActions++
        }
    }
    StateValueDialog { id: stateEditor; onValueSubmitted: window.submissions++ }
    SpeedLimitDialog { id: speedEditor; onLimitSubmitted: window.submissions++ }
    TmccKeypad { id: addressEditor; onSubmitted: window.submissions++ }
    SearchKeyboard { id: searchEditor }
}
"""
component = QQmlComponent(engine)
phase('qml-load-enter')
component.setData(source.encode(), QUrl.fromLocalFile(str(Path(sys.argv[1]) / "ActionSkinProbe.qml")))
assert component.status() == QQmlComponent.Ready, [error.toString() for error in component.errors()]
phase('root-create-enter')
window = component.create()
assert isinstance(window, QQuickWindow)
window.setWidth(width)
window.setHeight(height)
phase('initial-paint-wait')
observe_scene(window)
device = QTest.createTouchDevice(QInputDevice.DeviceType.TouchScreen)

def value(expression):
    query = QQmlExpression(QQmlEngine.contextForObject(window), window, expression)
    result = query.evaluate()
    assert not query.hasError(), query.error().toString()
    return result[0] if isinstance(result, tuple) else result

def center(control):
    return control.mapToScene(control.boundingRect().center()).toPoint()

def press(position, touch):
    if touch:
        QTest.touchEvent(window, device).press(0, position, window).commit()
    else:
        QTest.mousePress(window, Qt.LeftButton, pos=position)
    observe_scene(window)

def release(position, touch):
    if touch:
        QTest.touchEvent(window, device).release(0, position, window).commit()
    else:
        QTest.mouseRelease(window, Qt.LeftButton, pos=position)
    observe_scene(window)

def move(position, touch):
    if touch:
        QTest.touchEvent(window, device).move(0, position, window).commit()
    else:
        QTest.mouseMove(window, position)
    observe_scene(window)

def find(editor, label):
    return (
        "(function visit(item){if(item.text===" + json.dumps(label)
        + " && item.clicked!==undefined && item.visible)return item;"
        "for(var i=0;i<item.children.length;i++){var found=visit(item.children[i]);"
        "if(found)return found;}return null;})(" + editor + ".contentItem)"
    )

def expression_center(expression):
    coordinates = json.loads(value(
        "(function(){var item=" + expression
        + ";var p=item.mapToItem(null,item.width/2,item.height/2);"
        "return JSON.stringify([p.x,p.y]);})()"
    ))
    return QPoint(round(coordinates[0]), round(coordinates[1]))

names = ("state", "speed", "info", "dialog", "bell", "tmcc", "search")
expected_fonts = (24, 22, 20, 24, 24, 28, 22)
phase('button-checks-enter')
for name, font_size in zip(names, expected_fonts):
    phase("button", name)
    control = window.findChild(QObject, name)
    assert control is not None
    assert control.width() == 240 and control.height() == 72
    assert control.property("font").pixelSize() == font_size
    assert control.property("font").bold()
    assert control.property("leftPadding") == (12 if name == "dialog" else 8)
    assert control.property("rightPadding") == (36 if name == "dialog" else 8)
    expected_top = 15.2 if name == "tmcc" else 10 if name == "dialog" else 6
    expected_bottom = 28.16 if name == "tmcc" else 10 if name == "dialog" else 6
    assert abs(control.property("topPadding") - expected_top) < 0.01
    assert abs(control.property("bottomPadding") - expected_bottom) < 0.01
    expected_focus = Qt.NoFocus if name in ("state", "speed", "tmcc", "search") else (
        Qt.TabFocus if sys.platform == "darwin" else Qt.StrongFocus
    )
    assert control.property("focusPolicy") == expected_focus
    position = center(control)
    for touch in (False, True):
        before_actions, before_feedback = window.property("actions"), feedback.calls
        before_underlying = window.property("underlyingClicks")
        press(position, touch)
        assert control.property("down"), (name, touch)
        assert window.property("actions") == before_actions, (name, "activated before release")
        assert feedback.calls == before_feedback, (name, "Feedback must await accepted release", touch)
        release(position, touch)
        assert not control.property("down")
        assert window.property("actions") == before_actions + 1, (name, touch)
        assert feedback.calls == before_feedback + 1
        assert window.property("underlyingClicks") == before_underlying
        control.setEnabled(False)
        press(position, touch)
        release(position, touch)
        assert window.property("actions") == before_actions + 1
        assert feedback.calls == before_feedback + 1
        control.setEnabled(True)

# Preserve native in-key movement, outside cancellation, and re-entry semantics.
control = window.findChild(QObject, "info")
position = center(control)
inside = position + QPoint(70, 0)
outside = position + QPoint(160, 0)
for touch in (False, True):
    for destination, reenter, expected in ((inside, False, 1), (outside, False, 0), (outside, True, 1)):
        before_actions, before_feedback = window.property("actions"), feedback.calls
        press(position, touch)
        move(destination, touch)
        assert control.property("down") == (destination == inside)
        if reenter:
            move(position, touch)
            assert control.property("down")
        release(position if reenter else destination, touch)
        assert window.property("actions") == before_actions + expected, (destination, reenter, touch)
        assert feedback.calls == before_feedback + expected
control.forceActiveFocus()
before_feedback = feedback.calls
before_actions = window.property("actions")
QTest.keyPress(window, Qt.Key_Space)
assert control.property("down")
assert window.property("actions") == before_actions
QTest.keyRelease(window, Qt.Key_Space)
assert window.property("actions") == before_actions + 1
for key in (Qt.Key_Return, Qt.Key_Enter):
    QTest.keyClick(window, key)
assert window.property("actions") == before_actions + 1
assert feedback.calls == before_feedback, "Keyboard activation must not request pointer feedback"

# A drag that scrolls a command panel must not deliver the covered action.
phase('scroll-checks-enter')
scroll_control = window.findChild(QObject, "scrollAction")
scroller = window.findChild(QObject, "scroller")
position = center(scroll_control)
with observed_signal(scroller.movementEnded) as movement_finished:
    with controlled_timers(button_timers(scroll_control)):
        press(position, True)
        for offset in range(15, 151, 15):
            QTest.touchEvent(window, device).move(0, position - QPoint(0, offset), window).commit()
            observe_scene(window)
        release(position - QPoint(0, 150), True)
    if scroller.property("moving") or movement_finished.events:
        movement_finished.wait()
retire_button(scroll_control)
assert scroller.property("contentY") > 0
assert window.property("scrollActions") == 0

# Real popup actions wait for release, deliver one request, and never fall through.
window.setProperty("underlyingClicks", 0)
phase('popup-checks-enter')
for editor, opening in (
    ("stateEditor", "stateEditor.openFor('Brake',true,4,'ENGINE 31',5)"),
    ("speedEditor", "speedEditor.openFor(10,199,'ENGINE 31')"),
):
    popup_transition(window, value(editor), lambda: value(opening), opening=True)
    position = expression_center(find(editor, "Set"))
    before_submissions, before_feedback = window.property("submissions"), feedback.calls
    press(position, False)
    assert value(editor + ".visible")
    assert window.property("submissions") == before_submissions
    with observed_signal(value(editor).closed) as closed:
        release(position, False)
        closed.wait()
    assert not value(editor + ".visible")
    assert window.property("submissions") == before_submissions + 1
    assert feedback.calls == before_feedback + 1
    assert window.property("underlyingClicks") == 0

# Backspace holds clear their text once, preserve field focus, and suppress a release edit.
phase('hold-checks-enter')
for editor, opening, initial in (
    ("addressEditor", "addressEditor.openFor('42')", "42"),
    ("searchEditor", "searchEditor.openWithText('Freight')", "Freight"),
):
    for touch in (False, True):
        popup_transition(window, value(editor), lambda: value(opening), opening=True)
        assert value(editor + ".entryText") == initial
        position = expression_center(find(editor, "⌫"))
        before_feedback = feedback.calls
        with observed_signal(value(find(editor, "⌫")).gestureHeld) as held:
            press(position, touch)
            held.wait()
        assert value(editor + ".entryText") == "", (editor, touch)
        release(position, touch)
        assert value(editor + ".entryText") == ""
        assert feedback.calls == before_feedback + 1
        assert value(editor + ".visible")
        QTest.keyClick(window, Qt.Key_7)
        assert value(editor + ".entryText") == "7", "Touch keys must leave the entry focused"
        value(editor + ".close()")
        observe_scene(window)

assert window.property("underlyingClicks") == 0
phase('window-close-enter')
window.close()
phase("window-close-return")
print("ACTION_SKINS_OK", profile)
phase("python-tail")
'''
)


# Exact production profile keys intentionally retain their API spelling.
# noinspection SpellCheckingInspection
@pytest.mark.skipif(importlib.util.find_spec("PySide6") is None, reason="Install the qt-gui extra to test action skins")
@pytest.mark.parametrize("profile", ["pi", "deck", "pycab"])
@pytest.mark.qt_gui
@pytest.mark.qt_smoke
def test_action_skins_preserve_native_input_and_request_feedback(profile: str) -> None:
    qml_directory = Path(__file__).resolve().parents[2] / "src" / "pytrain_ui" / "qt" / "qml"
    environment = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software")
    try:
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                traceback_program(ACTION_SKINS_CHILD, interval=15, repeat=True),
                str(qml_directory),
                profile,
            ],
            env=environment,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        output = error.stdout or b""
        diagnostic = error.stderr or b""
        if isinstance(output, bytes):
            output = output.decode(errors="replace")
        if isinstance(diagnostic, bytes):
            diagnostic = diagnostic.decode(errors="replace")
        pytest.fail(f"Native child watchdog expired after {error.timeout}s\n{output}\n{diagnostic}", pytrace=False)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ACTION_SKINS_OK " + profile in result.stdout


def test_native_watchdog_keeps_partial_phase_and_stack_output(monkeypatch):
    def expired(*_args, **_kwargs):
        raise subprocess.TimeoutExpired("native child", 20, output=b"last phase", stderr=b"native stack")

    monkeypatch.setattr("subprocess.run", expired)
    with pytest.raises(pytest.fail.Exception) as failure:
        test_action_skins_preserve_native_input_and_request_feedback("pi")
    message = str(failure.value)
    assert "watchdog expired after 20s" in message
    assert "last phase" in message
    assert "native stack" in message
