#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Production-bound scene, timer and gesture receipts for accessory native tests."""

from __future__ import annotations

from contextlib import contextmanager
import sys
import json
from time import monotonic


def _cancellation(error):
    return error is not None and not isinstance(error, Exception)


# Secondary-report faults are never authoritative over the selected outcome.
# noinspection PyBroadException
def _secondary(primary, error):
    # Secondary diagnostics must preserve even cancellation identities.
    try:
        primary.add_note(f"Secondary accessory observer cleanup: {error!r}")
    # noinspection PyBroadException
    except BaseException:
        # A diagnostic note must not replace the selected primary outcome.
        pass


@contextmanager
def observed_signal(signal):
    """Observe this exact signal; elapsed time is a failure watchdog only."""
    events = []

    def received(*arguments):
        events.append(arguments)

    signal.connect(received)

    class Receipt:
        @staticmethod
        def wait(*, timeout=3):
            from PySide6.QtCore import QCoreApplication
            from PySide6.QtTest import QTest

            deadline = monotonic() + timeout
            while not events and monotonic() < deadline:
                QCoreApplication.processEvents()
                QTest.qWait(1)
            assert events, "The selected production signal was not delivered"
            return tuple(events)

        @property
        def events(self):
            return tuple(events)

    try:
        yield Receipt()
    finally:
        primary = sys.exception()
        try:
            if signal.disconnect(received) is False:
                raise AssertionError("Accessory observer disconnect was not acknowledged")
        except BaseException as error:
            if primary is None or (_cancellation(error) and not _cancellation(primary)):
                if primary is not None:
                    _secondary(error, primary)
                raise
            _secondary(primary, error)


def objects(parent):
    yield parent
    for child in parent.children():
        yield from objects(child)


def _property(item, name):
    return item.metaObject().indexOfProperty(name) >= 0


def scene_items(window):
    """Current scene owners, without expected bounds, text, state or model counts."""
    content = window.contentItem()
    return (
        content,
        *(child for child in content.childItems() if child.isVisible() and child.width() > 0 and child.height() > 0),
    )


def observe_scene(window, *, binding=None):
    from tests.ui.native_deck_support import wait_for_native_layout

    def current_items():
        return scene_items(window) if binding is None or binding() else None

    return wait_for_native_layout(window, current_items)


def catalog_binding(payload, *, allow_active=False):
    """Current controller/ordered row data, including deferred quick-action retirement."""
    if not isinstance(payload, str):
        return False
    state = json.loads(payload)
    if not isinstance(state, dict) or state.get("sourceCurrent") is not True:
        return False
    active, rows, model = state.get("active"), state.get("rows"), state.get("model")
    if type(active) is not int or active < 0 or not isinstance(rows, list) or not isinstance(model, list):
        return False
    if active:
        return allow_active
    return rows == model


def classifier(pointer):
    candidates = [child for child in objects(pointer) if _property(child, "firstTapTime")]
    assert len(candidates) == 1, "The current control must own one actual double-tap classifier"
    return candidates[0]


def pointer_handler(item):
    if _property(item, "pressed") and item.metaObject().indexOfSignal("doubleClicked()") >= 0:
        return item, item.doubleClicked
    handlers = [child for child in objects(item) if _property(child, "tapWindow")]
    assert len(handlers) == 1, "The current artwork must own one actual tap handler"
    return handlers[0], handlers[0].tappedTwice


def double_gesture(window, item, gesture, *, current, device=None, fractions=(0.2, 0.8)):
    from PySide6.QtCore import QPointF

    pointer, signal = pointer_handler(item)
    points = tuple(item.mapToScene(QPointF(item.width() * fraction, item.height() / 2)) for fraction in fractions)
    gesture(window, item, pointer, classifier(pointer), signal, points, current=current, device=device)


def timer_at(owner, interval, *, repeat=False):
    candidates = [
        child
        for child in objects(owner)
        if child.metaObject().indexOfSignal("triggered()") >= 0
        and child.property("interval") == interval
        and child.property("repeat") is repeat
    ]
    assert len(candidates) == 1, "The selected owner must have one matching actual timer"
    return candidates[0]


def repeat_timer(control):
    sessions = [
        child for child in objects(control) if _property(child, "activeSource") and child.property("control") is control
    ]
    assert len(sessions) == 1, "The current input must own one production SliderInteraction"
    session = sessions[0]
    return timer_at(session, max(1, session.property("repeatInterval")), repeat=True)


def deliver_retired_callbacks(control):
    """Prove source retirement, then deliver its real stale callbacks once."""
    from PySide6.QtCore import QMetaObject, Qt

    owners = [
        child for child in objects(control) if _property(child, "activeSource") or _property(child, "tapDeadline")
    ]
    assert owners, "The original relative input owners must remain inspectable"
    for owner in owners:
        assert not owner.property("active"), "The original relative input must be retired"
        timers = [child for child in owner.children() if child.metaObject().indexOfSignal("triggered()") >= 0]
        assert timers
        for timer in timers:
            assert not timer.property("running"), "A retired source must not retain a running timer"
            assert QMetaObject.invokeMethod(timer, "triggered", Qt.ConnectionType.DirectConnection)


@contextmanager
def pressed_hold(window, item, point):
    from PySide6.QtCore import QCoreApplication, QEvent, QPointF, QTimer, Qt
    from PySide6.QtGui import QMouseEvent

    handler, _signal = pointer_handler(item)
    assert handler.property("holdEnabled")
    queued = []
    with observed_signal(handler.heldGesture) as held:
        QTimer.singleShot(0, lambda: queued.append(True))
        event = QMouseEvent(
            QEvent.Type.MouseButtonPress,
            QPointF(point),
            QPointF(window.mapToGlobal(point)),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        QCoreApplication.sendEvent(window, event)
        assert queued == [] and handler.property("pressed")
        yield held


def press_until_held(window, item, point):
    with pressed_hold(window, item, point) as held:
        held.wait()


def cancel_before_hold(window, item, start, end):
    """Deliver the entire pre-threshold drag without pumping the hold timer."""
    from PySide6.QtCore import QCoreApplication, QEvent, QPointF, QTimer, Qt
    from PySide6.QtGui import QMouseEvent

    handler, _signal = pointer_handler(item)
    queued = []
    with observed_signal(handler.canceled) as canceled:
        QTimer.singleShot(0, lambda: queued.append(True))
        for kind, point, button, buttons in (
            (QEvent.Type.MouseButtonPress, start, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton),
            (QEvent.Type.MouseMove, end, Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton),
            (QEvent.Type.MouseButtonRelease, end, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton),
        ):
            event = QMouseEvent(
                kind,
                QPointF(point),
                QPointF(window.mapToGlobal(point)),
                button,
                buttons,
                Qt.KeyboardModifier.NoModifier,
            )
            QCoreApplication.sendEvent(window, event)
            assert queued == [], "A pre-threshold cancellation must not pump pending timers"
        assert canceled.events, "The originating row's actual pointer cancellation must be delivered"
        assert not handler.property("pressed") and not handler.property("active")
        assert not classifier(handler).property("running")


def press_guard(item):
    candidates = [
        child
        for child in objects(item)
        if _property(child, "committed") and _property(child, "scrollable") and child.property("control") is item
    ]
    assert len(candidates) == 1, "The current button must own one actual ScrollPressGuard"
    return candidates[0]


def named_popup(window, name):
    from PySide6.QtCore import QObject

    popup = window.findChild(QObject, name)
    assert popup is not None and popup.metaObject().indexOfSignal("opened()") >= 0
    return popup


def control_popup(control):
    from PySide6.QtQml import QQmlEngine, QQmlExpression

    # Reading the actual public property creates a lazy style popup before arming
    # its signal; it neither opens the popup nor pumps events.
    expression = QQmlExpression(QQmlEngine.contextForObject(control), control, "popup")
    expression.evaluate()
    assert not expression.hasError(), expression.error().toString()
    popups = [child for child in objects(control) if child.metaObject().indexOfSignal("opened()") >= 0]
    assert len(popups) == 1, "The current picker must own one actual popup"
    return popups[0]


def click_popup(window, control, popup, *, opening):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    assert popup.property("opened") is not opening, "The intended popup must start in the opposite phase"
    signal = popup.opened if opening else popup.closed
    with observed_signal(signal) as phase:
        point = control.mapToScene(control.boundingRect().center()).toPoint()
        QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=point)
        phase.wait()
    observe_scene(window)
