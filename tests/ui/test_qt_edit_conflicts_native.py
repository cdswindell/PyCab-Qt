#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Real editors retain drafts and mark only externally changed fields."""

import pytest

from tests.ui.native_deck_support import run_native_program


# QML and protocol names retain their required API spelling.
# noinspection SpellCheckingInspection
EDIT_CONFLICT_PROGRAM = r"""
from PySide6.QtCore import QObject, QPointF, Qt
from PySide6.QtTest import QTest
from pytrain.db.components import RouteComponent
from pytrain.protocol.constants import CommandScope
from pytrain.pdi.base_req import BaseReq
from pytrain.pdi.constants import PdiCommand
from tests.ui.native_deck_support import (
    populate_deck_store, run_deck_checks, wait_until, wait_for_native_layout, wait_for_native_target,
)
from tests.ui.test_qt_state_info import InfoPublication, admit_info_view, info_panel

store = populate_deck_store()
route = store.get_state(CommandScope.ROUTE,12)
assert route is not None
route.comp_data.components = [RouteComponent(12,0)]

def descendants(item):
    yield item
    for child in item.childItems(): yield from descendants(child)

def visible(window,name):
    return next((item for item in list(descendants(window))+window.findChildren(QObject)
                 if item.objectName()==name and item.isVisible()),None)

def tint(field):
    return next(item for item in descendants(field.property("background"))
                if item.objectName()=="externalEditConflictTint")

def set_name(state,name):
    state.comp_data.road_name=name
    packet=BaseReq(12,PdiCommand.BASE_MEMORY,scope=state.scope,data_bytes=state.comp_data.as_bytes())
    state.update(BaseReq(packet.as_bytes))

def checks(app,window,deck):
    deck._timer.stop()
    observations = {pane: InfoPublication(pane.controllers["stateInfoController"])
                    for pane in (deck.left, deck.right)}
    try:
        profile = __import__("os").environ["CONFLICT_PROFILE"]
        for target,pane in (("left",deck.left),("right",deck.right)):
            deck.focusPane(target)
            pane.workspace.setProperty("deckPane",profile=="deck")
            pane.workspace.setProperty("previewProfile",profile)
            other = deck.right if target=="left" else deck.left
            for scope,name in (("ACC","accessoryRoadName"),("SWITCH","roadNameField"),("ROUTE","routeNameField")):
                state = store.get_state(CommandScope[scope],12)
                assert state is not None
                set_name(state,"Original")
                if scope=="ACC":
                    pane.evaluate('window.changeScope("ACCESSORY",false); window.openStateInfo("ACC",12,false,"TMCC")')
                    controller = pane.controllers["stateInfoController"]
                else:
                    view = "switchOpsView" if scope=="SWITCH" else "routeOpsView"
                    controller = pane.controllers["switchOpsController" if scope=="SWITCH" else "routeOpsController"]
                    controller.reload()
                    wait_until(lambda: any(row["tmccId"]==12 and row["roadName"]=="Original"
                                           for row in controller.rows))
                    edit = "editSwitch" if scope=="SWITCH" else "editRoute"
                    pane.evaluate('window.changeScope("'+scope+'",false); '+view+'.'+edit+'(12)')
                if scope=="ACC":
                    def resolve_info():
                        field = visible(pane.workspace,name)
                        return (info_panel(field, controller), field)
                    admit_info_view(observations[pane],window,pane.workspace,resolve_info,scope,12,state)
                else:
                    wait_for_native_layout(window, lambda: (visible(pane.workspace,name),))
                field = visible(pane.workspace,name)
                field.setProperty("text","My retained draft")
                assert not tint(field).isVisible(), (scope,profile,target,field.property("text"))
                set_name(state,"Other operator")
                controller.refresh(True) if scope=="ACC" else controller.reload()
                wait_until(lambda: bool(controller.model.get("conflicts")) if scope=="ACC"
                           else bool(controller.editConflicts))
                if scope=="ACC":
                    admit_info_view(observations[pane],window,pane.workspace,resolve_info,scope,12,state)
                else:
                    wait_for_native_layout(window, lambda: (field,))
                assert field.property("text")=="My retained draft"
                assert tint(field).isVisible(), (scope,profile,target)
                number_name = "accessoryRoadNumber" if scope=="ACC" else (
                    "roadNumberField" if scope=="SWITCH" else "routeNumberField")
                number = visible(pane.workspace,number_name)
                assert not tint(number).isVisible(), "Unchanged editable fields must retain their ordinary background"
                # The opposite pane remains independently operable during a conflict.
                before = other.cab.tmccId
                assert other.cab.selectAddress("ENGINE",2 if before!=2 else 1)
                # An explicit reload discards the local draft and captures the new metadata.
                reload_key, _ = wait_for_native_target(window, lambda: visible(pane.workspace,"reloadConflictedEdit"))
                QTest.mouseClick(window,Qt.LeftButton,Qt.NoModifier,reload_key.mapToScene(QPointF(reload_key.width()/2,reload_key.height()/2)).toPoint())
                wait_until(lambda: not (controller.model.get("conflicts") if scope=="ACC"
                                        else controller.editConflicts))
                if scope=="ACC":
                    admit_info_view(observations[pane],window,pane.workspace,resolve_info,scope,12,state)
                else:
                    wait_for_native_layout(window, lambda: (field,))
                assert field.property("text")==("Other Operator" if scope=="ROUTE" else "Other operator"), scope
                assert not tint(field).isVisible()
                if scope=="ACC": pane.evaluate('window.closeStateInfo()')
                else: pane.evaluate(view+'.cancelTransientPanels()')
            # Ordered route components conflict independently of the name and alignment.
            controller = pane.controllers["routeOpsController"]
            pane.evaluate('window.changeScope("ROUTE",false); routeOpsView.editRoute(12)')
            route.comp_data.components = [RouteComponent(12,2)]
            controller.reload()
            wait_until(lambda: bool(controller.editConflicts.get("components")))
            assert controller.routeBuilderOpen
            pane.evaluate('routeOpsView.cancelTransientPanels()')
            route.comp_data.components = [RouteComponent(12,0)]
            controller.reload()

    finally:
        for observation in observations.values():
            observation.close()

run_deck_checks(checks)
"""


# Preview profile keys retain their persisted API spelling.
# noinspection SpellCheckingInspection
@pytest.mark.qt_gui
@pytest.mark.parametrize("profile", ["deck", "pi", "pycab"])
def test_conflicted_fields_keep_drafts_and_reload_without_blocking_the_other_pane(profile):
    result = run_native_program(EDIT_CONFLICT_PROGRAM, environment={"CONFLICT_PROFILE": profile})
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr


# Use the real field popup and deletion notification without sending hardware output.
# noinspection SpellCheckingInspection
FIELD_CONFLICT_PROGRAM = r"""
from PySide6.QtCore import QObject, Qt
from PySide6.QtTest import QSignalSpy, QTest
from pytrain.protocol.constants import CommandScope
from pytrain.pdi.base_req import BaseReq
from pytrain.pdi.constants import PdiCommand
from tests.ui.native_deck_support import (
    populate_deck_store, run_deck_checks, wait_until, wait_for_native_layout, wait_for_native_target,
)
from tests.ui.test_qt_state_info import InfoPublication, admit_info_view, info_panel

store = populate_deck_store()
def descendants(item):
    yield item
    for child in item.childItems(): yield from descendants(child)
def visible(parent,name):
    return next((item for item in list(descendants(parent))+parent.findChildren(QObject)
                 if item.objectName()==name and item.isVisible()),None)
def readback(state,number):
    state.comp_data.road_number=number
    packet=BaseReq(state.tmcc_id,PdiCommand.BASE_MEMORY,scope=state.scope,data_bytes=state.comp_data.as_bytes())
    state.update(BaseReq(packet.as_bytes))
def checks(app,window,deck):
    deck._timer.stop()
    observations = {pane: InfoPublication(pane.controllers["stateInfoController"])
                    for pane in (deck.left, deck.right)}
    try:
        for target,pane in (("left",deck.left),("right",deck.right)):
            deck.focusPane(target)
            profile=__import__("os").environ["CONFLICT_PROFILE"]
            pane.workspace.setProperty("deckPane",profile=="deck")
            pane.workspace.setProperty("previewProfile",profile)
            for scope,address in (("ENGINE",1),("TRAIN",41)):
                state=store.get_state(CommandScope[scope],address)
                assert state is not None
                state.initialize(CommandScope[scope],address)
                state.comp_data.control_type=1
                state.comp_data.engine_type=0
                state.comp_data.road_name="Editable target"
                readback(state,"0001")
                pane.evaluate('window.changeScope("'+scope+'",false); '
                              'window.openStateInfo("'+scope+'",'+str(address)+',false)')
                info=pane.controllers["stateInfoController"]
                def resolve_info():
                    field=visible(pane.workspace,"stateInfoIdentity-number")
                    return (info_panel(field,info),field)
                admit_info_view(observations[pane],window,pane.workspace,resolve_info,scope,address,state)
                button,_=wait_for_native_target(window,lambda: visible(pane.workspace,"stateInfoIdentity-number"))
                point=button.mapToScene(button.boundingRect().center()).toPoint()
                QTest.mouseMove(window,point)
                button,_=wait_for_native_target(window,lambda: visible(pane.workspace,"stateInfoIdentity-number"))
                point=button.mapToScene(button.boundingRect().center()).toPoint()
                clicked=QSignalSpy(button.clicked)
                QTest.mouseClick(window,Qt.LeftButton,Qt.NoModifier,point)
                wait_until(lambda: clicked.count()==1,
                           "The identity button did not accept the click for " + target + " " + scope
                           + " at " + str(point) + "; enabled=" + str(button.isEnabled())
                           + "; size=" + str((button.width(),button.height())))
                wait_until(lambda: any(item.objectName()=="stateInfoFieldEntry" and item.isVisible()
                                       for item in list(descendants(pane.workspace))
                                       +pane.workspace.findChildren(QObject)),
                           "The identity field editor did not open for " + target + " " + scope)
                entry=visible(pane.workspace,"stateInfoFieldEntry")
                entry.setProperty("text","1234")
                vars(state).update(_speed=24,_smoke=3,_direction=True)
                checkpoint=observations[pane].checkpoint()
                info.refresh(True)
                admit_info_view(observations[pane],window,pane.workspace,resolve_info,scope,address,state,after=checkpoint)
                assert not info.model.get("conflicts"), "Operating feedback must not conflict"
                readback(state,"0042")
                info.refresh(True)
                wait_until(lambda: bool(info.model.get("conflicts",{}).get("number")))
                admit_info_view(observations[pane],window,pane.workspace,resolve_info,scope,address,state)
                assert entry.property("text")=="1234"
                assert any(item.objectName()=="externalEditConflictTint" and item.isVisible()
                           for item in descendants(entry.property("background")))
                assert pane.workspace.property("stateInfoVisible")
                # Simulate the same external deletion notification used by the application.
                assert state.clear(notify=False,clear_db=False)
                info.receive_record_deletion(state)
                info.refresh(True)
                wait_until(lambda: bool(info.model.get("conflicts",{}).get("record")))
                admit_info_view(observations[pane],window,pane.workspace,resolve_info,scope,address,None)
                assert pane.workspace.property("stateInfoVisible")
                assert entry.property("text")=="1234", "External deletion must preserve the open field draft"
                editor=next(item for item in pane.workspace.findChildren(QObject)
                            if item.objectName()=="stateInfoFieldEditor" and item.property("visible"))
                closed=QSignalSpy(editor.closed)
                pane.evaluate('window.closeStateInfo()')
                # The pane's input shield is released on closed, after the exit transition.
                wait_until(lambda: closed.count()==1, "The previous pane's field editor did not close")
                assert not entry.isVisible()
    finally:
        for observation in observations.values():
            observation.close()

run_deck_checks(checks)
"""


# Preview profile keys retain their persisted API spelling.
# noinspection SpellCheckingInspection
@pytest.mark.qt_gui
@pytest.mark.parametrize("profile", ["deck", "pi", "pycab"])
def test_engine_and_train_field_drafts_survive_operating_feedback_and_external_deletion(profile):
    result = run_native_program(FIELD_CONFLICT_PROGRAM, environment={"CONFLICT_PROFILE": profile})
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
