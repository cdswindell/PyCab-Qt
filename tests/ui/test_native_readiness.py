#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Native readiness rejects hidden/zero-size scenes and reacquires replacements."""

import pytest

from tests.ui.native_deck_support import run_native_program


# QML and Qt identifiers retain their public API spelling.
# noinspection SpellCheckingInspection
READINESS_CHILD = r'''
import sys
import traceback
from PySide6.QtCore import QObject, QTimer, Qt
from shiboken6 import delete
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest
from tests.ui.native_deck_support import when_native_ready, wait_for_native_target

app = QGuiApplication([])
engine = QQmlApplicationEngine()
engine.loadData(b"""
import QtQuick
import QtQuick.Controls.Basic
ApplicationWindow {
    id: root
    width: 220
    height: 120
    visible: false
    property int clicks: 0
    property var current
    Component.onCompleted: current = initialTarget
    Button {
        id: initialTarget
        objectName: "target"
        property int generation: 1
        x: 20; y: 20; width: 80; height: 40
        onClicked: root.clicks++
    }
    Component {
        id: replacement
        Button {
            objectName: "target"
            property int generation: 2
            x: 120; y: 20; width: 80; height: 40
            onClicked: root.clicks++
        }
    }
    function replaceTarget() {
        current.visible = false
        current.destroy()
        current = replacement.createObject(root.contentItem)
    }
}
""")
assert engine.rootObjects()
window = engine.rootObjects()[0]
assert isinstance(window, QQuickWindow)
mode = sys.argv[1]
failures = []
completed = []

def checks():
    try:
        assert window.isVisible() and window.isExposed()
        assert window.isSceneGraphInitialized()
        if mode == "zero":
            window.property("current").setWidth(0)
            try:
                wait_for_native_target(window, lambda: window.property("current"), timeout=.12)
            except AssertionError as error:
                assert "positive visible hit geometry" in str(error)
            else:
                raise AssertionError("A zero-width target must never be considered ready")
            assert window.property("clicks") == 0
        else:
            if mode == "replacement":
                def replace():
                    expression = QQmlExpression(engine.rootContext(), window, "replaceTarget()")
                    expression.evaluate()
                    assert not expression.hasError(), expression.error().toString()
                QTimer.singleShot(0, replace)
            target, point = wait_for_native_target(window, lambda: window.property("current"))
            assert target.property("generation") == (2 if mode == "replacement" else 1)
            assert window.property("clicks") == 0, "Readiness must not synthesize an action"
            QTest.mouseClick(window, Qt.LeftButton, pos=point)
            assert window.property("clicks") == 1, "The physical event must reach the resolved target"
        completed.append(True)
    except Exception:
        failures.append(traceback.format_exc())
    finally:
        app.exit(1 if failures else 0)

def lookup():
    if mode == "query-error":
        raise ValueError("intentional lookup error")
    if mode == "retired-error":
        retired = QObject()
        delete(retired)
        raise AttributeError("retired lookup error", name="missing", obj=retired)
    return window

def run_checks():
    if mode == "checks-error":
        raise ValueError("intentional checks error")
    checks()

when_native_ready(app, run_checks, window_query=lookup,
                  on_failure=failures.append, timeout=.12 if mode == "hidden" else 5)
# The helper returns while construction is unfinished; it never forces the
# production window visible or enters a nested wait that blocks construction.
assert not completed and not window.isVisible()
if mode not in ("hidden", "query-error", "retired-error"):
    window.show()
result = app.exec()
if mode == "hidden":
    assert result == 1 and not completed
    assert len(failures) == 1 and "'visible': False" in failures[0], failures
elif mode in ("query-error", "checks-error", "retired-error"):
    assert result == 1 and not completed
    message = {"query-error": "intentional lookup error", "checks-error": "intentional checks error",
               "retired-error": "retired lookup error"}[mode]
    assert len(failures) == 1 and message in failures[0], failures
else:
    assert result == 0 and completed == [True] and not failures, failures
print("NATIVE_READINESS_OK", mode)
'''


@pytest.mark.qt_gui
@pytest.mark.parametrize(
    "mode", ["hidden", "zero", "replacement", "ready", "query-error", "checks-error", "retired-error"]
)
def test_native_readiness_requires_an_exposed_window_and_a_live_hit_target(mode):
    pytest.importorskip("PySide6")
    result = run_native_program(READINESS_CHILD, arguments=(mode,), timeout=12)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "NATIVE_READINESS_OK" in result.stdout
