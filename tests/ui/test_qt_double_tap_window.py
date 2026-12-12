"""Exercise gesture classification independently of rendering and runner load."""

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication, QMetaObject, Qt, QUrl
from PySide6.QtQml import QQmlComponent, QQmlEngine
from shiboken6 import delete

from tests.ui.native_deck_support import wait_until


@pytest.fixture
def tap_window():
    """Own the real QML timer and a controllable millisecond clock per test."""
    application = QCoreApplication.instance() or QCoreApplication([])
    engine = QQmlEngine()
    component = QQmlComponent(engine)
    qml = Path(__file__).parents[2] / "src/pytrain_ui/qt/qml"
    component.setData(
        b'import QtQuick\nimport "."\nDoubleTapWindow {\n'
        b"    property double virtualTime: 10000\n"
        b"    timeSource: () => virtualTime\n}\n",
        QUrl.fromLocalFile(str(qml / "controlled_tap_window.qml")),
    )
    assert component.status() == QQmlComponent.Status.Ready, [error.toString() for error in component.errors()]
    timer = component.create()
    assert timer is not None
    events = []
    getattr(timer, "singleTap").connect(lambda: events.append("single"))
    getattr(timer, "doubleTap").connect(lambda: events.append("double"))
    try:
        yield timer, events
    finally:
        invoke(timer, "stop")
        delete(timer)
        delete(component)
        delete(engine)
        application.processEvents()


def invoke(timer, method):
    assert QMetaObject.invokeMethod(timer, method, Qt.ConnectionType.DirectConnection), method


@pytest.mark.parametrize("immediate", [False, True])
@pytest.mark.parametrize("elapsed", [0, 399, 400, 401, -1])
def test_double_tap_classification_uses_elapsed_time_not_timeout_delivery(tap_window, immediate, elapsed):
    timer, events = tap_window
    timer.setProperty("immediateSingleTap", immediate)
    assert timer.property("interval") == 400
    invoke(timer, "registerTap")
    assert timer.property("running")
    assert events == (["single"] if immediate else [])
    timer.setProperty("virtualTime", 10000 + elapsed)
    # Do not pump Qt: emulate a busy event loop whose timeout is still queued.
    invoke(timer, "registerTap")
    if 0 <= elapsed <= 400:
        assert events == (["single", "double"] if immediate else ["double"])
        assert not timer.property("running")
    else:
        assert events == (["single", "single"] if immediate else ["single"])
        assert timer.property("running"), "An expired or reversed clock starts a new tap window"
        assert timer.property("firstTapTime") == 10000 + elapsed


@pytest.mark.parametrize("immediate", [False, True])
def test_canceled_window_cannot_classify_the_next_tap_as_a_double(tap_window, immediate):
    timer, events = tap_window
    timer.setProperty("immediateSingleTap", immediate)
    invoke(timer, "registerTap")
    invoke(timer, "stop")
    timer.setProperty("virtualTime", 10100)
    invoke(timer, "registerTap")
    assert events == (["single", "single"] if immediate else [])
    assert timer.property("running")
    assert timer.property("firstTapTime") == 10100


@pytest.mark.parametrize("immediate", [False, True])
def test_completed_double_starts_a_fresh_third_tap(tap_window, immediate):
    timer, events = tap_window
    timer.setProperty("immediateSingleTap", immediate)
    invoke(timer, "registerTap")
    timer.setProperty("virtualTime", 10100)
    invoke(timer, "registerTap")
    timer.setProperty("virtualTime", 10200)
    invoke(timer, "registerTap")
    assert events == (["single", "double", "single"] if immediate else ["double"])
    assert timer.property("running")
    assert timer.property("firstTapTime") == 10200


@pytest.mark.parametrize("immediate", [False, True])
def test_real_timer_expires_once_without_repeating_an_immediate_single(tap_window, immediate):
    timer, events = tap_window
    timer.setProperty("immediateSingleTap", immediate)
    invoke(timer, "registerTap")
    wait_until(lambda: not timer.property("running"), "The real 400 ms Qt timer must expire")
    assert events == ["single"]
    timer.setProperty("virtualTime", 10500)
    invoke(timer, "registerTap")
    assert events == (["single", "single"] if immediate else ["single"])
    assert timer.property("firstTapTime") == 10500
