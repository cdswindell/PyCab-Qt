#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Application requests cross the Qt queue and operate the focused workspace."""

import pytest

from tests.ui.native_deck_support import run_native_program


# The embedded native program uses the production Qt and QML API spellings.
# noinspection SpellCheckingInspection
REQUEST_CHECK = r"""
from threading import Thread, get_ident
from pytrain.protocol.constants import CommandScope
from pytrain_ui import cab_selection
from tests.ui.native_deck_support import populate_deck_store, run_deck_checks, wait_until

store = populate_deck_store()
for scope in (CommandScope.SWITCH, CommandScope.ROUTE):
    state = store.get_state(scope, 2)
    state.initialize(scope, 2)
    state.comp_data.road_name = "Other roster target"

def checks(app, window, deck):
    seen = []
    owner = get_ident()
    stop = cab_selection.subscribe(lambda target: seen.append((get_ident(), target)))
    def request(scope, address):
        results = []
        worker = Thread(target=lambda: results.append(cab_selection.request_selection(scope, address)))
        worker.start()
        worker.join(timeout=2)
        assert not worker.is_alive()
        pending = results[0]
        assert not pending.done(), "A worker must only queue GUI work"
        wait_until(pending.done)
        return pending

    try:
        for side, pane in (("left", deck.left), ("right", deck.right)):
            deck.focusPane(side)
            pane.evaluate('window.controllerShowRoster()')
            seen.clear()
            result = request("ENGINE", 6).result(timeout=0)
            assert (result.scope, result.tmcc_id) == (CommandScope.ENGINE, 6)
            assert seen == [(owner, result)], seen
            assert pane.controllers["cabController"].tmccId == 6
            assert not pane.workspace.property("engineCatalogVisible")
            revision = result.revision
            seen.clear()
            assert request("ENGINE", 6).result(timeout=0).revision == revision
            assert not seen
            result = request("TRAIN", 41).result(timeout=0)
            assert (result.scope, result.tmcc_id) == (CommandScope.TRAIN, 41)
            assert seen == [(owner, result)]
            assert pane.controllers["cabController"].scope == "TRAIN"
            assert pane.controllers["cabController"].tmccId == 41
            assert pane.workspace.property("activeScope") == "TRAIN"
            assert not pane.workspace.property("engineCatalogVisible")
            before = cab_selection.current
            failed = request("ENGINE", 9999)
            assert isinstance(failed.exception(timeout=0), RuntimeError)
            assert cab_selection.current == before
            assert pane.controllers["cabController"].tmccId == 41
            pane.evaluate('discardChanges.pendingAction = function() {}')
            failed = request("ENGINE", 2)
            assert isinstance(failed.exception(timeout=0), RuntimeError)
            assert cab_selection.current == before
            pane.evaluate('discardChanges.pendingAction = null')
            for scope in ("SWITCH", "ROUTE"):
                result = request(scope, 12).result(timeout=0)
                assert result.scope.name == scope and result.tmcc_id == 12
                assert pane.workspace.property("activeScope") == scope
                ops = pane.controllers["switchOpsController" if scope == "SWITCH" else "routeOpsController"]
                assert ops.selectedId == 12
                wait_until(lambda: pane.evaluate("window.controllerRoster.controllerRow.tmccId") == 12,
                           "External selection must focus the matching roster row")
                pane.evaluate("window.controllerRoster.directTmccId = 2")
                result = request(scope, 12).result(timeout=0)
                assert result.scope.name == scope and result.tmcc_id == 12
                wait_until(lambda: pane.evaluate("window.controllerRoster.controllerRow.tmccId") == 12,
                           "A stale roster filter must not hide the requested target")
        deck.focusPane("left")
        assert request("ENGINE", 3).result(timeout=0).tmcc_id == 3
        assert deck.right.controllers["cabController"].tmccId == 41
    finally:
        stop()

run_deck_checks(checks)
print("APPLICATION_SELECTION_OK", flush=True)
"""


@pytest.mark.qt_gui
def test_application_requests_select_the_focused_cab_and_controls_page():
    result = run_native_program(REQUEST_CHECK)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "APPLICATION_SELECTION_OK" in result.stdout
    for diagnostic in ("TypeError:", "ReferenceError:", "Binding loop detected", "Unable to assign"):
        assert diagnostic not in result.stderr, result.stderr


# The embedded program uses production Qt/QML names and exercises GUI-owned hooks.
# noinspection SpellCheckingInspection
HANDLE_CHECK = r"""
from PySide6.QtCore import QCoreApplication, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from pytrain_ui import CabSelectionMonitor, cab_selection
from pytrain_ui.qt.startup_observer import StartupSelectionObserver

app = QGuiApplication([])
engine = QQmlEngine()
component = QQmlComponent(engine)
component.setData(b'''import QtQml
QtObject {
    property var activeTarget: ({scope: "ENGINE", tmccId: 1})
    function selectApplicationTarget(scope, tmccId) {
        activeTarget = {scope: scope, tmccId: 0}
        activeTarget = {scope: scope, tmccId: tmccId}
        return true
    }
}''', QUrl())
assert component.isReady(), component.errors()
window = component.create()
assert window is not None
handle = CabSelectionMonitor()
observer = StartupSelectionObserver(window, handle)
observer.publish()
seen = []
handle.subscribe(seen.append)
pending = handle.request_selection("TRAIN", 41)
assert not pending.done()
QCoreApplication.processEvents()
assert pending.result(timeout=0) == handle.current == cab_selection.current
assert seen == [handle.current], seen
assert handle.tmcc_id == 41
pending = handle.request_selection("ENGINE", 2)
observer.close()
assert pending.cancelled()
QCoreApplication.processEvents()
assert handle.current.tmcc_id is None
assert cab_selection.current.tmcc_id is None
assert window.property("activeTarget").toVariant()["tmccId"] == 41
print("APPLICATION_HANDLE_OK", flush=True)
"""


@pytest.mark.qt_gui
def test_buttons_handle_uses_the_same_requests_and_cancels_them_on_close():
    result = run_native_program(HANDLE_CHECK)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "APPLICATION_HANDLE_OK" in result.stdout
