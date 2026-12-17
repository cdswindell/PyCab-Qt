#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Public pending-polish observation has no visual or ownership side effects."""

import pytest

from tests.ui.native_deck_support import run_native_program


# Embedded framework identifiers retain their public API spelling.
# noinspection SpellCheckingInspection
CHILD = r'''
import gc
import sys
import traceback
from threading import Event, Thread, get_ident
from time import monotonic, sleep
from unittest.mock import patch
from PySide6.QtCore import QCoreApplication, QEvent, QSignalBlocker, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem
from shiboken6 import delete, getCppPointer, isValid
from tests.ui import native_deck_support as native
from tests.ui import native_polish_support as support

unexpected = []
def callback_error(kind, error, trace):
    unexpected.append(kind.__name__)
    print("".join(traceback.format_list(traceback.extract_tb(trace))), kind.__name__,
          tuple(arg for arg in error.args if type(arg) in (str, int, float, bool, type(None))), file=sys.stderr)
sys.excepthook = callback_error
app = QGuiApplication([])
app.setQuitOnLastWindowClosed(False)
production = QQmlApplicationEngine()
production.loadData(b"""
import QtQuick
import QtQuick.Layouts
Window {
    width: 300; height: 150; visible: true
    RowLayout {
        objectName: "outer"; anchors.fill: parent
        RowLayout {
            objectName: "inner"; Layout.fillWidth: true
            Rectangle {
                objectName: "target"; color: "red"; focus: true
                Layout.preferredWidth: 40; Layout.preferredHeight: 40
            }
        }
    }
}
""")
assert production.rootObjects()
window = production.rootObjects()[0]
outer = window.findChild(QQuickItem, "outer")
inner = window.findChild(QQuickItem, "inner")
target = window.findChild(QQuickItem, "target")
attached = next(child for child in target.children()
                if child.metaObject().className().startswith("QQuickLayoutAttached"))
mode = sys.argv[1]
gui_thread = get_ident()
frames, pending_receipts = [], []
retired, engine_quits, app_quits = [], [], []
held_failure = []
app.aboutToQuit.connect(lambda: app_quits.append(True))

def until(predicate):
    deadline = monotonic() + 2
    while not predicate() and monotonic() < deadline:
        QCoreApplication.processEvents()
        sleep(.002)
    assert predicate(), "The controlled window must admit its native setup"

until(lambda: window.isExposed() and window.isSceneGraphInitialized())
target.forceActiveFocus()
focus = window.activeFocusItem()
assert focus is target
root_pointers = tuple(getCppPointer(root)[0] for root in production.rootObjects())
scene_pointers = tuple(getCppPointer(child)[0] for child in window.contentItem().childItems())
window_pointers = tuple(getCppPointer(item)[0] for item in app.allWindows())

def reconfigure():
    assert get_ident() == gui_thread, "Only the GUI thread may mutate layout input"
    frames.append(target.width())
    if mode == "continuous" or len(frames) == 2:
        width = (90 if attached.property("preferredWidth") == 40 else 40) if mode == "continuous" else 90
        attached.setProperty("preferredWidth", width)
        pending_receipts.append(support.polish_pending(window))

try:
    if mode == "load-error":
        support.OBSERVER_QML = b"import MissingNativePolishModule\nQtObject {}"
        try:
            support.polish_pending(window)
        except AssertionError as error:
            assert "could not be loaded" in str(error)
            held_failure.append(error)
        else:
            raise AssertionError("Missing QtTest support must never mean no pending polish")
    elif mode == "creation-budget":
        clock = [0.]
        real_load = QQmlApplicationEngine.loadData
        def load_and_advance(engine, *args, **kwargs):
            result = real_load(engine, *args, **kwargs)
            clock[0] = 4.
            return result
        with patch.object(native, "monotonic", lambda: clock[0]), patch.object(QQmlApplicationEngine, "loadData", load_and_advance):
            try:
                native.wait_for_native_layout(window, lambda: [target], timeout=3)
            except AssertionError as error:
                assert "two painted frames" in str(error)
                held_failure.append(error)
            else:
                raise AssertionError("Cold observer creation must share the original readiness budget")
        assert clock[0] == 4.
    else:
        until(lambda: not support.polish_pending(window))

    observer = window.findChild(QQmlApplicationEngine, support.OBSERVER_NAME, Qt.FindChildOption.FindDirectChildrenOnly)
    assert observer is not None and any(child is observer for child in window.children())
    observer.destroyed.connect(lambda: retired.append(("engine", get_ident())))
    observer.quit.connect(lambda: engine_quits.append(True))
    reader = observer.rootObjects()[0] if observer.rootObjects() else None
    if reader is not None:
        reader.destroyed.connect(lambda: retired.append(("reader", get_ident())))
        assert reader.parent() is observer and reader.parentItem() is None and reader.window() is None
        assert not reader.property("when") and reader.property("optional") and not reader.property("running")
        assert not reader.property("completed") and not reader.isVisible()
    if mode not in ("load-error", "creation-budget"):
        assert reader is not None
        if mode == "readonly":
            attached.setProperty("preferredWidth", 90)
            assert reader.pending(outer) is True and reader.pending(inner) is False
            assert support.polish_pending(window) is True and target.width() == 40
            assert support.polish_pending(window) is True and target.width() == 40
            until(lambda: not support.polish_pending(window))
            assert target.width() == 90
        elif mode == "non-boolean":
            reader.pending = lambda _window: "not a boolean"
            try:
                support.polish_pending(window)
            except AssertionError as error:
                assert "must return a boolean" in str(error)
                held_failure.append(error)
            else:
                raise AssertionError("An invalid observer result must never make layout ready")
        elif mode == "invalid-root":
            reader.deleteLater()
            QCoreApplication.sendPostedEvents(reader, QEvent.Type.DeferredDelete)
            assert not isValid(reader) and isValid(observer)
            assert retired == [("reader", gui_thread)], retired
            try:
                support.polish_pending(window)
            except AssertionError as error:
                assert "observer is invalid" in str(error)
                held_failure.append(error)
            else:
                raise AssertionError("A retired observer must not silently acknowledge layout")
        elif mode in ("frame-two", "continuous"):
            window.frameSwapped.connect(reconfigure)
            try:
                if mode == "continuous":
                    with patch.object(native, "monotonic", lambda: len(frames) * .05):
                        try:
                            native.wait_for_native_layout(window, lambda: [target], timeout=.15)
                        except AssertionError as error:
                            assert "two painted frames" in str(error)
                        else:
                            raise AssertionError("Frame-admitted pending work must not count as stable")
                    assert len(frames) >= 3 and len(set(frames)) >= 2
                    assert pending_receipts and all(pending_receipts)
                else:
                    selected, = native.wait_for_native_layout(window, lambda: [target])
                    assert selected.width() == 90, "A frame2 pending invalidation cannot return its old layout"
                    assert frames[:2] == [40, 40] and len(frames) >= 4 and frames[-2:] == [90, 90]
                    assert pending_receipts == [True] and not support.polish_pending(window)
            finally:
                window.frameSwapped.disconnect(reconfigure)
        elif mode == "zero-frames":
            assert not support.polish_pending(window)
            with QSignalBlocker(window):
                try:
                    native.wait_for_native_layout(window, lambda: [target], timeout=.15)
                except AssertionError as error:
                    assert "'frames': 0" in str(error)
                else:
                    raise AssertionError("An exposed idle window without frame receipts must not pass")
            assert window.isExposed()
        elif mode == "stable-oversized":
            attached.setProperty("minimumWidth", 400)
            attached.setProperty("preferredWidth", 400)
            ready = native.wait_for_native_layout(window, lambda: [outer, inner, target])
            assert ready[-1] is target and not support.polish_pending(window)
            assert target.width() == 400 and target.width() > outer.width(), (
                "Stable wrong layout bounds belong to the caller, not readiness")

    assert root_pointers == tuple(getCppPointer(root)[0] for root in production.rootObjects())
    assert scene_pointers == tuple(getCppPointer(child)[0] for child in window.contentItem().childItems())
    assert window_pointers == tuple(getCppPointer(item)[0] for item in app.allWindows())
    assert window.activeFocusItem() is focus
    assert not engine_quits and not app_quits
    if reader is not None and isValid(reader):
        assert not reader.property("when") and not reader.property("running") and not reader.property("completed")
    delete(production)
    assert not isValid(window) and not isValid(observer)
    assert reader is None or not isValid(reader)
    expected = ["engine"] if reader is None else ["engine", "reader"]
    assert sorted(role for role, _thread in retired) == expected, retired
    assert all(thread == gui_thread for _role, thread in retired), retired
    before_gc = list(retired)
    collected, collection_done = [], Event()
    def worker_collect():
        try:
            held_failure.clear()
            collected.append(gc.collect())
        finally:
            collection_done.set()
    Thread(target=worker_collect, daemon=True).start()
    assert collection_done.wait(3) and len(collected) == 1
    assert retired == before_gc and not engine_quits
finally:
    if isValid(production):
        delete(production)
assert not unexpected, unexpected
print("PUBLIC_POLISH_OBSERVER_OK", mode)
'''


@pytest.mark.qt_gui
@pytest.mark.parametrize(
    "mode",
    [
        "readonly",
        "non-boolean",
        "invalid-root",
        "load-error",
        "creation-budget",
        "frame-two",
        "continuous",
        "zero-frames",
        "stable-oversized",
    ],
)
def test_public_polish_observation_preserves_ownership_and_completion_contract(mode):
    result = run_native_program(CHILD, arguments=(mode,), timeout=12)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"PUBLIC_POLISH_OBSERVER_OK {mode}" in result.stdout
