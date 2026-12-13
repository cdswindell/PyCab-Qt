"""Layout readiness observes painted generations without accepting desired bounds."""

import pytest

from tests.ui.native_deck_support import run_native_program


# Embedded framework identifiers retain Qt's public API spelling.
# noinspection SpellCheckingInspection
CHILD = r'''
import sys
import traceback
from threading import get_ident
from PySide6.QtCore import QCoreApplication, QEvent, QPointF, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine, QQmlExpression
from PySide6.QtQuick import QQuickItem
from tests.ui.native_deck_support import wait_for_native_layout

unexpected = []
def unexpected_callback(kind, error, trace):
    unexpected.append(kind.__name__)
    locations = "".join(traceback.format_list(traceback.extract_tb(trace)))
    arguments = tuple(arg for arg in error.args if type(arg) in (str, int, float, bool, type(None)))
    print(locations, kind.__name__, arguments, file=sys.stderr)
sys.excepthook = unexpected_callback
app = QGuiApplication([])
engine = QQmlApplicationEngine()
engine.loadData(b"""
import QtQuick
import QtQuick.Controls.Basic
ApplicationWindow {
    id: root
    width: 240; height: 140
    visible: false
    property Item current: original
    Rectangle {
        id: layout
        objectName: "layout"
        x: 10; y: 10; width: 160; height: 100
        Rectangle {
            id: original
            property int generation: 1
            x: 20; y: 20; width: 40; height: 30
        }
    }
    Component {
        id: replacement
        Rectangle {
            property int generation: 2
            x: 30; y: 20; width: 50; height: 30
        }
    }
    function replaceChild() {
        const previous = current
        current = replacement.createObject(layout)
        previous.destroy()
    }
}
""")
assert engine.rootObjects()
window = engine.rootObjects()[0]
layout = window.findChild(QQuickItem, "layout")
mode = sys.argv[1]
observed = []

def resolve():
    if mode == "missing":
        return None
    child = window.property("current")
    observed.append((child.property("generation"), child.width()))
    return [child] if mode.startswith("ancestor-") else [layout, child]

if mode == "zero-child":
    window.property("current").setWidth(0)
    QTimer.singleShot(0, lambda: window.property("current").setWidth(40))
elif mode == "replacement":
    def replace():
        expression = QQmlExpression(engine.rootContext(), window, "replaceChild()")
        expression.evaluate()
        assert not expression.hasError(), expression.error().toString()
    QTimer.singleShot(0, replace)
elif mode == "bad-stable":
    window.property("current").setX(150)
elif mode == "disabled":
    layout.setEnabled(False)

painted_positions = []
gui_thread = get_ident()
def moving():
    assert get_ident() == gui_thread, "Painted-frame mutation must execute on the GUI thread"
    if mode == "ancestor-settles":
        position = (100, 0, 80)[min(len(painted_positions), 2)]
    else:
        position = layout.x() + 1
    layout.setX(position)
    painted_positions.append(position)
if mode in ("unstable", "ancestor-unstable", "ancestor-settles"):
    window.frameSwapped.connect(moving)
if mode == "ancestor-unstable":
    # Advance the helper deadline only after actual GUI-frame mutations. Missing
    # exposure cannot pass as motion rejection; the outer subprocess watchdog bounds it.
    import tests.ui.native_deck_support as support
    support.monotonic = lambda: len(painted_positions) * .05
if mode == "ancestor-bad-stable":
    layout.setX(400)
if mode != "hidden":
    window.show()
try:
    if mode in ("missing", "hidden", "unstable", "ancestor-unstable"):
        try:
            wait_for_native_layout(window, resolve, timeout=.15)
        except AssertionError as error:
            assert "two painted frames" in str(error)
            if mode == "ancestor-unstable":
                assert len(painted_positions) >= 3, "A deadline requires actual painted-frame mutations"
                assert len(set(painted_positions)) >= 3, "The unsampled ancestor must actually move"
        else:
            raise AssertionError("Missing, hidden, or changing layout must not be ready")
    else:
        ready = wait_for_native_layout(window, resolve)
        child = ready[-1]
        if mode.startswith("ancestor-"):
            assert len(ready) == 1 and ready[0] is window.property("current")
            assert child.x() == 20 and child.y() == 20, "Only the unsampled ancestor moves"
            if mode == "ancestor-settles":
                assert painted_positions[:3] == [100, 0, 80], f"Ancestor movement sequence incomplete: {painted_positions}"
                assert len(painted_positions) >= 4, "Observe stability after the ancestor's final movement"
                assert child.mapToScene(QPointF(0, 0)).x() == 100
            else:
                assert child.mapToScene(QPointF(0, 0)).x() > window.width(), (
                    "Readiness must return stable bad mapped bounds for the caller to reject")
        else:
            assert ready[0] is layout
        assert child.property("generation") == (2 if mode == "replacement" else 1)
        if mode == "zero-child":
            assert (1, 0) in observed and child.width() == 40
        if mode == "replacement":
            assert observed[0][0] == 1 and observed[-1][0] == 2
        if mode == "bad-stable":
            assert child.x() + child.width() > layout.width(), (
                "Readiness must not wait for an incorrect geometry assertion to become true")
        if mode == "disabled":
            assert not layout.isEnabled(), "Layout inspection must not force-enable a control"
finally:
    if mode in ("unstable", "ancestor-unstable", "ancestor-settles"):
        window.frameSwapped.disconnect(moving)
    window.close()
    engine.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
assert not unexpected, unexpected
print("NATIVE_LAYOUT_READY", mode)
'''


@pytest.mark.qt_gui
@pytest.mark.parametrize(
    "mode",
    [
        "ready",
        "zero-child",
        "replacement",
        "bad-stable",
        "missing",
        "unstable",
        "hidden",
        "disabled",
        "ancestor-unstable",
        "ancestor-settles",
        "ancestor-bad-stable",
    ],
)
def test_layout_readiness_reacquires_complete_items_without_masking_bad_geometry(mode):
    result = run_native_program(CHILD, arguments=(mode,), timeout=12)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "NATIVE_LAYOUT_READY" in result.stdout
