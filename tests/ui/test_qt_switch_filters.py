#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Exercise roster filters, row sizes, and live feedback in the real cab."""

import json
from pathlib import Path
import sys
from unittest.mock import Mock

import pytest

from tests.ui.native_deck_support import run_native_program


# Embedded Qt API identifiers must retain their exact spelling.
# noinspection SpellCheckingInspection
REALTIME_FILTER_CHILD = json.loads(Path(__file__).with_name("switch_realtime_policy.json").read_text())["source"]


# The isolated program retains exact framework/protocol/QML API spellings.
# noinspection SpellCheckingInspection
FILTER_CHILD = r"""
import faulthandler
import json
import sys
import traceback
from importlib.resources import files
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest.mock import Mock, patch

from PySide6.QtCore import QObject, QPointF, QSettings, QTimer, Qt, QUrl
from PySide6.QtGui import QGuiApplication, QFontMetricsF
from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from pytrain.db.comp_data import RouteData, encode_tmcc_speed
from pytrain.db.components import RouteComponent
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.pdi.base_req import BaseReq
from pytrain.pdi.constants import PdiCommand
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum, TMCC1SwitchCommandEnum
from pytrain_ui.qt.app import run_cab
from tests.ui.native_deck_support import native_window, when_native_ready
from tests.ui.native_row_size_steps import row_size_ui_step
from tests.ui.native_accessory_timing import observe_scene
from tests.ui.native_input_timing import tick_running
from tests.ui.native_deck_timing import fire_single_shot
from tests.ui.native_accessory_timing import classifier, objects
from tests.ui.test_qt_deck import SEQUENTIAL_DOUBLE_TAP
from tests.ui.native_catalog_timing import NativeCatalogReads
exec(SEQUENTIAL_DOUBLE_TAP, globals())
catalog_reads = None

from PySide6.QtCore import Slot
from pytrain_ui.qt.catalog_controller import EngineCatalogController as OriginalCatalog
from pytrain_ui.qt.ops_controller import OpsController as OriginalOps

class ObservedCatalog(OriginalCatalog):
    @Slot(object)
    def applyStateChanges(self, changes):
        super().applyStateChanges(changes)
        if catalog_reads is not None:
            catalog_reads.invalidated(self, changes)

class ObservedOps(OriginalOps):
    @Slot(object)
    def applyStateChanges(self, changes):
        super().applyStateChanges(changes)
        if catalog_reads is not None:
            catalog_reads.invalidated(self, changes)

def mark_state(state):
    if catalog_reads is not None:
        catalog_reads.arm(state.scope, state.tmcc_id)


store = ComponentStateStore.build()
engine = store.get_state(CommandScope.ENGINE, 1)
engine.initialize(CommandScope.ENGINE, 1)
engine.comp_data.road_name = "Test engine"
engine.comp_data.control_type = 1
engine.comp_data.engine_type = 0
for roster_scope in (CommandScope.ENGINE, CommandScope.TRAIN):
    for address, type_number, road_name in ((2, 1, "Test steam"), (3, 0, "Test diesel")):
        roster_state = store.get_state(roster_scope, address)
        roster_state.initialize(roster_scope, address)
        roster_state.comp_data.road_name = road_name
        roster_state.comp_data.control_type = 1
        roster_state.comp_data.engine_type = type_number
    for address in range(4, 43):
        roster_state = store.get_state(roster_scope, address)
        roster_state.initialize(roster_scope, address)
        roster_state.comp_data.road_name = f"Roster diesel {address}"
        roster_state.comp_data.road_number = f"{address:04d}"
        roster_state.comp_data.control_type = 1
        roster_state.comp_data.engine_type = 0
accessory = store.get_state(CommandScope.ACC, 8)
accessory.initialize(CommandScope.ACC, 8)
accessory.comp_data.road_name = "Test accessory"
for address in range(1, 42):
    state = store.get_state(CommandScope.SWITCH, address)
    state.initialize(CommandScope.SWITCH, address)
    if address != 41:
        state.comp_data.road_name = "North Passenger Terminal to Yard" if address == 1 else f"Switch {42 - address:02d}"
        state.comp_data.road_number = f"{address:04d}"
    if address != 40:
        command = TMCC1SwitchCommandEnum.THRU if address % 2 else TMCC1SwitchCommandEnum.OUT
        mark_state(state)
        state.update(CommandReq.build(command, address))
for address, source in ((1, 1), (2, 2), (3, 40)):
    data = RouteData(None, address)
    data.road_name = f"Test route {address}"
    data.components = [RouteComponent(source, 0)]
    request = BaseReq(address, PdiCommand.BASE_MEMORY, scope=CommandScope.ROUTE, data_bytes=data.as_bytes())
    mark_state(store.get_state(CommandScope.ROUTE, address))
    store.get_state(CommandScope.ROUTE, address).update(BaseReq(request.as_bytes))
failures = []
settings_directory = TemporaryDirectory(prefix="pycab-row-height-")


def publish_roster_identity(state):
    request = BaseReq(state.tmcc_id, PdiCommand.BASE_MEMORY, scope=state.scope,
                      data_bytes=state.comp_data.as_bytes())
    mark_state(state)
    state.update(BaseReq(request.as_bytes))


def pump_events(milliseconds):
    # Yield the GIL while pumping Qt so Python snapshot workers can complete.
    deadline = monotonic() + milliseconds / 1000
    while monotonic() < deadline:
        QGuiApplication.processEvents()
        sleep(0.002)
    QGuiApplication.processEvents()



def observe_current_scene():
    if catalog_reads is not None:
        catalog_reads.settle()
    window = native_window(QGuiApplication.instance(), "cab")
    observe_scene(window)


def wait_until(predicate):
    deadline = monotonic() + 2
    while not predicate() and monotonic() < deadline:
        pump_events(10)


def app_factory(argv):
    app = QGuiApplication(argv)

    def checks():
        try:
            window = native_window(app, "cab")
            window.resize(720, 1280)
            global catalog_reads
            context = QQmlEngine.contextForObject(window).engine().rootContext()
            catalog_reads = NativeCatalogReads(*(context.contextProperty(name) for name in (
                "engineCatalogController", "switchOpsController", "routeOpsController")))

            def evaluate(source, target=window):
                if target is window:
                    target = window.property("workspace")
                    context = QQmlEngine.contextForObject(target.childItems()[0])
                else:
                    context = QQmlEngine.contextForObject(target)
                expression = QQmlExpression(context, target, source)
                result = expression.evaluate()
                assert not expression.hasError(), expression.error().toString()
                return result[0] if isinstance(result, tuple) else result

            def descendants(item):
                yield item
                for child in item.childItems():
                    yield from descendants(child)

            def visible(name):
                return next(item for item in descendants(window.contentItem())
                            if item.isVisible() and item.objectName() == name)

            def tab(label):
                return next(item for item in descendants(visible("switchFilterTabs"))
                            if item.isVisible() and item.property("text") == label
                            and item.metaObject().indexOfSignal("clicked()") >= 0)

            def click(item, fraction=0.5):
                point = item.mapToScene(QPointF(item.width() * fraction, item.height() / 2)).toPoint()
                QTest.mouseClick(window, Qt.LeftButton, pos=point)
                observe_current_scene()

            def ids():
                return json.loads(evaluate("JSON.stringify(switchOpsView.rosterRows.map(row => row.tmccId))"))

            def badge_colors():
                return {item.property("tmccId"): item.property("color").name()
                        for item in descendants(window.contentItem())
                        if item.isVisible() and item.objectName() == "operationsIdBadge"}

            def row_colors():
                rows = [item for item in descendants(window.contentItem())
                        if item.isVisible() and item.objectName() == "operationsRosterRow"]
                result = {}
                for item in rows:
                    border = evaluate("String(border.color)", item)
                    if item.property("controllerHighlighted"):
                        assert border == "#55c7ff" and evaluate("border.width", item) == 3
                    else:
                        expected = ("#567d69" if item.property("aligned") else
                                    "#8b7652" if item.property("unaligned") else "#5b6c7d")
                        assert border == expected, "Unselected borders must retain state coding"
                    result[evaluate("rowData.tmccId", item)] = item.property("color").name()
                return result

            def open_options(prefix="operations"):
                tab = visible(prefix + "OptionsTab")
                viewport = visible("accessoryRoster" if prefix == "accessory" else "operationsRoster")
                original_geometry = (viewport.x(), viewport.y(), viewport.width(), viewport.height())
                if not tab.property("optionsOpen"):
                    click(tab)
                assert tab.property("optionsOpen")
                assert not viewport.isEnabled() and viewport.opacity() < 1, "The preview must look disabled"
                assert (viewport.x(), viewport.y(), viewport.width(), viewport.height()) == original_geometry
                panel = next(obj for obj in window.findChildren(QObject)
                             if obj.objectName() == prefix + "OptionsPanel" and obj.property("visible"))
                panel_parent = panel.property("parent")
                assert abs(panel.property("x") + panel.property("width") / 2 - panel_parent.width() / 2) <= 1
                assert abs(panel.property("y") - viewport.y()) <= 1, "Options must align with the top of the tiles"
                assert panel.property("y") + panel.property("height") <= viewport.y() + viewport.height() + 1
                close = visible(prefix + "OptionsCloseButton")
                controls = visible(prefix + "DisplayControls")
                close_top = close.mapToItem(controls.parentItem(), QPointF(0, 0)).y()
                controls_bottom = controls.mapToItem(controls.parentItem(), QPointF(0, controls.height())).y()
                assert close_top - controls_bottom >= 48, "Keep extra space above Close"
                assert evaluate("font.pixelSize", close) == 26
                assert close.height() == 3 * evaluate("font.pixelSize", close)
                assert evaluate("font.pixelSize", visible(prefix + "RowHeightPicker")) == 24

            def close_options(prefix="operations"):
                click(visible(prefix + "OptionsCloseButton"))
                assert not visible(prefix + "OptionsTab").property("optionsOpen")

            def choose_row_size(label):
                yield row_size_ui_step(row_preferences, label.lower(), lambda: (
                    open_options(),
                    click(visible("operationsRowHeightPicker")),
                    click(visible("operationsRowHeightOption" + label))))
                picker = visible("operationsRowHeightPicker")
                content_width = evaluate("contentItem.contentWidth", picker)
                available_width = evaluate(
                    "contentItem.width - (contentItem.leftPadding || 0) - (contentItem.rightPadding || 0)", picker)
                assert content_width <= available_width + 1, "Row Height values must remain fully visible"
                assert not visible("operationsRoster").isEnabled(), "Options must disable roster actions"
                close_options()

            def check_display_controls(prefix, has_unnamed):
                if prefix != "narrow":
                    open_options(prefix)
                controls = visible(prefix + "DisplayControls")
                picker = visible(prefix + "RowHeightPicker")
                group = visible(prefix + "RowHeightControls")
                assert abs(group.mapToItem(controls, QPointF(0, 0)).x()) <= 1, "Row Height must remain flush left"
                assert picker.mapToItem(controls, QPointF(picker.width(), 0)).x() <= controls.width()
                checkbox = next(item for item in descendants(controls)
                                if item.objectName() == prefix + "ShowUnnamed")
                assert checkbox.isVisible() == has_unnamed
                if has_unnamed:
                    indicator = checkbox.property("indicator")
                    left = indicator.mapToItem(controls, QPointF(0, 0)).x()
                    assert abs(left) <= 1, "Show Unnamed must remain flush left"
                    group_top = group.mapToItem(controls, QPointF(0, 0))
                    checkbox_bottom = checkbox.mapToItem(controls, QPointF(checkbox.width(), checkbox.height()))
                    assert group_top.y() >= checkbox_bottom.y(), "Row Height belongs below Show Unnamed"
                if prefix != "narrow":
                    close_options(prefix)

            def check_row_size(height, action_height=None):
                rows = [item for item in descendants(window.contentItem())
                        if item.isVisible() and item.objectName() == "operationsRosterRow"]
                assert rows
                for row in rows:
                    assert row.height() == height
                    for action in descendants(row):
                        if action.isVisible() and action.objectName() == "operationsRosterAction":
                            top = action.mapToItem(row, QPointF(0, 0))
                            bottom = action.mapToItem(row, QPointF(action.width(), action.height()))
                            assert top.x() >= 0 and top.y() >= 0
                            assert bottom.x() <= row.width() + 1 and bottom.y() <= row.height() + 1
                            assert action.height() == (height - 16 if action_height is None else action_height)
                            if action.property("symbol") in ("thru", "out"):
                                caption = next(item for item in descendants(action)
                                               if item.objectName() == "operationsActionLabel")
                                assert caption.property("text") in ("Thru", "Out")
                                assert not caption.property("truncated"), (
                                    "Keep the full turnout action visible", caption.property("text"),
                                    caption.width(), caption.property("implicitWidth"), action.width(),
                                    evaluate("font.pixelSize", caption), evaluate("font.letterSpacing", caption))

            def check_turnout_font_width(height):
                actions = [item for item in descendants(window.contentItem())
                           if item.isVisible() and item.objectName() == "operationsRosterAction"
                           and item.property("symbol") in ("thru", "out")]
                for action in actions:
                    evaluate("font.letterSpacing = 2", action)
                observe_current_scene()
                check_row_size(height, 64 if height==156 else None)
                for action in actions:
                    evaluate("font.letterSpacing = 0", action)
                observe_current_scene()

            evaluate('window.changeScope("SWITCH", false)')
            observe_current_scene()
            assert ids() == list(range(1, 41))
            switch_add_width = visible("rosterAddButton").width()
            header_font_size = evaluate("font.pixelSize", visible("rosterAddButton"))
            assert visible("switchLcsButton").property("beveled")
            click(visible("rosterAddButton"))
            for width, height in ((720, 1280), (480, 800)):
                window.resize(width, height)
                observe_current_scene()
                title = visible("addSwitchTitle")
                assert evaluate("font.pixelSize", title) == 26
                for name in ("addSwitchAddress", "addSwitchRoadName", "addSwitchRoadNumber"):
                    assert evaluate("font.pixelSize", visible(name)) == 22
                    assert visible(name).height() == (75 if height == 1280 else 50)
                scope_key = next(item for item in descendants(window.contentItem())
                                 if item.isVisible() and item.property("modelData") == "ENGINE")
                panel = next(obj for obj in window.findChildren(QObject)
                             if obj.objectName() == "addSwitchDialog" and obj.property("visible"))
                content = panel.property("contentItem")
                bottom = content.mapToScene(QPointF(0, content.height() + panel.property("bottomPadding"))).y()
                assert bottom <= scope_key.mapToScene(QPointF(0, 0)).y(), "Add Switch must fit above navigation"
                buttons = [item for item in descendants(content)
                           if item.isVisible() and item.property("text") in ("Cancel", "Add Switch")
                           and item.metaObject().indexOfSignal("clicked()") >= 0]
                assert len(buttons) == 2
                assert buttons[0].height() == buttons[1].height() == 66
            click(next(item for item in descendants(window.contentItem())
                       if item.isVisible() and item.property("text") == "Cancel"
                       and item.metaObject().indexOfSignal("clicked()") >= 0))
            window.resize(720, 1280)
            observe_current_scene()
            check_display_controls("operations", True)
            open_options()
            assert not visible("operationsRoster").isEnabled()
            click(visible("operationsShowUnnamed"))
            assert 41 in ids(), "Show Unnamed must update the preview while Options remains open"
            assert visible("operationsOptionsTab").property("optionsOpen")
            click(visible("operationsShowUnnamed"))
            assert 41 not in ids()
            close_options()
            assert visible("operationsRoster").isEnabled()
            check_row_size(76)
            check_turnout_font_width(76)
            sent_before_resize = command_sender.call_count
            row_preferences = QQmlEngine.contextForObject(window).engine().rootContext().contextProperty(
                "rowHeightPreferences")
            yield from choose_row_size("Large")
            check_row_size(156, 64)
            name = visible("operationsRoadName")
            assert name.property("text") == "North Passenger Terminal to Yard"
            assert not name.property("overflowing"), "Large titles must wrap without scrolling"
            flowing = name.findChild(QObject,"wrappedRosterText")
            required_lines = (2 if QFontMetricsF(flowing.property("font")).horizontalAdvance(name.property("text"))
                              > name.width() else 1)
            assert flowing.property("lineCount")>=required_lines and not flowing.property("truncated")
            before_scroll = flowing.x()
            assert not name.property("overflowing")
            observe_scene(window)
            assert flowing.x()==before_scroll, "Wrapped titles must stay still"
            assert command_sender.call_count == sent_before_resize, "Changing row height must not send train commands"
            check_turnout_font_width(156)
            window.resize(480, 800)
            observe_current_scene()
            check_display_controls("operations", True)
            check_row_size(156, 64)
            check_turnout_font_width(156)
            # Exercise the controls within the Options panel's narrow content width.
            qml_engine = QQmlEngine.contextForObject(window).engine()
            control_source = files("pytrain_ui.qt.qml").joinpath("RosterDisplayControls.qml")
            control_component = QQmlComponent(qml_engine, QUrl.fromLocalFile(str(control_source)))
            narrow_host = QQuickItem(window.contentItem())
            narrow_host.setWidth(360)
            narrow_host.setHeight(180)
            narrow_controls = control_component.createWithInitialProperties({
                "objectPrefix": "narrow",
                "preferences": qml_engine.rootContext().contextProperty("rowHeightPreferences"),
            })
            assert narrow_controls is not None, control_component.errorString()
            narrow_controls.setParentItem(narrow_host)
            narrow_controls.setWidth(360)
            narrow_controls.setHeight(narrow_controls.implicitHeight())
            observe_current_scene()
            check_display_controls("narrow", True)
            narrow_host.setVisible(False)
            narrow_controls.deleteLater()
            narrow_host.deleteLater()
            window.resize(720, 1280)
            evaluate('window.changeScope("ACCESSORY", false)')
            observe_current_scene()
            check_display_controls("accessory", True)
            assert visible("accessoryLcsButton").property("beveled")
            accessory_add = next(item for item in descendants(window.contentItem())
                                 if item.isVisible() and item.property("text") == "Add…"
                                 and item.metaObject().indexOfSignal("clicked()") >= 0)
            assert accessory_add.width() == switch_add_width
            assert evaluate("font.pixelSize", accessory_add) == header_font_size
            open_options("accessory")
            assert visible("accessoryRowHeightPicker").property("currentText") == "Large"
            accessory_row = next(item for item in descendants(window.contentItem())
                                 if item.isVisible() and item.objectName().startswith("accessoryRosterRow-"))
            assert accessory_row.height() == 156
            yield row_size_ui_step(row_preferences, "small", lambda: (
                click(visible("accessoryRowHeightPicker")),
                click(visible("accessoryRowHeightOptionSmall"))))
            expected_small_height = 62 if window.property("workspace").property("piLayout") else 112
            assert accessory_row.height() == expected_small_height
            yield row_size_ui_step(row_preferences, "large", lambda: (
                click(visible("accessoryRowHeightPicker")),
                click(visible("accessoryRowHeightOptionLarge"))))
            assert accessory_row.height() == 156
            assert command_sender.call_count == sent_before_resize, "Accessory row sizing must not send train commands"
            assert not visible("accessoryRoster").isEnabled()
            close_options("accessory")
            evaluate('window.changeScope("ROUTE", false)')
            observe_current_scene()
            open_options()
            assert visible("operationsRowHeightPicker").property("currentText") == "Large"
            close_options()
            assert visible("rosterAddButton").width() == switch_add_width
            assert evaluate("font.pixelSize", visible("rosterAddButton")) == header_font_size
            check_display_controls("operations", False)
            window.resize(480, 800)
            observe_current_scene()
            check_display_controls("operations", False)
            window.resize(720, 1280)
            observe_current_scene()
            check_row_size(156, 64)
            resized_source = store.get_state(CommandScope.SWITCH, 2)
            mark_state(resized_source)
            resized_source.update(CommandReq.build(TMCC1SwitchCommandEnum.THRU, 2))
            observe_current_scene()
            assert row_colors()[2] == "#264c40"
            check_row_size(156, 64)
            mark_state(resized_source)
            resized_source.update(CommandReq.build(TMCC1SwitchCommandEnum.OUT, 2))
            yield from choose_row_size("Small")
            evaluate('window.changeScope("SWITCH", false)')
            observe_current_scene()
            open_options()
            assert visible("operationsRowHeightPicker").property("currentText") == "Small"
            close_options()
            check_row_size(76)
            evaluate('switchOpsView.sortKey = "roadName"')
            observe_current_scene()
            colors = badge_colors()
            assert colors[40] == "#18232e"
            assert row_colors()[40] == "#27343f"
            click(tab("Thru"))
            assert set(ids()) == set(range(1, 40, 2))
            assert set(badge_colors().values()) == {"#23694c"}
            assert set(row_colors().values()) == {"#264c40"}
            click(tab("Out"))
            assert set(ids()) == set(range(2, 40, 2))
            assert set(badge_colors().values()) == {"#4b3920"}
            assert set(row_colors().values()) == {"#51442f"}
            evaluate('switchOpsView.sortKey = "tmccId"')
            assert ids() == list(range(2, 40, 2))
            evaluate('searchField.text = "Switch 40"', visible("operationsRoster"))
            assert ids() == [2]
            evaluate('searchField.text = ""', visible("operationsRoster"))
            evaluate('switchOpsView.showInactiveSwitches = true')
            click(tab("Thru"))
            assert 41 in ids()
            evaluate('switchOpsView.showInactiveSwitches = false')
            evaluate('searchField.text = "41";root.submitTmccId(true)', visible("operationsRoster"))
            assert ids() == [41], "Exact ID entry must bypass unnamed and state filters"
            evaluate('switchOpsView.directTmccId = 0')
            evaluate('searchField.text = ""', visible("operationsRoster"))
            click(tab("Out"))
            # Reproduce packet notification reaching Qt before the store update.
            evaluate('switchOpsController.commandReceived(2, "SWITCH")')
            observe_current_scene()
            assert 2 in ids()
            assert row_colors()[2] == "#51442f"
            state = store.get_state(CommandScope.SWITCH, 2)
            mark_state(state)
            state.update(CommandReq.build(TMCC1SwitchCommandEnum.THRU, 2))
            # Base state feedback need not produce a TMCC dispatcher notification.
            # Background snapshots may complete after a queued state-change wakeup.
            catalog_reads.settle()
            for _ in range(100):
                if 2 not in ids():
                    break
                pump_events(10)
            assert 2 not in ids(), "Authoritative state changes must update filter membership"
            click(tab("All"))
            assert row_colors()[2] == "#264c40"
            click(tab("Out"))

            roster = visible("operationsRoster")
            for gesture in ("double", "hold"):
                previous = classifier(tab("Out"))
                if previous.property("running"):
                    fire_single_shot(previous)
                evaluate('positionViewAtEnd()', roster)
                observe_current_scene()
                assert not roster.property("atYBeginning")
                control = tab("Out")
                if gesture == "double":
                    timer = classifier(control)
                    points = tuple(control.mapToScene(QPointF(control.width() * fraction, control.height()/2))
                                   for fraction in (.15, .85))
                    pointer = next(item for item in objects(control)
                                   if item.metaObject().indexOfProperty("tapWindow") >= 0)
                    sequential_double_tap(window, control, pointer, timer, pointer.tappedTwice,
                                          points, current=lambda: tab("Out"))
                else:
                    point = control.mapToScene(control.boundingRect().center()).toPoint()
                    QTest.mousePress(window, Qt.LeftButton, pos=point)
                    producer = next(item for item in objects(control)
                                    if item.metaObject().indexOfSignal("longPressed()") >= 0
                                    and item.property("pressed"))
                    from PySide6.QtCore import QMetaObject
                    assert control.property("pressed")
                    assert QMetaObject.invokeMethod(producer, "longPressed", Qt.DirectConnection)
                    QTest.mouseRelease(window, Qt.LeftButton, pos=point)
                observe_current_scene()
                assert roster.property("atYBeginning"), gesture
                assert evaluate('switchOpsView.switchStateFilter') == "OUT"

            evaluate('window.changeScope("ENGINE", false)')
            evaluate('window.changeScope("SWITCH", false)')
            observe_current_scene()
            assert tab("Out").property("checked")
            tabs = visible("switchFilterTabs")
            control = tab("Out")
            left = control.mapToItem(tabs, QPointF(0, 0)).x()
            assert left >= 0 and left + control.width() <= tabs.width() + 1

            mark_state(store.get_state(CommandScope.SWITCH, 2))
            store.get_state(CommandScope.SWITCH, 2).update(CommandReq.build(TMCC1SwitchCommandEnum.OUT, 2))
            evaluate('window.changeScope("ROUTE", false)')
            observe_current_scene()
            assert badge_colors() == {1: "#23694c", 2: "#4b3920", 3: "#18232e"}, badge_colors()
            assert row_colors() == {
                1: "#264c40",
                2: "#51442f",
                3: "#27343f",
            }, row_colors()
            source = store.get_state(CommandScope.SWITCH, 2)
            mark_state(source)
            source.update(CommandReq.build(TMCC1SwitchCommandEnum.THRU, 2))
            wait_until(lambda: badge_colors().get(2) == "#23694c")
            assert badge_colors()[2] == "#23694c"
            assert row_colors()[2] == "#264c40"
            mark_state(source)
            source.update(CommandReq.build(TMCC1SwitchCommandEnum.OUT, 2))
            wait_until(lambda: row_colors().get(2) == "#51442f")
            assert row_colors()[2] == "#51442f"
            evaluate('window.changeScope("SWITCH", false)')
            click(tab("All"))
            created = store.get_state(CommandScope.SWITCH, 42)
            created.initialize(CommandScope.SWITCH, 42)
            created.comp_data.road_name = "New turnout"
            created.comp_data.road_number = "0042"
            mark_state(created)
            created.update(CommandReq.build(TMCC1SwitchCommandEnum.OUT, 42))
            wait_until(lambda: 42 in ids())
            assert 42 in ids(), "New states must enter the roster without a command broadcast"
            assert created.clear()
            wait_until(lambda: 42 not in ids())
            assert 42 not in ids(), "Deleted states must leave the roster without a DELETE broadcast"

            for scope_name, filter_name, labels in (
                ("SWITCH", "switchFilterTabs", ("All", "Thru", "Out")),
                ("ROUTE", "routeFilterTabs", ("All", "Aligned", "Unset")),
            ):
                evaluate('window.changeScope("' + scope_name + '", false)')
                observe_current_scene()
                empty_roster = visible("operationsRoster")
                evaluate('searchField.text = "No matching record"', empty_roster)
                observe_current_scene()
                state_tabs = visible(filter_name)
                for label_text in labels:
                    state_tab = next(item for item in descendants(state_tabs)
                                     if item.isVisible() and item.property("text") == label_text
                                     and item.metaObject().indexOfSignal("clicked()") >= 0)
                    click(state_tab)
                    assert empty_roster.property("count") == 0
                    assert visible("operationsNoneFound").property("text") == "None found"
                evaluate('searchField.text = ""', empty_roster)

            for scope_name in ("ENGINE", "TRAIN"):
                evaluate('window.changeScope("' + scope_name + '", false); window.engineCatalogVisible = true')
                observe_current_scene()
                catalog_view = visible("engineRoster").parentItem().parentItem()
                assert visible("rosterCabButton").property("beveled")
                state = store.get_state(CommandScope[scope_name], 2)

                def engine_row():
                    return next(item for item in descendants(visible("engineRoster"))
                                if item.objectName() == "engineRosterRow" and evaluate("rowData.tmccId", item) == 2)

                def engine_row_color():
                    return engine_row().property("color").name()

                def subtitle():
                    return next(item for item in descendants(engine_row())
                                if item.objectName() == "engineRosterSubtitle")

                assert engine_row_color() == "#23303d"
                mark_state(state)
                state.update(CommandReq.build(
                    TMCC1EngineCommandEnum.START_UP_IMMEDIATE, 2, scope=CommandScope[scope_name]))
                wait_until(lambda: engine_row_color() == "#264c40")
                assert engine_row_color() == "#264c40", "Startup must highlight the roster without reopening it"
                mark_state(state)
                state.update(CommandReq.build(
                    TMCC1EngineCommandEnum.SHUTDOWN_IMMEDIATE, 2, scope=CommandScope[scope_name]))
                wait_until(lambda: engine_row_color() == "#23303d")
                assert engine_row_color() == "#23303d"
                for speed, expected in ((20, "#264c40"), (0, "#23303d")):
                    # Completed PDI updates use this same public state-notification path.
                    mark_state(state)
                    with state.synchronizer:
                        state.comp_data.speed = encode_tmcc_speed(speed, state.is_legacy)
                        state.synchronizer.notify_all()
                    wait_until(lambda: engine_row_color() == expected)
                    assert engine_row_color() == expected, "Readback state changes must refresh the roster color"
                    if speed:
                        original_row = engine_row()
                        for direction, label in ((TMCC1EngineCommandEnum.FORWARD_DIRECTION, "Fwd"),
                                                 (TMCC1EngineCommandEnum.REVERSE_DIRECTION, "Rev")):
                            mark_state(state)
                            state.update(CommandReq.build(direction, 2, scope=CommandScope[scope_name]))
                            # Model readback in the engine's native speed encoding after each direction update.
                            mark_state(state)
                            with state.synchronizer:
                                state.comp_data.speed = encode_tmcc_speed(20, state.is_legacy)
                                state.synchronizer.notify_all()
                            observe_current_scene()
                            assert subtitle().property("text").startswith("Speed 20 · " + label + " · "), (
                                scope_name, label, subtitle().property("text"), state.speed, state.direction_label)
                            assert engine_row() is original_row, "Direction updates must preserve roster delegates"
                        mark_state(state)
                        with state.synchronizer:
                            state.comp_data.speed = encode_tmcc_speed(21, state.is_legacy)
                            state.synchronizer.notify_all()
                        wait_until(lambda: subtitle().property("text").startswith("Speed 21 · Rev · "))
                        assert subtitle().property("text").startswith("Speed 21 · Rev · ")
                        assert engine_row() is original_row, "Speed updates must preserve in-progress roster taps"
                        assert not subtitle().property("truncated")
                    else:
                        assert not subtitle().property("text").startswith("Speed ")
                category_tabs = visible("engineFilterTabs")
                keys = json.loads(evaluate("JSON.stringify(typeFilters.map(filter => filter.key))", catalog_view))
                assert set(keys) == {"ALL", "DIESEL", "STEAM"}, (scope_name, keys)
                selected_property = "trainTypeFilter" if scope_name == "TRAIN" else "engineTypeFilter"
                evaluate(selected_property + ' = "STEAM"; searchText = "DIESEL"', catalog_view)
                observe_current_scene()
                keys = json.loads(evaluate("JSON.stringify(typeFilters.map(filter => filter.key))", catalog_view))
                assert keys == ["ALL", "DIESEL"], (
                    "Empty engine and train type tabs must be hidden", scope_name, keys,
                    evaluate("searchText", catalog_view),
                    evaluate("JSON.stringify(eligibleTargets())", catalog_view))
                assert evaluate(selected_property, catalog_view) == "ALL"
                evaluate('searchText = "No matching record"', catalog_view)
                observe_current_scene()
                assert not category_tabs.isVisible()
                evaluate('searchText = ""', catalog_view)
                observe_current_scene()
                assert category_tabs.isVisible()
                roster = visible("engineRoster")
                evaluate("positionViewAtIndex(19, ListView.Beginning); contentY += 19; forceLayout()", roster)
                observe_current_scene()
                anchor = evaluate("itemAtIndex(indexAt(width / 2, contentY))", roster)
                anchor_id = evaluate("rowData.tmccId", anchor)
                anchor_position = anchor.mapToItem(roster, QPointF(0, 0)).y()
                scroll_position = roster.property("contentY")
                state = store.get_state(CommandScope[scope_name], anchor_id)
                for command in (TMCC1EngineCommandEnum.START_UP_IMMEDIATE,
                                TMCC1EngineCommandEnum.SHUTDOWN_IMMEDIATE):
                    mark_state(state)
                    state.update(CommandReq.build(command, anchor_id, scope=CommandScope[scope_name]))
                    observe_current_scene()
                    assert abs(roster.property("contentY") - scroll_position) <= 1, (
                        "Live startup and shutdown updates must preserve roster scrolling", scope_name)
                    current = evaluate("itemAtIndex(indexAt(width / 2, contentY))", roster)
                    assert current is anchor, "Live state feedback must retain the visible roster delegate"
                    assert abs(current.mapToItem(roster, QPointF(0, 0)).y() - anchor_position) <= 1
                    expected = "#264c40" if command == TMCC1EngineCommandEnum.START_UP_IMMEDIATE else "#23303d"
                    assert current.property("color").name() == expected
                for speed in (20, 21, 0):
                    mark_state(state)
                    with state.synchronizer:
                        state.comp_data.speed = encode_tmcc_speed(speed, state.is_legacy)
                        state.synchronizer.notify_all()
                    observe_current_scene()
                    assert abs(roster.property("contentY") - scroll_position) <= 1, (
                        "Starting, changing speed, and stopping must preserve roster scrolling", scope_name, speed)
                    current = evaluate("itemAtIndex(indexAt(width / 2, contentY))", roster)
                    assert current is anchor
                renamed = f"Renamed {scope_name.title()} {anchor_id}"
                state.comp_data.road_name = renamed
                publish_roster_identity(state)
                observe_current_scene()
                assert evaluate("rowData.roadName", anchor) == renamed, "Renames must update the existing row"
                assert abs(anchor.mapToItem(roster, QPointF(0, 0)).y() - anchor_position) <= 1
                count_before = roster.property("count")
                created = store.get_state(CommandScope[scope_name], 43)
                created.initialize(CommandScope[scope_name], 43)
                created.comp_data.road_name = "New Roster Diesel"
                created.comp_data.control_type = 1
                created.comp_data.engine_type = 0
                publish_roster_identity(created)
                wait_until(lambda: roster.property("count") == count_before + 1)
                assert roster.property("count") == count_before + 1, "New records must appear without reopening"
                assert abs(anchor.mapToItem(roster, QPointF(0, 0)).y() - anchor_position) <= 1
                for query, expected_id in ((renamed, anchor_id), ("New Roster Diesel", 43)):
                    evaluate("searchText = " + json.dumps(query), catalog_view)
                    observe_current_scene()
                    assert roster.property("count") == 1
                    assert evaluate("rosterRows[0].tmccId", catalog_view) == expected_id
                evaluate(
                    'searchText = "Roster diesel"; sortMode = "name"; ' + selected_property + ' = "DIESEL"',
                    catalog_view,
                )
                observe_current_scene()
                count_before = roster.property("count")
                filtered_created = store.get_state(CommandScope[scope_name], 44)
                filtered_created.initialize(CommandScope[scope_name], 44)
                filtered_created.comp_data.road_name = "Roster Diesel New Arrival"
                filtered_created.comp_data.control_type = 1
                filtered_created.comp_data.engine_type = 0
                publish_roster_identity(filtered_created)
                observe_current_scene()
                assert roster.property("count") == count_before + 1
                assert evaluate("rosterRows.some(row => row.tmccId === 44)", catalog_view)
                assert evaluate("sortMode", catalog_view) == "name"
                assert evaluate(selected_property, catalog_view) == "DIESEL"
                evaluate('searchText = ""; sortMode = "tmcc"; ' + selected_property + ' = "ALL"', catalog_view)
                observe_current_scene()
            from threading import enumerate as threads
            assert len([thread for thread in threads() if thread.name == "PyCab state changes"]) == 1
            assert not any("State Watcher Switch" in thread.name or "State Watcher Route" in thread.name
                           for thread in threads())
            print("STATE_FILTERS_OK")
        except Exception as error:
            traceback.print_exc()
            failures.append(error)
        finally:
            if catalog_reads is not None:
                catalog_reads.close()
                catalog_reads = None
            app.exit(1 if failures else 0)

    when_native_ready(app, checks,
                      window_query=lambda: native_window(app, 'cab'),
                      on_failure=failures.append)
    return app


app_factory._catalog_observer = True

with (
    patch("PySide6.QtGui.QGuiApplication", side_effect=app_factory),
    patch("pytrain_ui.qt.catalog_controller.EngineCatalogController",
          ObservedCatalog if getattr(app_factory, "_catalog_observer", False) else OriginalCatalog),
    patch("pytrain_ui.qt.ops_controller.OpsController",
          ObservedOps if getattr(app_factory, "_catalog_observer", False) else OriginalOps),
    patch("pytrain.comm.command_listener.CommandDispatcher.get", return_value=Mock()),
    patch("pytrain_ui.qt.session.restore_engine", return_value=None),
    patch("pytrain_ui.qt.session.save_engine"),
    patch("pytrain.protocol.command_req.CommandReq.send") as command_sender,
    patch(
        "pytrain_ui.qt.row_height_preferences.QSettings",
        lambda: QSettings(settings_directory.name + "/row-height.ini", QSettings.Format.IniFormat),
    ),
    patch("pytrain.comm.comm_buffer.CommBuffer.build", return_value=Mock()),
    patch("pytrain.pdi.base_req.BaseReq.process_sync_reqs"),
):
    result = run_cab(CommandScope.ENGINE, 1, [])
sys.exit(result)
"""


@pytest.mark.qt_gui
def test_switch_filters_preserve_search_gestures_row_sizes_and_live_state_colors() -> None:
    pytest.importorskip("PySide6")
    result = run_native_program(
        FILTER_CHILD, timeout=60, periodic_tracebacks=True, traceback_interval=45, repeat_tracebacks=False
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "STATE_FILTERS_OK" in result.stdout
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected", "Must construct a QGuiApplication"):
        assert error not in result.stderr, result.stderr


@pytest.mark.qt_gui
def test_native_row_size_choice_cannot_pass_when_the_real_ui_request_is_a_no_op():
    anchor = '            yield from choose_row_size("Large")'
    assert FILTER_CHILD.count(anchor) == 1
    # Keep the actual native clicks and the original assertions. Only this
    # negative control disconnects the real intent at its existing guard seam.
    source = FILTER_CHILD.replace(
        anchor,
        "            row_preferences._guard.request = lambda *_args, **_kwargs: None\n" + anchor,
    )
    result = run_native_program(
        source, timeout=60, periodic_tracebacks=True, traceback_interval=45, repeat_tracebacks=False
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert "The native row-size action did not issue exactly one intent" in result.stderr
    assert "STATE_FILTERS_OK" not in result.stdout


def test_scope_invalidations_handle_replacement_creation_deleted_flags_and_close(monkeypatch) -> None:
    module = pytest.importorskip("pytrain_ui.qt.ops_controller")
    scope = module.CommandScope.SWITCH

    def switch(address, name):
        state = module.SwitchState(scope)
        state.initialize(scope, address)
        state.update(module.CommandReq.build(module.TMCC1SwitchCommandEnum.THRU, address))
        state.comp_data.road_name = name
        return state

    states = [switch(1, "First"), switch(2, "Second")]
    store = Mock()
    store.get_all.side_effect = lambda _: states
    # PyCharm cannot resolve these patch targets on the dynamically imported module.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(module.ComponentStateStore, "get", Mock(return_value=store))
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(
        module.ComponentStateStore,
        "get_state",
        lambda _scope, address, **_: next((state for state in states if state.address == address), None),
    )
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(module.ComponentStateStore, "delete_state", lambda _: None)
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(module.CommandDispatcher, "get", Mock(return_value=Mock()))
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(module.PdiDispatcher, "is_built", lambda: False)
    controller = module.OpsController(scope)
    states[:] = [switch(1, "Replacement"), switch(3, "New")]
    controller.applyStateChanges(
        frozenset({module.StateChange(scope, 1), module.StateChange(scope, 2), module.StateChange(scope, 3)})
    )
    # These Qt role names must retain their public API spelling.
    # noinspection SpellCheckingInspection
    assert [row["tmccId"] for row in controller.rows] == [1, 3]
    assert controller.rows[0]["roadName"] == "Replacement"
    # Keep the deleted object in the fake store to exercise is_deleted itself.
    assert states[1].clear()
    controller.applyStateChanges(frozenset({module.StateChange(scope, 3)}))
    # noinspection SpellCheckingInspection
    assert [row["tmccId"] for row in controller.rows] == [1]
    controller.close()
    states.append(switch(4, "Late"))
    controller.applyStateChanges(frozenset({module.StateChange(scope, 4)}))
    controller.reload()
    # noinspection SpellCheckingInspection
    assert [row["tmccId"] for row in controller.rows] == [1]


@pytest.mark.qt_gui
@pytest.mark.qt_performance
def test_original_elapsed_switch_filter_policy(monkeypatch):
    monkeypatch.setattr(sys.modules[__name__], "FILTER_CHILD", REALTIME_FILTER_CHILD)
    test_switch_filters_preserve_search_gestures_row_sizes_and_live_state_colors()
