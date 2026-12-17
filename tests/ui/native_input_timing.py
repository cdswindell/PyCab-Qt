#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Selected input producers and stopped-source receipts for native fixtures."""

from time import monotonic
from contextlib import contextmanager
import sys
from typing import Any
from functools import partial

from tests.ui.native_accessory_timing import (
    deliver_retired_callbacks,
    named_popup,
    classifier,
    double_gesture,
    objects,
    observe_scene,
    observed_signal,
    press_guard,
    repeat_timer,
    timer_at,
)


__all__ = [
    "deliver_retired_callbacks",
    "named_popup",
    "classifier",
    "double_gesture",
    "observe_scene",
    "observed_signal",
    "press_guard",
    "repeat_timer",
    "timer_at",
    "INPUT_SETUP",
    "wait_count",
    "event_fence",
    "raw_pointer",
    "retire_button",
    "retire_value_slider",
    "tick_running",
    "popup_transition",
    "value_timer",
    "button_timers",
    "controlled_timers",
    "verify_canceled_button",
    "controlled_clock",
    "tap_pair",
    "step_timer",
    "deck_clock",
]

INPUT_SETUP = r"""
from tests.ui.native_input_timing import (observe_scene, observed_signal, timer_at, repeat_timer,
    wait_count, event_fence, raw_pointer, retire_button, retire_value_slider, tick_running, popup_transition,
    classifier, double_gesture, press_guard, named_popup, value_timer, button_timers,
    controlled_timers, verify_canceled_button, controlled_clock, tap_pair, step_timer,
    deliver_retired_callbacks, deck_clock)
from tests.ui.test_qt_deck import SEQUENTIAL_DOUBLE_TAP
exec(SEQUENTIAL_DOUBLE_TAP, globals())
"""


def wait_count(receipt, count, *, timeout=3):
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtTest import QTest

    deadline = monotonic() + timeout
    while len(receipt.events) < count and monotonic() < deadline:
        QCoreApplication.processEvents()
        QTest.qWait(1)
    assert len(receipt.events) >= count, "The selected producer did not deliver the required callbacks"
    return receipt.events


def event_fence():
    from PySide6.QtCore import QCoreApplication, QTimer
    from PySide6.QtTest import QTest

    done = []
    QTimer.singleShot(0, lambda: done.append(True))
    deadline = monotonic() + 3
    while not done and monotonic() < deadline:
        QCoreApplication.processEvents()
        QTest.qWait(1)
    assert done, "The queued input turn did not return"


def raw_pointer(window: Any, action: str, point: Any, *, device=None):
    from PySide6.QtCore import QCoreApplication, QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    if device is not None:
        from PySide6.QtTest import QTest

        sequence = QTest.touchEvent(window, device, False)
        getattr(sequence, action)(0, point, window)
        sequence.commit(False)
        return
    kind = {
        "press": QEvent.Type.MouseButtonPress,
        "move": QEvent.Type.MouseMove,
        "release": QEvent.Type.MouseButtonRelease,
    }[action]
    button = Qt.MouseButton.NoButton if action == "move" else Qt.MouseButton.LeftButton
    buttons = Qt.MouseButton.NoButton if action == "release" else Qt.MouseButton.LeftButton
    event = QMouseEvent(
        kind, QPointF(point), QPointF(window.mapToGlobal(point)), button, buttons, Qt.KeyboardModifier.NoModifier
    )
    QCoreApplication.sendEvent(window, event)


def retire_button(button):
    """Stop is the Qt GUI timer contract; do not invent a signal after its stop."""
    assert not button.property("pressed") or button.property("interactionCanceled")
    timers = [child for child in objects(button) if child.metaObject().indexOfSignal("triggered()") >= 0]
    assert timers
    for timer in timers:
        assert not timer.property("running"), "The selected button retained an active timer after retirement"
    guard = press_guard(button)
    assert guard.property("canceled") or guard.property("committed") or not button.property("pressed")
    event_fence()


def retire_value_slider(slider):
    from PySide6.QtCore import QMetaObject, Qt

    assert slider.property("controllerDirection") == 0
    timer = next(child for child in objects(slider) if child.objectName() == "cabValueRepeat")
    assert not timer.property("running")
    assert QMetaObject.invokeMethod(timer, "triggered", Qt.ConnectionType.DirectConnection)
    event_fence()


def tick_running(timer):
    from PySide6.QtCore import QMetaObject, Qt

    assert timer.property("running"), "A controlled tick must belong to the active current producer"
    assert QMetaObject.invokeMethod(timer, "triggered", Qt.ConnectionType.DirectConnection)


def popup_transition(window, popup, action, *, opening):
    assert popup.property("opened") is not opening
    signal = popup.opened if opening else popup.closed
    with observed_signal(signal) as phase:
        action()
        phase.wait()
    observe_scene(window)


def value_timer(slider):
    selected = [child for child in objects(slider) if child.objectName() == "cabValueRepeat"]
    assert len(selected) == 1
    return selected[0]


def button_timers(button):
    """Exactly the current FunctionButton's gesture producers, excluding haptics."""
    guard = press_guard(button)
    progress = [child for child in button.children() if child.metaObject().indexOfProperty("elapsed") >= 0]
    assert len(progress) == 1
    selected = (
        timer_at(guard, 180),
        classifier(button),
        timer_at(button, button.property("holdThreshold")),
        timer_at(button, button.property("repeatInterval"), repeat=True),
        progress[0],
    )
    assert len({id(timer) for timer in selected}) == 5
    return selected


def _running(timer):
    value = timer.property("running")
    return timer.isActive() if value is None else value


# Secondary diagnostics must never replace the selected primary/cancellation.
# noinspection PyBroadException
def _note(primary, secondary):
    try:
        primary.add_note(f"Secondary controlled-scheduler cleanup: {secondary!r}")
    except BaseException:
        pass


def _record_retirement(record: list[bool], *_arguments):
    record.append(True)


@contextmanager
def controlled_timers(timers):
    """Control only selected scheduling delivery; keep real input/output live."""
    from PySide6.QtCore import QSignalBlocker
    from shiboken6 import isValid

    timers = tuple(timers)
    assert timers
    assert all(isValid(timer) and not _running(timer) for timer in timers), (
        "A controlled gesture must not inherit a pending producer"
    )
    leases: list[dict[str, Any]] = []
    try:
        for timer in timers:
            destroyed = []

            retired = partial(_record_retirement, destroyed)

            lease = {
                "timer": timer,
                "destroyed": destroyed,
                "retired": retired,
                "original": timer.signalsBlocked(),
                "blocker": None,
            }
            timer.destroyed.connect(retired)
            leases.append(lease)
            lease["blocker"] = QSignalBlocker(timer)
        yield
    finally:
        primary = sys.exception()
        errors: list[BaseException] = []
        for lease in reversed(leases):
            timer, blocker = lease["timer"], lease["blocker"]
            alive = isValid(timer)
            if alive:
                try:
                    assert not _running(timer), "The controlled producer did not retire before restoring delivery"
                except BaseException as error:
                    errors.append(error)
                if blocker is not None:
                    try:
                        blocker.unblock()
                    except BaseException as error:
                        errors.append(error)
                    try:
                        blocker.dismiss()
                    except BaseException as error:
                        errors.append(error)
                try:
                    assert timer.signalsBlocked() == lease["original"]
                    assert timer.destroyed.disconnect(lease["retired"]) is not False
                except BaseException as error:
                    errors.append(error)
            else:
                if not lease["destroyed"]:
                    errors.append(AssertionError("A retired producer has no actual destroyed receipt"))
                if blocker is not None:
                    try:
                        blocker.dismiss()
                    except BaseException as error:
                        errors.append(error)
        if errors:
            cancellation = next((error for error in errors if not isinstance(error, Exception)), None)
            if primary is None or (isinstance(primary, Exception) and cancellation is not None):
                selected = cancellation or errors[0]
                if primary is not None:
                    _note(selected, primary)
                raise selected
            for error in errors:
                _note(primary, error)


def verify_canceled_button(button):
    from PySide6.QtCore import QMetaObject, Qt

    guard = press_guard(button)
    assert button.property("interactionCanceled") and guard.property("canceled")
    retire_button(button)
    # These two callbacks have explicit current-state guards. The stopped,
    # unconditional repeat/classifier callbacks are never manufactured.
    for timer in (timer_at(guard, 180), timer_at(button, button.property("holdThreshold"))):
        assert not timer.property("running") and not timer.signalsBlocked()
        assert QMetaObject.invokeMethod(timer, "triggered", Qt.ConnectionType.DirectConnection)


@contextmanager
def controlled_clock(owner: Any, initial: int = 10000):
    from PySide6.QtCore import QMetaObject, Qt
    from PySide6.QtQml import QQmlEngine, QQmlExpression

    assert owner.property("tapInterval") == 750 and owner.property("holdInterval") == 150
    assert not owner.property("active")
    original = owner.property("timeSource")

    def select(now: int):
        query = QQmlExpression(QQmlEngine.contextForObject(owner), owner, "timeSource = () => " + str(now))
        query.evaluate()
        assert not query.hasError(), query.error().toString()

    try:
        select(initial)
        yield select
    finally:
        primary = sys.exception()
        errors: list[BaseException] = []
        try:
            if primary is not None:
                assert QMetaObject.invokeMethod(owner, "cancel", Qt.ConnectionType.DirectConnection)
            else:
                assert not owner.property("active"), "The controlled gesture must retire before clock restoration"
        except BaseException as error:
            errors.append(error)
        try:
            assert owner.setProperty("timeSource", original) is not False
        except BaseException as error:
            errors.append(error)
        if errors:
            cancellation = next((error for error in errors if not isinstance(error, Exception)), None)
            if primary is None or (isinstance(primary, Exception) and cancellation is not None):
                selected = cancellation or errors[0]
                if primary is not None:
                    _note(selected, primary)
                raise selected
            for error in errors:
                _note(primary, error)


def tap_pair(window, key, point, *, device=None):
    from PySide6.QtCore import QTimer

    queued = []
    with observed_signal(key.clicked) as clicked, observed_signal(key.released) as released:
        QTimer.singleShot(0, lambda: queued.append(True))
        raw_pointer(window, "press", point, device=device)
        assert key.property("pressed")
        raw_pointer(window, "release", point, device=device)
        assert not key.property("pressed") and queued == []
        assert len(clicked.events) == len(released.events) == 1


def step_timer(key):
    steps = key.property("relativeInput")
    assert steps is not None
    return timer_at(steps, 150)


@contextmanager
def deck_clock(initial=None):
    """Inject only the existing Deck module clock, never the process clock."""
    from types import SimpleNamespace
    from unittest.mock import patch
    import time
    import pytrain_ui.qt.deck as module

    now = [time.monotonic() if initial is None else initial]
    original = module.time
    process_clock = time.monotonic

    class Clock:
        @staticmethod
        def read():
            return now[0]

        @staticmethod
        def advance(delta):
            assert delta >= 0
            now[0] += delta

    lease = patch.object(module, "time", SimpleNamespace(monotonic=Clock.read))
    entered = False
    try:
        lease.__enter__()
        entered = True
        assert time.monotonic is process_clock
        yield Clock
    finally:
        primary = sys.exception()
        errors: list[BaseException] = []
        if entered:
            try:
                lease.__exit__(None, None, None)
            except BaseException as error:
                errors.append(error)
        try:
            assert module.time is original and time.monotonic is process_clock
        except BaseException as error:
            errors.append(error)
        if errors:
            cancellation = next((error for error in errors if not isinstance(error, Exception)), None)
            if primary is None or (isinstance(primary, Exception) and cancellation is not None):
                selected = cancellation or errors[0]
                if primary is not None:
                    _note(selected, primary)
                raise selected
            for error in errors:
                _note(primary, error)
