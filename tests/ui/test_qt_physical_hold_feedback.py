#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Physical ASC2 Hold must visibly select the actual roster key."""

import pytest

from tests.ui.native_deck_support import run_native_program
from tests.ui.native_input_timing import INPUT_SETUP


# Native Qt and protocol identifiers retain their API spelling.
# noinspection SpellCheckingInspection
PHYSICAL_HOLD = (
    INPUT_SETUP
    + r"""
from unittest.mock import patch
from types import SimpleNamespace
import json
from PySide6.QtTest import QTest
from PySide6.QtQml import QQmlEngine
from pytrain_ui.controls.steam_deck_input import DeckAction
from pytrain.pdi.asc2_req import Asc2Req
from pytrain.pdi.constants import Asc2Action, PdiCommand
from pytrain.pdi.pdi_state_store import PdiStateStore
from pytrain.protocol.constants import CommandScope
from tests.ui.native_deck_support import populate_deck_store, run_deck_checks, visual_named, wait_until
from tests.ui.native_row_size_steps import row_size_step

store = populate_deck_store()
config = Asc2Req(90, PdiCommand.ASC2_RX, Asc2Action.CONFIG, mode=0)
PdiStateStore().register_pdi_device(config)
state = store.get_state(CommandScope.ACC,90)
assert state is not None
state.initialize(CommandScope.ACC,90)
state.update(config)
state.comp_data.road_name = "Physical Hold relay"

def descendants(item):
    yield item
    for child in item.childItems():
        yield from descendants(child)

def checks(app,window,deck):
    deck._timer.stop()
    preferences = QQmlEngine.contextForObject(window).contextProperty("rowHeightPreferences")
    for size in ("small","large"):
        for target,pane in (("left",deck.left),("right",deck.right)):
            deck.focusPane(target)
            yield row_size_step(preferences, size)
            pane.evaluate('window.changeScope("ACCESSORY",false); window.accessoryOperatingVisible=false; '
                'accessoryCatalog.showUnnamedAccessories=true; accessoryCatalog.clearSearch()')
            controller = pane.controllers["accessoryCatalogController"]
            def published():
                return next((entry for entry in controller.rows
                             if entry["primaryTmccId"]==90 and entry["kind"]=="ASC2"
                             and any(action["key"]=="HOLD" for action in entry["quickActions"])), None)
            wait_until(lambda: published() is not None, "The seeded current ASC2 must be published")
            expected_key = published()["key"]
            version = json.dumps(published(), sort_keys=True)
            workspace = pane.workspace
            def current_binding():
                if pane.workspace is not workspace or json.dumps(published(), sort_keys=True) != version:
                    return False
                raw = pane.evaluate('JSON.stringify({source:window.activeScope==="ACCESSORY" && '
                    '!window.accessoryOperatingVisible && '
                    'window.controllerRoster.controller===accessoryCatalogController,'
                    'rows:window.controllerRoster.rosterRows,model:window.controllerRoster.inputRoster.model})')
                if not raw:
                    return False
                state = json.loads(raw)
                current = [next((entry for entry in state[field] if entry["key"]==expected_key), None)
                           for field in ("rows","model")]
                return state["source"] and all(json.dumps(entry,sort_keys=True)==version for entry in current)
            wait_until(current_binding, "The intended current pane must bind the complete published ASC2 record")
            observe_scene(window)
            pane.evaluate('window.controllerNavigate(0,-1); window.controllerNavigate('
                'window.controllerRows.findIndex(row=>row.key===' + json.dumps(expected_key) + '))')
            wait_until(lambda: pane.input_state.get("row",{}).get("key")==expected_key,
                       "Navigation must acknowledge the intended current record")
            observe_scene(window)
            roster = visual_named(pane.workspace,"accessoryRoster")
            assert roster is not None
            row = roster.property("currentItem")
            assert row is not None
            hold = next(item for item in descendants(row)
                        if item.property("action")=="HOLD" and item.isVisible())
            face = hold.property("background")
            assert face is not None
            address = pane.input_state["row"]["primaryTmccId"]
            selected_key = pane.input_state["row"]["key"]
            position = roster.property("contentY")
            controller = pane.controllers["accessoryCatalogController"]
            assert not hold.property("selected") and not face.property("depressed")
            with patch.object(controller,"holdQuickAction") as deliver:
                with observed_signal(hold.feedbackPressedChanged) as pressed_feedback:
                    deck._router.handle(DeckAction("bell","focused",1.,"pressed",1))
                    pressed_feedback.wait()
                observe_scene(window)
                deliver.assert_called_once_with(address,True)
                assert hold.property("feedbackPressed"), "The physical input must reach the visible key"
                assert hold.property("selected"), "Physical Hold must use the same selected face as touch Hold"
                assert face.property("selected") and face.property("depressed")
                assert pane.input_state["row"]["key"]==selected_key
                assert abs(roster.property("contentY")-position)<1
                # Release remains owned by the original pane after focus changes.
                with observed_signal(hold.feedbackPressedChanged) as retired_feedback:
                    deck.focusPane("right" if target=="left" else "left")
                    deck._router.handle(DeckAction("bell","focused",0.,"released",1))
                    retired_feedback.wait()
                observe_scene(window)
                assert deliver.call_count==2 and deliver.call_args.args==(address,False)
                assert not hold.property("feedbackPressed") and not hold.property("selected")
                assert not face.property("depressed") and not face.property("selected")
            deck._router.clear()

with patch("pytrain.accessories.configured_accessory.ConfiguredAccessorySet.from_file",
           return_value=SimpleNamespace(configured_all=list)):
    run_deck_checks(checks)
"""
)


@pytest.mark.qt_gui
def test_b_hold_selects_and_depresses_small_and_large_roster_keys_in_both_panes():
    result = run_native_program(PHYSICAL_HOLD)
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
