#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Public search requests seed the focused roster and wait for an operator choice."""

# Test dependencies are declared in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest

from tests.ui.native_deck_support import run_native_program


# Qt and QML identifiers retain their public API spelling.
# noinspection SpellCheckingInspection
SEARCH_CHECK = r"""
from threading import Thread
from PySide6.QtCore import QObject, Qt
from PySide6.QtTest import QTest
from pytrain.protocol.constants import CommandScope
from pytrain_ui import cab_selection
from tests.ui.native_deck_support import (
    populate_deck_store, run_deck_checks, wait_until, wait_for_native_layout,
)

store = populate_deck_store()
for address, number in ((53, "0753"), (72, "0742")):
    state = store.get_state(CommandScope.ENGINE, address)
    state.initialize(CommandScope.ENGINE, address)
    state.comp_data.road_name = "Union Pacific GP35"
    state.comp_data.road_number = number
    # Seed synchronized metadata without connecting to a live Base or server.
    # noinspection PyProtectedMember
    state._road_name = "Union Pacific GP35"
    # noinspection PyProtectedMember
    state._road_number = number
    state.comp_data.control_type = 1
    state.comp_data.engine_type = 0


def checks(_app, window, deck):
    seen = []
    unsubscribe = cab_selection.subscribe(seen.append)

    def request(scope, query):
        results = []
        thread = Thread(target=lambda: results.append(cab_selection.request_roster_search(scope, query)))
        thread.start()
        thread.join(timeout=2)
        assert not thread.is_alive()
        future = results[0]
        assert not future.done()
        wait_until(future.done)
        future.result(timeout=0)

    try:
        for side, pane in (("left", deck.left), ("right", deck.right)):
            deck.focusPane(side)
            before = cab_selection.current
            seen.clear()
            request("ENGINE", "Union Pacific GP35")
            assert cab_selection.current == before and not seen
            assert pane.workspace.property("engineCatalogVisible")
            catalog = pane.evaluate("engineCatalog")
            field = catalog.findChild(QObject, "engineRosterSearchField")
            wait_until(lambda: field.property("text") == "Union Pacific GP35")
            wait_for_native_layout(window, lambda: [pane.workspace])
            def descendants(item):
                yield item
                for child in item.childItems():
                    yield from descendants(child)
            def matching_rows():
                rows = []
                for row in descendants(pane.workspace):
                    if row.objectName() != "engineRosterRow":
                        continue
                    data = row.property("rowData")
                    if hasattr(data, "toVariant"):
                        data = data.toVariant()
                    if row.isVisible() and data.get("tmccId") in (53, 72):
                        rows.append((data["tmccId"], row))
                return rows
            try:
                wait_until(lambda: sorted(address for address, _ in matching_rows()) == [53, 72])
            except AssertionError:
                for key in ("scope", "targets", "rosterRows", "searchText", "visible", "width", "height"):
                    value = catalog.property(key)
                    if hasattr(value, "toVariant"):
                        value = value.toVariant()
                    print("ROSTER_DIAGNOSTIC", key, value, flush=True)
                print("ROW_DIAGNOSTIC", [(row.objectName(), row.isVisible())
                    for row in descendants(pane.workspace) if "Roster" in row.objectName()], flush=True)
                raise
            row = next(row for address, row in matching_rows() if address == 72)
            wait_for_native_layout(window, lambda: [row])
            point = row.mapToScene(row.boundingRect().center()).toPoint()
            QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
            wait_until(lambda: cab_selection.current.tmcc_id == 72)
            assert len(seen) == 1 and seen[0].scope == CommandScope.ENGINE
            assert not pane.workspace.property("engineCatalogVisible")
            assert pane.controllers["cabController"].tmccId == 72
            seen.clear()
            before = cab_selection.current
            request("TRAIN", "Train")
            assert cab_selection.current == before and not seen
            assert pane.controllers["cabController"].tmccId == 72
            catalog = pane.evaluate("engineCatalog")
            field = catalog.findChild(QObject, "engineRosterSearchField")
            assert field.property("text") == "Train"
            assert pane.evaluate('window.closeApplicationRosterSearch()')
            assert cab_selection.current == before and not seen
            pane.evaluate('discardChanges.pendingAction = function() {}')
            results = []
            thread = Thread(target=lambda: results.append(cab_selection.request_roster_search("ENGINE", "GP35")))
            thread.start()
            thread.join(timeout=2)
            assert not thread.is_alive()
            wait_until(results[0].done)
            assert isinstance(results[0].exception(timeout=0), RuntimeError)
            pane.evaluate('discardChanges.pendingAction = null')
    finally:
        unsubscribe()

run_deck_checks(checks)
print("APPLICATION_ROSTER_SEARCH_OK")
"""


@pytest.mark.qt_gui
def test_roster_search_seeds_focused_pane_without_selecting_until_a_row_is_clicked():
    result = run_native_program(SEARCH_CHECK, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "APPLICATION_ROSTER_SEARCH_OK" in result.stdout
    for diagnostic in ("TypeError:", "ReferenceError:", "Binding loop detected", "Unable to assign"):
        assert diagnostic not in result.stderr, result.stderr
