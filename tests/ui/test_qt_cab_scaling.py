#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Native cab scaling preserves physical bounds, popup geometry, and pointer input."""

import pytest

from tests.ui.native_deck_support import run_native_program


# This isolated child uses the public Qt API names and existing cab object names.
# noinspection SpellCheckingInspection
SCALING_PROGRAM = r"""
import sys
import traceback
from unittest.mock import Mock, patch
from PySide6.QtCore import QObject, QPointF, Qt, QMetaObject, qInstallMessageHandler
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from pytrain.protocol.constants import CommandScope
from src.pytrain_ui.qt.app import run_cab, run_deck
from tests.ui.native_deck_support import native_window, populate_deck_store, wait_for_native_layout, when_native_ready
from tests.ui.native_accessory_timing import observed_signal

kind, scale = sys.argv[1], float(sys.argv[2])
width, height = (1280, 800) if kind == 'deck' else (720, 1280)
store = populate_deck_store()
failures, warnings = [], []

def capture(_kind, _context, message):
    if '.qml' in message or 'Cannot find member' in message:
        warnings.append(message)

qInstallMessageHandler(capture)

def create_application(argv):
    application = QGuiApplication(argv)
    def checks():
        try:
            window = native_window(application, kind)
            assert (window.width(), window.height()) == (width, height)
            surface = window.findChild(QObject, 'cabScaledSurface')
            assert surface is not None
            wait_for_native_layout(window, lambda: (surface,))
            assert abs(surface.width() * scale - width) < 0.01
            assert abs(surface.height() * scale - height) < 0.01
            assert surface.property('scale') == scale
            workspace = window.property('leftPane' if kind == 'deck' else 'workspace')
            scope_bar = workspace.findChild(QObject, 'cabScopeBar')
            assert scope_bar is not None and scope_bar.isVisible()
            wait_for_native_layout(window, lambda: (surface, scope_bar))
            origin = scope_bar.mapToScene(QPointF(0, 0))
            edge = scope_bar.mapToScene(QPointF(scope_bar.width(), scope_bar.height()))
            assert abs(edge.y() - origin.y() - scope_bar.height() * scale) < 0.01
            assert 0 <= origin.x() < edge.x() <= width
            assert 0 <= origin.y() < edge.y() <= height
            def check_emergency_keys():
                keys = [key for key in window.findChildren(QObject, 'allStopButton')
                        if key.isVisible() and key.isEnabled()]
                assert len(keys) >= (2 if kind == 'deck' else 1)
                for key in keys:
                    start = key.mapToScene(QPointF(0, 0))
                    end = key.mapToScene(QPointF(key.width(), key.height()))
                    assert 0 <= start.x() < end.x() <= window.width()
                    assert 0 <= start.y() < end.y() <= window.height()
            check_emergency_keys()
            menu = workspace.findChild(QObject, 'cabNavigationMenu')
            with observed_signal(menu.opened) as opened:
                assert QMetaObject.invokeMethod(menu, 'open', Qt.DirectConnection)
                opened.wait()
            close = workspace.findChild(QObject, 'cabNavigationCloseButton')
            wait_for_native_layout(window, lambda: (surface, scope_bar, menu.property('contentItem'), close))
            assert menu.property('opened') and close.isVisible() and close.isEnabled()
            check_emergency_keys()
            overlay = close.parentItem()
            while overlay is not None and overlay.metaObject().className() != 'QQuickOverlay':
                overlay = overlay.parentItem()
            assert overlay is not None
            assert abs(overlay.width() * scale - width) < 0.01
            assert abs(overlay.height() * scale - height) < 0.01
            top_left = close.mapToScene(QPointF(0, 0))
            bottom_right = close.mapToScene(QPointF(close.width(), close.height()))
            assert abs(bottom_right.y() - top_left.y() - close.height() * scale) < 0.01
            assert 0 <= top_left.x() < bottom_right.x() <= width
            assert 0 <= top_left.y() < bottom_right.y() <= height
            with observed_signal(menu.closed) as closed:
                QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier,
                                 close.mapToScene(close.boundingRect().center()).toPoint())
                closed.wait()
            assert not menu.property('visible')
            # Resizing must preserve logical coverage; no stale overlay dimensions.
            window.setWidth(width + 120)
            wait_for_native_layout(window, lambda: (surface, scope_bar))
            assert abs(surface.width() * scale - window.width()) < 0.01
            with observed_signal(menu.opened) as opened:
                assert QMetaObject.invokeMethod(menu, 'open', Qt.DirectConnection)
                opened.wait()
            wait_for_native_layout(window, lambda: (surface, scope_bar, menu.property('contentItem'), close))
            assert menu.property('opened')
            assert close.mapToScene(close.boundingRect().bottomRight()).x() <= window.width()
            with observed_signal(menu.closed) as closed:
                QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier,
                                 close.mapToScene(close.boundingRect().center()).toPoint())
                closed.wait()
            assert not menu.property('visible')
        except Exception:
            traceback.print_exc()
            failures.append(True)
        finally:
            application.quit()
    when_native_ready(application, checks, window_query=lambda: native_window(application, kind),
                      on_failure=failures.append)
    return application

with patch('PySide6.QtGui.QGuiApplication', side_effect=create_application), \
     patch('pytrain.utils.host_info.is_steam_deck', return_value=False), \
     patch('pytrain.comm.command_listener.CommandDispatcher.get', return_value=Mock()), \
     patch('pytrain.protocol.command_req.CommandReq.send'), \
     patch('pytrain.protocol.sequence.ramp_speed_req.RampSpeedReq.send'), \
     patch('pytrain.pdi.pdi_req.PdiReq.send'):
    launch = run_deck if kind == 'deck' else run_cab
    result = launch(CommandScope.ENGINE, 1, [], width=width, height=height,
                    full_screen=False, scale_by=scale)
assert result == 0
assert not warnings, warnings
assert not failures
print('CAB_SCALING_OK')
"""


@pytest.mark.qt_gui
@pytest.mark.parametrize("kind", ["cab", "deck"])
@pytest.mark.parametrize("scale", [0.8, 1.0, 1.25])
def test_cab_scaling_keeps_popups_and_pointer_input_in_display_bounds(kind: str, scale: float):
    result = run_native_program(SCALING_PROGRAM, arguments=(kind, str(scale)), timeout=45)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "CAB_SCALING_OK" in result.stdout
