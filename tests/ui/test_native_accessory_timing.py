#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Fault controls for the exact accessory sequence observers."""

import ast
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest

from tests.ui import native_accessory_timing as module


class Signal:
    def __init__(self):
        self.callbacks = []
        self.disconnect_failure = None
        self.acknowledged = True

    def connect(self, callback):
        self.callbacks.append(callback)

    def disconnect(self, callback):
        self.callbacks.remove(callback)
        if self.disconnect_failure is not None:
            Mock(side_effect=self.disconnect_failure)()
        return self.acknowledged

    def emit(self, *arguments):
        for callback in tuple(self.callbacks):
            callback(*arguments)


class Node:
    def __init__(self, properties=None, children=(), *, timer=False):
        self.values = properties or {}
        self.owned = tuple(children)
        self.timer = timer

    def children(self):
        return self.owned

    def property(self, name):
        return self.values.get(name)

    # The actual Qt API spelling is deliberate in this fixture.
    # noinspection PyPep8Naming
    def metaObject(self):
        return SimpleNamespace(
            indexOfProperty=lambda name: 0 if name in self.values else -1,
            indexOfSignal=lambda name: 0 if self.timer and name == "triggered()" else -1,
        )


@pytest.mark.parametrize("primary", [None, ValueError("body"), KeyboardInterrupt(), SystemExit(2)])
@pytest.mark.parametrize("cleanup", [ValueError("disconnect"), KeyboardInterrupt(), SystemExit(3)])
def test_selected_signal_cleanup_preserves_cancellation_precedence(primary, cleanup):
    signal = Signal()
    signal.disconnect_failure = cleanup
    expected = primary if isinstance(primary, (KeyboardInterrupt, SystemExit)) else cleanup
    if isinstance(cleanup, Exception) and primary is not None:
        expected = primary
    with pytest.raises(type(expected)) as caught:
        with module.observed_signal(signal):
            if primary is not None:
                Mock(side_effect=primary)()
    assert caught.value is expected
    assert signal.callbacks == []


def test_selected_signal_disconnect_false_is_failure():
    signal = Signal()
    signal.acknowledged = False
    with pytest.raises(AssertionError, match="disconnect was not acknowledged"):
        with module.observed_signal(signal):
            pass
    assert signal.callbacks == []


@pytest.mark.parametrize("note_failure", [ValueError("note"), KeyboardInterrupt(), SystemExit(9)])
def test_selected_signal_note_failure_cannot_replace_primary(monkeypatch, note_failure):
    signal = Signal()
    signal.disconnect_failure = ValueError("disconnect")
    primary = KeyboardInterrupt()
    monkeypatch.setattr(primary, "add_note", Mock(side_effect=note_failure))
    with pytest.raises(KeyboardInterrupt) as caught:
        with module.observed_signal(signal):
            Mock(side_effect=primary)()
    assert caught.value is primary
    assert signal.callbacks == []


def test_selected_signal_wait_requires_actual_current_delivery(monkeypatch):
    from PySide6 import QtCore, QtTest

    selected, other = Signal(), Signal()
    times = iter((10, 10, 14))
    monkeypatch.setattr(module, "monotonic", lambda: next(times))
    monkeypatch.setattr(QtCore.QCoreApplication, "processEvents", lambda: other.emit("wrong owner"))
    monkeypatch.setattr(QtTest.QTest, "qWait", lambda _milliseconds: None)
    with module.observed_signal(selected) as receipt:
        with pytest.raises(AssertionError, match="selected production signal"):
            receipt.wait()
    assert selected.callbacks == []


def test_selected_signal_wait_accepts_queued_delivery_and_retains_payload(monkeypatch):
    from PySide6 import QtCore, QtTest

    selected = Signal()
    monkeypatch.setattr(module, "monotonic", lambda: 0)
    monkeypatch.setattr(QtCore.QCoreApplication, "processEvents", lambda: selected.emit(17, "current"))
    monkeypatch.setattr(QtTest.QTest, "qWait", lambda _milliseconds: None)
    with module.observed_signal(selected) as receipt:
        assert receipt.events == ()
        assert receipt.wait() == ((17, "current"),)
    assert selected.callbacks == []


def test_timer_selection_rejects_duplicate_or_wrong_owner():
    timer = Node({"interval": 400, "repeat": False}, timer=True)
    wrong = Node({"interval": 401, "repeat": False}, timer=True)
    assert module.timer_at(Node(children=(timer, wrong)), 400) is timer
    with pytest.raises(AssertionError, match="one matching actual timer"):
        module.timer_at(Node(children=(wrong,)), 400)
    with pytest.raises(AssertionError, match="one matching actual timer"):
        module.timer_at(Node(children=(timer, timer)), 400)


def test_repeat_selection_uses_actual_control_owner_not_descendant_session():
    intended, descendant = Node(), Node()
    selected_timer = Node({"interval": 1, "repeat": True}, timer=True)
    other_timer = Node({"interval": 200, "repeat": True}, timer=True)
    selected = Node({"activeSource": "", "control": intended, "repeatInterval": 0}, (selected_timer,))
    other = Node({"activeSource": "", "control": descendant, "repeatInterval": 200}, (other_timer,))
    intended.owned = (selected, other)
    assert module.repeat_timer(intended) is selected_timer
    intended.owned = (other,)
    with pytest.raises(AssertionError, match="own one production"):
        module.repeat_timer(intended)


@pytest.mark.parametrize("active,running", [(True, False), (False, True)])
def test_retired_callback_delivery_rejects_active_source_or_timer(monkeypatch, active, running):
    from PySide6 import QtCore

    timer = Node({"running": running}, timer=True)
    owner = Node({"activeSource": "pointer", "active": active}, (timer,))
    invoke = Mock(return_value=True)
    monkeypatch.setattr(QtCore.QMetaObject, "invokeMethod", invoke)
    with pytest.raises(AssertionError):
        module.deliver_retired_callbacks(Node(children=(owner,)))
    invoke.assert_not_called()


def test_retired_callback_delivery_invokes_each_selected_real_slot_once(monkeypatch):
    from PySide6 import QtCore

    first, second = (Node({"running": False}, timer=True) for _ in range(2))
    owner = Node({"activeSource": "", "active": False}, (first, second))
    invoke = Mock(return_value=True)
    monkeypatch.setattr(QtCore.QMetaObject, "invokeMethod", invoke)
    module.deliver_retired_callbacks(Node(children=(owner,)))
    assert [call.args[:2] for call in invoke.call_args_list] == [(first, "triggered"), (second, "triggered")]


def test_scene_observer_reacquires_current_scene_without_expected_geometry(monkeypatch):
    from tests.ui import native_deck_support

    visible = SimpleNamespace(isVisible=lambda: True, width=lambda: 1, height=lambda: 1)
    first = SimpleNamespace(childItems=lambda: (visible,))
    second = SimpleNamespace(childItems=tuple)
    current = [first]
    window = SimpleNamespace(contentItem=lambda: current[0])
    observed = []

    def observe(actual_window, resolve):
        assert actual_window is window
        observed.append(resolve())
        current[0] = second
        observed.append(resolve())
        return observed[-1]

    monkeypatch.setattr(native_deck_support, "wait_for_native_layout", observe)
    assert module.observe_scene(window) == (second,)
    assert observed == [(first, visible), (second,)]


def test_scene_observation_keeps_bad_bounds_for_the_original_assertion(monkeypatch):
    from tests.ui.test_qt_accessory_commands import ROSTER_CHILD

    caption = SimpleNamespace(
        isVisible=lambda: True,
        width=lambda: 1,
        height=lambda: 1,
        property=lambda name: 100 if name == "contentHeight" else None,
    )
    content = SimpleNamespace(childItems=lambda: (caption,))
    window = SimpleNamespace(contentItem=lambda: content)
    from tests.ui import native_deck_support

    monkeypatch.setattr(native_deck_support, "wait_for_native_layout", lambda _window, resolve: resolve())
    assert module.observe_scene(window) == (content, caption)
    # Parse only the actual assertion line; embedded byte-QML has unrelated
    # legacy escape warnings when the entire scenario is parsed as Python.
    assertion_source = next(
        line.lstrip()
        for line in ROSTER_CHILD.splitlines()
        if line.lstrip().startswith("assert caption.property(") and '"contentHeight"' in line and ".height()" in line
    )
    assertion = ast.parse(assertion_source).body[0]

    code = compile(
        ast.fix_missing_locations(ast.Module(body=[assertion], type_ignores=[])), "original-roster-assert", "exec"
    )
    with pytest.raises(AssertionError):
        exec(code, {"caption": caption})


@pytest.mark.parametrize("changed", ["controller", "model-value", "model-order", "deferred", "malformed"])
def test_catalog_binding_rejects_stale_or_foreign_current_graph(changed: str):
    import json

    rows = [{"key": "a", "powerState": "on"}, {"key": "b", "powerState": "off"}]
    state: dict[str, Any] = {"sourceCurrent": True, "rows": rows, "model": [dict(row) for row in rows], "active": 0}
    if changed == "controller":
        state["sourceCurrent"] = False
    elif changed == "model-value":
        state["model"][0]["powerState"] = "off"
    elif changed == "model-order":
        state["model"].reverse()
    elif changed == "deferred":
        state["active"] = 1
    else:
        state["rows"] = None
    assert not module.catalog_binding(json.dumps(state))


def test_catalog_binding_allows_only_explicit_in_progress_feedback_phase():
    import json

    state = {
        "sourceCurrent": True,
        "rows": [{"key": "a", "powerState": "on"}],
        "model": [{"key": "a", "powerState": "off"}],
        "active": 1,
    }
    assert module.catalog_binding(json.dumps(state), allow_active=True)
    assert not module.catalog_binding(json.dumps(state))
    state["active"] = 0
    assert not module.catalog_binding(json.dumps(state), allow_active=True)
    state["model"] = state["rows"]
    assert module.catalog_binding(json.dumps(state))
    state["sourceCurrent"] = False
    assert not module.catalog_binding(json.dumps(state), allow_active=True)


def test_scene_observer_withholds_layout_until_current_binding(monkeypatch):
    from tests.ui import native_deck_support

    content = SimpleNamespace(childItems=tuple)
    window = SimpleNamespace(contentItem=lambda: content)
    bound = [False]
    captured = []

    def observe(_window, resolve):
        captured.append(resolve())
        bound[0] = True
        captured.append(resolve())
        return captured[-1]

    monkeypatch.setattr(native_deck_support, "wait_for_native_layout", observe)
    assert module.observe_scene(window, binding=lambda: bound[0]) == (content,)
    assert captured == [None, (content,)]


def test_actual_popup_phase_requires_its_own_signal_and_known_closed_state(monkeypatch):
    from PySide6 import QtCore, QtTest

    intended, foreign = Signal(), Signal()
    popup = SimpleNamespace(property=lambda name: False if name == "opened" else None, opened=intended, closed=Signal())
    point = SimpleNamespace(toPoint=lambda: "point")
    control = SimpleNamespace(
        boundingRect=lambda: SimpleNamespace(center=lambda: None), mapToScene=lambda _point: point
    )
    times = iter((0, 0, 4))
    monkeypatch.setattr(module, "monotonic", lambda: next(times))
    monkeypatch.setattr(QtTest.QTest, "mouseClick", lambda *_args, **_kwargs: foreign.emit())
    monkeypatch.setattr(QtTest.QTest, "qWait", lambda _milliseconds: None)
    monkeypatch.setattr(QtCore.QCoreApplication, "processEvents", lambda: None)
    observe = Mock()
    monkeypatch.setattr(module, "observe_scene", observe)
    with pytest.raises(AssertionError, match="selected production signal"):
        module.click_popup(object(), control, popup, opening=True)
    observe.assert_not_called()
    assert intended.callbacks == []
    with pytest.raises(AssertionError, match="opposite phase"):
        module.click_popup(object(), control, popup, opening=False)


def test_actual_popup_phase_accepts_selected_opened_then_observes_layout(monkeypatch):
    from PySide6 import QtTest

    signal = Signal()
    popup = SimpleNamespace(property=lambda name: False, opened=signal)
    point = SimpleNamespace(toPoint=lambda: "point")
    control = SimpleNamespace(
        boundingRect=lambda: SimpleNamespace(center=lambda: None), mapToScene=lambda _point: point
    )
    monkeypatch.setattr(QtTest.QTest, "mouseClick", lambda *_args, **_kwargs: signal.emit())
    observe = Mock()
    monkeypatch.setattr(module, "observe_scene", observe)
    window = object()
    module.click_popup(window, control, popup, opening=True)
    observe.assert_called_once_with(window)
    assert signal.callbacks == []


def test_noop_data_can_never_wait_the_original_color_assertion_into_passing():
    import json

    from tests.ui.test_qt_accessory_commands import ROSTER_CHILD

    old = [{"key": "ASC2", "powerState": "off"}]
    # A broken producer can leave both view projections equally old. Geometry
    # admission must not use the expected color as its readiness predicate.
    assert module.catalog_binding(json.dumps({"sourceCurrent": True, "rows": old, "model": old, "active": 0}))
    source = next(
        line.lstrip()
        for line in ROSTER_CHILD.splitlines()
        if line.lstrip().startswith("assert row_colors(row) == (expected_fill, expected_border)")
    )
    assertion = ast.parse(source).body[0]
    code = compile(
        ast.fix_missing_locations(ast.Module(body=[assertion], type_ignores=[])), "original-color-assert", "exec"
    )
    with pytest.raises(AssertionError, match="tile colors"):
        exec(
            code,
            {
                "row_colors": lambda _row: ("#51442f", "#8b7652"),
                "row": object(),
                "expected_fill": "#264c40",
                "expected_border": "#567d69",
                "kind": "ASC2",
                "state": 1,
            },
        )


@pytest.fixture
def hold_input(monkeypatch):
    from PySide6 import QtCore, QtGui

    values = {"pressed": False, "active": False, "holdEnabled": True}
    canceled, held = Signal(), Signal()
    handler = SimpleNamespace(property=lambda name: values.get(name), canceled=canceled, heldGesture=held)
    timer = SimpleNamespace(property=lambda name: False if name == "running" else None)
    sent, queued = [], []
    window, item = SimpleNamespace(mapToGlobal=lambda point: point), object()
    monkeypatch.setattr(module, "pointer_handler", lambda _item: (handler, Signal()))
    monkeypatch.setattr(module, "classifier", lambda _handler: timer)
    monkeypatch.setattr(QtGui, "QMouseEvent", lambda kind, *_args: kind)
    monkeypatch.setattr(QtCore.QTimer, "singleShot", lambda _interval, callback: queued.append(callback))

    def deliver(_window, kind):
        sent.append(kind)
        if kind == QtCore.QEvent.Type.MouseButtonPress:
            values.update(pressed=True, active=True)
        elif kind == QtCore.QEvent.Type.MouseMove:
            values.update(pressed=False, active=False)
            canceled.emit()
        else:
            values.update(pressed=False, active=False)

    monkeypatch.setattr(QtCore.QCoreApplication, "sendEvent", deliver)
    return SimpleNamespace(
        window=window,
        item=item,
        values=values,
        canceled=canceled,
        held=held,
        sent=sent,
        queued=queued,
        start=QtCore.QPoint(10, 10),
        end=QtCore.QPoint(10, 130),
    )


def test_cancel_before_hold_threshold_requires_actual_own_cancellation_without_pump(hold_input):
    case = hold_input
    module.cancel_before_hold(case.window, case.item, case.start, case.end)
    assert len(case.sent) == 3
    assert len(case.queued) == 1
    assert case.canceled.callbacks == []


def test_cancel_before_hold_threshold_rejects_noop_delivery_and_old_receipt(hold_input, monkeypatch):
    from PySide6 import QtCore

    case = hold_input
    case.canceled.emit()  # Earlier activity must not acknowledge this gesture.
    monkeypatch.setattr(QtCore.QCoreApplication, "sendEvent", lambda *_args: None)
    with pytest.raises(AssertionError, match="actual pointer cancellation"):
        module.cancel_before_hold(case.window, case.item, case.start, case.end)
    assert case.canceled.callbacks == []


def test_cancel_before_hold_threshold_rejects_hidden_event_pump(hold_input, monkeypatch):
    from PySide6 import QtCore

    case = hold_input
    monkeypatch.setattr(QtCore.QCoreApplication, "sendEvent", lambda *_args: case.queued[0]())
    with pytest.raises(AssertionError, match="must not pump pending timers"):
        module.cancel_before_hold(case.window, case.item, case.start, case.end)
    assert case.canceled.callbacks == []


def test_actual_hold_receipt_is_armed_before_press_and_waits_for_signal(hold_input, monkeypatch):
    from PySide6 import QtCore, QtTest

    case = hold_input
    monkeypatch.setattr(module, "monotonic", lambda: 0)
    monkeypatch.setattr(QtCore.QCoreApplication, "processEvents", lambda: case.held.emit())
    monkeypatch.setattr(QtTest.QTest, "qWait", lambda _milliseconds: None)
    with module.pressed_hold(case.window, case.item, case.start) as receipt:
        assert receipt.events == ()
        assert case.values["pressed"]
        assert len(case.sent) == 1
        assert receipt.wait() == ((),)
    assert case.held.callbacks == []


def test_actual_hold_receipt_rejects_disabled_policy_before_input(hold_input):
    case = hold_input
    case.values["holdEnabled"] = False
    entered = []
    with pytest.raises(AssertionError):
        with module.pressed_hold(case.window, case.item, case.start):
            entered.append(True)
    assert entered == [] and case.sent == []
