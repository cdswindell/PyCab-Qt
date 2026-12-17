#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Layout readiness observes painted generations without accepting desired bounds."""

import pytest

from tests.ui.native_deck_support import run_native_program


# Embedded framework identifiers retain Qt's public API spelling.
# noinspection SpellCheckingInspection
CHILD = r'''
import sys
import traceback
from threading import get_ident
from PySide6.QtCore import QCoreApplication, QEvent, QPointF, QTimer, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine, QQmlExpression
from PySide6.QtQuick import QQuickItem
from tests.ui.native_deck_support import wait_for_native_layout
from tests.ui.paint_receipts import PaintReceipts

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

painted_positions, committed_frames = [], []
observing_frames, admitted_instability = [True], [False]
receipts, pending_epoch = PaintReceipts(), [None]
gui_thread = get_ident()
def mutate_instability():
    position = layout.x() + 1
    layout.setX(position)
    pending_epoch[0] = receipts.commit()
    painted_positions.append(position)
    window.update()
def moving():
    if not observing_frames[0] or (mode in ("unstable", "ancestor-unstable") and not admitted_instability[0]):
        return
    assert get_ident() == gui_thread, "Frame-associated mutation must execute on the GUI thread"
    if mode in ("unstable", "ancestor-unstable"):
        if not receipts.complete(pending_epoch[0]):
            window.update()
            return
        assert window.isExposed() and window.isSceneGraphInitialized()
        child = window.property("current")
        # This geometry stayed unchanged from commit through its sync/swap receipt.
        geometry = (layout.x(), child.mapToScene(QPointF(0, 0)).x())
        assert geometry[0] == painted_positions[-1]
        committed_frames.append((pending_epoch[0], geometry))
        mutate_instability()
    else:
        position = (100, 0, 80)[min(len(painted_positions), 2)]
        layout.setX(position)
        painted_positions.append(position)
if mode in ("unstable", "ancestor-unstable"):
    # Direct render callbacks touch only the existing lock-protected primitive receipts.
    window.afterSynchronizing.connect(receipts.synchronized, Qt.DirectConnection)
    window.frameSwapped.connect(receipts.swapped, Qt.DirectConnection)
if mode in ("unstable", "ancestor-unstable", "ancestor-settles"):
    window.frameSwapped.connect(moving, Qt.QueuedConnection)
if mode in ("unstable", "ancestor-unstable"):
    # Only completed admitted epochs advance the helper deadline. No frame means
    # the outer process watchdog fails, rather than falsely proving motion rejection.
    import tests.ui.native_deck_support as support
    support.monotonic = lambda: len(committed_frames) * .05
if mode == "ancestor-bad-stable":
    layout.setX(400)
if mode != "hidden":
    window.show()
try:
    admitted_instability[0] = True
    if mode in ("unstable", "ancestor-unstable"):
        mutate_instability()
    if mode in ("missing", "hidden", "unstable", "ancestor-unstable"):
        try:
            wait_for_native_layout(window, resolve, timeout=.15)
        except AssertionError as error:
            assert "two painted frames" in str(error)
            if mode in ("unstable", "ancestor-unstable"):
                assert len(committed_frames) >= 3, "A deadline requires admitted sync/swap epochs"
                assert len({epoch for epoch, _geometry in committed_frames}) >= 3
                assert len({geometry[1] for _epoch, geometry in committed_frames}) >= 3, (
                    "Distinct mapped geometries must each complete a post-commit sync/swap epoch")
                assert len(painted_positions) >= 3 and len(set(painted_positions)) >= 3, (
                    "The selected layout must actually keep moving during admission")
        else:
            raise AssertionError("Missing, hidden, or changing layout must not be ready")
    else:
        ready = wait_for_native_layout(window, resolve)
        child = ready[-1]
        if mode.startswith("ancestor-"):
            assert len(ready) == 1 and ready[0] is window.property("current")
            assert child.x() == 20 and child.y() == 20, "Only the unsampled ancestor moves"
            if mode == "ancestor-settles":
                assert painted_positions[:3] == [100, 0, 80], (
                    f"Ancestor movement sequence incomplete: {painted_positions}")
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
    observing_frames[0] = False
    if mode in ("unstable", "ancestor-unstable", "ancestor-settles"):
        window.frameSwapped.disconnect(moving)
    if mode in ("unstable", "ancestor-unstable"):
        window.afterSynchronizing.disconnect(receipts.synchronized)
        window.frameSwapped.disconnect(receipts.swapped)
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


@pytest.mark.parametrize("mode", ["unstable", "ancestor-unstable"])
@pytest.mark.parametrize("stage", ["before-admission", "no-frame", "old-swap", "current-swap", "retired"])
def test_actual_instability_clock_requires_current_committed_frame_before_next_mutation(mode, stage):
    import ast
    from threading import get_ident
    from types import SimpleNamespace
    from unittest.mock import Mock, call
    from tests.ui.paint_receipts import PaintReceipts

    parsed = ast.parse(CHILD)
    functions = [
        node
        for node in parsed.body
        if isinstance(node, ast.FunctionDef) and node.name in ("mutate_instability", "moving")
    ]
    clock_assignment = next(
        node
        for node in ast.walk(parsed)
        if isinstance(node, ast.Assign)
        and isinstance(node.targets[0], ast.Attribute)
        and node.targets[0].attr == "monotonic"
    )
    receipts, position, operations = PaintReceipts(), [10], Mock()
    operations.local.side_effect = lambda: position[0]
    operations.move.side_effect = lambda value: position.__setitem__(0, value)
    operations.exposed.return_value = operations.initialized.return_value = True
    operations.scene_x.side_effect = lambda: position[0] + 20
    operations.map.return_value = SimpleNamespace(x=operations.scene_x)
    operations.current.return_value = SimpleNamespace(mapToScene=operations.map)
    namespace = {
        "mode": mode,
        "receipts": receipts,
        "pending_epoch": [None],
        "painted_positions": [],
        "committed_frames": [],
        "gui_thread": get_ident(),
        "observing_frames": [stage != "retired"],
        "admitted_instability": [stage != "before-admission"],
        "get_ident": get_ident,
        "QPointF": lambda x, y: (x, y),
        "support": SimpleNamespace(),
        "layout": SimpleNamespace(x=operations.local, setX=operations.move),
        "window": SimpleNamespace(
            update=operations.update,
            property=operations.current,
            isExposed=operations.exposed,
            isSceneGraphInitialized=operations.initialized,
        ),
    }
    exec(
        compile(
            ast.Module(body=functions + [clock_assignment], type_ignores=[]),
            "<actual instability epoch controls>",
            "exec",
        ),
        namespace,
    )
    if stage == "old-swap":
        receipts.synchronized()
    namespace["mutate_instability"]()
    if stage == "old-swap":
        receipts.swapped()
    elif stage == "current-swap":
        receipts.synchronized()
        receipts.swapped()
    operations.reset_mock()
    namespace["moving"]()
    if stage == "current-swap":
        assert namespace["committed_frames"] == [(1, (11, 31))]
        assert namespace["pending_epoch"] == [2] and namespace["support"].monotonic() == 0.05
        assert operations.mock_calls == [
            call.exposed(),
            call.initialized(),
            call.current("current"),
            call.local(),
            call.map((0, 0)),
            call.scene_x(),
            call.local(),
            call.move(12),
            call.update(),
        ]
    else:
        assert not namespace["committed_frames"] and namespace["support"].monotonic() == 0
        assert namespace["pending_epoch"] == [1]
        assert operations.mock_calls == ([] if stage in ("before-admission", "retired") else [call.update()])
