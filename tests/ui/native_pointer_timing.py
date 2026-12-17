#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Actual pointer delivery and a scoped classifier clock for native test sequences."""

from contextlib import contextmanager
import sys


def pointer_event(window, position, kind, *, device=None):
    """Deliver one actual event without a QtTest event-loop pump or delay."""
    from PySide6.QtCore import QCoreApplication, QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtTest import QTest

    if device is not None:
        sequence = QTest.touchEvent(window, device, False)
        getattr(sequence, kind)(0, position.toPoint(), window)
        sequence.commit(False)
        return
    event_type = {
        "press": QEvent.Type.MouseButtonPress,
        "release": QEvent.Type.MouseButtonRelease,
        "move": QEvent.Type.MouseMove,
    }[kind]
    button = Qt.MouseButton.NoButton if kind == "move" else Qt.MouseButton.LeftButton
    buttons = Qt.MouseButton.NoButton if kind == "release" else Qt.MouseButton.LeftButton
    event = QMouseEvent(
        event_type,
        QPointF(position),
        QPointF(window.mapToGlobal(position.toPoint())),
        button,
        buttons,
        Qt.KeyboardModifier.NoModifier,
    )
    QCoreApplication.sendEvent(window, event)


def unprocessed_turn():
    from PySide6.QtCore import QTimer

    delivered = []
    QTimer.singleShot(0, lambda: delivered.append(True))
    return lambda: not delivered


@contextmanager
def classifier_clock(timer):
    """Keep the real interval and timer, changing only its existing clock collaborator."""
    assert timer.property("interval") == 400
    assert not timer.property("running"), "An earlier gesture cannot contribute a pending tap"
    original = timer.property("timeSource")

    def set_time(value):
        from PySide6.QtQml import QQmlEngine, QQmlExpression

        expression = QQmlExpression(QQmlEngine.contextForObject(timer), timer, "timeSource = () => " + str(value))
        expression.evaluate()
        assert not expression.hasError(), expression.error().toString()

    try:
        yield set_time
    finally:
        primary = sys.exception()
        try:
            assert timer.setProperty("timeSource", original) is not False, "The original clock must be restored"
        except BaseException as error:
            if primary is None or (not isinstance(error, Exception) and isinstance(primary, Exception)):
                raise
            # Reporting is secondary to an active failure/cancellation, including note faults.
            # noinspection PyBroadException
            try:
                primary.add_note("Secondary classifier clock cleanup: " + repr(error))
            except BaseException:
                # Diagnostic failures must preserve the chosen primary/cancellation.
                pass
