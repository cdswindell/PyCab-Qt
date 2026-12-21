#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Application requests cross the Qt queue and reuse the appropriate Deck pane."""

import pytest

from tests.ui.native_deck_support import run_native_program


# The embedded native program uses the production Qt and QML API spellings.
# noinspection SpellCheckingInspection
REQUEST_CHECK = r"""
from threading import Thread, get_ident
from unittest.mock import Mock
from PySide6.QtQml import QQmlEngine
from pytrain.protocol.constants import CommandScope
from pytrain_ui import cab_selection
from tests.ui.native_deck_support import populate_deck_store, run_deck_checks, wait_until

store = populate_deck_store()
for scope in (CommandScope.SWITCH, CommandScope.ROUTE, CommandScope.ACC):
    state = store.get_state(scope, 2)
    state.initialize(scope, 2)
    state.comp_data.road_name = "Other roster target"

def checks(app, window, deck):
    seen = []
    owner = get_ident()
    stop = cab_selection.subscribe(lambda target: seen.append((get_ident(), target)))
    voice = QQmlEngine.contextForObject(window).contextProperty("localVoiceController")
    worker_stub = Mock()
    # Replace only the worker to observe real cancellation without speech hardware.
    # noinspection PyProtectedMember
    voice._worker = worker_stub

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

    def prepare(pane, scope, address):
        assert pane.evaluate(f'window.selectApplicationTarget("{scope}", {address})')

    def target(pane):
        return pane.evaluate('window.activeTarget')

    try:
        wait_until(lambda: bool(deck.left.controllers["accessoryCatalogController"].rows))
        wait_until(lambda: bool(deck.right.controllers["accessoryCatalogController"].rows))
        for side, pane, other in (("left", deck.left, deck.right), ("right", deck.right, deck.left)):
            other_side = "right" if side == "left" else "left"
            for scope, address in (("ENGINE", 6), ("TRAIN", 41), ("SWITCH", 12), ("ROUTE", 12), ("ACC", 12)):
                prepare(pane, "ENGINE", 1)
                prepare(other, scope, address)
                deck.focusPane(side)
                before = target(pane)
                seen.clear()
                worker_stub.reset_mock()
                result = request(scope, address).result(timeout=0)
                assert (result.scope.name, result.tmcc_id) == (scope, address)
                assert deck.focusedPane == other_side
                assert target(pane) == before, "Routing must preserve the other pane"
                assert target(other) == {"scope": scope, "tmccId": address}
                assert seen == [(owner, result)], seen
                worker_stub.cancel.assert_not_called()
                revision = result.revision
                seen.clear()
                assert request(scope, address).result(timeout=0).revision == revision
                assert not seen
                # A real operator focus change must still cancel pending voice work.
                deck.focusPane(side)
                worker_stub.cancel.assert_called_once_with()

            # An open scope roster is preferred even when a different row is selected.
            for scope in ("SWITCH", "ROUTE", "ACC"):
                prepare(pane, "ENGINE", 1)
                prepare(other, scope, 2)
                deck.focusPane(side)
                result = request(scope, 12).result(timeout=0)
                assert result.scope.name == scope and result.tmcc_id == 12
                assert deck.focusedPane == other_side
                assert target(pane) == {"scope": "ENGINE", "tmccId": 1}
                row_id = "primaryTmccId" if scope == "ACC" else "tmccId"
                wait_until(lambda: other.evaluate(f"window.controllerRoster.controllerRow.{row_id}") == 12,
                           "The matching pane must outline the requested roster row")
                if scope != "ACC":
                    other.evaluate("window.controllerRoster.directTmccId = 2")
                    assert request(scope, 12).result(timeout=0).tmcc_id == 12
                    wait_until(lambda: other.evaluate("window.controllerRoster.controllerRow.tmccId") == 12,
                               "A stale roster filter must not hide the requested target")

                # Refuse a blocked destination rather than overwriting the focused pane.
                deck.focusPane(side)
                other.evaluate('discardChanges.pendingAction = function() {}')
                before = cab_selection.current
                failed = request(scope, 12)
                assert isinstance(failed.exception(timeout=0), RuntimeError)
                assert deck.focusedPane == side and cab_selection.current == before
                assert target(pane) == {"scope": "ENGINE", "tmccId": 1}
                other.evaluate('discardChanges.pendingAction = null')

            # Without an existing target/scope, retain the focused-pane fallback.
            for scope, address in (("ENGINE", 6), ("TRAIN", 41), ("SWITCH", 12), ("ROUTE", 12), ("ACC", 12)):
                prepare(pane, "ENGINE", 1)
                prepare(other, "ENGINE", 2)
                deck.focusPane(side)
                assert request(scope, address).result(timeout=0).tmcc_id == address
                assert deck.focusedPane == side
                assert target(other) == {"scope": "ENGINE", "tmccId": 2}
                before = cab_selection.current
                failed = request(scope, 99 if scope in ("SWITCH", "ROUTE", "ACC") else 9999)
                assert isinstance(failed.exception(timeout=0), RuntimeError)
                assert cab_selection.current == before and deck.focusedPane == side

            # Exact identity wins over another pane that merely has the same scope.
            prepare(pane, "ROUTE", 2)
            prepare(other, "ROUTE", 12)
            deck.focusPane(side)
            assert request("ROUTE", 12).result(timeout=0).tmcc_id == 12
            assert deck.focusedPane == other_side
            assert target(pane) == {"scope": "ROUTE", "tmccId": 2}

            prepare(pane, "ENGINE", 6)
            prepare(other, "ENGINE", 6)
            deck.focusPane(side)
            pane.evaluate('operatingCabView.selectControlPage(1)')
            assert pane.evaluate('operatingCabView.effectsVisible')
            assert request("ENGINE", 6).result(timeout=0).tmcc_id == 6
            assert deck.focusedPane == side, "Identical targets prefer the focused pane"
            assert pane.evaluate('operatingCabView.effectsVisible'), "Keep the existing operating tab"

        # A selected Train Link car is an engine target in its existing train pane.
        prepare(deck.left, "ENGINE", 1)
        prepare(deck.right, "TRAIN", 41)
        links = deck.right.controllers["trainLinkController"]
        wait_until(lambda: any(row["tmccId"] == 8 for row in links.rows))
        links.select(8)
        deck.focusPane("left")
        assert request("ENGINE", 8).result(timeout=0).tmcc_id == 8
        assert deck.focusedPane == "right"
        assert deck.right.workspace.property("activeScope") == "TRAIN"
        assert links.selectedId == 8
        assert deck.right.controllers["cabController"].tmccId == 41
        assert target(deck.left) == {"scope": "ENGINE", "tmccId": 1}
        deck.focusPane("left")
        assert request("TRAIN", 41).result(timeout=0).tmcc_id == 41
        assert deck.focusedPane == "right", "Reuse the parent train's pane when a linked car was active"
        assert links.selectedId == 0
        assert target(deck.right) == {"scope": "TRAIN", "tmccId": 41}
        assert target(deck.left) == {"scope": "ENGINE", "tmccId": 1}
    finally:
        stop()

run_deck_checks(checks)
print("APPLICATION_SELECTION_OK", flush=True)
"""


@pytest.mark.qt_gui
def test_application_requests_reuse_matching_deck_panes_and_preserve_manual_focus_safety():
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
