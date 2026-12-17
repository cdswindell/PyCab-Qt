#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Observe pending polish through Qt Quick Test's public QML API."""

from PySide6.QtCore import QThread, Qt
from PySide6.QtQml import QQmlApplicationEngine
from shiboken6 import isValid

OBSERVER_NAME = "nativeLayoutPolishObserver"
OBSERVER_QML = b"""
import QtQuick
import QtTest
TestCase {
    name: "NativeLayoutPolishObserver"
    when: false
    optional: true
    visible: false
    function pending(observedWindow) { return isPolishScheduled(observedWindow) }
}
"""


def polish_pending(window):
    """Read window-wide pending work without forcing layout or owning a scene."""
    assert isValid(window), "The native layout window was destroyed"
    assert QThread.currentThread() == window.thread(), "Polish observation belongs to the GUI thread"
    engine = window.findChild(QQmlApplicationEngine, OBSERVER_NAME, Qt.FindChildOption.FindDirectChildrenOnly)
    if engine is None:
        engine = QQmlApplicationEngine(window)
        engine.setObjectName(OBSERVER_NAME)
        engine.loadData(OBSERVER_QML)
        roots = engine.rootObjects()
        assert len(roots) == 1, "The public QtTest polish observer could not be loaded"
        roots[0].setParent(engine)
    assert isValid(engine), "The native polish observer was retired"
    roots = engine.rootObjects()
    assert len(roots) == 1 and isValid(roots[0]), "The public QtTest polish observer is invalid"
    reader = roots[0]
    assert reader.parent() is engine and reader.parentItem() is None, "Polish observation needs QObject-only ownership"
    assert reader.property("when") is False and reader.property("running") is False, "The observer must not run tests"
    assert reader.property("optional") is True, "The observer must not register mandatory tests"
    assert reader.property("completed") is False, "The observer must never have executed tests"
    assert reader.isVisible() is False, "The polish observer must stay outside the visual scene"
    result = reader.pending(window)
    assert type(result) is bool, "The public QtTest polish query must return a boolean"
    return result
