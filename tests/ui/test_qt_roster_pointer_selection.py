#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Pointer selection remains highlighted when returning to every scope roster."""

import pytest

from tests.ui.native_deck_support import run_native_program

from tests.ui.native_view_timing import VIEW_SETUP


# Framework identifiers and production QML names retain their existing spelling.
# noinspection SpellCheckingInspection
POINTER_SELECTION_CHILD = (
    VIEW_SETUP
    + r"""
import sys
import traceback
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from PySide6.QtCore import QPointF, QSettings, QTimer, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest

from pytrain.protocol.constants import CommandScope
from pytrain_ui import cab_selection
from pytrain_ui.qt.app import run_cab
from tests.ui.native_deck_support import native_window, when_native_ready
from tests.ui.native_row_size_steps import row_size_step
from tests.ui.native_deck_support import populate_deck_store, visual_named, wait_until

settings = TemporaryDirectory()
QSettings.setDefaultFormat(QSettings.IniFormat)
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, settings.name)
store = populate_deck_store()
for scope in (CommandScope.TRAIN, CommandScope.SWITCH, CommandScope.ROUTE, CommandScope.ACC):
    for address in (13, 14):
        state = store.get_state(scope, address)
        state.initialize(scope, address)
        state.comp_data.road_name = "Pointer target " + str(address)
        state.comp_data.road_number = str(address).zfill(4)
        if scope == CommandScope.TRAIN:
            state.comp_data.engine_type = 0
            state.comp_data.control_type = 1
failures = []
applications = []


def factory(argv):
    app = QGuiApplication(argv)
    applications.append(app)

    def checks():
        try:
            window = native_window(app, "cab")
            workspace = window.property("workspace")
            context = QQmlEngine.contextForObject(workspace.childItems()[0])
            preferences = context.engine().rootContext().contextProperty("rowHeightPreferences")

            def evaluate(source, target=workspace):
                expression = QQmlExpression(context, target, source)
                result = expression.evaluate()
                assert not expression.hasError(), expression.error().toString()
                return result[0] if isinstance(result, tuple) else result

            def descendants(item):
                yield item
                for child in item.childItems():
                    yield from descendants(child)

            def data(item):
                result = item.property("rowData") or item.property("modelData")
                return result.toVariant() if hasattr(result, "toVariant") else result

            def row_for(roster, address):
                return next((row for row in descendants(roster) if row.isVisible()
                             and row.objectName().startswith(("engineRosterRow", "operationsRosterRow",
                                                              "accessoryRosterRow-"))
                             and (data(row).get("tmccId") or data(row).get("primaryTmccId")) == address), None)

            def click(item, point=None):
                QTest.mouseClick(window, Qt.LeftButton,
                                 pos=item.mapToScene(point or item.boundingRect().center()).toPoint())
                observe_scene(window)

            seen = []
            unsubscribe = cab_selection.subscribe(seen.append)
            profiles = [("pi", 720, 1280), ("deck", 639, 800)]
            if sys.platform == "darwin":
                profiles.insert(1, ("pycab", 720, 1280))
            for profile, width, height in profiles:
                workspace.setProperty("deckPane", sys.platform != "darwin" and profile == "deck")
                window.resize(width, height + 44)
                workspace.setProperty("previewProfile", profile)
                workspace.setProperty("previewWidth", width)
                workspace.setProperty("previewHeight", height)
                for size in ("small", "large"):
                    yield row_size_step(preferences, size)
                    for scope, roster_id, address in (
                        ("ENGINE", "engineCatalog", 2), ("TRAIN", "engineCatalog", 13),
                        ("SWITCH", "switchOpsView", 13), ("ROUTE", "routeOpsView", 13),
                        ("ACCESSORY", "accessoryCatalog", 13),
                    ):
                        if size == "large" and scope in ("ENGINE", "TRAIN"):
                            continue
                        evaluate('window.changeScope("' + scope + '",false);'
                                 'window.engineCatalogVisible=true;window.accessoryOperatingVisible=false')
                        catalog = evaluate(roster_id)
                        if scope == "ACCESSORY":
                            catalog.setProperty("typeFilter", "TMCC")
                        elif scope == "SWITCH":
                            catalog.setProperty("switchStateFilter", "ALL")
                        elif scope == "ROUTE":
                            catalog.setProperty("routeStateFilter", "ALL")
                        roster = catalog.property("inputRoster")
                        wait_until(lambda: row_for(roster, address) is not None)
                        roster.setProperty("currentIndex", 0)
                        row = row_for(roster, address)
                        click(row, QPointF(90, row.height() / 2))
                        expected_scope = CommandScope.ACC if scope == "ACCESSORY" else CommandScope[scope]
                        wait_until(lambda: (cab_selection.scope, cab_selection.tmcc_id) == (expected_scope, address))
                        assert seen and (seen[-1].scope, seen[-1].tmcc_id) == (expected_scope, address)
                        revision = cab_selection.current.revision
                        # Refreshing the selected model is feedback, not a new selection.
                        if scope not in ("ENGINE", "TRAIN"):
                            evaluate("window.controllerRoster.controller.reload()")
                        assert cab_selection.current.revision == revision
                        if scope in ("ENGINE", "TRAIN"):
                            wait_until(lambda: not evaluate("window.engineCatalogVisible"))
                            reset = visual_named(workspace, "cabResetButton")
                            decorator = next(child for child in descendants(reset)
                                             if child.objectName() == "functionButtonGestureDecorator")
                            expected = 7 / 6 if profile == "pi" else 1
                            assert abs(decorator.scale() - expected) < .001
                            corner = decorator.mapToItem(reset, QPointF(decorator.width(), 0))
                            assert abs(reset.width() - corner.x() - 7) < .5 and abs(corner.y() - 7) < .5
                            click(visual_named(workspace, "scopeButton-" + scope))
                            wait_until(lambda: evaluate("window.engineCatalogVisible"))
                        elif scope == "ACCESSORY":
                            wait_until(lambda: evaluate("window.accessoryOperatingVisible"))
                            keypad_key = visual_named(workspace, "accessoryCabKey_1")
                            assert keypad_key is not None
                            assert abs(keypad_key.property("decoratorScale") - (7 / 6 if profile == "pi" else 1)) < .001
                            evaluate("accessoryOperatingView.closeRequested()")
                            wait_until(lambda: not evaluate("window.accessoryOperatingVisible"))
                        else:
                            # Editing is a nested action; it must select its row too.
                            roster.setProperty("currentIndex", 0)
                            edit = next(child for child in descendants(row)
                                        if child.objectName() == "operationsRosterAction")
                            click(edit)
                            evaluate("window.controllerClosePopup()")
                        wait_until(lambda: roster.property("currentItem") is not None)
                        current = roster.property("currentItem")
                        assert (data(current).get("tmccId") or data(current).get("primaryTmccId")) == address, (
                            profile, size, scope, address, data(current))
                        assert current.property("controllerHighlighted"), (profile, size, scope)
                        color = QQmlExpression(QQmlEngine.contextForObject(current), current, "border.color.toString()")
                        result = color.evaluate()
                        result = result[0] if isinstance(result, tuple) else result
                        assert result == "#55c7ff", (profile, size, scope, result)
            unsubscribe()
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            app.quit()

    when_native_ready(app, checks,
                      window_query=lambda: native_window(app, 'cab'),
                      on_failure=failures.append)
    return app


with patch("PySide6.QtGui.QGuiApplication", side_effect=factory), \
     patch("pytrain.comm.command_listener.CommandDispatcher.get", return_value=Mock()), \
     patch("pytrain.protocol.command_req.CommandReq.send"), \
     patch("pytrain.protocol.sequence.ramp_speed_req.RampSpeedReq.send"), \
     patch("pytrain.pdi.pdi_req.PdiReq.send"), \
     patch("pytrain_ui.qt.session.restore_engine", return_value=None), \
     patch("pytrain_ui.qt.session.save_engine"):
    result = run_cab(CommandScope.ENGINE, 1, [])
assert result == 0 and not failures
print("ROSTER_POINTER_SELECTION_OK", flush=True)
"""
)


@pytest.mark.qt_gui
def test_pointer_selection_survives_return_and_nested_edit_on_all_rosters_and_profiles():
    pytest.importorskip("PySide6")
    result = run_native_program(POINTER_SELECTION_CHILD, timeout=55)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ROSTER_POINTER_SELECTION_OK" in result.stdout
    for diagnostic in ("TypeError:", "ReferenceError:", "Binding loop detected", "Unable to assign"):
        assert diagnostic not in result.stderr, result.stderr
