#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Native ScopeBar wiring, independent of full-application navigation work."""

import os

import pytest

from tests.ui.native_deck_support import run_native_program


# This fixture imports the unchanged production components and exact Qt APIs.
# noinspection SpellCheckingInspection
SCOPE_INPUT_CHILD = r'''
import os
import sys
import traceback
from pathlib import Path
from PySide6.QtCore import QObject, QCoreApplication, QEvent, QPointF, Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from shiboken6 import isValid
from tests.ui.native_deck_support import when_native_ready, wait_for_native_target, wait_for_native_layout, visual_named

QQuickStyle.setStyle('Basic')
app = QGuiApplication([])
engine = QQmlEngine(app)
component = QQmlComponent(engine)
QObject.setParent(component, engine)
qml = Path('src/pytrain_ui/qt/qml').resolve()
component.setData(b"""
import QtQuick
import QtQuick.Controls
import "."
ApplicationWindow {
    width: 720; height: 180; visible: true
    ScopeBar {
        objectName: "scopeInputBar"
        x: 20; y: 20; width: parent.width - 40
        height: implicitHeight
        currentScope: "ENGINE"
    }
}
""", QUrl.fromLocalFile(str(qml / 'scope_input_fixture.qml')))
assert component.status() == QQmlComponent.Status.Ready, [error.toString() for error in component.errors()]
window = component.create()
assert window is not None
QObject.setParent(window, app)
failures, completed, events = [], [], []
root_destroyed, engine_destroyed, component_destroyed = [], [], []
window.destroyed.connect(lambda: root_destroyed.append(True))
engine.destroyed.connect(lambda: engine_destroyed.append(True))
component.destroyed.connect(lambda: component_destroyed.append(True))
bar = window.findChild(QQuickItem, 'scopeInputBar')
assert bar is not None
bar.scopePressed.connect(lambda scope, keypad: events.append((scope, keypad)))
device = QTest.createTouchDevice()
use_touch = os.environ['SCOPE_INPUT_DEVICE'] == 'touch'

def checks():
    try:
        for profile, width, expected in (('pi', 720, 84), ('pycab', 800, 84), ('deck', 639, 64)):
            window.resize(width, 180)
            bar.setProperty('compactHeight', profile == 'deck')
            wait_for_native_layout(window, lambda: (bar,))
            assert bar.height() == expected, profile
            def current_key():
                key = visual_named(bar, 'scopeButton-ENGINE')
                return key if key is not None and key.window() is window else None
            key, _ = wait_for_native_target(window, current_key)
            assert key is current_key()
            assert key.property('distinguishDoubleClick') and key.property('immediateSingleTap')
            first = key.mapToScene(QPointF(10, key.height() / 2)).toPoint()
            second = key.mapToScene(QPointF(key.width() - 10, key.height() / 2)).toPoint()
            assert first != second
            events.clear()
            if use_touch:
                QTest.touchEvent(window, device).press(0, first, window).commit()
                QTest.touchEvent(window, device).release(0, first, window).commit()
                assert events == [('ENGINE', False)], 'The first release must navigate immediately'
                QTest.touchEvent(window, device).press(0, second, window).commit()
                QTest.touchEvent(window, device).release(0, second, window).commit()
            else:
                QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, first, delay=0)
                QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, first, delay=0)
                assert events == [('ENGINE', False)], 'The first release must navigate immediately'
                QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, second, delay=0)
                QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, second, delay=0)
            assert events == [('ENGINE', False), ('ENGINE', True)], (profile, use_touch, events)
            print('SCOPE_NATIVE_DOUBLE_COMPLETE', profile, 'touch' if use_touch else 'mouse', flush=True)
        completed.append(True)
    except BaseException:
        traceback.print_exc()
        failures.append(True)
    finally:
        app.quit()

when_native_ready(app, checks, window_query=lambda: window, on_failure=failures.append)
try:
    result = app.exec()
    assert result == 0 and not failures and completed == [True]
finally:
    # Retire the actual QML root on the GUI thread before its engine/context.
    primary = sys.exception()
    errors = []
    for owned in (window, engine):
        try:
            if isValid(owned):
                owned.deleteLater()
                QCoreApplication.sendPostedEvents(owned, QEvent.Type.DeferredDelete)
        except BaseException as error:
            errors.append(error)
    if errors:
        if primary is not None:
            for error in errors:
                primary.add_note('Scope fixture cleanup also failed: ' + type(error).__name__)
        else:
            raise next((error for error in errors if not isinstance(error, Exception)), errors[0])
assert root_destroyed == [True] and engine_destroyed == [True] and component_destroyed == [True]
print('SCOPE_INPUT_COMPLETED', flush=True)
'''


# The approved PyCab profile label is an exact fixture key.
# noinspection SpellCheckingInspection
@pytest.mark.qt_gui
@pytest.mark.parametrize("device", ["mouse", "touch"])
def test_scope_bar_native_double_input_is_independent_of_application_navigation(device):
    result = run_native_program(
        SCOPE_INPUT_CHILD,
        environment=dict(os.environ, SCOPE_INPUT_DEVICE=device),
        timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ReferenceError" not in result.stderr, result.stderr
    assert "TypeError:" not in result.stderr, result.stderr
    assert "Binding loop" not in result.stderr, result.stderr
    assert "SCOPE_INPUT_COMPLETED" in result.stdout
    for profile in ("pi", "pycab", "deck"):
        assert f"SCOPE_NATIVE_DOUBLE_COMPLETE {profile} {device}" in result.stdout
