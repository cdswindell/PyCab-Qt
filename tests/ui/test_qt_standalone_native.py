#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""The standalone tools host the existing Qt panels, touch keys, and edit guards."""

import pytest

from tests.ui.native_deck_support import run_native_program


# Qt identifiers in the isolated native program retain their framework spelling.
# noinspection SpellCheckingInspection
STANDALONE_PROGRAM = r"""
import sys
import traceback
from unittest.mock import Mock, patch
from PySide6.QtCore import QObject, QMetaObject, QTimer, Qt, qInstallMessageHandler
from PySide6.QtGui import QGuiApplication
from pytrain_ui.qt.app_icon import tools_icon
from PySide6.QtQml import QQmlEngine, QQmlExpression
from pytrain_ui.qt.app import run_standalone
from tests.ui.native_deck_support import native_window, populate_deck_store, wait_until, when_native_ready

panel, width, height, scale_by = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), float(sys.argv[4])
store = populate_deck_store()
failures = []
warnings = []

def capture(_kind, _context, message):
    if '.qml' in message or 'Cannot find member' in message:
        warnings.append(message)

qInstallMessageHandler(capture)

def evaluate(window, source):
    expression = QQmlExpression(QQmlEngine.contextForObject(window), window, source)
    result = expression.evaluate()
    assert not expression.hasError(), expression.error().toString()
    return result[0] if isinstance(result, tuple) else result

def create_application(argv):
    application = QGuiApplication(argv)
    def checks():
        try:
            window = native_window(application, 'standalone')
            assert window.objectName() == 'standalonePanelWindow'
            expected_icon = tools_icon()
            assert not expected_icon.isNull()
            assert application.windowIcon().pixmap(64, 64).toImage() == expected_icon.pixmap(64, 64).toImage()
            assert window.width() == width and window.height() == height
            context = QQmlEngine.contextForObject(window)
            assert context.contextProperty('standalonePanel') == panel
            stop = next((key for key in window.findChildren(QObject, 'allStopButton') if key.isVisible()), None)
            assert stop is not None and stop.isVisible() and stop.isEnabled()
            assert stop.mapToScene(stop.boundingRect().bottomRight()).y() <= height
            if panel == 'routes':
                view = evaluate(window, 'routesView')
                assert view.objectName() == 'standaloneRoutesView'
                title = view.findChild(QObject, 'cabMenuTitleLabel')
                assert title is not None and title.property('text') == 'Routes'
                assert view.property('cabMenuEnabled') is False
                assert not title.parentItem().parentItem().isEnabled()
                controller = context.contextProperty('routeOpsController')
                wait_until(lambda: len(controller.rows) > 0)
                assert any(row['tmccId'] == 12 for row in controller.rows)
                roster = window.findChild(QObject, 'operationsRoster')
                scroll_bar = roster.findChild(QObject, 'operationsRosterScrollBar')
                tabs = window.findChild(QObject, 'routeFilterTabs')
                tab_bar = tabs.findChild(QObject, 'rosterFilterScrollBar')
                assert roster is not None and scroll_bar is not None
                assert tabs is not None and tab_bar is not None
                overflows = roster.property('contentHeight') > roster.height()
                wait_until(lambda: scroll_bar.isVisible() == overflows)
                if overflows:
                    evaluate(window, 'routesView.inputRoster.positionViewAtEnd()')
                    wait_until(lambda: roster.property('atYEnd'))
                    assert roster.property('contentY') > 0
                else:
                    assert scroll_bar.property('gutterWidth') == 0
                # Test both fitting and overflowing tabs independently of UI scaling.
                window.setWidth(1200)
                wait_until(lambda: tabs.property('contentWidth') <= tabs.width()
                           and not tab_bar.isVisible())
                assert not tab_bar.isVisible(), 'Fitting Route tabs must hide their scrollbar'
                # Narrowing the actual host must reveal the tab bar below the tabs.
                window.setWidth(400)
                wait_until(lambda: tabs.property('contentWidth') > tabs.width()
                           and tab_bar.isVisible()
                           and tab_bar.y() >= tabs.property('tabHeight'))
                assert tabs.height() >= tabs.property('tabHeight') + tab_bar.height()
                window.setWidth(1200)
                wait_until(lambda: tabs.property('contentWidth') <= tabs.width()
                           and not tab_bar.isVisible())
                window.setWidth(width)
                evaluate(window, 'routesView.openAddRoute()')
                field = window.findChild(QObject, 'routeNameField')
                assert field is not None
                field.setProperty('text', 'Standalone route draft')
            else:
                view = evaluate(window, 'lcsView')
                assert view.property('visible')
                controller = context.contextProperty('lcsConfigController')
                assert len(controller.devices) >= 4
                controller.selectDevice('asc2')
            wait_until(lambda: bool(window.property('hasUnsavedChanges')))
            assert window.close() is False
            confirmation = window.findChild(QObject, 'discardChangesConfirmation')
            wait_until(lambda: confirmation.property('visible'))
            assert window.title() != 'accepted'
            assert stop.isVisible() and stop.isEnabled()
            keep = window.findChild(QObject, 'standaloneKeepEditing')
            assert QMetaObject.invokeMethod(keep, 'clicked', Qt.DirectConnection)
            wait_until(lambda: not confirmation.property('visible'))
            assert window.property('hasUnsavedChanges')
            evaluate(window, 'requestExit(function() { host.title = "accepted" })')
            wait_until(lambda: confirmation.property('visible'))
            discard = window.findChild(QObject, 'standaloneDiscardChanges')
            assert QMetaObject.invokeMethod(discard, 'clicked', Qt.DirectConnection)
            wait_until(lambda: window.title() == 'accepted')
        except Exception:
            traceback.print_exc()
            failures.append(True)
        finally:
            for window in application.allWindows():
                if window.objectName() == 'standalonePanelWindow':
                    window.setProperty('discardOnClose', True)
            application.quit()
    when_native_ready(application, checks,
                      window_query=lambda: native_window(application, 'standalone'),
                      on_failure=failures.append)
    return application

with patch('PySide6.QtGui.QGuiApplication', side_effect=create_application), \
     patch('pytrain.comm.command_listener.CommandDispatcher.get', return_value=Mock()), \
     patch('pytrain.protocol.command_req.CommandReq.send'), \
     patch('pytrain.protocol.sequence.ramp_speed_req.RampSpeedReq.send'), \
     patch('pytrain.pdi.pdi_req.PdiReq.send'), \
     patch('pytrain_ui.qt.session.restore_engine') as restore, \
     patch('pytrain_ui.qt.session.save_cab_target') as save:
    result = run_standalone(panel, width=width, height=height, full_screen=False, scale_by=scale_by)
    restore.assert_not_called()
    save.assert_not_called()
assert result == 0
assert not warnings, warnings
assert not failures
print('STANDALONE_OK')
"""


@pytest.mark.qt_gui
@pytest.mark.parametrize("panel", ["routes", "lcs"])
@pytest.mark.parametrize("dimensions", [(720, 1280), (800, 480)])
@pytest.mark.parametrize("scale_by", [1.0, 1.25])
def test_standalone_panels_keep_existing_editors_and_protect_unsaved_changes(
    panel: str, dimensions: tuple[int, int], scale_by: float
):
    result = run_native_program(STANDALONE_PROGRAM, arguments=(panel, *map(str, dimensions), str(scale_by)), timeout=45)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "STANDALONE_OK" in result.stdout
