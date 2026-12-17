#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
import os
import subprocess
import sys

import pytest

from tests.ui.periodic_tracebacks import traceback_program

from tests.ui.test_qt_deck import DECK_CHILD


# The native fixture uses Qt API names and exact component identifiers.
# noinspection SpellCheckingInspection
ACCESSORY_NAVIGATION_CHILD = (
    DECK_CHILD[: DECK_CHILD.index("def factory(argv):")]
    + r"""
from types import SimpleNamespace
from PySide6.QtQml import QQmlEngine
from PySide6.QtTest import QSignalSpy
from pytrain.gui.accessories.accessory_gui_catalog import AccessoryGuiCatalog
from pytrain.accessories.accessory_registry import AccessoryRegistry
from pytrain.accessories.configured_accessory import ConfiguredAccessory
from pytrain.pdi.pdi_req import PdiReq
from pytrain.pdi.pdi_state_store import PdiStateStore

packet = PdiReq.from_bytes(bytes.fromhex("d1461a031a0000000202020303010100000000000000000075df"))
PdiStateStore().register_pdi_device(packet)
state = store.get_state(CommandScope.ACC, 26)
state.update(packet)
state.initialize(CommandScope.ACC, 26)
state.comp_data.road_name = "AMC2 Back navigation"

registry = AccessoryRegistry.get()
registry.bootstrap()
configured = ConfiguredAccessory(
    {"gui":"smoke", "tmcc_id":29, "instance_id":"back-test"}, registry, AccessoryGuiCatalog())
configured_patch = patch("pytrain_ui.qt.accessory_controller.ConfiguredAccessorySet.from_file",
                         return_value=SimpleNamespace(configured_all=lambda:[configured]))
configured_patch.start()

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            window = native_window(app, 'deck')
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()

            from PySide6.QtQml import QJSValue
            from tests.ui.native_deck_support import wait_for_native_layout as display_navigation
            from tests.ui.native_deck_support import wait_for_native_target as navigation_target
            observed_graph = []

            def plain(value):
                return value.toVariant() if isinstance(value, QJSValue) else value

            def navigation_items(pane, workspace, controller, phase, key=None):
                # Reacquire the current originating graph, never let a retained
                # old graph acknowledge its own replacement.
                if pane.workspace is not workspace:
                    return None
                scope = key if phase == "scope" else "ACCESSORY"
                if (workspace.property("activeScope") != scope or
                        pane.input_state.get("scope") != scope):
                    return None
                if phase == "scope":
                    observed_graph[:] = [workspace]
                    return [workspace]
                roster = pane.evaluate("window.controllerRoster")
                if roster is None or roster.property("controller") is not controller:
                    return None
                view = pane.evaluate("accessoryOperatingView")
                if view is None or view.property("controller") is not controller:
                    return None
                graph = [workspace, roster, view]
                if phase == "options":
                    panel = roster.findChild(QObject, "accessoryOptionsPanel")
                    if panel is None or not panel.property("opened"):
                        return None
                    popup_scope = next((child for child in panel.findChildren(QObject)
                        if child.metaObject().className().startswith("PanePopupScope")), None)
                    if popup_scope is None or not popup_scope.property("geometryActive"):
                        return None
                    content = panel.property("contentItem")
                    close = panel.findChild(QObject, "accessoryOptionsCloseButton")
                    graph.extend((panel, popup_scope, content, close))
                    observed_graph[:] = graph
                    return [workspace, content, close] if content is not None and close is not None else None
                if phase == "roster":
                    if workspace.property("accessoryOperatingVisible") or workspace.property("stateInfoVisible"):
                        return None
                    observed_graph[:] = graph
                    return [workspace, roster]
                expected = controller.operatingView(key)
                if (not expected or expected.get("key") != key or
                        workspace.property("activeAccessoryKey") != key or
                        not workspace.property("accessoryOperatingVisible") or
                        plain(view.property("accessory")) != expected):
                    return None
                if phase == "info":
                    info = pane.controllers["stateInfoController"]
                    current = pane.evaluate("window.controllerInfo")
                    address = expected.get("tmccId")
                    if (not workspace.property("stateInfoVisible") or not workspace.property("stateInfoFromTab") or
                            info._scope != CommandScope.ACC or info._id != address or
                            info._record_state is not store.get_state(CommandScope.ACC, address, create=False) or
                            info._record_state is None or current is None or
                            current.property("controller") is not info or
                            plain(current.property("record")) != info.model):
                        return None
                    graph.append(current)
                    observed_graph[:] = graph
                    return [workspace, view, current]
                if phase != "operating" or workspace.property("stateInfoVisible"):
                    return None
                back_button = view.findChild(QObject, "accessoryBackButton")
                graph.append(back_button)
                # Keep only this current wrapper graph alive while the public
                # display helper receives its children. C++ deletion remains
                # detectable and every probe still reacquires actual ownership.
                observed_graph[:] = graph
                return [workspace, view, back_button] if back_button is not None else None

            def observe_navigation(pane, workspace, controller, phase, key=None):
                result = display_navigation(window, lambda: navigation_items(pane, workspace, controller, phase, key))
                current = navigation_items(pane, workspace, controller, phase, key)
                assert current is not None and tuple(current) == result, (
                    "The displayed navigation must still belong to the current originating graph")
                return result

            def invoke_navigation(pane, issue, expected):
                original = pane._input.call
                completed = []
                def called(method, *arguments):
                    result = original(method, *arguments)
                    completed.append((method, arguments))
                    return result
                with patch.object(pane._input, "call", side_effect=called):
                    issue()
                if expected is not None:
                    assert completed.count((expected, ())) == 1, (
                        "The single original navigation input must complete its own named action", expected, completed)
                return completed

            def press(name, button):
                origin = deck.left if deck.focusedPane == "left" else deck.right
                state = origin.input_state
                options = bool(origin.evaluate("accessoryCatalog.optionsOpen"))
                previous = origin.evaluate("window.controllerAccessoryOptionsReturn") if options else None
                key = origin.workspace.property("activeAccessoryKey")
                expected = ("toggleRosterOptions" if name == "scope_catalog" else
                            "accessoryBack" if name == "bell" and state.get("scope") == "ACCESSORY" else
                            "closePopup" if state.get("blocked") else None)
                def issue():
                    deck._router.handle(DeckAction(name,"focused",1.,"pressed",button))
                    deck._router.handle(DeckAction(name,"focused",0.,"released",button))
                invoke_navigation(origin, issue, expected)
                if state.get("scope") == "ACCESSORY":
                    phase = ("info" if previous and previous.get("info") else
                             "operating" if previous else "roster") if options else (
                             "options" if name == "scope_catalog" else "roster")
                    observe_navigation(origin, origin.workspace,
                                       origin.controllers["accessoryCatalogController"], phase, key)

            for target, pane, other in (("left",deck.left,deck.right),("right",deck.right,deck.left)):
                deck.focusPane(target)
                pane.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = false')
                assert pane.cab.selectAddress("ENGINE",1)
                with patch.object(pane.cab,"sendControllerCommand") as engine_command:
                    press("bell",1)
                    assert engine_command.call_count == 1, "Engine B must retain Bell"
                pane.evaluate('window.changeScope("ACCESSORY", false)')
                controller = pane.controllers["accessoryCatalogController"]
                rows = controller.rows
                generic = next(row["key"] for row in rows if row["kind"] == "TMCC")
                motors = next(row["key"] for row in rows if row["kind"] == "AMC2")
                view = pane.evaluate("accessoryOperatingView")
                back = QSignalSpy(view.closeRequested)
                other_before = (other.workspace.property("activeScope"),
                                other.workspace.property("activeAccessoryKey"),
                                other.workspace.property("accessoryOperatingVisible"))

                def open_accessory(key):
                    pane.workspace.setProperty("activeAccessoryKey",key)
                    pane.workspace.setProperty("accessoryOperatingVisible",True)
                    observe_navigation(pane, pane.workspace, controller, "operating", key)

                with patch.object(controller,"tmccCommand") as accessory_command:
                    for key, tabs in (("configured:back-test",(0,1,2)),(generic,(0,)),(motors,(0,))):
                        for tab in tabs:
                            for close_name, close_button in (("scope_catalog",7),("bell",1),("reset",2)):
                                open_accessory(key)
                                view.setProperty("controllerTabIndex",tab)
                                observe_navigation(pane, pane.workspace, controller, "operating", key)
                                if key == motors:
                                    for device_tab in (0, 1, 2):
                                        view.setProperty("deviceControlTabIndex", device_tab)
                                        observe_navigation(pane, pane.workspace, controller, "operating", key)
                                        before_motor_back = back.count()
                                        press("bell", 1)
                                        assert back.count() == before_motor_back + 1, "B must leave every AMC2 tab"
                                        assert not pane.workspace.property("accessoryOperatingVisible")
                                        open_accessory(key)
                                    view.setProperty("deviceControlTabIndex", 0)
                                before_back = back.count()
                                press("scope_catalog",7)
                                assert pane.evaluate("accessoryCatalog.optionsOpen"), "Menu must open Options"
                                assert not pane.workspace.property("accessoryOperatingVisible")
                                press(close_name,close_button)
                                assert not pane.evaluate("accessoryCatalog.optionsOpen")
                                assert pane.workspace.property("accessoryOperatingVisible"), "Restore controls"
                                assert pane.workspace.property("activeAccessoryKey") == key
                                assert view.property("controllerTabIndex") == tab, "Restore the previous accessory tab"
                                assert back.count() == before_back, "Closing Options must not press accessory Back"
                                press("bell",1)
                                assert back.count() == before_back+1, "B must invoke the visible Back action"
                                assert not pane.workspace.property("accessoryOperatingVisible")
                        open_accessory(key)
                        press("scope_catalog",7)
                        close = pane.workspace.findChild(QObject,"accessoryOptionsCloseButton")
                        assert close is not None and close.isVisible()
                        panel = pane.evaluate("window.controllerRoster").findChild(QObject, "accessoryOptionsPanel")
                        closed = []
                        def observed_close():
                            closed.append(True)
                        connection = panel.closed.connect(observed_close)
                        try:
                            target, point = navigation_target(window, lambda: close
                                if navigation_items(pane, pane.workspace, controller, "options", key) else None)
                            assert target is close
                            QTest.mouseClick(window,Qt.LeftButton,pos=point)
                            wait_until(lambda: bool(closed), "The original Close click must close its owned Options")
                            observe_navigation(pane, pane.workspace, controller, "operating", key)
                        except BaseException as primary:
                            try:
                                assert QObject.disconnect(connection) is not False
                            except BaseException as cleanup:
                                primary.add_note("Options close cleanup failed: " + type(cleanup).__name__)
                            raise
                        else:
                            assert QObject.disconnect(connection) is not False
                        assert pane.workspace.property("accessoryOperatingVisible")

                    # TMCC Info uses a shared information panel, which Options must also restore.
                    open_accessory(generic)
                    pane.evaluate('window.openStateInfo("ACC", window.activeAccessory.tmccId, false, "TMCC", true)')
                    observe_navigation(pane, pane.workspace, controller, "info", generic)
                    assert pane.workspace.property("stateInfoVisible")
                    press("scope_catalog",7)
                    assert pane.evaluate("accessoryCatalog.optionsOpen")
                    assert not pane.workspace.property("stateInfoVisible")
                    press("bell",1)
                    assert pane.workspace.property("stateInfoVisible") and pane.workspace.property("stateInfoFromTab")
                    assert pane.workspace.property("activeAccessoryKey") == generic
                    press("bell",1)
                    assert not pane.workspace.property("stateInfoVisible")
                    assert not pane.workspace.property("accessoryOperatingVisible")

                    # A roster-origin Options panel must return to the roster, without a stale accessory target.
                    press("scope_catalog",7)
                    assert pane.evaluate("accessoryCatalog.optionsOpen")
                    press("bell",1)
                    assert not pane.evaluate("accessoryCatalog.optionsOpen")
                    assert not pane.workspace.property("accessoryOperatingVisible")
                    # Scope navigation explicitly cancels the saved return destination.
                    open_accessory("configured:back-test")
                    press("scope_catalog",7)
                    pane.evaluate('window.changeScope("SWITCH", false)')
                    observe_navigation(pane, pane.workspace, controller, "scope", "SWITCH")
                    assert pane.workspace.property("activeScope") == "SWITCH"
                    assert not pane.workspace.property("accessoryOperatingVisible")
                    assert pane.evaluate("window.controllerAccessoryOptionsReturn === null")
                    accessory_command.assert_not_called()
                assert (other.workspace.property("activeScope"), other.workspace.property("activeAccessoryKey"),
                        other.workspace.property("accessoryOperatingVisible")) == other_before
            observed_graph.clear()
            assert "B: Back" in deck.controlsText
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            app.quit()
    when_native_ready(app, checks,
                      window_query=lambda: native_window(app, 'deck'),
                      on_failure=failures.append)
    return app
"""
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :]
)


@pytest.mark.qt_gui
def test_deck_accessory_back_and_options_return_to_the_previous_panel_without_commands():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            traceback_program(ACCESSORY_NAVIGATION_CHILD, interval=50),
        ],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
