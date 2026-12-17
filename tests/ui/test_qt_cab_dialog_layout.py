#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Cab sub-dialogs keep full choices, scrolling cues, and pane-local navigation."""

from pathlib import Path

import pytest

from tests.ui.native_deck_support import run_native_program


# Embedded Qt identifiers and the production command names retain their spelling.
# noinspection SpellCheckingInspection
DIALOG_LAYOUT_CHILD = r'''
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, Qt, QUrl, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from shiboken6 import delete, isValid

from pytrain_ui.panels import panel_actions, panel_title
from tests.ui.native_deck_support import wait_for_native_layout

QQuickStyle.setStyle("Basic")
app = QGuiApplication([])

class Cab(QObject):
    def __init__(self):
        super().__init__()
        self.calls = []

    @Slot(str, result=str)
    def panelTitle(self, key):
        return panel_title(key)

    @Slot(str, result=list)
    def panelModel(self, key):
        return [dict(section=action.section, label=action.label, command=action.command)
                for action in panel_actions(key)]

    @Slot(str)
    def playDialog(self, command):
        self.calls.append(("dialog", command))

    @Slot(str)
    def triggerPanelCommand(self, command):
        self.calls.append(("command", command))

cab = Cab()
# Match the application owner: a standalone root belongs to its QML engine.
engine = QQmlApplicationEngine()
engine.rootContext().setContextProperty("testCab", cab)
engine.loadData(b"""
import QtQuick
import QtQuick.Controls
import "."
ApplicationWindow {
    visible: true
    CabDialogPanel {
        objectName: "testedCabDialog"
        x: 8; y: 8
        width: parent.width - 16
        height: parent.height - 16
        cab: QtObject {
            property bool isSteam: false
            property bool isLegacy: true
            function panelTitle(key) { return testCab.panelTitle(key) }
            function panelModel(key) { return testCab.panelModel(key) }
            function playDialog(command) { testCab.playDialog(command) }
            function triggerPanelCommand(command) { testCab.triggerPanelCommand(command) }
        }
    }
}
""", QUrl.fromLocalFile(str(Path(sys.argv[2]) / "cab_dialog_bounds.qml")))
assert len(engine.rootObjects()) == 1, "The standalone QML window must load"
window = engine.rootObjects()[0]
profile = sys.argv[1]
window.resize(639 if profile == "deck" else 720, 500 if profile == "deck" else 900)
panel = window.findChild(QObject, "testedCabDialog")
panel.setProperty("deckLayout", profile == "deck")


def descendants(item):
    yield item
    for child in item.childItems():
        yield from descendants(child)


def buttons(item):
    return [child for child in descendants(item) if child.isVisible()
            and child.metaObject().indexOfSignal("clicked()") >= 0]


def settle():
    wait_for_native_layout(window, lambda: [
        window.contentItem(), *(item for item in descendants(panel)
            if item.isVisible() and item.width() > 0 and item.height() > 0)])

settle()


def check_page(key, category):
    panel.openFor(key)
    panel.setProperty("category", category)
    settle()
    scroll = next(child for child in descendants(panel)
                  if child.metaObject().className().startswith("ScrollView"))
    flick = scroll.property("contentItem")
    bar = next(child for child in descendants(scroll)
               if child.metaObject().className().startswith("ScrollBar")
               and child.property("orientation") == Qt.Vertical)
    choices = buttons(flick)
    assert choices, (key, category)
    viewport = scroll.property("availableHeight")
    overflow = scroll.property("contentHeight") > viewport + 1
    complete_rows = set()
    for button in choices:
        origin = button.mapToItem(flick, QPointF(0, 0))
        assert origin.x() >= -.5, (key, category, button.property("text"), origin)
        right_limit = scroll.property("availableWidth")
        if profile == "deck" and overflow:
            right_limit = bar.mapToItem(flick, QPointF(0, 0)).x() - 5
        assert origin.x() + button.width() <= right_limit + .5, (
            key, category, button.property("text"), origin.x(), button.width(), right_limit)
        if origin.y() >= -.5 and origin.y() + button.height() <= viewport + .5:
            complete_rows.add(round(origin.y()))
        assert button.height() >= 74, (key, category, button.height())
    if profile == "deck":
        if (key, category) in {("crew", ""), ("crew", "Acknowledge"), ("tower", "Speed")}:
            assert len(complete_rows) >= 3, (key, category, "Need three complete choice rows", complete_rows, viewport)
        hint = panel.findChild(QObject, "cabDialogScrollHint")
        assert hint is not None
        assert hint.isVisible() == overflow, (key, category, overflow)
        assert bar.isVisible() == overflow
        if overflow:
            assert hint.property("text") == "\u2193 More Below"
            end = scroll.property("contentHeight") - viewport
            flick.setProperty("contentY", end)
            settle()
            assert hint.property("text") == "\u2191 More Above"
            # The last control must scroll completely into the viewport.
            last = max(choices, key=lambda button: button.mapToItem(flick, QPointF(0, 0)).y())
            position = last.mapToItem(scroll, QPointF(0, 0))
            assert position.y() + last.height() <= scroll.height() + .5
            flick.setProperty("contentY", end / 2)
            settle()
            assert hint.property("text") == "\u2191 More Above"
            flick.setProperty("contentY", end * .75)
            settle()
            assert hint.property("text") == "\u2193 More Below"
    close = next(button for button in buttons(panel) if button.property("text") == "Close")
    point = close.mapToItem(panel, QPointF(0, close.height()))
    assert point.y() <= panel.height() - 1
    assert close.height() == 72
    # A displayed choice retains its actual dialog/command dispatch.
    flick.setProperty("contentY", 0)
    settle()
    if profile == "deck" and key == "crew" and not category and overflow:
        before = len(cab.calls)
        touch = QTest.createTouchDevice()
        start = scroll.mapToScene(QPointF(scroll.width() * .4, scroll.height() * .8)).toPoint()
        QTest.touchEvent(window, touch).press(0, start, window).commit()
        QTest.qWait(20)
        for step in range(1, 7):
            position = start - QPointF(0, step * 18).toPoint()
            QTest.touchEvent(window, touch).move(0, position, window).commit()
            QTest.qWait(20)
        QTest.touchEvent(window, touch).release(0, position, window).commit()
        # Finish the actual drag producer before measuring the retained viewport.
        flick.cancelFlick()
        settle()
        assert flick.property("contentY") > 1, "Finger scrolling must move the dialog body"
        assert len(cab.calls) == before and panel.property("category") == ""
        flick.cancelFlick()
        flick.setProperty("contentY", 0)
        settle()
    action = next((button for button in buttons(flick) if not button.property("navigates")), None)
    if action is not None:
        prior = len(cab.calls)
        QTest.mouseClick(window, Qt.LeftButton, pos=action.mapToScene(action.boundingRect().center()).toPoint())
        settle()
        assert len(cab.calls) == prior + 1, (key, category, action.property("text"), cab.calls)
        assert cab.calls[-1][0] == ("command" if key in ("lights", "conductor", "station", "steward") else "dialog")


for key in ("crew", "tower", "lights", "conductor", "station", "steward"):
    check_page(key, "")
    panel.openFor(key)
    categories = panel.property("categories")
    categories = categories.toVariant() if hasattr(categories, "toVariant") else categories
    if key in ("crew", "tower", "lights"):
        for category in categories:
            check_page(key, category)

panel.close()
retired = []
window.destroyed.connect(lambda: retired.append("window"))
engine.destroyed.connect(lambda: retired.append("engine"))
assert isValid(window) and isValid(engine)
delete(window)
assert retired == ["window"]
assert not isValid(window) and isValid(engine)
delete(engine)
assert retired == ["window", "engine"]
assert not isValid(engine)
print("CAB_DIALOG_LAYOUT_OK", flush=True)
'''


REAL_TIME_DIALOG_LAYOUT_CHILD = DIALOG_LAYOUT_CHILD
DIALOG_LAYOUT_CHILD = "\n".join(line for line in DIALOG_LAYOUT_CHILD.split("\n") if line.strip() != "QTest.qWait(20)")


@pytest.mark.qt_gui
@pytest.mark.parametrize("profile", ["deck", "pi"])
def test_cab_dialog_choices_keep_rows_scroll_gutters_hints_and_actions(profile, source=DIALOG_LAYOUT_CHILD):
    pytest.importorskip("PySide6")
    qml = Path(__file__).resolve().parents[2] / "src" / "pytrain_ui" / "qt" / "qml"
    result = run_native_program(source, arguments=(profile, str(qml)), timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "CAB_DIALOG_LAYOUT_OK" in result.stdout
    for diagnostic in ("TypeError:", "ReferenceError:", "Binding loop detected", "Unable to assign"):
        assert diagnostic not in result.stderr, result.stderr


# Native framework and existing production identifiers retain their exact spelling.
# noinspection SpellCheckingInspection
DIALOG_NAVIGATION_CHILD = r"""
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from pytrain_ui.controls.steam_deck_input import DeckAction
from pytrain.protocol.constants import CommandScope
from tests.ui.native_deck_support import populate_deck_store, run_deck_checks, visual_named, wait_for_native_layout
from tests.ui.native_cab_readiness import observe_selected_cab
from tests.ui.native_accessory_timing import observed_signal

store = populate_deck_store()
for address in (1, 2):
    state = store.get_state(CommandScope.ENGINE, address)
    state.comp_data.control_type = 2
    state.comp_data.engine_type = 0 if address == 1 else 1
    # The fixture represents received Legacy records without real Base delivery.
    # noinspection PyProtectedMember
    state._is_legacy = True


def checks(_app, window, deck):
    # Read the production router through the established native test boundary.
    # noinspection PyProtectedMember
    deck._timer.stop()

    def press(button):
        # This is the same decoded event boundary used by the physical provider.
        # noinspection PyProtectedMember
        deck._router.handle(DeckAction("ui_control", "focused", 1, "pressed", button))
        # noinspection PyProtectedMember
        deck._router.handle(DeckAction("ui_control", "focused", 0, "released", button))

    def descendants(item):
        yield item
        for child in item.childItems():
            yield from descendants(child)

    for side, pane in (("left", deck.left), ("right", deck.right)):
        deck.focusPane(side)
        assert pane.cab.selectAddress("ENGINE", 1)
        pane.evaluate('window.changeScope("ENGINE",false);window.engineCatalogVisible=false')
        observe_selected_cab(window, pane, "ENGINE", 1, lambda: [pane.workspace])
        assert pane.cab.property("isLegacy")
        view = pane.evaluate("operatingCabView")
        panel = next(child for child in descendants(view)
                     if child.metaObject().className().startswith("CabDialogPanel"))
        assert panel.property("deckLayout"), "The real Deck cab must enable its compact dialog layout"
        for key, category in (("lights", "Cab Lights"), ("crew", "Acknowledge"),
                              ("crew", "Station"), ("tower", "Speed")):
            panel.openFor(key)
            panel.setProperty("category", category)
            wait_for_native_layout(window, lambda: [pane.workspace, panel])
            assert panel.isVisible(), (side, key, category, "Dialog closed before physical Back")
            press(1)
            assert panel.isVisible() and panel.property("panelKey") == key, (
                side, key, category, pane.input_state, panel.property("panelKey"),
                pane.evaluate("operatingCabView.dialogPanelOpen"))
            assert panel.property("category") == "", (key, "B must go back one level")
            press(1)
            assert not panel.isVisible(), "B on the main panel must return to the cab"
            panel.openFor(key)
            panel.setProperty("category", category)
            wait_for_native_layout(window, lambda: [pane.workspace, panel])
            press(2)
            assert not panel.isVisible(), "X must close both the category and main dialog"
            assert pane.evaluate("window.activeScope") == "ENGINE"
        panel.openFor("lights")
        other = deck.right if side == "left" else deck.left
        scope = visual_named(other.workspace, "scopeButton-ROUTE")
        QTest.mouseClick(window, Qt.LeftButton, pos=scope.mapToScene(scope.boundingRect().center()).toPoint())
        assert other.workspace.property("activeScope") == "ROUTE"
        assert panel.isVisible(), "The other pane must remain independently operational"
        deck.focusPane(side)
        press(2)
        horn = visual_named(pane.workspace, "actionControl_horn")
        bell = visual_named(pane.workspace, "actionControl_bell")
        assert horn is not None and horn.property("deferForHold")
        assert horn.property("additionalHoldAction"), "Horn must show the alternate-action plus decorator"
        assert not bell.property("additionalHoldAction"), "Bell retains its panel decorator"
        view.setProperty("selectedAnalogMode", "Brake")
        wait_for_native_layout(window, lambda: [pane.workspace, view, horn])
        horn.setProperty("holdThreshold", 40)
        position = horn.mapToScene(horn.boundingRect().center()).toPoint()
        assert not horn.property("holdTriggered")
        with observed_signal(horn.held) as held:
            QTest.mousePress(window, Qt.LeftButton, pos=position)
            try:
                assert horn.property("pressed")
                held.wait()
            finally:
                QTest.mouseRelease(window, Qt.LeftButton, pos=position)
        assert view.property("selectedAnalogMode") == "Horn", "Changing the decorator must preserve Horn's hold action"


run_deck_checks(checks)
print("CAB_DIALOG_NAVIGATION_OK", flush=True)
"""


@pytest.mark.qt_gui
def test_deck_sub_dialog_back_cancel_horn_hold_and_other_pane_remain_independent():
    pytest.importorskip("PySide6")
    result = run_native_program(DIALOG_NAVIGATION_CHILD, timeout=35)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "CAB_DIALOG_NAVIGATION_OK" in result.stdout
    for diagnostic in ("TypeError:", "ReferenceError:", "Binding loop detected", "Unable to assign"):
        assert diagnostic not in result.stderr, result.stderr


@pytest.mark.qt_gui
@pytest.mark.qt_performance
def test_cab_dialog_retains_real_time_window_system_finger_scroll():
    test_cab_dialog_choices_keep_rows_scroll_gutters_hints_and_actions("deck", source=REAL_TIME_DIALOG_LAYOUT_CHILD)
