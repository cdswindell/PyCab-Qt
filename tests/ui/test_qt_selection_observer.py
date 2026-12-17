#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Committed QML targets feed polling and callbacks without event-loop sleeps."""

import pytest

from tests.ui.native_deck_support import run_native_program


# The embedded program contains valid Qt API names and a Python byte literal.
# noinspection SpellCheckingInspection
OBSERVER_CHECK = r"""
from unittest.mock import Mock
from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from pytrain.protocol.constants import CommandScope
from pytrain_ui import cab_selection
from pytrain_ui.qt.startup_observer import StartupSelectionObserver

app = QGuiApplication([])
engine = QQmlEngine()
component = QQmlComponent(engine)
component.setData(b'import QtQml; QtObject { property var activeTarget: ({scope: "ENGINE", tmccId: 37}) }', QUrl())
assert component.isReady(), component.errors()
window = component.create()
assert window is not None
legacy = Mock()
seen = []
stop = cab_selection.subscribe(seen.append)
observer = StartupSelectionObserver(window, legacy)
observer.publish()
assert (cab_selection.current.scope, cab_selection.current.tmcc_id) == (CommandScope.ENGINE, 37)
legacy.report_selection.assert_called_once_with("ENGINE", 37)
window.setProperty("activeTarget", {"scope": "TRAIN", "tmccId": 502})
assert (cab_selection.current.scope, cab_selection.current.tmcc_id) == (CommandScope.TRAIN, 502)
assert len(seen) == 2
stop()
window.setProperty("activeTarget", {"scope": "SWITCH", "tmccId": 4})
assert len(seen) == 2
assert (cab_selection.scope, cab_selection.tmcc_id) == (CommandScope.SWITCH, 4)
observer.close()
assert cab_selection.current.scope is None
window.setProperty("activeTarget", {"scope": "ENGINE", "tmccId": 38})
assert cab_selection.current.scope is None
"""


@pytest.mark.qt_gui
def test_qml_selection_observer_publishes_initial_and_subsequent_targets():
    result = run_native_program(OBSERVER_CHECK)
    assert result.returncode == 0, result.stdout + result.stderr


# Framework and production controller names retain their API spelling.
# noinspection SpellCheckingInspection
WORKSPACE_CHECK = r"""
from types import SimpleNamespace
from unittest.mock import patch
from PySide6.QtCore import QPointF, Qt
from pytrain.pdi.asc2_req import Asc2Req
from pytrain.pdi.constants import Asc2Action, PdiCommand
from pytrain.pdi.pdi_req import PdiReq
from pytrain.pdi.pdi_state_store import PdiStateStore
from pytrain.protocol.constants import CommandScope
from pytrain_ui import cab_selection
from tests.ui.native_deck_support import populate_deck_store, run_deck_checks, wait_until, wait_for_native_target

store = populate_deck_store()
for scope in (CommandScope.SWITCH, CommandScope.ROUTE, CommandScope.ACC):
    state = store.get_state(scope, 13)
    state.initialize(scope, 13)
    state.comp_data.road_name = "Second selection target"
packet = PdiReq.from_bytes(Asc2Req(20, PdiCommand.ASC2_RX, Asc2Action.CONFIG, mode=0).as_bytes)
PdiStateStore().register_pdi_device(packet)
store.get_state(CommandScope.ACC, 20).update(packet)
for address in (20, 21):
    state = store.get_state(CommandScope.ACC, address)
    state.initialize(CommandScope.ACC, address)
    state.comp_data.road_name = "Relay " + str(address)


def checks(app, window, deck):
    from PySide6.QtTest import QTest

    seen = []
    unsubscribe = cab_selection.subscribe(seen.append)

    def descendants(item):
        yield item
        for child in item.childItems():
            yield from descendants(child)

    def row(pane, catalog, address):
        roster = pane.evaluate(catalog + ".inputRoster")
        for item in descendants(roster):
            if not item.isVisible() or not item.objectName().startswith(("operationsRosterRow", "accessoryRosterRow-")):
                continue
            value = item.property("rowData") or item.property("modelData")
            value = value.toVariant() if hasattr(value, "toVariant") else value
            if value and (value.get("tmccId") or value.get("primaryTmccId")) == address:
                return item
        return None

    def button(pane, catalog, address, caption):
        owner = row(pane, catalog, address)
        return next((item for item in descendants(owner) if item.isVisible() and item.property("text") == caption), None) if owner else None

    def click(resolve, row_body=False):
        item, position = wait_for_native_target(window, resolve)
        if row_body:
            position = item.mapToScene(QPointF(100, item.height() / 2)).toPoint()
        QTest.mouseClick(window, Qt.LeftButton, pos=position)

    def expect(scope, address):
        wait_until(lambda: (cab_selection.scope, cab_selection.tmcc_id) == (scope, address))
        assert seen and (seen[-1].scope, seen[-1].tmcc_id) == (scope, address)

    try:
        for side, pane in (("left", deck.left), ("right", deck.right)):
            deck.focusPane(side)
            for scope, catalog, caption in (("SWITCH", "switchOpsView", "Thru"), ("ROUTE", "routeOpsView", "Align")):
                pane.evaluate('window.changeScope("' + scope + '",false)')
                click(lambda: row(pane, catalog, 13), row_body=True)
                expect(CommandScope[scope], 13)
                click(lambda: button(pane, catalog, 12, caption))
                expect(CommandScope[scope], 12)
                # Handheld activation dispatches straight to the controller, without a pointer row tap.
                controller = pane.controllers["switchOpsController" if scope == "SWITCH" else "routeOpsController"]
                if scope == "SWITCH":
                    controller.operateSwitch(13, "OUT")
                else:
                    controller.fireRoute(13)
                expect(CommandScope[scope], 13)
                revision = cab_selection.current.revision
                controller.reload()
                assert cab_selection.current.revision == revision

            pane.evaluate('window.changeScope("ACCESSORY",false); window.accessoryOperatingVisible=false; accessoryCatalog.typeFilter="TMCC"')
            click(lambda: row(pane, "accessoryCatalog", 13), row_body=True)
            expect(CommandScope.ACC, 13)
            pane.evaluate('accessoryOperatingView.closeRequested(); accessoryCatalog.typeFilter="ASC2"')
            click(lambda: button(pane, "accessoryCatalog", 20, "On"))
            expect(CommandScope.ACC, 20)
            item, position = wait_for_native_target(window, lambda: button(pane, "accessoryCatalog", 21, "Hold"))
            QTest.mousePress(window, Qt.LeftButton, pos=position)
            expect(CommandScope.ACC, 21)
            revision = cab_selection.current.revision
            QTest.mouseRelease(window, Qt.LeftButton, pos=position)
            assert cab_selection.current.revision == revision
            # Controller quick actions must also commit the selected accessory.
            pane.controllers["accessoryCatalogController"].quickAction("ON", 20, "ASC2")
            expect(CommandScope.ACC, 20)
            # Reopening the same panel by controller must supersede a later quick-action target.
            pane.evaluate('accessoryCatalog.typeFilter="TMCC"')
            wait_until(lambda: row(pane, "accessoryCatalog", 13) is not None)
            pane.evaluate('accessoryCatalog.inputRoster.currentIndex = accessoryCatalog.rosterRows.findIndex(row => row.primaryTmccId === 13); window.controllerSelect()')
            expect(CommandScope.ACC, 13)
            assert pane.workspace.property("accessoryOperatingVisible")
            pane.evaluate('accessoryOperatingView.closeRequested()')
            pane.controllers["accessoryCatalogController"].quickAction("ON", 20, "ASC2")
            expect(CommandScope.ACC, 20)

        deck.focusPane("left")
        expect(CommandScope.ACC, 20)
        revision = cab_selection.current.revision
        deck.right.controllers["switchOpsController"].operateSwitch(12, "THRU")
        assert cab_selection.current.revision == revision, "An unfocused pane must not replace the active selection"
        deck.right.evaluate('window.changeScope("SWITCH",false)')
        assert cab_selection.current.revision == revision
        deck.focusPane("right")
        expect(CommandScope.SWITCH, 12)
    finally:
        unsubscribe()


with patch("pytrain.accessories.configured_accessory.ConfiguredAccessorySet.from_file",
           return_value=SimpleNamespace(configured_all=list)):
    run_deck_checks(checks)
print("WORKSPACE_SELECTION_OK", flush=True)
"""


@pytest.mark.qt_gui
def test_real_workspace_taps_operations_and_focused_pane_publish_selection():
    result = run_native_program(WORKSPACE_CHECK)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "WORKSPACE_SELECTION_OK" in result.stdout
    for diagnostic in ("TypeError:", "ReferenceError:", "Binding loop detected", "Unable to assign"):
        assert diagnostic not in result.stderr, result.stderr
