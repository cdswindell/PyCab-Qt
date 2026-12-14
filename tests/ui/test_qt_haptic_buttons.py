"""Native pointer feedback preserves shared button gestures and physical input."""

import os
from pathlib import Path
import subprocess
import sys
from typing import NoReturn

import pytest

from tests.ui.test_qt_deck import DECK_CHILD
from tests.ui.native_deck_support import run_native_program


# Public QML and Qt API names retain their framework spelling inside the scenario.
# noinspection SpellCheckingInspection
HAPTIC_BUTTON_CHILD = r'''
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


# These real roster components retain their Qt API and command names.
# noinspection SpellCheckingInspection
ROSTER_HAPTIC_CHILD = (
    DECK_CHILD[: DECK_CHILD.index("def factory(argv):")]
    + r"""
import os
import faulthandler
faulthandler.enable()
faulthandler.dump_traceback_later(5, repeat=True)
from tests.ui.native_deck_support import when_native_ready, wait_for_native_target as ready_accessory_target
from tests.ui.accessory_haptic_sequence import accessory_haptic_sequence, AccessoryResponseReceipt
import json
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
temporary = QTemporaryDir()
settings = QSettings(temporary.path() + '/haptics.ini', QSettings.Format.IniFormat)
def create_feedback(*args, **kwargs):
    kwargs.update(headless=False, output_factory=lambda: output)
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
            def visible_named(name):
                def find():
                    return next((item for item in descendants(pane.workspace)
                                 if item.isVisible() and item.objectName() == name), None)
                # Model rows are delivered asynchronously after changing roster scope.
                wait_until(lambda: find() is not None, "The requested roster control must become visible: " + name)
                return find()
            touch = os.environ['HAPTIC_CASE'] == 'roster-touch'
            device = QTest.createTouchDevice()
            def tap(item):
                position = item.mapToScene(QPointF(24, item.height()/2)).toPoint()
                if touch:
                    QTest.touchEvent(window,device).press(0,position,window).commit()
                    QTest.touchEvent(window,device).release(0,position,window).commit()
                else:
                    QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, position)
                QTest.qWait(65)
            def accessory_row_target():
                workspace = pane.workspace
                if workspace.property('activeScope') != 'ACCESSORY' or workspace.property('accessoryOperatingVisible'):
                    return None
                view = workspace.findChild(QObject, 'accessoryRoster')
                if view is None or not view.isVisible():
                    return None
                keys = {row['key'] for row in pane.controllers['accessoryCatalogController'].rows}
                names = {'accessoryRosterRow-' + key for key in keys}
                return next((item for item in descendants(view)
                             if item.isVisible() and item.objectName() in names), None)
            def current_accessory_row():
                row, _point = ready_accessory_target(window, accessory_row_target)
                assert row is accessory_row_target(), "Native readiness substituted a stale or other-pane accessory row"
                return row
            def scope(name):
                pane.evaluate('window.changeScope("' + name + '",false); window.engineCatalogVisible=true')
                QTest.qWait(150)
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
                        with patch.object(controller,method) as action:
                            tap(row)
                            tap(row)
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
                for profile, width, height in (('pi',720,1280),('pycab',800,1280),('deck',639,800)):
                    pane.workspace.setProperty('deckPane',False)
                    pane.workspace.setProperty('previewWidth',width)
                    pane.workspace.setProperty('previewHeight',height)
                    pane.workspace.setProperty('previewProfile',profile)
                    pane.evaluate('window.manageVisible=true')
                    feedback.setEnabled(True)
                    output.set_available(True)
                    QTest.qWait(80)
                    heading = visible_named('managePyTrainFeedbackSection')
                    toggle = visible_named('buttonHapticsSetting')
                    scroll = visible_named('managePyTrainScroll')
                    flickable = scroll.property('contentItem')

                    def tap_setting():
                        center = toggle.mapToItem(flickable,QPointF(0,toggle.height()/2)).y()
                        target = float(flickable.property('contentY')) + center - flickable.height()/2
                        maximum = max(0,float(flickable.property('contentHeight'))-flickable.height())
                        flickable.setProperty('contentY',max(0,min(maximum,target)))
                        QTest.qWait(30)
                        tap(toggle)

                    assert feedback.available and toggle.property('selected'), profile
                    tap_setting()
                    assert not feedback.enabled and not toggle.property('selected'), profile
                    assert toggle.isVisible() and toggle.isEnabled(), profile
                    assert not settings.value('cab/button_haptics',type=bool), profile
                    output.set_available(False)
                    QTest.qWait(20)
                    assert not heading.isVisible() and not toggle.isVisible(), profile
                    assert not feedback.enabled, profile
                    output.set_available(True)
                    QTest.qWait(20)
                    assert heading.isVisible() and toggle.isVisible() and toggle.isEnabled(), profile
                    assert not toggle.property('selected'), profile
                    tap_setting()
                    assert feedback.enabled and toggle.property('selected'), profile
                    assert settings.value('cab/button_haptics',type=bool), profile
                    output.set_available(False)
                    QTest.qWait(20)
                    assert not heading.isVisible() and not toggle.isVisible(), profile
                    assert feedback.enabled, profile
                    output.set_available(True)
                    QTest.qWait(20)
                    assert heading.isVisible() and toggle.isVisible() and toggle.property('selected'), profile
                    pane.evaluate('window.manageVisible=false')
            else:
                scope('ROUTE')
                tools = visible_named('deckRouteRosterSearchSortKey')
                add = visible_named('rosterAddButton')
                assert tools.isEnabled() and add.isEnabled()
                for open_builder in ('openAddRoute()', 'editRoute(12)'):
                    pane.evaluate('routeOpsView.' + open_builder)
                    QTest.qWait(80)
                    assert not add.isEnabled() and not tools.isEnabled(), open_builder
                    pane.evaluate('routeOpsView.openSearchSort()')
                    assert not pane.evaluate('routeOpsView.searchSortOpen')
                    pane.evaluate('routeOpsView.discardRouteBuilder()')
                    QTest.qWait(80)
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
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :].replace(
        "assert result == 0",
        'assert result == 0\nassert completed == [True], "Haptic native checks did not complete"',
    )
)


# Phase reporting is opt-in and never reads an event, receiver, or Qt property.
# The original profile keys and Qt input APIs are exact source seams.
# noinspection SpellCheckingInspection
def haptic_crash_diagnostic_source(source):
    prefix = """import os as _native_os
import time as _native_time
import threading as _native_threading
_native_started = _native_time.monotonic()
_native_actions = 0
def native_phase(value):
    try:
        _line = ("HAPTIC_NATIVE_PHASE " + str(_native_time.monotonic() - _native_started)
                 + " " + str(_native_threading.get_ident()) + " " + value + "\\n")
        _native_os.write(2, _line.encode())
    except BaseException:
        pass
native_phase("child-bootstrap")
"""
    replacements = (
        (
            "    app = QGuiApplication(argv)",
            """    native_phase("application-construction-entry")
    app = QGuiApplication(argv)
    native_phase("application-construction-return")
    _native_exec = QGuiApplication.exec
    def diagnostic_exec():
        native_phase("selected-exec-entry")
        try:
            return _native_exec()
        finally:
            native_phase("selected-exec-return")
    app.exec = diagnostic_exec""",
        ),
        ("    def checks():", '    def checks():\n        native_phase("checks-entry")'),
        (
            "            def scope(name):",
            '            def scope(name):\n                native_phase("scope-entry:" + name)',
        ),
        (
            "                QTest.qWait(150)",
            '                QTest.qWait(150)\n                native_phase("scope-return:" + name)',
        ),
        (
            "            def tap(item):",
            """            def tap(item):
                global _native_actions
                _native_actions += 1
                native_phase("tap-entry:" + str(_native_actions))""",
        ),
        (
            "                QTest.qWait(65)",
            '                QTest.qWait(65)\n                native_phase("tap-return:" + str(_native_actions))',
        ),
        (
            (
                "            if os.environ['HAPTIC_CASE'].startswith('roster-'):\n"
                "                for profile, width, height in (('pi',720,1280),('pycab',800,1280),('deck',639,800)):"
            ),
            (
                "            if os.environ['HAPTIC_CASE'].startswith('roster-'):\n"
                "                for profile, width, height in (('pi',720,1280),('pycab',800,1280),('deck',639,800)):\n"
                '                    native_phase("profile-entry:" + profile)'
            ),
        ),
        (
            "            completed.append(True)",
            '            completed.append(True)\n            native_phase("checks-body-complete")',
        ),
        (
            "            app.quit()",
            '            native_phase("quit-entry")\n            app.quit()\n            native_phase("quit-return")',
        ),
        (
            "    result = run_deck(CommandScope.ENGINE, 1, [], full_screen=False)",
            (
                '    native_phase("run-deck-entry")\n'
                "    result = run_deck(CommandScope.ENGINE, 1, [], full_screen=False)\n"
                '    native_phase("run-deck-return")'
            ),
        ),
    )
    for original, replacement in replacements:
        seam = "\n" + original + "\n"
        if source.count(seam) != 1 or source.count("\n" + original) != 1:
            raise ValueError("Expected exactly one native crash phase seam: " + original)
        source = source.replace(seam, "\n" + replacement + "\n", 1)
    return prefix + source


# Diagnostic logging is secondary even to cancellation; the original child outcome remains authoritative.
# noinspection PyBroadException
def run_roster_haptic_child(case, *, root, environment):
    if os.environ.get("PYTRAIN_QT_HAPTIC_NATIVE_CRASH_DIAGNOSTIC") == "1" and case == "roster-touch":
        from tests.ui.native_crash_diagnostic import run_native_crash_child

        result = run_native_crash_child(
            haptic_crash_diagnostic_source(ROSTER_HAPTIC_CHILD), env=environment, cwd=root, timeout=30
        )
        # Preserve healthy and failing debugger evidence in captured JUnit streams.
        for value, stream in ((result.stdout, sys.stdout), (result.stderr, sys.stderr)):
            try:
                print(value, file=stream, flush=True)
            except BaseException:
                pass
        return result
    return subprocess.run(
        [sys.executable, "-c", ROSTER_HAPTIC_CHILD],
        cwd=root,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
    )


@pytest.mark.qt_gui
@pytest.mark.parametrize("case", ["roster-mouse", "roster-touch", "route-edit", "availability"])
def test_roster_feedback_and_route_editor_button_availability(case):
    root = Path(__file__).resolve().parents[2]
    environment = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software", HAPTIC_CASE=case)
    try:
        result = run_roster_haptic_child(case, root=root, environment=environment)
    except subprocess.TimeoutExpired as error:
        _fail_roster_timeout(error)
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
    root = Path(__file__).resolve().parents[2]
    try:
        result = subprocess.run(
            [sys.executable, "-c", source],
            cwd=root,
            env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software", HAPTIC_CASE="roster-mouse"),
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.TimeoutExpired as error:
        _fail_roster_timeout(error)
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
    root = Path(__file__).resolve().parents[2]
    try:
        result = subprocess.run(
            [sys.executable, "-c", source],
            cwd=root,
            env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software", HAPTIC_CASE="roster-mouse"),
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.TimeoutExpired as error:
        _fail_roster_timeout(error)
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
    result = run_native_program(source, environment={"HAPTIC_CASE": "route-edit"}, timeout=30)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "Haptic native checks did not complete" in result.stderr
    assert "HAPTIC_CHECKS_COMPLETED" not in result.stdout
