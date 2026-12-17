#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
import hashlib
import json
from pathlib import Path

from tests.ui.native_deck_support import run_native_program

import pytest


# The embedded Qt API identifiers retain their exact spelling.
# noinspection SpellCheckingInspection
DECK_ROSTER_CHILD = r"""
from pathlib import Path
import os
import sys
from tempfile import TemporaryDirectory
from functools import partial
from threading import Thread, get_ident
import gc
import json
from time import monotonic, sleep
from shiboken6 import isValid
from tests.ui.native_deck_support import wait_for_native_layout, wait_for_native_target, wait_until

from PySide6.QtCore import QObject, QCoreApplication, QEvent, QPoint, QPointF, QSettings, Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from pytrain_ui.qt.row_height_preferences import RowHeightPreferences
from tests.ui.native_row_size_steps import finish_component_row_size
from tests.ui.native_accessory_timing import observed_signal, pointer_handler, classifier, objects
from tests.ui.native_input_timing import raw_pointer, event_fence
from tests.ui.test_qt_deck import SEQUENTIAL_DOUBLE_TAP
from PySide6.QtCore import QMetaObject
exec(SEQUENTIAL_DOUBLE_TAP, globals())

from pytrain_ui.qt.qml_runtime import configure_qml_memory
configure_qml_memory()

QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
directory = TemporaryDirectory(prefix="pycab-deck-accessory-roster-")
preferences = RowHeightPreferences(QSettings(directory.name + "/rows.ini", QSettings.Format.IniFormat), app)
preferences.prepare_runtime(app)
engine = QQmlEngine(app)
context = engine.rootContext()
context.setContextProperty("rowHeightPreferences", preferences)
component = QQmlComponent(engine)
QObject.setParent(component, engine)
assert engine.parent() is app and component.parent() is engine
window = None
retired = []
gui_thread = get_ident()
def destroyed(name, *_arguments):
    retired.append((name, get_ident()))
engine.destroyed.connect(partial(destroyed, "engine"))
component.destroyed.connect(partial(destroyed, "component"))
def exercise():
    global window
    component.setData(br'''
    import QtQuick
    import QtQuick.Controls
    import "."
    ApplicationWindow {
        id: win
        width: 639; height: 800
        visible: true
        property bool deck: true
        property bool pi: false
        property string filterKey: "ALL"
        property string calls: ""
        property string opened: ""
        property string operatingArtwork: ""
        property int powerState: 0
        QtObject {
            id: backend
            readonly property var rows: ["OPERATING", "BPC2", "ASC2", "AMC2", "SENSOR", "TMCC"].map((kind, index) => ({
                kind: kind, key: kind, primaryTmccId: index + 10, tmccIds: [index + 10],
                roadName: ({OPERATING: "Coal Loader", BPC2: "Yard Track", ASC2: "Platform Lights",
                    AMC2: "Motors", SENSOR: "Mainline Sensor", TMCC: "Announcement"})[kind],
                roadNumber: "9999", imageSource: kind === "OPERATING" ? win.operatingArtwork : "", uncoupler: false,
                categoryAccent: ({BPC2: "#b28aff", ASC2: "#e5ac45", AMC2: "#9fe9e2",
                    SENSOR: "#c1ccd8", OPERATING: "", TMCC: "#e5ac45"})[kind],
                lcsAssociations: kind === "TMCC" ? "" : kind === "SENSOR" ? "Sensor Track 14" : "ASC2 10 Port 1",
                stateSummary: kind === "OPERATING" ? "Power: Off \u00b7 Load/Unload: Off" :
                    kind === "SENSOR" ? "R \u2192 L: Journey Begin \u00b7 L \u2192 R: Journey End" :
                    kind === "AMC2" ? "Motor 1: 0% \u00b7 Motor 2: 0% \u00b7 Lights 1-4: Off" : "",
                sensorOption: "Begin Run R\u279fL/End Run L\u279fR", sensorActivity: "",
                userDefined: true, availableViews: [],
                quickActions: kind === "BPC2" || kind === "ASC2" ? [
                    {key: "ON", label: "On", selected: win.powerState === 1},
                    {key: "OFF", label: "Off", selected: win.powerState === 0}
                ].concat(kind === "ASC2" ? [{key: "HOLD", label: "Hold", selected: false}] : []) : []
            }))
            signal actionObserved(string action, int address, string kind, bool pressed)
            function holdQuickAction(address, pressed) {
                win.calls += address + (pressed ? "+" : "-")
                actionObserved("HOLD", address, "ASC2", pressed)
            }
            function quickAction(action, address, kind) {
                win.calls += action + address + kind
                actionObserved(action, address, kind, false)
            }
            function toggleQuickAction(address, kind) {
                win.calls += "TOGGLE" + address + kind
                actionObserved("TOGGLE", address, kind, false)
            }
        }
        AccessoryCatalog {
            id: roster
            objectName: "accessoryCatalogPanel"
            anchors.fill: parent
            controller: backend
            deckLayout: win.deck
            compactRows: win.deck || win.pi
            compactTabs: win.deck
            typeFilter: win.filterKey
            onAccessoryRequested: key => win.opened = key
            onInfoRequested: key => win.calls += "INFO" + key
            onEditRequested: (address, kind) => win.calls += "EDIT" + address + kind
        }
    }
    ''', QUrl.fromLocalFile(str(Path(sys.argv[1]) / "deck-accessory-roster-test.qml")))
    window = component.create()
    assert window is not None, component.errors()
    QObject.setParent(window, app)
    assert QObject.parent(window) is app
    window.destroyed.connect(partial(destroyed, "root"))
    preferences.start_runtime([window])
    profile = sys.argv[2]
    window.setProperty("deck", profile == "deck")
    window.setProperty("pi", profile == "pi")
    artwork = Path(directory.name) / "operating.svg"
    artwork.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="120" height="80">'
        '<rect width="120" height="80" fill="white"/></svg>')
    window.setProperty("operatingArtwork", QUrl.fromLocalFile(str(artwork)).toString())
    assert QTest.qWaitForWindowExposed(window)

    def descendants(item):
        for child in item.childItems():
            yield child
            yield from descendants(child)

    def named(parent, name):
        return next(item for item in descendants(parent) if item.objectName() == name and item.isVisible())

    def declared(parent, name):
        # Alternate Small/Large layouts share names. Inspect a current visible declaration
        # first; only visibility/structural assertions may use the hidden declaration.
        matches = [item for item in descendants(parent) if item.objectName() == name]
        return next((item for item in matches if item.isVisible()), matches[0])

    viewport = window.findChild(QQuickItem, "accessoryRoster")
    assert viewport is not None
    catalog = window.findChild(QQuickItem, "accessoryCatalogPanel")
    assert catalog is not None

    def row_geometry_items(row):
        names = {"accessoryIdBadge", "rosterBadgeRoadNumber", "accessoryRoadNameLabel", "accessoryAssociations",
                 "accessoryStateSummary", "accessoryQuickActions", "accessoryRosterArtwork",
                 "accessoryRosterArtworkTile",
                 "tmccAccessoryEditButton", "accessoryEditButton", "wrappedRosterText"}
        return [viewport, row, *[item for item in descendants(row)
                                if item.isVisible() and item.objectName() in names]]

    def current_row_items(kind):
        if preferences.pending or window.property("filterKey") != kind or catalog.property("typeFilter") != kind:
            return None
        published = json.loads(evaluate(catalog, "JSON.stringify(rosterRows)"))
        displayed = json.loads(evaluate(viewport, "JSON.stringify(model)"))
        if published != displayed or viewport.property("count") != len(displayed):
            return None
        if (focus.property("category") != kind or focus.property("updating")
                or focus.property("defaultPending")):
            return None
        rows = []
        for index, data in enumerate(displayed):
            if kind != "ALL" and data.get("key") != kind:
                continue
            row = evaluate(viewport, f"itemAtIndex({index})")
            if row is None or not row.isVisible():
                continue
            ancestor = row.parentItem()
            while ancestor is not None and ancestor is not viewport:
                ancestor = ancestor.parentItem()
            if ancestor is not viewport or json.loads(evaluate(row, "JSON.stringify(modelData)")) != data:
                return None
            rows.append(row)
        if not rows or (kind != "ALL" and len(rows) != 1):
            return None
        return row_geometry_items(rows[0]) if kind != "ALL" else [viewport, *rows]

    def observe_rows(kind):
        measured = wait_for_native_layout(window, lambda: current_row_items(kind))
        assert tuple(current_row_items(kind) or ()) == measured, "The measured current row graph was replaced"
        return measured

    def row_for(kind):
        window.setProperty("filterKey", kind)
        wait_until(lambda: current_row_items(kind) is not None,
                   "The selected filter must reach its current model and delegate before clearing selection")
        viewport.setProperty("currentIndex", -1)
        return observe_rows(kind)[1]

    def observe_preserved_row(row):
        # Active gestures intentionally retain their old displayed model during feedback.
        return wait_for_native_layout(window, lambda: row_geometry_items(row))

    def scene_center(item):
        target, position = wait_for_native_target(window, lambda: item)
        assert target is item
        return position

    def evaluate(item, source):
        expression = QQmlExpression(QQmlEngine.contextForObject(item), item, source)
        value = expression.evaluate()
        assert not expression.hasError(), expression.error().toString()
        return value[0] if isinstance(value, tuple) else value

    focus = evaluate(viewport, "rosterFocus")
    assert isinstance(focus, QObject), "The current catalog must expose its exact lexical focus owner"

    def await_current_artwork(image, expected_source):
        deadline = monotonic() + 1
        while not (image.property("source").toString() == expected_source
                   and evaluate(image, "Number(status)") == 1):
            assert monotonic() < deadline, "The current artwork source did not finish loading"
            QCoreApplication.processEvents()
            sleep(0.002)

    def inside_row(item, row):
        top = item.mapToItem(row, QPointF(0, 0))
        bottom = item.mapToItem(row, QPointF(item.width(), item.height()))
        assert top.x() >= 1 and top.y() >= 1, (item.objectName(), top)
        assert bottom.x() <= row.width() - 1 and bottom.y() <= row.height() - 1, (item.objectName(), bottom)

    def relay_button(row, action):
        return next(item for item in descendants(row) if item.isVisible() and item.property("action") == action)

    def assert_power_preview(row, on):
        assert row.property("color").name() == ("#264c40" if on else "#51442f")
        assert bool(relay_button(row,"ON").property("selected")) is on
        assert bool(relay_button(row,"OFF").property("selected")) is not on

    def fixture_action(source, signal_name, expected, action, clicked_source=None):
        # Private to this synchronous fixture backend/current catalog: not a delayed-operation epoch service.
        receipts, accepted, retired_sources, connections = [], [], [], []
        issued, returned, withheld = [False], [False], []
        def response(*arguments):
            if issued[0] and arguments == expected:
                if (os.environ.get("PYTRAIN_ACCESSORY_RESPONSE_NEGATIVE")
                        and signal_name == "actionObserved" and expected[0] == "ON"):
                    withheld.append(arguments)
                else:
                    receipts.append(True)
        def clicked(*_arguments):
            if issued[0]:
                accepted.append(True)
        def retired(identity, *_arguments):
            retired_sources.append(identity)
        def connect(owner, name, callback):
            getattr(owner, name).connect(callback)
            connections.append((owner, name, callback))
        def cleanup():
            errors = []
            for owner, name, callback in reversed(connections):
                try:
                    if not isValid(owner):
                        assert id(owner) in retired_sources, "A retired source needs its actual destruction receipt"
                    else:
                        assert getattr(owner, name).disconnect(callback) is not False
                except BaseException as error:
                    errors.append(error)
            if errors:
                raise errors[0]
        try:
            connect(source, "destroyed", partial(retired, id(source)))
            connect(source, signal_name, response)
            if clicked_source is not None:
                connect(clicked_source, "destroyed", partial(retired, id(clicked_source)))
                connect(clicked_source, "clicked", clicked)
            issued[0] = True
            action()
            returned[0] = True
            if withheld:
                assert len(withheld) == 1
                current_effect = window.property("calls")
                assert current_effect == expected[0] + str(expected[1]) + expected[2]
                print("ACTUAL_ACCESSORY_RESPONSE_WITHHELD_AFTER_EFFECT", expected, current_effect, flush=True)
            wait_until(lambda: returned[0] and len(receipts) == 1
                       and (clicked_source is None or len(accepted) == 1),
                       "This original input must produce its exact originating action receipt")
            assert isValid(source), "The originating response owner must remain current"
        except BaseException as primary:
            try:
                cleanup()
            except BaseException as error:
                primary.add_note("Accessory action observation cleanup failed: " + type(error).__name__)
            raise
        else:
            cleanup()

    backend = catalog.property("controller")
    def check_hold_feedback(device):
        window.setProperty("powerState", 0)
        row = row_for("ASC2")
        hold = relay_button(row,"HOLD")
        point = scene_center(hold)
        window.setProperty("calls", "")
        fixture_action(backend, "actionObserved", ("HOLD", 12, "ASC2", True),
                       lambda: raw_pointer(window, "press", point, device=device))
        assert window.property("calls") == "12+", window.property("calls")
        assert_power_preview(row,True)
        window.setProperty("powerState",1)
        observe_preserved_row(row)
        assert named(viewport,"accessoryRosterRow-ASC2") is row, "Feedback must preserve the pressed row"
        assert relay_button(row,"HOLD") is hold and hold.property("heldAddress") == 12
        assert_power_preview(row,True)
        event_fence()
        observe_preserved_row(row)
        fixture_action(backend, "actionObserved", ("HOLD", 12, "ASC2", False),
                       lambda: QTest.touchEvent(window,device).release(0,point,window).commit())
        assert window.property("calls") == "12+12-", "Release the original momentary owner once"
        row = named(viewport,"accessoryRosterRow-ASC2")
        assert_power_preview(row,False)
        window.setProperty("powerState",0)
        row = row_for("ASC2")
        assert_power_preview(row,False)
        catalog = named(window.contentItem(),"accessoryCatalogPanel")
        assert evaluate(catalog,"Object.keys(momentaryPreviews).length") == 0, "Off feedback confirms the preview"

    if os.environ.get("PYTRAIN_ROSTER_RETIREMENT_NEGATIVE"):
        raise RuntimeError("Controlled accessory roster body failure")

    for size, plain_height in (("small", 62), ("large", 156)):
        preferences.setPreferredSize(size)
        finish_component_row_size(preferences)
        for width in (480, 639, 720):
            window.resize(width, 800)
            for kind in ("TMCC", "OPERATING", "BPC2", "ASC2", "AMC2", "SENSOR"):
                row = row_for(kind)
                if kind == "TMCC":
                    assert row.height() == plain_height, (size, width, row.height())
                    edit = named(row,"tmccAccessoryEditButton")
                    assert edit.isVisible() and edit.width() >= (64 if size == "large" else 70) and edit.height() >= 56
                    inside_row(edit,row)
                elif size == "small":
                    assert row.height() <= 90, (kind, width, row.height())
                badge = named(row, "accessoryIdBadge")
                inside_row(badge, row)
                road = named(badge, "rosterBadgeRoadNumber")
                assert road.property("text") == "#9999" and road.isVisible()
                inside_row(road, badge)
                expected_accent = {"TMCC":"#e5ac45", "BPC2":"#b28aff", "ASC2":"#e5ac45",
                                   "AMC2":"#9fe9e2", "SENSOR":"#c1ccd8", "OPERATING":"#596574"}[kind]
                assert evaluate(badge, "border.color").name() == expected_accent
                associations = declared(row, "accessoryAssociations")
                summary = declared(row, "accessoryStateSummary")
                if kind == "OPERATING":
                    image = named(row, "accessoryRosterArtwork")
                    expected_source = json.loads(evaluate(row, "JSON.stringify(modelData)"))["imageSource"]
                    await_current_artwork(image, expected_source)
                    observe_preserved_row(row)
                    assert evaluate(image, "Number(status)") == 1
                    tile = named(row, "accessoryRosterArtworkTile")
                    assert abs(tile.height() - badge.height()) <= 0.5
                    assert abs(tile.width() - round(badge.width()*1.6)) <= 0.5
                    assert tile.property("color").name() == "#ffffff"
                    assert abs(image.height() - tile.height() + 8) <= 0.5
                    assert abs(image.width() - tile.width() + 8) <= 0.5
                    assert abs(image.property("paintedWidth") / image.property("paintedHeight") - 1.5) <= 0.02
                    inside_row(image, row)
                    assert not associations.isVisible(), "Keep operating state below the title without LCS details"
                    assert summary.property("text") == "Power: Off · Load/Unload: Off"
                    assert summary.isVisible() and not summary.property("truncated")
                    inside_row(summary, row)
                    title_left = named(row, "accessoryRoadNameLabel").mapToItem(row, QPointF(0, 0)).x()
                    tall_artwork = Path(directory.name) / "operating-tall.svg"
                    tall_artwork.write_text(
                        '<svg xmlns="http://www.w3.org/2000/svg" width="40" height="80">'
                        '<rect width="40" height="80" fill="white"/></svg>')
                    window.setProperty("operatingArtwork", QUrl.fromLocalFile(str(tall_artwork)).toString())
                    row = row_for("OPERATING")
                    image = named(row, "accessoryRosterArtwork")
                    expected_source = json.loads(evaluate(row, "JSON.stringify(modelData)"))["imageSource"]
                    await_current_artwork(image, expected_source)
                    observe_preserved_row(row)
                    assert evaluate(image, "Number(status)") == 1
                    badge = named(row, "accessoryIdBadge")
                    tile = named(row, "accessoryRosterArtworkTile")
                    assert abs(tile.height()-badge.height()) <= 0.5
                    assert abs(tile.width()-round(badge.width()*1.6)) <= 0.5
                    assert tile.property("color").name() == "#ffffff"
                    assert abs(image.property("paintedWidth")/image.property("paintedHeight")-0.5) <= 0.02
                    assert abs(named(row,"accessoryRoadNameLabel").mapToItem(row,QPointF(0,0)).x()-title_left) <= 0.5
                    window.setProperty("operatingArtwork", QUrl.fromLocalFile(str(artwork)).toString())
                if kind == "SENSOR":
                    assert associations.property("text") == "Begin Run R➟L/End Run L➟R"
                    assert not associations.property("truncated")
                    inside_row(associations, row)
                    assert not summary.isVisible(), "Do not repeat configuration below the configured option"
                if kind in ("BPC2", "ASC2"):
                    actions = named(row, "accessoryQuickActions")
                    identity = declared(row, "accessoryIdentityRow")
                    assert (actions.parentItem() == identity) is (size == "small")
                    assert actions.property("spacing") == (24 if size == "large" else 10)
                    for button in actions.childItems():
                        if button.metaObject().indexOfSignal("clicked()") < 0:
                            continue
                        assert button.width() >= (64 if size == "large" else 70) and button.height() >= 56
                        inside_row(button, row)
                        if button.property("action"):
                            group = named(button, "accessoryActionCaption")
                            center = group.mapToItem(button, QPointF(group.width()/2,group.height()/2))
                            assert abs(center.x()-button.width()/2) <= 0.5, "Center icon and caption together"
                        caption = button.property("contentItem")
                        for label in descendants(caption):
                            if label.property("text") == button.property("text"):
                                assert not label.property("truncated"), "Compact button captions must fit"
                    assert named(row,"accessoryEditButton").width() >= (64 if size == "large" else 70)
                    assert named(row,"accessoryEditButton").property("font").pixelSize() == (
                        36 if size == "large" else 24)
                    assert row.property("color").name() == "#51442f"
                    assert evaluate(row, "border.color").name() == "#8b7652"

                if kind == "AMC2":
                    assert not associations.isVisible() and not summary.isVisible(), "Configuration belongs on Info"
                if size == "large":
                    # Artwork feedback replaces delegates; reacquire their current children.
                    row = row_for(kind)
                    badge = named(row,"accessoryIdBadge")
                    road = named(badge,"rosterBadgeRoadNumber")
                    associations = declared(row,"accessoryAssociations")
                    assert row.height() == 156
                    assert badge.width() == 68 and badge.height() == 84
                    assert named(badge,"rosterBadgeId").property("font").pixelSize() == 33
                    assert named(badge,"rosterBadgeCategory").property("font").pixelSize() == 15
                    assert road.property("font").pixelSize() == 16
                    title = named(row,"accessoryRoadNameLabel")
                    assert title.property("font").pixelSize() == 36
                    inside_row(title,row)
                    if kind in ("BPC2","ASC2"):
                        assert associations.isVisible() and associations.property("font").pixelSize() == 13
                        assert associations.mapToItem(row,QPointF(0,0)).x() >= title.mapToItem(row,QPointF(0,0)).x()
                        assert named(row,"largeAccessoryPowerState").property("text") == "Off"
                        if kind == "BPC2":
                            title.setProperty("text","W" * 32)
                            observe_preserved_row(row)
                            flow = named(title,"wrappedRosterText")
                            title_top = flow.mapToItem(row,QPointF(0,0)).y()
                            detail_top = associations.mapToItem(row,QPointF(0,0)).y()
                            assert detail_top >= title_top + flow.property("contentHeight") + 2.5
                            assert title.property("contentHeight") <= title.height() + 0.5
                            assert not flow.property("truncated")
                            assert flow.property("lineCount") >= 2, "Wrap a long road name before its port details"
                        else:
                            title.setProperty("text","W" * 32)
                            observe_preserved_row(row)
                            assert title.property("overflowing"), "ASC2 keeps its full Large font and scrolls"
                            assert associations.mapToItem(row,QPointF(0,0)).y() >= (
                                title.mapToItem(row,QPointF(0,title.height())).y() + 2.5)
                    if kind not in ("BPC2","ASC2","OPERATING"):
                        edit = named(row,"tmccAccessoryEditButton" if kind == "TMCC" else "accessoryEditButton")
                        assert edit.isVisible() and edit.width() == edit.height() == 64
                        assert edit.property("font").pixelSize() == 36
                        inside_row(edit,row)

    preferences.setPreferredSize("small")
    finish_component_row_size(preferences)
    window.resize(720 if profile == "pi" else 639, 1280 if profile == "pi" else 800)
    window.setProperty("filterKey", "ALL")
    observe_rows("ALL")
    visible_rows = [item for item in descendants(viewport) if item.objectName().startswith("accessoryRosterRow-")
                    and item.mapToItem(viewport, QPointF(0,0)).y() >= 0
                    and item.mapToItem(viewport, QPointF(0,item.height())).y() <= viewport.height()]
    assert len(visible_rows) >= 5, "Small compact rows must fit more entries in the roster"
    viewport.setProperty("currentIndex", 0)
    active = next(row for row in visible_rows if row.property("controllerHighlighted"))
    assert evaluate(active, "border.color").name() == "#55c7ff"
    assert evaluate(active, "border.width") == 3
    if os.environ.get("PYTRAIN_ROSTER_SCREENSHOT"):
        assert window.grabWindow().save(os.environ["PYTRAIN_ROSTER_SCREENSHOT"])
    viewport.setProperty("currentIndex", -1)

    for gesture_size in ("small", "large"):
        preferences.setPreferredSize(gesture_size)
        finish_component_row_size(preferences)
        device = QTest.createTouchDevice()
        for kind, address in (("BPC2",11), ("ASC2",12)):
            row = row_for(kind)
            window.setProperty("calls", "")
            on = next(item for item in descendants(row) if item.property("action") == "ON")
            point = scene_center(on)
            fixture_action(on, "accessoryPressChanged", (True,),
                           lambda: QTest.touchEvent(window, device).press(0, point, window).commit())
            window.setProperty("powerState", 1)
            observe_preserved_row(row)
            assert window.property("calls") == "", "Feedback must preserve release activation"
            fixture_action(backend, "actionObserved", ("ON", address, kind, False),
                           lambda: QTest.touchEvent(window, device).release(0, point, window).commit(), on)
            assert window.property("calls") == f"ON{address}{kind}", "A touch action must run once on the captured row"
            row = row_for(kind)
            assert row.property("color").name() == "#264c40"
            assert evaluate(row, "border.color").name() == "#567d69"
            window.setProperty("powerState", -1)
            row = row_for(kind)
            assert row.property("color").name() == "#27343f"
            assert evaluate(row, "border.color").name() == "#5b6c7d"

        row = row_for("ASC2")
        for action in ("ON", "OFF", "HOLD", "EDIT"):
            if action == "HOLD":
                check_hold_feedback(device)
                continue
            window.setProperty("calls", "")
            row = row_for("ASC2")
            button = next(item for item in descendants(row) if item.property("action") == action or
                          (action == "EDIT" and item.objectName() == "accessoryEditButton"))
            point = scene_center(button)
            raw_pointer(window, "press", point, device=device)
            assert button.property("pressed")
            event_fence()
            observe_preserved_row(row)
            assert window.property("calls") == ("12+" if action == "HOLD" else ""), action
            response_owner = catalog if action == "EDIT" else backend
            response_signal = "editRequested" if action == "EDIT" else "actionObserved"
            expected_response = (12, "ASC2") if action == "EDIT" else (action, 12, "ASC2", False)
            fixture_action(response_owner, response_signal, expected_response,
                           lambda: QTest.touchEvent(window, device).release(0, point, window).commit(), button)
            assert window.property("calls") == ("12+12-" if action == "HOLD" else action + "12ASC2"), action

        row = row_for("ASC2")
        point = scene_center(named(row,"accessoryIdBadge"))
        window.setProperty("calls", "")
        handler, _doubled = pointer_handler(row)
        assert handler.property("holdEnabled") and handler.property("longPressThreshold") == 0.55
        with observed_signal(handler.heldGesture) as held:
            fixture_action(backend, "actionObserved", ("HOLD", 12, "ASC2", True),
                           lambda: raw_pointer(window, "press", point))
            assert held.events == ((),)
        assert window.property("calls") == "12+", "ASC2 row-body hold must remain available"
        assert_power_preview(row,True)
        fixture_action(backend, "actionObserved", ("HOLD", 12, "ASC2", False),
                       lambda: QTest.mouseRelease(window, Qt.LeftButton, pos=point))
        assert window.property("calls") == "12+12-"
        row = row_for("ASC2")
        point = scene_center(named(row,"accessoryIdBadge"))
        window.setProperty("calls", "")
        handler, doubled = pointer_handler(row)
        fixture_action(backend, "actionObserved", ("TOGGLE", 12, "ASC2", False), lambda:
            sequential_double_tap(window,row,handler,classifier(handler),doubled,
                (QPointF(point),QPointF(point + QPoint(8,0))),
                current=lambda: row if row.isVisible() and window.property("filterKey") == "ASC2" else None))
        assert window.property("calls") == "TOGGLE12ASC2", "Two taps on the row body must still toggle once"

        row = row_for("ASC2")
        point = scene_center(named(row,"accessoryIdBadge"))
        window.setProperty("calls", "")
        handler, _doubled = pointer_handler(row)
        with observed_signal(handler.canceled) as canceled:
            raw_pointer(window,"press",point,device=device)
            raw_pointer(window,"move",point + QPoint(0,100),device=device)
            raw_pointer(window,"release",point + QPoint(0,100),device=device)
            assert canceled.events and not handler.property("pressed")
            assert not classifier(handler).property("running")
        event_fence()
        assert window.property("calls") == "", "A scroll must not start an ASC2 hold or toggle"

        row = row_for("TMCC")
        window.setProperty("calls", "")
        window.setProperty("opened", "")
        edit = named(row,"tmccAccessoryEditButton")
        point = scene_center(edit)
        fixture_action(catalog, "infoRequested", ("TMCC",), lambda: (
            QTest.touchEvent(window, device).press(0,point,window).commit(),
            QTest.touchEvent(window, device).release(0,point,window).commit()), edit)
        assert window.property("calls") == "INFOTMCC"
        assert window.property("opened") == "", "Edit must not also open the row's Controls page"

        if gesture_size == "large":
            for direct_kind in ("AMC2", "SENSOR"):
                row = row_for(direct_kind)
                window.setProperty("calls", "")
                window.setProperty("opened", "")
                edit = named(row,"accessoryEditButton")
                point = scene_center(edit)
                fixture_action(catalog, "infoRequested", (direct_kind,),
                               lambda: QTest.mouseClick(window,Qt.LeftButton,pos=point), edit)
                assert window.property("calls") == "INFO" + direct_kind
                assert window.property("opened") == "", "Info owns the pencil gesture"

        row = row_for("OPERATING")
        window.setProperty("opened", "")
        fixture_action(catalog, "accessoryRequested", ("OPERATING",), lambda: (
            QTest.touchEvent(window, device).press(0, scene_center(row), window).commit(),
            QTest.touchEvent(window, device).release(0, scene_center(row), window).commit()))
        assert window.property("opened") == "OPERATING"

    # Switching back to an ordinary profile restores its approved sizes and placement.
    window.setProperty("deck", False)
    window.setProperty("pi", False)
    for size, normal_height, relay_height, action_height in (
            ("small",112,146,60),("large",156,156,64)):
        preferences.setPreferredSize(size)
        finish_component_row_size(preferences)
        for kind in ("TMCC","BPC2","ASC2","SENSOR","OPERATING"):
            row = row_for(kind)
            if kind != "SENSOR":
                assert row.height() == (relay_height if kind in ("BPC2","ASC2") else normal_height)
            associations = declared(row,"accessoryAssociations")
            if kind == "SENSOR":
                expected_option = "Begin Run R➟L/End Run L➟R" if size == "large" else "Sensor Track 14"
                assert associations.property("text") == expected_option
                if size == "small":
                    assert named(row,"accessoryStateSummary").property("text").startswith("R → L:")
            if kind in ("BPC2","ASC2"):
                actions = named(row,"accessoryQuickActions")
                assert actions.parentItem() != declared(row,"accessoryIdentityRow")
                assert actions.property("spacing") == (24 if size == "large" else 12)
                for button in actions.childItems():
                    if button.metaObject().indexOfSignal("clicked()") >= 0:
                        assert abs(button.height() - action_height) < 1
                        inside_row(button,row)
                edit = named(row,"accessoryEditButton")
                assert edit.property("text") == "✎" and edit.width() >= (64 if size == "large" else 70)
                first_action = next(item for item in descendants(actions) if item.property("action") == "ON")
                assert abs(edit.width() - first_action.width()) <= 0.5, "Edit and power keys need equal touch areas"
                assert abs(edit.height() - first_action.height()) <= 0.5
                inside_row(edit,row)
    for size in ("small","large"):
        preferences.setPreferredSize(size)
        finish_component_row_size(preferences)
        check_hold_feedback(device)
    def await_current_preview_expiry(catalog, key, owner, issue):
        # The production timer scans the current map; it has no per-owner callback epoch.
        # Observe this release's stored deadline and both real effects, in either Qt slot order.
        def previews():
            return json.loads(evaluate(catalog, "JSON.stringify(momentaryPreviews)"))
        assert key not in previews(), "A prior preview cannot acknowledge this new short release"
        timers = [child for child in catalog.children()
                  if child.property("interval") == 100 and child.property("repeat") is True
                  and child.metaObject().indexOfSignal("triggered()") >= 0]
        assert len(timers) == 1, "Observe the actual catalog-owned repeating expiry timer"
        timer = timers[0]
        issued, released, removed, ticks, replaced = [False], [], [], [], []
        def changed():
            if not issued[0]:
                return
            entry = previews().get(key)
            if entry is None:
                if released:
                    if evaluate(catalog, "Date.now()") >= released[0]["expiresAt"]:
                        removed.append(True)
                    else:
                        replaced.append(True)  # Feedback cleared this epoch before its expiry deadline.
            elif entry.get("owner") == owner and entry.get("active") is False:
                if not released:
                    released.append(dict(entry))
                elif any(entry.get(field) != released[0].get(field)
                         for field in ("owner", "active", "releasedRevision", "expiresAt")):
                    replaced.append(True)
            elif released:
                replaced.append(True)
        def triggered():
            if issued[0] and released:
                now = evaluate(catalog, "Date.now()")
                if now >= released[0]["expiresAt"]:
                    ticks.append(now)
        connections = []
        def disconnect_all():
            errors = []
            for connection in connections:
                try:
                    assert QObject.disconnect(connection) is not False
                except BaseException as error:
                    errors.append(error)
            if errors:
                raise errors[0]
        try:
            connections.append(catalog.momentaryPreviewsChanged.connect(changed))
            connections.append(timer.triggered.connect(triggered))
            issued[0] = True
            issue()
            wait_until(lambda: bool(released and removed and ticks) and not replaced,
                       "The current short release must receive its actual timer expiry and map removal")
            assert key not in previews(), "The current expired preview must remain removed"
            print("ACCESSORY_CURRENT_PREVIEW_EXPIRY_OBSERVED", owner, released[0]["expiresAt"], ticks[-1], flush=True)
        except BaseException as primary:
            try:
                disconnect_all()
            except BaseException as cleanup:
                primary.add_note("Momentary expiry observer cleanup failed: " + type(cleanup).__name__)
            raise
        else:
            disconnect_all()

    # Exercise delayed/coalesced feedback and stale release timers without hardware delivery.
    row_for("ASC2")
    window.setProperty("powerState",0)
    row_for("ASC2")
    catalog = named(window.contentItem(),"accessoryCatalogPanel")
    evaluate(catalog,'previewMomentary("ASC2", "old", true); previewMomentary("ASC2", "old", false)')
    preview_timer = next(child for child in catalog.children()
        if child.property("interval") == 100 and child.property("repeat") is True
        and child.metaObject().indexOfSignal("triggered()") >= 0)
    assert preview_timer.property("running")
    evaluate(catalog,'previewMomentary("ASC2", "new", true)')
    assert not preview_timer.property("running")
    # The old timer callback scans the new active owner. Its real guarded handler
    # must preserve that owner even if an already-retired callback is delivered.
    assert QMetaObject.invokeMethod(preview_timer,"triggered",Qt.DirectConnection)
    assert_power_preview(row_for("ASC2"),True)
    evaluate(catalog,'previewMomentary("ASC2", "old", false)')
    assert_power_preview(row_for("ASC2"),True)
    evaluate(catalog,'previewMomentary("ASC2", "new", false)')
    window.setProperty("powerState",1)
    row_for("ASC2")
    assert_power_preview(row_for("ASC2"),False), "Late On feedback must not flash after release"
    window.setProperty("powerState",0)
    row_for("ASC2")
    assert evaluate(catalog,"Object.keys(momentaryPreviews).length") == 0
    # A short hold can be coalesced into an unchanged Off report; its preview must expire.
    await_current_preview_expiry(catalog, "ASC2", "short", lambda: evaluate(
        catalog,'previewMomentary("ASC2", "short", true); previewMomentary("ASC2", "short", false)'))
    assert evaluate(catalog,"Object.keys(momentaryPreviews).length") == 0
    assert_power_preview(row_for("ASC2"),False)

    print("ACCESSORY_ROSTER_CHECKS_COMPLETED", flush=True)


def retire_fixture():
    errors = []
    def attempt(action):
        try:
            action()
        except BaseException as error:
            errors.append(error)
    attempt(preferences.close)
    if window is not None and isValid(window):
        attempt(window.close)
        attempt(window.deleteLater)
        attempt(lambda: QCoreApplication.sendPostedEvents(window, QEvent.Type.DeferredDelete))
    attempt(engine.deleteLater)
    attempt(lambda: QCoreApplication.sendPostedEvents(engine, QEvent.Type.DeferredDelete))
    expected = {"engine", "component"} | ({"root"} if window is not None else set())
    attempt(lambda: retirement_assertions(expected))
    if errors:
        raise errors[0]
    collected = []
    worker = Thread(target=lambda: collected.append(gc.collect()))
    worker.start()
    worker.join(3)
    assert not worker.is_alive() and len(collected) == 1, "Post-retirement worker GC must finish"
    print("ACCESSORY_FIXTURE_RETIRED_ON_GUI", sorted(expected), flush=True)

def retirement_assertions(expected):
    assert len(retired) == len(expected) and {name for name, _thread in retired} == expected, retired
    assert all(thread == gui_thread for _name, thread in retired), retired
    assert not isValid(engine) and not isValid(component) and not isValid(context)
    assert window is None or not isValid(window)

try:
    exercise()
except BaseException as primary:
    try:
        retire_fixture()
    except BaseException as cleanup:
        primary.add_note("Accessory fixture retirement failed: " + type(cleanup).__name__)
    raise
else:
    retire_fixture()
"""


@pytest.mark.qt_gui
@pytest.mark.parametrize("profile", ["deck", "pi"])
def test_compact_accessory_rows_preserve_touch_targets_gestures_colors_and_mac_layout(
    profile, source=DECK_ROSTER_CHILD
):
    qml_directory = Path(__file__).resolve().parents[2] / "src" / "pytrain_ui" / "qt" / "qml"
    result = run_native_program(source, arguments=(str(qml_directory), profile), timeout=40)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Error:" not in result.stderr, result.stderr
    assert "Binding loop" not in result.stderr, result.stderr
    assert "ACCESSORY_ROSTER_CHECKS_COMPLETED" in result.stdout
    assert "ACCESSORY_CURRENT_PREVIEW_EXPIRY_OBSERVED" in result.stdout
    assert "ACCESSORY_FIXTURE_RETIRED_ON_GUI" in result.stdout


@pytest.mark.qt_gui
def test_accessory_roster_body_failure_retires_live_context_before_worker_gc():
    from tests.ui.native_deck_support import run_native_program

    qml_directory = Path(__file__).resolve().parents[2] / "src" / "pytrain_ui" / "qt" / "qml"
    result = run_native_program(
        DECK_ROSTER_CHILD,
        arguments=(str(qml_directory), "deck"),
        environment={"PYTRAIN_ROSTER_RETIREMENT_NEGATIVE": "1"},
        timeout=40,
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert "Controlled accessory roster body failure" in result.stderr
    assert "ACCESSORY_FIXTURE_RETIRED_ON_GUI" in result.stdout
    assert "ACCESSORY_ROSTER_CHECKS_COMPLETED" not in result.stdout
    assert "retirement failed" not in result.stderr


@pytest.mark.qt_gui
def test_accessory_roster_matching_backend_value_cannot_replace_current_response_receipt():
    from tests.ui.native_deck_support import run_native_program

    qml_directory = Path(__file__).resolve().parents[2] / "src" / "pytrain_ui" / "qt" / "qml"
    result = run_native_program(
        DECK_ROSTER_CHILD,
        arguments=(str(qml_directory), "deck"),
        environment={"PYTRAIN_ACCESSORY_RESPONSE_NEGATIVE": "1"},
        timeout=40,
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert "ACTUAL_ACCESSORY_RESPONSE_WITHHELD_AFTER_EFFECT" in result.stdout
    assert "ON11BPC2" in result.stdout
    assert "This original input must produce its exact originating action receipt" in result.stderr
    assert "ACCESSORY_FIXTURE_RETIRED_ON_GUI" in result.stdout
    assert "ACCESSORY_ROSTER_CHECKS_COMPLETED" not in result.stdout
    assert "retirement failed" not in result.stderr


@pytest.mark.qt_gui
@pytest.mark.qt_performance
@pytest.mark.parametrize("profile", ["deck", "pi"])
def test_accessory_roster_retains_real_time_hold_double_tap_and_preview_policy(profile):
    record = json.loads(Path(__file__).with_name("accessory_roster_realtime_source.json").read_text())
    source = record["source"]
    assert hashlib.sha256(source.encode()).hexdigest() == record["source_sha256"]
    test_compact_accessory_rows_preserve_touch_targets_gestures_colors_and_mac_layout(profile, source=source)
