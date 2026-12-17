#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Direct protocol/fault controls for the actual native pointer timing helpers."""

import ast
from types import SimpleNamespace
from unittest.mock import Mock
from typing import Any

import pytest

from tests.ui import native_pointer_timing as timing
from tests.ui.test_qt_haptic_buttons import HAPTIC_BUTTON_CHILD


@pytest.mark.parametrize("device", [None, object()])
@pytest.mark.parametrize("kind", ["press", "move", "release"])
def test_pointer_delivery_has_no_implicit_event_pump(monkeypatch, device, kind):
    from PySide6 import QtCore, QtGui, QtTest

    window = Mock()
    window.mapToGlobal.return_value = QtCore.QPoint(50, 60)
    event = Mock()
    constructor = Mock(return_value=event)
    send = Mock()
    sequence = Mock()
    touch = Mock(return_value=sequence)
    monkeypatch.setattr(QtGui, "QMouseEvent", constructor)
    monkeypatch.setattr(QtCore.QCoreApplication, "sendEvent", send)
    monkeypatch.setattr(QtTest.QTest, "touchEvent", touch)
    timing.pointer_event(window, QtCore.QPointF(10, 20), kind, device=device)
    if device is None:
        touch.assert_not_called()
        send.assert_called_once_with(window, event)
        types = {
            "press": QtCore.QEvent.Type.MouseButtonPress,
            "move": QtCore.QEvent.Type.MouseMove,
            "release": QtCore.QEvent.Type.MouseButtonRelease,
        }
        assert constructor.call_args.args[0] == types[kind]
    else:
        constructor.assert_not_called()
        touch.assert_called_once_with(window, device, False)
        getattr(sequence, kind).assert_called_once_with(0, QtCore.QPoint(10, 20), window)
        sequence.commit.assert_called_once_with(False)


@pytest.fixture
def clock_owner(monkeypatch):
    from PySide6 import QtQml

    timer = Mock()
    old = object()
    timer.property.side_effect = lambda name: {"interval": 400, "running": False, "timeSource": old}[name]
    timer.setProperty.return_value = True
    expressions = []

    def expression(_context, owner, source):
        assert owner is timer
        expressions.append(source)
        return SimpleNamespace(evaluate=lambda: None, hasError=lambda: False)

    monkeypatch.setattr(QtQml, "QQmlExpression", expression)
    monkeypatch.setattr(QtQml.QQmlEngine, "contextForObject", lambda owner: None)
    return timer, old, expressions


def test_actual_clock_collaborator_is_scoped_and_restored(clock_owner):
    timer, old, expressions = clock_owner
    with timing.classifier_clock(timer) as set_time:
        set_time(10000)
        set_time(10100)
    assert expressions == ["timeSource = () => 10000", "timeSource = () => 10100"]
    timer.setProperty.assert_called_once_with("timeSource", old)


@pytest.mark.parametrize("primary", [None, AssertionError("body"), KeyboardInterrupt(), SystemExit(7)])
@pytest.mark.parametrize("cleanup", [ValueError("restore"), KeyboardInterrupt(), SystemExit(8)])
def test_clock_cleanup_preserves_cancellation_precedence(clock_owner, primary, cleanup):
    timer, _old, _expressions = clock_owner
    timer.setProperty.side_effect = cleanup
    chosen = (
        primary
        if primary is not None and not isinstance(primary, Exception)
        else (cleanup if not isinstance(cleanup, Exception) or primary is None else primary)
    )
    with pytest.raises(type(chosen)) as caught:
        with timing.classifier_clock(timer):
            if primary is not None:
                Mock(side_effect=primary)()
    assert caught.value is chosen
    timer.setProperty.assert_called_once()


def test_zero_turn_probe_observes_delivery_instead_of_host_time(monkeypatch):
    from PySide6.QtCore import QTimer

    callbacks = []
    monkeypatch.setattr(QTimer, "singleShot", lambda interval, callback: callbacks.append((interval, callback)))
    unprocessed = timing.unprocessed_turn()
    assert unprocessed()
    assert callbacks[0][0] == 0
    callbacks[0][1]()
    assert not unprocessed()


@pytest.mark.parametrize("method", ["press", "release"])
def test_original_pulse_assertion_rejects_noop_after_input_state_acknowledgement(method):
    from PySide6.QtCore import QPoint, QPointF
    from pytrain_ui.qt.haptics import HapticFeedback

    tree = ast.parse(HAPTIC_BUTTON_CHILD)
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == method)
    control = Mock()
    control.metaObject.return_value.indexOfProperty.return_value = 0
    control.property.return_value = True
    namespace: dict[str, Any] = {
        "output": SimpleNamespace(calls=0),
        "point": lambda name: (control, QPoint(10, 20)),
        "feedback_clock": [0.0],
        "HapticFeedback": HapticFeedback,
        "pointer_event": Mock(),
        "QPointF": QPointF,
        "window": object(),
    }
    exec(compile(ast.Module(body=[function], type_ignores=[]), "<actual haptic input helper>", "exec"), namespace)
    with pytest.raises(AssertionError):
        if method == "press":
            namespace[method]("function")
        else:
            namespace[method](QPoint(10, 20), pulse=True)
    namespace["pointer_event"].assert_called_once()


@pytest.fixture
def current_roster_row():
    from tests.ui.test_qt_haptic_buttons import ROSTER_HAPTIC_CHILD

    tree = ast.parse(ROSTER_HAPTIC_CHILD)
    names = {"variant", "row_owner", "current_row"}
    functions: list[ast.stmt] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in names:
            functions.append(node)
    assert len(functions) == 3
    data = {"tmccId": 12, "roadName": "current publication", "stateText": "OUT"}
    controller = SimpleNamespace(engines=[dict(data)], trains=[dict(data)], rows=[dict(data)])
    workspace = Mock()
    workspace.property.return_value = "ENGINE"
    workspace.parentItem.return_value = None
    owner = Mock()
    owner.metaObject.return_value.indexOfProperty.return_value = 0
    owner.isVisible.return_value = True
    owner.parentItem.return_value = workspace
    values = {"catalog": controller, "controller": controller, "scope": "ENGINE", "rosterRows": [dict(data)]}
    owner.property.side_effect = values.get
    row = Mock()
    row.objectName.return_value = "engineRosterRow"
    row.property.return_value = dict(data)
    row.parentItem.return_value = owner
    pane = SimpleNamespace(
        workspace=workspace,
        controllers={
            "engineCatalogController": controller,
            "routeOpsController": controller,
            "switchOpsController": controller,
        },
    )
    namespace: dict[str, Any] = {"pane": pane}
    exec(compile(ast.Module(body=functions, type_ignores=[]), "<actual haptic current publication>", "exec"), namespace)
    return namespace["current_row"], pane, row, owner, values


def test_current_roster_row_requires_complete_published_data(current_roster_row):
    admit, _pane, row, _owner, values = current_roster_row
    assert admit(row)
    values["rosterRows"][0]["roadName"] = "stale same identity"
    row.property.return_value = dict(values["rosterRows"][0])
    assert not admit(row), "Matching keys must not admit stale view data"


@pytest.mark.parametrize(
    "fault", ["other_workspace", "other_controller", "wrong_scope", "missing_model", "hidden_owner"]
)
def test_current_roster_row_rejects_stale_or_wrong_pane_publication(current_roster_row, fault):
    admit, _pane, row, owner, values = current_roster_row
    if fault == "other_workspace":
        owner.parentItem.return_value = None
    elif fault == "other_controller":
        values["catalog"] = object()
    elif fault == "wrong_scope":
        values["scope"] = "TRAIN"
    elif fault == "missing_model":
        values["rosterRows"] = []
    else:
        owner.isVisible.return_value = False
    assert not admit(row)


@pytest.mark.parametrize("scope", ["SWITCH", "ROUTE"])
def test_current_operations_row_is_bound_to_its_actual_controller(current_roster_row, scope):
    admit, pane, row, _owner, values = current_roster_row
    pane.workspace.property.return_value = scope
    row.objectName.return_value = "operationsRosterRow"
    assert admit(row)
    values["controller"] = object()
    assert not admit(row)


@pytest.mark.parametrize("fault", [None, "missing_current_key", "wrong_scope", "operating", "hidden_target"])
def test_accessory_input_selects_only_the_intended_current_published_key(fault):
    from PySide6.QtCore import QObject
    from tests.ui.test_qt_haptic_buttons import ROSTER_HAPTIC_CHILD

    tree = ast.parse(ROSTER_HAPTIC_CHILD)
    function = next(
        node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "accessory_row_target"
    )
    workspace = Mock()
    values = {"activeScope": "ACCESSORY", "accessoryOperatingVisible": False}
    workspace.property.side_effect = values.get
    view = Mock()
    workspace.findChild.return_value = view
    view.isVisible.return_value = True
    other, target = Mock(), Mock()
    other.objectName.return_value = "accessoryRosterRow-acc:9"
    target.objectName.return_value = "accessoryRosterRow-acc:12"
    other.isVisible.return_value = target.isVisible.return_value = True
    controller = SimpleNamespace(rows=[{"key": "acc:9"}, {"key": "acc:12"}])
    if fault == "missing_current_key":
        controller.rows = [{"key": "acc:9"}]
    elif fault == "wrong_scope":
        values["activeScope"] = "ENGINE"
    elif fault == "operating":
        values["accessoryOperatingVisible"] = True
    elif fault == "hidden_target":
        target.isVisible.return_value = False
    pane = SimpleNamespace(workspace=workspace, controllers={"accessoryCatalogController": controller})
    namespace: dict[str, Any] = {"pane": pane, "QObject": QObject, "descendants": lambda item: (other, target)}
    exec(compile(ast.Module(body=[function], type_ignores=[]), "<actual accessory input target>", "exec"), namespace)
    assert namespace["accessory_row_target"]() is (target if fault is None else None)
