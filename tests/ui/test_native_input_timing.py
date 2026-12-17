#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Counterfactual controls for selected input scheduling and real QML policy."""

import ast
from pathlib import Path
from unittest.mock import Mock
from typing import Any

import pytest
from PySide6.QtCore import QCoreApplication, QTimer, QUrl
from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression
from shiboken6 import delete

from tests.ui import native_input_timing as module


pytestmark = pytest.mark.usefixtures("application")


@pytest.fixture
def application():
    return QCoreApplication.instance() or QCoreApplication([])


def test_selected_delivery_does_not_block_real_input_or_unselected_timer():
    selected, other, input_owner = QTimer(), QTimer(), QTimer()
    records = []
    selected.timeout.connect(lambda: records.append("selected"))
    other.timeout.connect(lambda: records.append("other"))
    input_owner.timeout.connect(lambda: records.append("input"))
    with module.controlled_timers((selected,)):
        selected.timeout.emit()
        other.setSingleShot(True)
        other.start(0)
        module.event_fence()
        input_owner.timeout.emit()
        assert records == ["other", "input"]
    selected.timeout.emit()
    assert records == ["other", "input", "selected"]
    assert not selected.signalsBlocked() and not selected.isActive()


def test_original_blocked_state_is_restored():
    timer = QTimer()
    timer.blockSignals(True)
    with module.controlled_timers((timer,)):
        assert timer.signalsBlocked()
    assert timer.signalsBlocked() and not timer.isActive()


def test_pending_timer_cannot_be_hidden():
    timer = QTimer()
    timer.start(10000)
    entered = Mock()
    try:
        with pytest.raises(AssertionError, match="pending producer"):
            with module.controlled_timers((timer,)):
                entered()
        assert not timer.signalsBlocked()
        entered.assert_not_called()
    finally:
        timer.stop()


def test_nonretired_timer_fails_and_restores_delivery():
    timer = QTimer()
    try:
        with pytest.raises(AssertionError, match="did not retire"):
            with module.controlled_timers((timer,)):
                timer.start(10000)
        assert not timer.signalsBlocked()
    finally:
        timer.stop()


def test_actual_destroyed_receipt_dismisses_blocker_without_dereference():
    timer = QTimer()
    destroyed = []
    timer.destroyed.connect(lambda: destroyed.append(True))
    with module.controlled_timers((timer,)):
        delete(timer)
    assert destroyed == [True]


@pytest.mark.parametrize("primary", [None, ValueError("body"), KeyboardInterrupt(), SystemExit(2)])
@pytest.mark.parametrize("cleanup", [ValueError("unblock"), KeyboardInterrupt(), SystemExit(3)])
def test_all_timer_leases_retire_with_exact_cancellation_precedence(monkeypatch, primary, cleanup):
    from PySide6 import QtCore

    timers = QTimer(), QTimer()
    ledger = []
    real = QtCore.QSignalBlocker

    class Blocker:
        def __init__(self, timer):
            self.timer = timer
            self.delegate = real(timer)

        def unblock(self):
            self.delegate.unblock()
            ledger.append((self.timer, "unblock"))
            Mock(side_effect=cleanup)()

        def dismiss(self):
            ledger.append((self.timer, "dismiss"))
            self.delegate.dismiss()

    monkeypatch.setattr(QtCore, "QSignalBlocker", Blocker)
    expected = primary if isinstance(primary, (KeyboardInterrupt, SystemExit)) else cleanup
    if isinstance(cleanup, Exception) and primary is not None:
        expected = primary
    with pytest.raises(type(expected)) as caught:
        with module.controlled_timers(timers):
            if primary is not None:
                Mock(side_effect=primary)()
    assert caught.value is expected
    assert ledger == [(timers[1], "unblock"), (timers[1], "dismiss"), (timers[0], "unblock"), (timers[0], "dismiss")]
    assert all(not timer.signalsBlocked() for timer in timers)


def test_scoped_clock_keeps_global_time_and_restores_after_cancellation():
    import time
    import pytrain_ui.qt.deck as deck

    original = deck.time
    process_clock = time.monotonic
    cancellation = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt) as caught:
        with module.deck_clock(100) as clock:
            assert deck.time is not original and time.monotonic is process_clock
            assert deck.time.monotonic() == 100
            clock.advance(0.110)
            assert deck.time.monotonic() == 100.110
            Mock(side_effect=cancellation)()
    assert caught.value is cancellation
    assert deck.time is original and time.monotonic is process_clock


@pytest.fixture
def steps(application):
    engine = QQmlEngine()
    component = QQmlComponent(engine)
    source = Path(__file__).parents[2] / "src/pytrain_ui/qt/qml"
    component.setData(
        b'import QtQuick\nimport "."\nRelativeStepInput { control: Item { width: 100; height: 100 } }',
        QUrl.fromLocalFile(str(source / "controlled_relative_step.qml")),
    )
    assert component.status() == QQmlComponent.Status.Ready, [error.toString() for error in component.errors()]
    owner = component.create()
    assert owner is not None
    query = QQmlExpression(QQmlEngine.contextForObject(owner), owner, "timeSource === Date.now")
    assert query.evaluate()[0] is True
    try:
        yield owner, engine
    finally:
        QQmlExpression(QQmlEngine.contextForObject(owner), owner, "cancel()").evaluate()
        delete(owner)
        delete(component)
        delete(engine)
        application.processEvents()


def evaluate(owner: Any, expression: str):
    query = QQmlExpression(QQmlEngine.contextForObject(owner), owner, expression)
    result = query.evaluate()
    assert not query.hasError(), query.error().toString()
    return result[0] if isinstance(result, tuple) else result


@pytest.mark.parametrize("elapsed,expected", [(749, 2), (750, 2), (751, 1)])
def test_real_relative_streak_uses_actual_750_boundary_without_timer_pump(steps, elapsed, expected):
    owner, _engine = steps
    values = []
    owner.moved.connect(values.append)
    with module.controlled_clock(owner) as select:
        evaluate(owner, "press(control, 1, false)")
        assert owner.property("tapCount") == 1 and owner.property("tapDeadline") == 10750
        select(10000 + elapsed)
        evaluate(owner, "press(control, 1, true)")
        evaluate(owner, "holdTimer.triggered()")
        assert owner.property("tapCount") == 0
        assert values == [1, 1, expected]
        assert owner.property("direction") == 1
        evaluate(owner, "release(control)")
        assert not owner.property("active")
    # Confirm the default provider itself is restored, not an equivalent constant.
    assert evaluate(owner, "timeSource === Date.now") is True


def test_expired_hold_callback_cannot_emit_after_release(steps):
    owner, _engine = steps
    values = []
    owner.moved.connect(values.append)
    with module.controlled_clock(owner):
        evaluate(owner, "press(control, -1, true)")
        evaluate(owner, "release(control)")
        checkpoint = tuple(values)
        evaluate(owner, "holdTimer.triggered()")
        assert tuple(values) == checkpoint == (-1,)


# Exact keys from the extracted native helper preserve the Qt API spelling.
# noinspection SpellCheckingInspection
def test_actual_queued_router_callback_uses_selected_clock_and_preserves_default():
    from threading import Event
    from types import SimpleNamespace
    from tests.ui.test_qt_relative_throttles import RECORDED_SENDERS_SETUP

    tree = ast.parse(RECORDED_SENDERS_SETUP)
    function = next(
        node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "queued_router_tick"
    )
    ticks = []
    process_read = Mock(return_value=900.0)
    namespace: dict[str, Any] = {
        "Event": Event,
        "QTimer": SimpleNamespace(singleShot=lambda _delay, call: call()),
        "monotonic": process_read,
        "wait_until": lambda ready, _message: ready(),
    }
    exec(compile(ast.Module(body=[function], type_ignores=[]), "<actual queued router callback>", "exec"), namespace)
    router = SimpleNamespace(tick=ticks.append)
    namespace["queued_router_tick"](router, lambda: 100.110)
    assert ticks == [100.110]
    process_read.assert_not_called()
    namespace["queued_router_tick"](router)
    process_read.assert_called_once_with()
    assert ticks == [100.110, 900.0]


def test_partial_timer_lease_failure_restores_previous_owner(monkeypatch):
    from PySide6 import QtCore

    timers = QTimer(), QTimer()
    real = QtCore.QSignalBlocker
    failure = ValueError("second lease")
    calls = []

    def construct(timer: Any) -> Any:
        calls.append(timer)
        if len(calls) == 2:
            Mock(side_effect=failure)()
        return real(timer)

    monkeypatch.setattr(QtCore, "QSignalBlocker", construct)
    entered = Mock()
    with pytest.raises(ValueError) as caught:
        with module.controlled_timers(timers):
            entered()
    assert caught.value is failure
    entered.assert_not_called()
    assert calls == list(timers) and all(not timer.signalsBlocked() for timer in timers)


def test_noop_unblock_cannot_be_accepted(monkeypatch):
    from PySide6 import QtCore

    timer = QTimer()
    real = QtCore.QSignalBlocker

    class NoopBlocker:
        def __init__(self, owner):
            self.delegate = real(owner)

        def unblock(self):
            pass

        def dismiss(self):
            self.delegate.dismiss()

    monkeypatch.setattr(QtCore, "QSignalBlocker", NoopBlocker)
    try:
        with pytest.raises(AssertionError):
            with module.controlled_timers((timer,)):
                pass
        assert timer.signalsBlocked()
    finally:
        timer.blockSignals(False)


@pytest.mark.parametrize("primary", [None, ValueError("body"), KeyboardInterrupt(), SystemExit(2)])
@pytest.mark.parametrize("cleanup", [ValueError("clock restoration"), KeyboardInterrupt(), SystemExit(3)])
def test_deck_clock_restoration_preserves_exact_primary_and_cancellation(monkeypatch, primary, cleanup):
    from unittest.mock import patch
    import time
    import pytrain_ui.qt.deck as deck

    original = deck.time
    real_patch = patch.object
    process_clock = time.monotonic
    restored = []

    class Lease:
        def __init__(self, delegate):
            self.delegate = delegate

        def __enter__(self):
            return self.delegate.__enter__()

        def __exit__(self, *arguments):
            self.delegate.__exit__(*arguments)
            restored.append(True)
            Mock(side_effect=cleanup)()

    monkeypatch.setattr(patch, "object", lambda *args, **kwargs: Lease(real_patch(*args, **kwargs)))
    expected = primary if isinstance(primary, (KeyboardInterrupt, SystemExit)) else cleanup
    if isinstance(cleanup, Exception) and primary is not None:
        expected = primary
    with pytest.raises(type(expected)) as caught:
        with module.deck_clock(100):
            if primary is not None:
                Mock(side_effect=primary)()
    assert caught.value is expected
    assert restored == [True] and deck.time is original and time.monotonic is process_clock
