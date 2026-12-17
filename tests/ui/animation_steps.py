#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Advance a selected real QML animation without sampling the host clock."""

from contextlib import contextmanager
from pathlib import Path
import sys


@contextmanager
def animation_steps(animation, *, message):
    """Borrow an active animation for explicit elapsed positions, then restart it.

    AnimationController drives the original Qt animation and target bindings.
    A stopped or paused source is rejected before control can revive it.
    """
    from PySide6.QtCore import QMetaObject, Qt, QUrl
    from PySide6.QtQml import QQmlComponent, QQmlContext, QQmlEngine
    from shiboken6 import delete

    assert animation.property("running") and not animation.property("paused"), message
    duration = sum(
        child.property("duration") for child in animation.children() if child.property("duration") is not None
    )
    assert duration > 0, "The selected animation must have a finite cycle"
    owner = QQmlEngine.contextForObject(animation)
    assert owner is not None
    context = QQmlContext(owner)
    component = QQmlComponent(owner.engine())
    controller = None
    try:
        context.setContextProperty("selectedAnimation", animation)
        component.setData(
            b"import QtQuick\nAnimationController { animation: selectedAnimation }",
            QUrl.fromLocalFile(str(Path(__file__).with_name("controlled-animation.qml"))),
        )
        assert component.isReady(), [error.toString() for error in component.errors()]
        controller = component.create(context)
        assert controller is not None
        # An already-playing target may not be at the controller's default zero.
        # Traverse the real cycle boundary to establish a fresh initial phase.
        assert controller.setProperty("progress", 1.0)
        assert controller.setProperty("progress", 0.0)

        def advance(elapsed_ms):
            assert 0 <= elapsed_ms <= duration
            assert controller.setProperty("progress", elapsed_ms / duration)

        yield advance
    finally:
        primary, errors = sys.exception(), []

        def detached():
            if controller is not None:
                assert controller.setProperty("animation", None)
                delete(controller)

        def restarted():
            assert QMetaObject.invokeMethod(animation, "restart", Qt.ConnectionType.DirectConnection)

        for action in (detached, lambda: delete(component), lambda: delete(context), restarted):
            try:
                action()
            except BaseException as error:
                errors.append(error)
        if errors:
            cancellation = next((error for error in errors if not isinstance(error, Exception)), None)
            if primary is None:
                raise cancellation or errors[0]
            if isinstance(primary, Exception) and cancellation is not None:
                raise cancellation from primary
            for error in errors:
                # Diagnostic annotation cannot replace the selected primary failure.
                # noinspection PyBroadException
                try:
                    primary.add_note("Animation observation cleanup failed: " + repr(error))
                except BaseException:
                    # Diagnostic annotation must not replace the selected primary failure.
                    pass
