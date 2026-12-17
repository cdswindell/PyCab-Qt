#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Exercise the actual shared selector, real frames, and owner retirement."""

import pytest

from tests.ui.native_deck_support import run_native_program


# Embedded Qt API names retain their required spelling.
# noinspection SpellCheckingInspection
GUARD_CHILD = r'''
import gc
import sys
import traceback
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread, get_ident
from time import monotonic

from PySide6.QtCore import QCoreApplication, QEvent, QSettings, QTimer, QUrl, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from shiboken6 import getCppPointer, isValid
from pytrain_ui.qt.row_height_preferences import RowHeightPreferences
from tests.ui.native_deck_support import visual_named, wait_for_native_target

mode = sys.argv[1]
QQuickStyle.setStyle("Basic")
application = QGuiApplication([])
application.setQuitOnLastWindowClosed(False)
gui_thread = get_ident()
errors, commits, retired = [], [], []

def exception_hook(kind, value, trace):
    traceback.print_exception(kind, value, trace)
    errors.append(kind.__name__)
    application.exit(1)
sys.excepthook = exception_hook

directory = TemporaryDirectory()
preferences = RowHeightPreferences(QSettings(directory.name+"/rows.ini", QSettings.IniFormat), application)
preferences.setPreferredSize("large")
preferences.prepare_runtime(application)
guard = preferences._guard
engines, windows = [], []
source = b"""
import QtQuick
import QtQuick.Window
Window {
    width: 720; height: 220; visible: true
    RosterRowHeightControl { x: 16; y: 20; preferences: rows; objectPrefix: "guardLeft" }
    RosterRowHeightControl { x: 365; y: 20; preferences: rows; objectPrefix: "guardRight" }
}
"""

def create_window():
    engine = QQmlApplicationEngine(application)
    engine.rootContext().setContextProperty("rows", preferences)
    engine.loadData(source, QUrl.fromLocalFile(str(Path("src/pytrain_ui/qt/qml/RowGuardProbe.qml").resolve())))
    assert len(engine.rootObjects()) == 1
    window = engine.rootObjects()[0]
    engines.append(engine)
    windows.append(window)
    return window

window_a = create_window()
window_b = create_window() if mode != "one-window" else window_a
window_c = create_window() if mode in ("initial-hidden", "expose-host") else None
if window_c is not None:
    window_c.hide()
preferences.start_runtime(windows)
retired_a = []
if window_a is not window_b:
    window_a.destroyed.connect(lambda: retired_a.append(get_ident()))
window_b.destroyed.connect(lambda: retired.append(get_ident()))

def selected_window_items():
    return [visual_named(window.contentItem(), prefix+"RowHeightPicker")
            for window in windows if isValid(window)
            for prefix in ("guardLeft", "guardRight")]

def committed():
    assert get_ident() == gui_thread
    commits.append((preferences.preferredSize, preferences.pending))
    assert preferences.pending, "Selectors must remain pending during actual preference application"
    assert all(not item.isEnabled() for item in selected_window_items())
    if mode == "post-destroy":
        window_b.deleteLater()
    elif mode == "post-nonowner":
        window_a.deleteLater()
    elif mode == "missing-post-frame":
        guard._hosts[getCppPointer(window_b)[0]].frames.complete = lambda _generation: False
preferences.changed.connect(committed)

steps = []
current = [None]
watchdog = QTimer(application)
watchdog.setSingleShot(True)
watchdog.timeout.connect(lambda: application.exit(2))
watchdog.start(15000)
timer = QTimer(application)
timer.setSingleShot(True)

def add(predicate, action, description):
    steps.append((predicate, action, description))

def click(item, window):
    item, point = wait_for_native_target(window, lambda: item)
    QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point, delay=0)

def open_picker():
    picker = visual_named(window_b.contentItem(), "guardLeftRowHeightPicker")
    assert picker.isEnabled()
    click(picker, window_b)

def small_option():
    option = visual_named(window_b.contentItem(), "guardLeftRowHeightOptionSmall")
    return option if option is not None and option.isVisible() else None

busy_attempted = [False]
def activate():
    if mode == "retention-limit" and not busy_attempted[0]:
        busy_attempted[0] = True
        for _index in range(guard.MAX_RETURN_TOKENS * 2):
            QCoreApplication.sendEvent(window_a, QEvent(QEvent.Type.User))
        assert guard._saturated and len(guard._owned_tokens) <= guard.MAX_RETURN_TOKENS
        click(small_option(), window_b)
        assert not preferences.pending and preferences.preferredSize == "large"
        assert "busy" in preferences.changeStatus
        return
    if mode == "missing-pre-frame":
        guard._hosts[getCppPointer(window_b)[0]].frames.complete = lambda _generation: False
    click(small_option(), window_b)
    assert preferences.pending and preferences.preferredSize == "large"
    assert all(not item.isEnabled() for item in selected_window_items())
    if mode in ("pre-destroy", "reopen") and not retired:
        window_b.deleteLater()
    elif mode == "pre-nonowner":
        window_a.deleteLater()
    elif mode == "pre-hide":
        window_b.hide()
    elif mode == "new-host":
        create_window()
    elif mode == "expose-host":
        window_c.show()
    elif mode == "destroy-preferences":
        preferences.deleteLater()


def finish():
    assert not errors
    if mode == "destroy-preferences":
        assert not isValid(preferences) and not isValid(guard)
        assert retired_guard == [gui_thread]
        done = Event()
        def collect():
            gc.collect()
            done.set()
        worker = Thread(target=collect)
        worker.start()
        worker.join(1)
        assert done.is_set(), "Retired GUI objects must not leave worker GC blocked"
    else:
        assert not preferences.pending
        if mode in ("pre-destroy", "pre-hide", "new-host", "pre-nonowner", "expose-host", "missing-pre-frame"):
            assert preferences.preferredSize == "large" and commits == []
            assert "unchanged" in preferences.changeStatus
        else:
            assert preferences.preferredSize == "small" and commits == [("small", True)]
            if mode in ("post-destroy", "post-nonowner", "missing-post-frame"):
                assert "applied, but layout was not confirmed" in preferences.changeStatus
            else:
                assert preferences.changeStatus == ""
        assert all(item.isEnabled() for item in selected_window_items())
        if mode in ("pre-destroy", "post-destroy"):
            assert not isValid(window_b) and retired == [gui_thread]
        if mode in ("pre-nonowner", "post-nonowner"):
            assert not isValid(window_a) and retired_a == [gui_thread]
        if mode == "reopen":
            assert retired == [gui_thread] and isValid(window_b)
        if mode == "initial-hidden":
            assert not window_c.isVisible()
        assert guard._token_highwater <= guard.MAX_RETURN_TOKENS
        assert len(guard._owned_tokens) <= guard.MAX_RETURN_TOKENS
        saved = QSettings(directory.name+"/rows.ini", QSettings.IniFormat)
        assert saved.value("cab/row_height") == preferences.preferredSize
        preferences.close()
    print("ROW_GUARD_NATIVE_OK", mode, commits, flush=True)
    application.quit()

def one_window_received():
    key = getCppPointer(window_a)[0]
    return (guard._phase == ("before" if mode == "missing-pre-frame" else "after")
            and bool(guard._quorum) and key in guard._quorum
            and guard._hosts[key].frames.complete(guard._quorum[key]))

def expire_missing_receipt():
    assert preferences.pending and all(not item.isEnabled() for item in selected_window_items())
    assert preferences.preferredSize == ("large" if mode == "missing-pre-frame" else "small")
    # The real first window has acknowledged. A controlled lost second-window
    # receipt must not turn into partial-quorum success. Deliver the real deadline
    # signal without an incidental multi-second wait in this outcome test.
    guard._deadline.start(0)

def reopen():
    global window_b
    assert preferences.preferredSize == "large" and "unchanged" in preferences.changeStatus
    assert retired == [gui_thread]
    window_b = create_window()

retired_guard = []
guard.destroyed.connect(lambda: retired_guard.append(get_ident()))
add(lambda: all(not window.isVisible() or (window.isExposed() and window.isSceneGraphInitialized())
                for window in windows),
    open_picker, "initial exposed hosts")
add(small_option, activate, "actual Small option")
if mode == "retention-limit":
    add(lambda: not guard._saturated, open_picker, "bounded event backlog retired")
    add(small_option, activate, "retry after the busy callback returned")
if mode == "reopen":
    add(lambda: not preferences.pending and retired, reopen, "canceled original owner")
    add(lambda: window_b.isExposed() and window_b.isSceneGraphInitialized(), open_picker, "reopened host")
    add(small_option, activate, "new owner's Small option")
if mode in ("missing-pre-frame", "missing-post-frame"):
    add(one_window_received, expire_missing_receipt, "one real host frame with the other receipt held")
if mode == "destroy-preferences":
    add(lambda: not isValid(preferences), finish, "actual preference retirement")
else:
    add(lambda: not preferences.pending, finish, "applied or explicitly canceled intent")

def advance():
    try:
        if current[0] is None:
            predicate, action, description = steps.pop(0)
            current[0] = (predicate, action, description, monotonic()+3)
        predicate, action, description, deadline = current[0]
        if predicate():
            current[0] = None
            action()
            if steps:
                timer.start(0)
        else:
            assert monotonic() < deadline, description
            for window in windows:
                if isValid(window):
                    window.update()
            timer.start(0)
    except BaseException:
        traceback.print_exc()
        errors.append("scenario")
        application.exit(1)
timer.timeout.connect(advance)
timer.start(0)
result = application.exec()
assert result == 0 and not errors and not steps and current[0] is None
watchdog.stop()
if isValid(preferences):
    preferences.close()
for engine in engines:
    engine.deleteLater()
QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
assert retired_guard == ([gui_thread] if mode == "destroy-preferences" else [])
if isValid(preferences):
    preferences.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
assert retired_guard == [gui_thread]
'''


@pytest.mark.qt_gui
@pytest.mark.parametrize(
    "mode",
    [
        pytest.param("one-window", marks=pytest.mark.qt_smoke),
        "two-windows",
        "initial-hidden",
        "pre-destroy",
        "pre-hide",
        "pre-nonowner",
        "post-destroy",
        "post-nonowner",
        "new-host",
        "expose-host",
        "reopen",
        "missing-pre-frame",
        "missing-post-frame",
        "retention-limit",
        "destroy-preferences",
    ],
)
def test_native_shared_row_size_selector_and_lifecycle(mode):
    result = run_native_program(GUARD_CHILD, arguments=[mode], timeout=20)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ROW_GUARD_NATIVE_OK" in result.stdout
    assert "Error:" not in result.stderr


# The copied component has an intentionally injected reentry point. It proves the
# guard's mechanism, not the unidentified original spontaneous callback.
# noinspection SpellCheckingInspection
REENTRY_CHILD = r"""
import sys
import traceback
from tempfile import TemporaryDirectory
from threading import get_ident
from PySide6.QtCore import QObject, QCoreApplication, QEvent, QEventLoop, QMetaObject, QSettings, QTimer, QUrl, Qt, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from pytrain_ui.qt.row_height_preferences import RowHeightPreferences
from tests.ui.native_deck_support import visual_named, wait_for_native_target, wait_for_native_layout
from tests.ui.native_polish_support import polish_pending
from tests.ui.row_size_reentry_support import has_consecutive_idle_samples, roster_reentry_qml
from tests.ui.paint_receipts import PaintReceipts

mode = sys.argv[1]
cross_window = mode in ("cross-window", "late-callback")
QQuickStyle.setStyle("Basic")
application = QGuiApplication([])
application.setQuitOnLastWindowClosed(False)
directory = TemporaryDirectory()
preferences = RowHeightPreferences(QSettings(directory.name+"/rows.ini", QSettings.IniFormat), application)
preferences.setPreferredSize("large")
if mode != "unguarded":
    preferences.prepare_runtime(application)
errors, barriers, applications, observations, retired = [], [], [], [], []
sequence = []
late_active = [False]
def phase(name):
    guard = preferences._guard
    receipts = () if guard is None else tuple(
        (key, generation, guard._hosts[key].frames.complete(generation))
        for key, generation in guard._quorum.items()
    )
    item = (name, preferences.preferredSize, preferences.pending,
            guard._phase if guard is not None else "bootstrap", receipts,
            len(guard._tokens) if guard is not None else 0)
    sequence.append(item)
    print("ROW_GUARD_SEQUENCE", item, flush=True)
gui_thread = get_ident()
engines = []
def callback_exception(kind, value, trace):
    traceback.print_exception(kind, value, trace)
    errors.append(kind.__name__)
    application.exit(1)
sys.excepthook = callback_exception

class Hooks(QObject):
    def __init__(self):
        super().__init__(application)
        self.active = False
    @Slot()
    def beginWidth(self):
        self.active = True
        phase("width-enter")
    @Slot()
    def endWidth(self):
        phase("width-returning")
        self.active = False
    @Slot()
    def select_other(self):
        picker = visual_named(window_b.contentItem(), "reentryRowHeightPicker")
        _item, point = wait_for_native_target(window_b, lambda: picker)
        QTest.mouseClick(window_b, Qt.LeftButton, Qt.NoModifier, point, delay=0)
        option = visual_named(window_b.contentItem(), "reentryRowHeightOptionSmall")
        _item, point = wait_for_native_target(window_b, lambda: option)
        QTest.mouseClick(window_b, Qt.LeftButton, Qt.NoModifier, point, delay=0)
        phase("other-window-request")
    @Slot()
    def pumpBeforeReturn(self):
        from tests.ui.paint_receipts import PaintReceipts

        loop = QEventLoop()
        receipt = PaintReceipts()
        generation = [None]
        painted = [0]
        timed_out = []
        watchdog = QTimer(self)
        watchdog.setSingleShot(True)
        def expired():
            timed_out.append(True)
            loop.quit()
        watchdog.timeout.connect(expired)
        watchdog.start(2000)
        def barrier():
            if cross_window and mode != "late-callback":
                self.select_other()
            QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
            barriers.append((self.active, preferences.preferredSize, preferences.pending))
            generation[0] = receipt.commit()
            window.update()
        def observed_frame():
            assert get_ident() == gui_thread
            if generation[0] is None or not receipt.complete(generation[0]):
                return
            painted[0] += 1
            phase("held-fresh-frame")
            barriers.append((self.active, preferences.preferredSize, preferences.pending))
            if painted[0] == 3:
                loop.quit()
            else:
                generation[0] = receipt.commit()
                window.update()
        connections = [
            window.afterSynchronizing.connect(receipt.synchronized, Qt.DirectConnection),
            window.frameSwapped.connect(receipt.swapped, Qt.DirectConnection),
            window.frameSwapped.connect(observed_frame, Qt.QueuedConnection),
        ]
        try:
            QTimer.singleShot(0, barrier)
            loop.exec()
            assert not timed_out and painted[0] == 3, "The held callback did not observe three fresh frames"
        finally:
            watchdog.stop()
            watchdog.deleteLater()
            for connection in connections:
                QObject.disconnect(connection)

hooks = Hooks()
def committed():
    assert get_ident() == gui_thread
    applications.append((preferences.preferredSize, hooks.active))
    assert not late_active[0], "A later active layout callback must return before applying the row size"
    phase("preference-applied")
preferences.changed.connect(committed)
source, qml_directory = roster_reentry_qml(cross_window)
engine = QQmlApplicationEngine(application)
engine.rootContext().setContextProperty("rowHeightPreferences", preferences)
engine.rootContext().setContextProperty("guardHooks", hooks)
engine.loadData(source, QUrl.fromLocalFile(str(qml_directory/"RowReentryProbe.qml")))
assert len(engine.rootObjects()) == 1
engines.append(engine)
window = engine.rootObjects()[0]
root = window.findChild(QQuickItem, "reentryRoot")
window_b = None
if cross_window:
    other = QQmlApplicationEngine(application)
    other.rootContext().setContextProperty("rows", preferences)
    other.loadData(b'import QtQuick; import QtQuick.Window; '
                   b'Window { width:400; height:180; visible:true; property bool controlsReady:false; '
                   b'Loader { x:20; y:20; active:controlsReady; sourceComponent:Component { '
                   b'RosterRowHeightControl { objectPrefix:"reentry"; preferences:rows } } } }',
                   QUrl.fromLocalFile(str(qml_directory/"OtherRowProbe.qml")))
    assert len(other.rootObjects()) == 1
    window_b = other.rootObjects()[0]
    engines.append(other)
class Driver(QObject):
    def __init__(self):
        super().__init__(application)
        self.phase = "initial"
        self.busy = False
        self.receipts = PaintReceipts()
        self.generation = None
    @Slot()
    def frame(self):
        if self.busy:
            return
        self.busy = True
        try:
            assert get_ident() == gui_thread
            if self.phase == "initial":
                if mode == "late-callback":
                    self.phase = "late-wait"
                    hooks.select_other()
                    window.update()
                    return
                self.phase = "target"
                root.setProperty("recordCount", 41)
                QMetaObject.invokeMethod(root, "positionTarget")
            if self.phase == "late-wait":
                guard = preferences._guard
                if not guard._quorum or not all(
                    guard._hosts[key].frames.complete(generation) for key, generation in guard._quorum.items()
                ):
                    window.update()
                    return
                assert guard._phase == "before" and preferences.preferredSize == "large"
                phase("completed-pre-quorum")
                late_active[0] = True
                try:
                    self.phase = "target"
                    phase("later-semantic-enter")
                    root.setProperty("recordCount", 41)
                    QMetaObject.invokeMethod(root, "positionTarget")
                    phase("later-semantic-returning")
                finally:
                    late_active[0] = False
            guard = preferences._guard
            if mode == "late-callback" and guard._phase == "after" and guard._quorum:
                phase("post-frame-received")
            if self.phase == "target":
                row = visual_named(window.contentItem(), "diagnosticRow-7")
                if row is None or preferences.preferredSize != "small" or preferences.pending:
                    window.update()
                    return
                wait_for_native_layout(window, lambda: [
                    row, visual_named(row, "diagnosticActions"), visual_named(row, "diagnosticEdit")])
                self.phase = "observe"
                phase("post-confirmed")
            if self.generation is not None and not self.receipts.complete(self.generation):
                window.update()
                return
            row = visual_named(window.contentItem(), "diagnosticRow-7")
            action = visual_named(row, "diagnosticActions")
            edit = visual_named(row, "diagnosticEdit")
            observations.append(([action.width(), action.height()],
                                 [edit.x(), edit.y(), edit.width(), edit.height()], polish_pending(window)))
            if len(observations) == 8:
                application.quit()
            else:
                self.generation = self.receipts.commit()
                window.update()
        except BaseException:
            traceback.print_exc()
            errors.append("frame")
            application.exit(1)
        finally:
            self.busy = False
driver = Driver()
window.afterSynchronizing.connect(driver.receipts.synchronized, Qt.DirectConnection)
window.frameSwapped.connect(driver.receipts.swapped, Qt.DirectConnection)
window.frameSwapped.connect(driver.frame, Qt.QueuedConnection)
if mode == "late-callback":
    window_b.frameSwapped.connect(driver.frame, Qt.QueuedConnection)
if cross_window:
    window_b.setProperty("controlsReady", True)
if mode != "unguarded":
    preferences.start_runtime([window] + ([window_b] if cross_window else []))
window.destroyed.connect(lambda: retired.append(get_ident()))
watchdog = QTimer(application)
watchdog.setSingleShot(True)
watchdog.timeout.connect(lambda: application.exit(2))
watchdog.start(10000)
window.update()
result = application.exec()
assert result == 0 and not errors and len(observations) == 8, (result, errors, observations, barriers)
expected = [248.0, 2.0, 60.0, 60.0] if mode == "unguarded" else [188.0, 0.0, 60.0, 60.0]
assert all(size == [248.0, 60.0] and edit == expected
           for size, edit, _pending in observations), observations
assert applications == [("small", mode == "unguarded")], applications
if mode == "unguarded":
    assert has_consecutive_idle_samples(pending for _size, _edit, pending in observations), (
        "The stale arrangement needs two consecutive idle painted samples", observations)
if mode != "unguarded":
    assert barriers and all(active and size == "large" and pending for active, size, pending in barriers), barriers
preferences.close()
watchdog.stop()
for owner in engines:
    owner.deleteLater()
QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
assert retired == [gui_thread]
preferences.deleteLater()
QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
print("ROW_GUARD_REENTRY_OK", mode, observations[-1], barriers, applications, flush=True)
"""


@pytest.mark.qt_gui
@pytest.mark.parametrize("mode", ["unguarded", "guarded", "cross-window", "late-callback"])
def test_native_row_size_guard_protects_the_exact_reentrant_geometry(mode):
    result = run_native_program(REENTRY_CHILD, arguments=[mode], timeout=15)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ROW_GUARD_REENTRY_OK" in result.stdout
    if mode == "late-callback":
        print(result.stdout, end="", flush=True)
    assert "Error:" not in result.stderr
