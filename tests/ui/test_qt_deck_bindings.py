#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Native checks for custom profile navigation and context-sensitive Deck help."""

from __future__ import annotations

import json

import pytest

from pytrain_ui.controls.steam_deck_input import DEFAULT_PROFILE
from tests.ui.native_deck_support import DECK_RUN, DECK_SETUP, run_native_program

# Reuse the real two-pane fixture and its isolated hardware boundaries. The assertions
# below exercise actual roster and popup QML rather than replacing navigation methods.
# noinspection SpellCheckingInspection
REALTIME_PROFILE_CHILD = (
    DECK_SETUP
    + r"""
def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            from PySide6.QtQml import QQmlEngine
            from unittest.mock import call
            window = native_window(app, 'deck')
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            from PySide6.QtQml import QJSValue
            from tests.ui.native_deck_support import wait_for_native_layout as observe_help_layout
            from tests.ui.native_deck_support import wait_for_native_target as ready_help_target
            help_graph = []

            def plain_help(value):
                return value.toVariant() if isinstance(value, QJSValue) else value

            def current_help_items(after_revision=None, names=()):
                current = window.findChild(QObject, "deckControlsHelp")
                if (current is None or current.property("controller") is not deck or
                        not deck.controlsVisible or not current.property("opened") or
                        plain_help(current.property("sections")) != deck.controlsGuide):
                    return None
                scope = next((child for child in current.findChildren(QObject)
                    if child.metaObject().className().startswith("PanePopupScope")), None)
                revision = current.property("scrollResetRevision")
                if (scope is None or not scope.property("geometryActive") or
                        (after_revision is not None and revision <= after_revision) or
                        current.property("scrollResetPending") or
                        current.property("appliedScrollResetRevision") != revision):
                    return None
                stops = [next((item for item in origin.workspace.findChildren(QObject, "allStopButton")
                               if item.isVisible()), None) for origin in (deck.left, deck.right)]
                items = [current.property("contentItem"), *stops]
                items.extend(visual_named(current.property("contentItem"), name) for name in names)
                if any(item is None for item in items):
                    return None
                help_graph[:] = [current, scope, *items]
                return items

            def observe_help(after_revision=None, names=()):
                items = observe_help_layout(window, lambda: current_help_items(after_revision, names))
                assert tuple(current_help_items(after_revision, names) or ()) == items, (
                    "The painted Help must still own its current model and completed reset")
                return items

            def help_action(issue):
                current = window.findChild(QObject, "deckControlsHelp")
                assert current is not None
                before_revision = current.property("scrollResetRevision")
                issue()
                return observe_help(before_revision)

            def close_help():
                current = window.findChild(QObject, "deckControlsHelp")
                assert current is not None
                scope = next((child for child in current.findChildren(QObject)
                    if child.metaObject().className().startswith("PanePopupScope")), None)
                assert scope is not None
                deck.closeControls()
                wait_until(lambda: not deck.controlsVisible and not current.property("visible")
                           and not scope.property("engaged"),
                           "The owned Help must finish closing before the next opening")
                assert window.findChild(QObject, "deckControlsHelp") is current, (
                    "A replaced Help cannot acknowledge the prior owner's close")

            def finish_help_drag(gesture):
                current = window.findChild(QObject, "deckControlsScroll")
                assert current is not None
                changed, issued = [], [False]
                def moved():
                    if issued[0]:
                        changed.append(True)
                current.contentYChanged.connect(moved)
                try:
                    issued[0] = True
                    gesture()
                    wait_until(lambda: bool(changed) and not any(current.property(name)
                               for name in ("dragging", "moving", "flicking")),
                               "The original Help drag must move and finish its motion")
                    observe_help()
                    assert window.findChild(QObject, "deckControlsScroll") is current
                except BaseException as primary:
                    try:
                        assert current.contentYChanged.disconnect(moved) is not False
                    except BaseException as cleanup:
                        primary.add_note("Help drag cleanup failed: " + type(cleanup).__name__)
                    raise
                else:
                    assert current.contentYChanged.disconnect(moved) is not False

            def current_keypad_items():
                if pane.input_state.get("scope") != "ENGINE" or not pane.input_state.get("catalog"):
                    return None
                owner = pane.evaluate("window.controllerRoster")
                if owner is None or owner.property("catalog") is not pane.controllers["engineCatalogController"]:
                    return None
                popup = owner.findChild(QObject, "engineTmccKeypad")
                if popup is None or not popup.property("opened"):
                    return None
                scope = next((child for child in popup.findChildren(QObject)
                    if child.metaObject().className().startswith("PanePopupScope")), None)
                if scope is None or not scope.property("geometryActive"):
                    return None
                content = popup.property("contentItem")
                help_graph[:] = [owner, popup, scope, content]
                return [pane.workspace, content] if content is not None else None

            def current_admin_entry():
                origin = deck.right
                if (not origin.workspace.property("manageVisible") or
                        not origin.input_state.get("manageScroll")):
                    return None
                panel = origin.workspace.findChild(QObject, "managePyTrainPanel")
                entry = origin.workspace.findChild(QObject, "managePyTrainControlsGuide")
                if panel is None or panel.property("admin") is not origin.controllers["managePyTrainController"]:
                    return None
                help_graph[:] = [origin.workspace, panel, entry]
                return entry

            def current_switch_items(origin):
                if origin.workspace.property("activeScope") != "SWITCH" or origin.input_state.get("scope") != "SWITCH":
                    return None
                owner = origin.evaluate("window.controllerRoster")
                if owner is None or owner.property("controller") is not origin.controllers["switchOpsController"]:
                    return None
                rows = plain_help(owner.property("rosterRows"))
                row = origin.input_state.get("row")
                if not row or not isinstance(rows, list) or row not in rows:
                    return None
                help_graph[:] = [origin.workspace, owner]
                return [origin.workspace, owner]

            deck.focusPane("left")
            pane = deck.left
            pane.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = true')
            deck.right.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = true')
            wait_until(lambda: pane.evaluate('engineCatalog.inputRoster.count') >= 2)
            pane.evaluate('engineCatalog.inputRoster.currentIndex = 1')
            with patch.object(pane, "on_engine_command") as command:
                deck._router.handle(DeckAction("horn", "focused", 1, "pressed", 3))
                wait_until(lambda: not pane.input_state.get("catalog"))
                assert pane.cab.tmccId == 2
                assert deck.right.input_state.get("catalog"), "The other pane must retain its roster"
                command.assert_not_called()
            pane.evaluate('window.engineCatalogVisible = true')
            help_action(deck.showControls)
            assert deck.controlsContext == "Rosters"
            assert deck.controlsText.index("Rosters") < deck.controlsText.index("Sticks and triggers")
            assert "Y: Select highlighted entry" in deck.controlsText
            assert "R4: Close" in deck.controlsText
            deck._router.handle(DeckAction("reset", "focused", 1, "pressed", 2))
            assert deck.controlsVisible, "The former Close key must not close the guide"
            with patch.object(pane.cab, "halt") as halt:
                deck._router.handle(DeckAction("halt", "global", 1, "pressed"))
                halt.assert_called_once()
            scroll = window.findChild(QObject, "deckControlsScroll")
            scroll.setProperty("contentY", 200)
            deck._router.handle(DeckAction("volume_up", "focused", 1, "pressed", 16))
            assert not deck.controlsVisible
            pane.evaluate('engineCatalog.openTmccKeypad()')
            observe_help_layout(window, current_keypad_items)
            keypad = pane.workspace.findChild(QObject, "engineTmccKeypad")
            assert keypad.property("visible")
            deck._router.handle(DeckAction("volume_up", "focused", 1, "pressed", 16))
            assert not keypad.property("visible"), "Configured Close must dismiss the real keypad"
            pane.evaluate('window.engineCatalogVisible = false')
            help_action(deck.showControls)
            assert deck.controlsContext == "Engine / Train"
            observe_help()
            assert scroll.property("contentY") == 0, "Each opening must start at the relevant section"
            close_help()
            # The two-column guide uses the whole window below both original halt keys.
            deck.focusPane("right")
            deck.right.evaluate('window.engineCatalogVisible = false')
            help_action(deck.showControls)
            guide = window.findChild(QObject, "deckControlsHelp")
            from tests.ui.native_deck_support import wait_for_native_layout
            from tests.ui.paint_receipts import PaintReceipts
            help_scope = next(item for item in guide.findChildren(QObject)
                              if item.metaObject().className().startswith("PanePopupScope"))
            wait_until(lambda: guide.property("opened") and help_scope.property("geometryActive"),
                       "The current Help popup must finish its own pane-scope capture")
            def help_layout_items():
                current = window.findChild(QObject, "deckControlsHelp")
                if current is not guide or not guide.property("opened") or not help_scope.property("geometryActive"):
                    return None
                stops = [next((item for item in other.workspace.findChildren(QObject, "allStopButton")
                               if item.isVisible()), None) for other in (deck.left, deck.right)]
                return [guide.property("contentItem"), *stops]
            measured_help_items = wait_for_native_layout(window, help_layout_items)
            help_paints = PaintReceipts()
            window.afterSynchronizing.connect(help_paints.synchronized, Qt.ConnectionType.DirectConnection)
            window.frameSwapped.connect(help_paints.swapped, Qt.ConnectionType.DirectConnection)
            try:
                help_generation = help_paints.commit()
                window.update()
                wait_until(lambda: help_paints.complete(help_generation),
                           "The measured Help content must synchronize and paint")
                assert tuple(help_layout_items() or ()) == measured_help_items, "The current Help layout was replaced"
            finally:
                window.afterSynchronizing.disconnect(help_paints.synchronized)
                window.frameSwapped.disconnect(help_paints.swapped)
            scroll = window.findChild(QObject, "deckControlsScroll")
            divider = window.findChild(QObject, "deckControlsDivider")
            left_column = visual_named(guide.property("contentItem"), "deckControlsColumn0")
            right_column = visual_named(guide.property("contentItem"), "deckControlsColumn1")
            hint = window.findChild(QObject, "deckControlsScrollHint")
            close = window.findChild(QObject, "deckControlsClose")
            assert guide.property("width") >= window.width() - 24
            assert guide.property("sectionId") == "engine"
            tabs = window.findChild(QObject, "deckControlsTabs")
            assert not tabs.property("overflowing") and tabs.property("count") == 6
            tab_bar = window.findChild(QObject, "deckControlsTabScrollBar")
            assert not tab_bar.isVisible(), "Full-width tabs must not reserve a scrollbar"
            tab_list = window.findChild(QObject, "deckControlsTabList")
            body = window.findChild(QObject, "deckControlsBody")
            for section in deck.controlsGuide:
                tab = visual_named(guide.property("contentItem"), "deckControlsCategory-" + section["id"])
                assert tab.y() >= 0 and tab.y() + tab.height() <= tab_list.height(), "Tab tops must not be clipped"
            bar_bottom = tabs.mapToScene(QPointF(0,tabs.height())).y()
            assert 0 <= body.mapToScene(QPointF(0,0)).y() - bar_bottom <= 3, "Reclaim the space below the tabs"
            captions = [section["title"] for section in deck.controlsGuide]
            assert "Engines / Trains" in captions and "Switches / Routes" in captions
            assert abs(left_column.width() - right_column.width()) <= 1
            gap_left = left_column.mapToScene(QPointF(left_column.width(), 0)).x()
            gap_right = right_column.mapToScene(QPointF(0, 0)).x()
            divider_x = divider.mapToScene(QPointF(0, 0)).x()
            assert gap_left < divider_x < gap_right
            assert divider.width() <= 2 and divider.height() > 100 and divider.opacity() < .8
            for other in (deck.left, deck.right):
                stop = next(item for item in other.workspace.findChildren(QObject, "allStopButton") if item.isVisible())
                content_top = guide.property("contentItem").mapToScene(QPointF(0, -guide.property("topPadding"))).y()
                stop_bottom = stop.mapToScene(QPointF(0, stop.height())).y()
                assert content_top >= stop_bottom + 8
            assert "R4" in close.property("text") and "Close" in close.property("text")
            assert hint.property("text") == "↓ More Below"
            maximum = scroll.property("contentHeight") - scroll.height()
            assert maximum > 100
            # Capturing can render/polish: keep the original geometry assertions before it.
            import os
            if os.environ.get("PYTRAIN_GUIDE_SCREENSHOT"):
                window.grabWindow().save(os.environ["PYTRAIN_GUIDE_SCREENSHOT"])
            scroll.setProperty("contentY", maximum / 2)
            assert hint.property("text") == "↓ More Below"
            scroll.setProperty("contentY", maximum / 3)
            assert hint.property("text") == "↑ More Above"
            scroll.setProperty("contentY", maximum)
            assert hint.property("text") == "↑ More Above"
            scroll.setProperty("contentY", 0)
            assert hint.property("text") == "↓ More Below"
            # Observe actual timer admissions and cancellation, not fixed-duration scroll samples.
            from PySide6.QtTest import QSignalSpy
            scroll_timer = guide.findChild(QObject, "deckControlsScrollTimer")
            assert scroll_timer is not None
            scroll_ticks = QSignalSpy(getattr(scroll_timer, "triggered"))
            # Both sticks scroll while held, stop at center, and change tabs once per horizontal deflection.
            with (patch.object(deck.left, "on_engine_command") as left_command,
                  patch.object(deck.right, "on_engine_command") as right_command):
                for side in ("left", "right"):
                    wait_until(lambda: not guide.property("scrollResetPending"))
                    assert guide.property("appliedScrollResetRevision") == guide.property("scrollResetRevision")
                    scroll.setProperty("contentY", maximum / 2)
                    before = scroll.property("contentY")
                    previous_ticks = scroll_ticks.count()
                    deck._router.handle(DeckAction("throttle", side, -1, "changed"))
                    assert guide.property("stickScroll") == -1 and scroll_timer.property("running"), side
                    wait_until(lambda: scroll_ticks.count() >= previous_ticks + 2)
                    assert scroll.property("contentY") > before + 10, side
                    deck._router.handle(DeckAction("throttle", side, 0, "changed"))
                    assert guide.property("stickScroll") == 0 and not scroll_timer.property("running")
                    before = scroll.property("contentY")
                    previous_ticks = scroll_ticks.count()
                    app.processEvents()
                    assert scroll_ticks.count() == previous_ticks, "Center must cancel the repeat source"
                    assert abs(scroll.property("contentY") - before) <= .5, "Center must stop scrolling"
                    deck._router.handle(DeckAction("throttle", side, 1, "changed"))
                    assert guide.property("stickScroll") == 1 and scroll_timer.property("running"), side
                    wait_until(lambda: scroll_ticks.count() >= previous_ticks + 2)
                    assert scroll.property("contentY") < before - 10, side
                    deck._router.handle(DeckAction("throttle", side, 0, "changed"))
                    assert guide.property("stickScroll") == 0 and not scroll_timer.property("running")
                    deck._router.handle(DeckAction("direction", side, 1, "changed"))
                    assert guide.property("sectionId") == "rosters", side
                    deck._router.handle(DeckAction("direction", side, 1, "changed"))
                    assert guide.property("sectionId") == "rosters", "Holding a stick must not race through tabs"
                    deck._router.handle(DeckAction("direction", side, 0, "changed"))
                    deck._router.handle(DeckAction("direction", side, -1, "changed"))
                    assert guide.property("sectionId") == "engine", side
                    deck._router.handle(DeckAction("direction", side, 0, "changed"))
                deck._router.handle(DeckAction("dpad_right", "focused", 1, "pressed"))
                assert guide.property("sectionId") == "rosters"
                deck._router.handle(DeckAction("dpad_left", "focused", 1, "pressed"))
                assert guide.property("sectionId") == "engine"
                deck._router.handle(DeckAction("throttle", "left", -1, "changed"))
                assert guide.property("stickScroll") == -1 and scroll_timer.property("running")
                deck.release()
                assert guide.property("stickScroll") == 0 and not scroll_timer.property("running")
                before = scroll.property("contentY")
                previous_ticks = scroll_ticks.count()
                app.processEvents()
                assert scroll_ticks.count() == previous_ticks, "Release must cancel the repeat source"
                assert abs(scroll.property("contentY") - before) <= .5, "Disconnect/release must stop Help scrolling"
                left_command.assert_not_called()
                right_command.assert_not_called()
            scroll.setProperty("contentY", 0)
            # Real finger dragging scrolls text without changing pane focus or sending commands.
            touch = QTest.createTouchDevice()
            start = scroll.mapToScene(QPointF(scroll.width() * .25, scroll.height() * .8)).toPoint()
            end = scroll.mapToScene(QPointF(scroll.width() * .25, scroll.height() * .2)).toPoint()
            with (patch.object(deck.left, "on_engine_command") as left_command,
                  patch.object(deck.right, "on_engine_command") as right_command):
                def original_help_drag():
                    QTest.touchEvent(window, touch).press(0, start, window).commit()
                    for step in range(1, 9):
                        point = start + (end - start) * (step / 8)
                        QTest.touchEvent(window, touch).move(0, point, window).commit()
                        QTest.qWait(12)
                    QTest.touchEvent(window, touch).release(0, end, window).commit()
                finish_help_drag(original_help_drag)
                assert scroll.property("contentY") > 30
                left_command.assert_not_called()
                right_command.assert_not_called()
            assert deck.focusedPane == "right", "Reading a global guide must preserve focus"
            scroll.cancelFlick()
            category, category_point = ready_help_target(window, lambda: visual_named(
                guide.property("contentItem"), "deckControlsCategory-rosters") if current_help_items() else None)
            help_action(lambda: QTest.mouseClick(window, Qt.LeftButton, pos=category_point))
            assert guide.property("sectionId") == "rosters" and scroll.property("contentY") == 0
            assert deck.focusedPane == "right"
            with patch.object(deck.left.cab, "halt") as left_halt, patch.object(deck.right.cab, "halt") as right_halt:
                for other in (deck.left, deck.right):
                    stop = next(item for item in other.workspace.findChildren(QObject, "allStopButton")
                                if item.isVisible())
                    QTest.mouseClick(window, Qt.LeftButton, pos=stop.mapToScene(stop.boundingRect().center()).toPoint())
                left_halt.assert_called_once()
                right_halt.assert_called_once()
            window.setWidth(960)
            window.setHeight(640)
            observe_help(names=("deckControlsBody", "deckControlsTabs", "deckControlsTabList", "deckControlsClose"))
            footer_bottom = close.mapToScene(QPointF(0, close.height())).y()
            assert footer_bottom <= window.height() - 8
            assert guide.property("width") <= window.width()
            assert tabs.property("overflowing"), "Narrow windows must allow horizontal tab scrolling"
            assert tab_bar.isVisible()
            tab_list = window.findChild(QObject, "deckControlsTabList")
            tab_list.setProperty("contentX", tab_list.property("contentWidth") - tab_list.width())
            assert tab_list.property("contentX") > 0
            window.setWidth(1280)
            window.setHeight(800)
            observe_help(names=("deckControlsBody", "deckControlsTabs", "deckControlsClose"))
            current_close, close_point = ready_help_target(window, lambda: close if current_help_items() else None)
            assert current_close is close
            QTest.mouseClick(window, Qt.LeftButton, pos=close_point)
            assert not deck.controlsVisible
            # Opening from either pane must choose that roster's scope rather than a stale tab.
            for side in ("left", "right"):
                deck.focusPane(side)
                current = deck.left if side == "left" else deck.right
                for scope, category in (("ENGINE", "engine"), ("TRAIN", "engine"), ("SWITCH", "routes"),
                                        ("ROUTE", "routes"), ("ACCESSORY", "accessories")):
                    current.evaluate('window.changeScope("' + scope + '", false); window.engineCatalogVisible = true;'
                                     'window.accessoryOperatingVisible = false')
                    help_action(lambda: deck._router.handle(DeckAction("show_controls", "global", 1, "pressed")))
                    assert deck.controlsCategory == category, (side,scope,deck.controlsContext)
                    assert guide.property("sectionId") == category, (side,scope,guide.property("sectionId"))
                    close_help()
                current.evaluate('window.changeScope("SWITCH",false);window.controllerNavigate(0,-1)')
                observe_help_layout(window, lambda: current_switch_items(current))
                address = current.input_state["row"]["tmccId"]
                with patch.object(current.controllers["switchOpsController"], "operateSwitch") as operate:
                    deck._router.handle(DeckAction("dpad_left", side, 1, "pressed"))
                    deck._router.handle(DeckAction("dpad_left", side, 0, "released"))
                    deck._router.handle(DeckAction("dpad_right", side, 1, "pressed"))
                    deck._router.handle(DeckAction("dpad_right", side, 0, "released"))
                    assert operate.call_args_list == [call(address,"OUT"), call(address,"THRU")]
                    assert current.catalog_visible
            deck.right.evaluate('window.changeScope("ENGINE",false);window.engineCatalogVisible = false')
            # Admin supplies a discoverable touch entry and is retained after closing help.
            deck.right.evaluate('window.manageVisible = true')
            observe_help_layout(window, lambda: [deck.right.workspace, current_admin_entry()]
                                if current_admin_entry() is not None else None)
            entry = current_admin_entry()
            assert entry is not None and entry.isVisible()
            ancestor = entry.parentItem()
            while ancestor is not None:
                if ancestor.property("contentY") is not None:
                    center = entry.mapToItem(ancestor, entry.boundingRect().center()).y()
                    limit = max(0, ancestor.property("contentHeight") - ancestor.height())
                    position = ancestor.property("contentY") + center - ancestor.height() / 2
                    ancestor.setProperty("contentY", max(0, min(limit, position)))
                    break
                ancestor = ancestor.parentItem()
            current_entry, entry_point = ready_help_target(window, current_admin_entry)
            assert current_entry is entry
            help_action(lambda: QTest.mouseClick(window, Qt.LeftButton, pos=entry_point))
            assert deck.controlsVisible and guide.property("sectionId") == "dialogs"
            assert deck.controlsContext == "Manage PyTrain"
            close_help()
            assert deck.right.workspace.property("manageVisible")
            deck.right.evaluate('window.manageVisible=false')
            # Physical stick presses select a pane, then open its context guide on a second press.
            for side,scope,category in (("left","ACCESSORY","accessories"),("right","ROUTE","routes")):
                deck.focusPane("right" if side=="left" else "left")
                current = deck.left if side=="left" else deck.right
                current.evaluate('window.changeScope("' + scope + '",false);window.accessoryOperatingVisible=false')
                action = DeckAction("focus_" + side,"global",1,"pressed")
                deck._router.handle(action)
                assert deck.focusedPane==side and not deck.controlsVisible
                deck.focusPane(side)
                assert not deck.controlsVisible, "Passive touch focus must remain idempotent"
                help_action(lambda: deck._router.handle(action))
                assert deck.controlsVisible and guide.property("sectionId")==category
                deck._router.handle(action)
                assert deck.controlsVisible, "An already-open guide stays open"
                close_help()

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
    + DECK_RUN
)


# The isolated program retains exact Deck directional-pad and QML API names.
# noinspection SpellCheckingInspection
PROFILE_CHILD = (
    DECK_SETUP
    + r"""
def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            from PySide6.QtQml import QQmlEngine
            from unittest.mock import call
            window = native_window(app, 'deck')
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            from PySide6.QtQml import QJSValue
            from tests.ui.native_deck_support import wait_for_native_layout as observe_help_layout
            from tests.ui.native_deck_support import wait_for_native_target as ready_help_target
            help_graph = []

            def plain_help(value):
                return value.toVariant() if isinstance(value, QJSValue) else value

            def current_help_items(after_revision=None, names=()):
                current = window.findChild(QObject, "deckControlsHelp")
                if (current is None or current.property("controller") is not deck or
                        not deck.controlsVisible or not current.property("opened") or
                        plain_help(current.property("sections")) != deck.controlsGuide):
                    return None
                scope = next((child for child in current.findChildren(QObject)
                    if child.metaObject().className().startswith("PanePopupScope")), None)
                revision = current.property("scrollResetRevision")
                if (scope is None or not scope.property("geometryActive") or
                        (after_revision is not None and revision <= after_revision) or
                        current.property("scrollResetPending") or
                        current.property("appliedScrollResetRevision") != revision):
                    return None
                stops = [next((item for item in origin.workspace.findChildren(QObject, "allStopButton")
                               if item.isVisible()), None) for origin in (deck.left, deck.right)]
                items = [current.property("contentItem"), *stops]
                items.extend(visual_named(current.property("contentItem"), name) for name in names)
                if any(item is None for item in items):
                    return None
                help_graph[:] = [current, scope, *items]
                return items

            def observe_help(after_revision=None, names=()):
                items = observe_help_layout(window, lambda: current_help_items(after_revision, names))
                assert tuple(current_help_items(after_revision, names) or ()) == items, (
                    "The painted Help must still own its current model and completed reset")
                return items

            def help_action(issue):
                current = window.findChild(QObject, "deckControlsHelp")
                assert current is not None
                before_revision = current.property("scrollResetRevision")
                issue()
                return observe_help(before_revision)

            def close_help():
                current = window.findChild(QObject, "deckControlsHelp")
                assert current is not None
                scope = next((child for child in current.findChildren(QObject)
                    if child.metaObject().className().startswith("PanePopupScope")), None)
                assert scope is not None
                deck.closeControls()
                wait_until(lambda: not deck.controlsVisible and not current.property("visible")
                           and not scope.property("engaged"),
                           "The owned Help must finish closing before the next opening")
                assert window.findChild(QObject, "deckControlsHelp") is current, (
                    "A replaced Help cannot acknowledge the prior owner's close")

            def finish_help_drag(gesture):
                current = window.findChild(QObject, "deckControlsScroll")
                assert current is not None
                changed, issued = [], [False]
                def moved():
                    if issued[0]:
                        changed.append(True)
                current.contentYChanged.connect(moved)
                try:
                    issued[0] = True
                    gesture()
                    wait_until(lambda: bool(changed) and not any(current.property(name)
                               for name in ("dragging", "moving", "flicking")),
                               "The original Help drag must move and finish its motion")
                    observe_help()
                    assert window.findChild(QObject, "deckControlsScroll") is current
                except BaseException as primary:
                    try:
                        assert current.contentYChanged.disconnect(moved) is not False
                    except BaseException as cleanup:
                        primary.add_note("Help drag cleanup failed: " + type(cleanup).__name__)
                    raise
                else:
                    assert current.contentYChanged.disconnect(moved) is not False

            def current_keypad_items():
                if pane.input_state.get("scope") != "ENGINE" or not pane.input_state.get("catalog"):
                    return None
                owner = pane.evaluate("window.controllerRoster")
                if owner is None or owner.property("catalog") is not pane.controllers["engineCatalogController"]:
                    return None
                popup = owner.findChild(QObject, "engineTmccKeypad")
                if popup is None or not popup.property("opened"):
                    return None
                scope = next((child for child in popup.findChildren(QObject)
                    if child.metaObject().className().startswith("PanePopupScope")), None)
                if scope is None or not scope.property("geometryActive"):
                    return None
                content = popup.property("contentItem")
                help_graph[:] = [owner, popup, scope, content]
                return [pane.workspace, content] if content is not None else None

            def current_admin_entry():
                origin = deck.right
                if (not origin.workspace.property("manageVisible") or
                        not origin.input_state.get("manageScroll")):
                    return None
                panel = origin.workspace.findChild(QObject, "managePyTrainPanel")
                entry = origin.workspace.findChild(QObject, "managePyTrainControlsGuide")
                if panel is None or panel.property("admin") is not origin.controllers["managePyTrainController"]:
                    return None
                help_graph[:] = [origin.workspace, panel, entry]
                return entry

            def current_switch_items(origin):
                if origin.workspace.property("activeScope") != "SWITCH" or origin.input_state.get("scope") != "SWITCH":
                    return None
                owner = origin.evaluate("window.controllerRoster")
                if owner is None or owner.property("controller") is not origin.controllers["switchOpsController"]:
                    return None
                rows = plain_help(owner.property("rosterRows"))
                row = origin.input_state.get("row")
                if not row or not isinstance(rows, list) or row not in rows:
                    return None
                help_graph[:] = [origin.workspace, owner]
                return [origin.workspace, owner]

            deck.focusPane("left")
            pane = deck.left
            pane.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = true')
            deck.right.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = true')
            wait_until(lambda: pane.evaluate('engineCatalog.inputRoster.count') >= 2)
            pane.evaluate('engineCatalog.inputRoster.currentIndex = 1')
            with patch.object(pane, "on_engine_command") as command:
                deck._router.handle(DeckAction("horn", "focused", 1, "pressed", 3))
                wait_until(lambda: not pane.input_state.get("catalog"))
                assert pane.cab.tmccId == 2
                assert deck.right.input_state.get("catalog"), "The other pane must retain its roster"
                command.assert_not_called()
            pane.evaluate('window.engineCatalogVisible = true')
            help_action(deck.showControls)
            assert deck.controlsContext == "Rosters"
            assert deck.controlsText.index("Rosters") < deck.controlsText.index("Sticks and triggers")
            assert "Y: Select highlighted entry" in deck.controlsText
            assert "R4: Close" in deck.controlsText
            deck._router.handle(DeckAction("reset", "focused", 1, "pressed", 2))
            assert deck.controlsVisible, "The former Close key must not close the guide"
            with patch.object(pane.cab, "halt") as halt:
                deck._router.handle(DeckAction("halt", "global", 1, "pressed"))
                halt.assert_called_once()
            scroll = window.findChild(QObject, "deckControlsScroll")
            scroll.setProperty("contentY", 200)
            deck._router.handle(DeckAction("volume_up", "focused", 1, "pressed", 16))
            assert not deck.controlsVisible
            pane.evaluate('engineCatalog.openTmccKeypad()')
            observe_help_layout(window, current_keypad_items)
            keypad = pane.workspace.findChild(QObject, "engineTmccKeypad")
            assert keypad.property("visible")
            deck._router.handle(DeckAction("volume_up", "focused", 1, "pressed", 16))
            assert not keypad.property("visible"), "Configured Close must dismiss the real keypad"
            pane.evaluate('window.engineCatalogVisible = false')
            help_action(deck.showControls)
            assert deck.controlsContext == "Engine / Train"
            observe_help()
            assert scroll.property("contentY") == 0, "Each opening must start at the relevant section"
            close_help()
            # The two-column guide uses the whole window below both original halt keys.
            deck.focusPane("right")
            deck.right.evaluate('window.engineCatalogVisible = false')
            help_action(deck.showControls)
            guide = window.findChild(QObject, "deckControlsHelp")
            from tests.ui.native_deck_support import wait_for_native_layout
            from tests.ui.paint_receipts import PaintReceipts
            help_scope = next(item for item in guide.findChildren(QObject)
                              if item.metaObject().className().startswith("PanePopupScope"))
            wait_until(lambda: guide.property("opened") and help_scope.property("geometryActive"),
                       "The current Help popup must finish its own pane-scope capture")
            def help_layout_items():
                current = window.findChild(QObject, "deckControlsHelp")
                if current is not guide or not guide.property("opened") or not help_scope.property("geometryActive"):
                    return None
                stops = [next((item for item in other.workspace.findChildren(QObject, "allStopButton")
                               if item.isVisible()), None) for other in (deck.left, deck.right)]
                return [guide.property("contentItem"), *stops]
            measured_help_items = wait_for_native_layout(window, help_layout_items)
            help_paints = PaintReceipts()
            window.afterSynchronizing.connect(help_paints.synchronized, Qt.ConnectionType.DirectConnection)
            window.frameSwapped.connect(help_paints.swapped, Qt.ConnectionType.DirectConnection)
            try:
                help_generation = help_paints.commit()
                window.update()
                wait_until(lambda: help_paints.complete(help_generation),
                           "The measured Help content must synchronize and paint")
                assert tuple(help_layout_items() or ()) == measured_help_items, "The current Help layout was replaced"
            finally:
                window.afterSynchronizing.disconnect(help_paints.synchronized)
                window.frameSwapped.disconnect(help_paints.swapped)
            scroll = window.findChild(QObject, "deckControlsScroll")
            divider = window.findChild(QObject, "deckControlsDivider")
            left_column = visual_named(guide.property("contentItem"), "deckControlsColumn0")
            right_column = visual_named(guide.property("contentItem"), "deckControlsColumn1")
            hint = window.findChild(QObject, "deckControlsScrollHint")
            close = window.findChild(QObject, "deckControlsClose")
            assert guide.property("width") >= window.width() - 24
            assert guide.property("sectionId") == "engine"
            tabs = window.findChild(QObject, "deckControlsTabs")
            assert not tabs.property("overflowing") and tabs.property("count") == 6
            tab_bar = window.findChild(QObject, "deckControlsTabScrollBar")
            assert not tab_bar.isVisible(), "Full-width tabs must not reserve a scrollbar"
            tab_list = window.findChild(QObject, "deckControlsTabList")
            body = window.findChild(QObject, "deckControlsBody")
            for section in deck.controlsGuide:
                tab = visual_named(guide.property("contentItem"), "deckControlsCategory-" + section["id"])
                assert tab.y() >= 0 and tab.y() + tab.height() <= tab_list.height(), "Tab tops must not be clipped"
            bar_bottom = tabs.mapToScene(QPointF(0,tabs.height())).y()
            assert 0 <= body.mapToScene(QPointF(0,0)).y() - bar_bottom <= 3, "Reclaim the space below the tabs"
            captions = [section["title"] for section in deck.controlsGuide]
            assert "Engines / Trains" in captions and "Switches / Routes" in captions
            assert abs(left_column.width() - right_column.width()) <= 1
            gap_left = left_column.mapToScene(QPointF(left_column.width(), 0)).x()
            gap_right = right_column.mapToScene(QPointF(0, 0)).x()
            divider_x = divider.mapToScene(QPointF(0, 0)).x()
            assert gap_left < divider_x < gap_right
            assert divider.width() <= 2 and divider.height() > 100 and divider.opacity() < .8
            for other in (deck.left, deck.right):
                stop = next(item for item in other.workspace.findChildren(QObject, "allStopButton") if item.isVisible())
                content_top = guide.property("contentItem").mapToScene(QPointF(0, -guide.property("topPadding"))).y()
                stop_bottom = stop.mapToScene(QPointF(0, stop.height())).y()
                assert content_top >= stop_bottom + 8
            assert "R4" in close.property("text") and "Close" in close.property("text")
            assert hint.property("text") == "↓ More Below"
            maximum = scroll.property("contentHeight") - scroll.height()
            assert maximum > 100
            # Capturing can render/polish: keep the original geometry assertions before it.
            import os
            if os.environ.get("PYTRAIN_GUIDE_SCREENSHOT"):
                window.grabWindow().save(os.environ["PYTRAIN_GUIDE_SCREENSHOT"])
            scroll.setProperty("contentY", maximum / 2)
            assert hint.property("text") == "↓ More Below"
            scroll.setProperty("contentY", maximum / 3)
            assert hint.property("text") == "↑ More Above"
            scroll.setProperty("contentY", maximum)
            assert hint.property("text") == "↑ More Above"
            scroll.setProperty("contentY", 0)
            assert hint.property("text") == "↓ More Below"
            # Observe actual timer admissions and cancellation, not fixed-duration scroll samples.
            from PySide6.QtTest import QSignalSpy
            scroll_timer = guide.findChild(QObject, "deckControlsScrollTimer")
            assert scroll_timer is not None
            scroll_ticks = QSignalSpy(getattr(scroll_timer, "triggered"))
            # Both sticks scroll while held, stop at center, and change tabs once per horizontal deflection.
            with (patch.object(deck.left, "on_engine_command") as left_command,
                  patch.object(deck.right, "on_engine_command") as right_command):
                for side in ("left", "right"):
                    wait_until(lambda: not guide.property("scrollResetPending"))
                    assert guide.property("appliedScrollResetRevision") == guide.property("scrollResetRevision")
                    scroll.setProperty("contentY", maximum / 2)
                    before = scroll.property("contentY")
                    previous_ticks = scroll_ticks.count()
                    deck._router.handle(DeckAction("throttle", side, -1, "changed"))
                    assert guide.property("stickScroll") == -1 and scroll_timer.property("running"), side
                    wait_until(lambda: scroll_ticks.count() >= previous_ticks + 2)
                    assert scroll.property("contentY") > before + 10, side
                    deck._router.handle(DeckAction("throttle", side, 0, "changed"))
                    assert guide.property("stickScroll") == 0 and not scroll_timer.property("running")
                    before = scroll.property("contentY")
                    previous_ticks = scroll_ticks.count()
                    app.processEvents()
                    assert scroll_ticks.count() == previous_ticks, "Center must cancel the repeat source"
                    assert abs(scroll.property("contentY") - before) <= .5, "Center must stop scrolling"
                    deck._router.handle(DeckAction("throttle", side, 1, "changed"))
                    assert guide.property("stickScroll") == 1 and scroll_timer.property("running"), side
                    wait_until(lambda: scroll_ticks.count() >= previous_ticks + 2)
                    assert scroll.property("contentY") < before - 10, side
                    deck._router.handle(DeckAction("throttle", side, 0, "changed"))
                    assert guide.property("stickScroll") == 0 and not scroll_timer.property("running")
                    deck._router.handle(DeckAction("direction", side, 1, "changed"))
                    assert guide.property("sectionId") == "rosters", side
                    deck._router.handle(DeckAction("direction", side, 1, "changed"))
                    assert guide.property("sectionId") == "rosters", "Holding a stick must not race through tabs"
                    deck._router.handle(DeckAction("direction", side, 0, "changed"))
                    deck._router.handle(DeckAction("direction", side, -1, "changed"))
                    assert guide.property("sectionId") == "engine", side
                    deck._router.handle(DeckAction("direction", side, 0, "changed"))
                deck._router.handle(DeckAction("dpad_right", "focused", 1, "pressed"))
                assert guide.property("sectionId") == "rosters"
                deck._router.handle(DeckAction("dpad_left", "focused", 1, "pressed"))
                assert guide.property("sectionId") == "engine"
                deck._router.handle(DeckAction("throttle", "left", -1, "changed"))
                assert guide.property("stickScroll") == -1 and scroll_timer.property("running")
                deck.release()
                assert guide.property("stickScroll") == 0 and not scroll_timer.property("running")
                before = scroll.property("contentY")
                previous_ticks = scroll_ticks.count()
                app.processEvents()
                assert scroll_ticks.count() == previous_ticks, "Release must cancel the repeat source"
                assert abs(scroll.property("contentY") - before) <= .5, "Disconnect/release must stop Help scrolling"
                left_command.assert_not_called()
                right_command.assert_not_called()
            scroll.setProperty("contentY", 0)
            # Real finger dragging scrolls text without changing pane focus or sending commands.
            touch = QTest.createTouchDevice()
            start = scroll.mapToScene(QPointF(scroll.width() * .25, scroll.height() * .8)).toPoint()
            end = scroll.mapToScene(QPointF(scroll.width() * .25, scroll.height() * .2)).toPoint()
            with (patch.object(deck.left, "on_engine_command") as left_command,
                  patch.object(deck.right, "on_engine_command") as right_command):
                from tests.ui.native_accessory_timing import observe_scene
                def original_help_drag():
                    QTest.touchEvent(window, touch).press(0, start, window).commit()
                    for step in range(1, 9):
                        point = start + (end - start) * (step / 8)
                        QTest.touchEvent(window, touch).move(0, point, window).commit()
                        observe_scene(window)
                    QTest.touchEvent(window, touch).release(0, end, window).commit()
                finish_help_drag(original_help_drag)
                assert scroll.property("contentY") > 30
                left_command.assert_not_called()
                right_command.assert_not_called()
            assert deck.focusedPane == "right", "Reading a global guide must preserve focus"
            scroll.cancelFlick()
            category, category_point = ready_help_target(window, lambda: visual_named(
                guide.property("contentItem"), "deckControlsCategory-rosters") if current_help_items() else None)
            help_action(lambda: QTest.mouseClick(window, Qt.LeftButton, pos=category_point))
            assert guide.property("sectionId") == "rosters" and scroll.property("contentY") == 0
            assert deck.focusedPane == "right"
            with patch.object(deck.left.cab, "halt") as left_halt, patch.object(deck.right.cab, "halt") as right_halt:
                for other in (deck.left, deck.right):
                    stop = next(item for item in other.workspace.findChildren(QObject, "allStopButton")
                                if item.isVisible())
                    QTest.mouseClick(window, Qt.LeftButton, pos=stop.mapToScene(stop.boundingRect().center()).toPoint())
                left_halt.assert_called_once()
                right_halt.assert_called_once()
            window.setWidth(960)
            window.setHeight(640)
            observe_help(names=("deckControlsBody", "deckControlsTabs", "deckControlsTabList", "deckControlsClose"))
            footer_bottom = close.mapToScene(QPointF(0, close.height())).y()
            assert footer_bottom <= window.height() - 8
            assert guide.property("width") <= window.width()
            assert tabs.property("overflowing"), "Narrow windows must allow horizontal tab scrolling"
            assert tab_bar.isVisible()
            tab_list = window.findChild(QObject, "deckControlsTabList")
            tab_list.setProperty("contentX", tab_list.property("contentWidth") - tab_list.width())
            assert tab_list.property("contentX") > 0
            window.setWidth(1280)
            window.setHeight(800)
            observe_help(names=("deckControlsBody", "deckControlsTabs", "deckControlsClose"))
            current_close, close_point = ready_help_target(window, lambda: close if current_help_items() else None)
            assert current_close is close
            QTest.mouseClick(window, Qt.LeftButton, pos=close_point)
            assert not deck.controlsVisible
            # Opening from either pane must choose that roster's scope rather than a stale tab.
            for side in ("left", "right"):
                deck.focusPane(side)
                current = deck.left if side == "left" else deck.right
                for scope, category in (("ENGINE", "engine"), ("TRAIN", "engine"), ("SWITCH", "routes"),
                                        ("ROUTE", "routes"), ("ACCESSORY", "accessories")):
                    current.evaluate('window.changeScope("' + scope + '", false); window.engineCatalogVisible = true;'
                                     'window.accessoryOperatingVisible = false')
                    help_action(lambda: deck._router.handle(DeckAction("show_controls", "global", 1, "pressed")))
                    assert deck.controlsCategory == category, (side,scope,deck.controlsContext)
                    assert guide.property("sectionId") == category, (side,scope,guide.property("sectionId"))
                    close_help()
                current.evaluate('window.changeScope("SWITCH",false);window.controllerNavigate(0,-1)')
                observe_help_layout(window, lambda: current_switch_items(current))
                address = current.input_state["row"]["tmccId"]
                with patch.object(current.controllers["switchOpsController"], "operateSwitch") as operate:
                    deck._router.handle(DeckAction("dpad_left", side, 1, "pressed"))
                    deck._router.handle(DeckAction("dpad_left", side, 0, "released"))
                    deck._router.handle(DeckAction("dpad_right", side, 1, "pressed"))
                    deck._router.handle(DeckAction("dpad_right", side, 0, "released"))
                    assert operate.call_args_list == [call(address,"OUT"), call(address,"THRU")]
                    assert current.catalog_visible
            deck.right.evaluate('window.changeScope("ENGINE",false);window.engineCatalogVisible = false')
            # Admin supplies a discoverable touch entry and is retained after closing help.
            deck.right.evaluate('window.manageVisible = true')
            observe_help_layout(window, lambda: [deck.right.workspace, current_admin_entry()]
                                if current_admin_entry() is not None else None)
            entry = current_admin_entry()
            assert entry is not None and entry.isVisible()
            ancestor = entry.parentItem()
            while ancestor is not None:
                if ancestor.property("contentY") is not None:
                    center = entry.mapToItem(ancestor, entry.boundingRect().center()).y()
                    limit = max(0, ancestor.property("contentHeight") - ancestor.height())
                    position = ancestor.property("contentY") + center - ancestor.height() / 2
                    ancestor.setProperty("contentY", max(0, min(limit, position)))
                    break
                ancestor = ancestor.parentItem()
            current_entry, entry_point = ready_help_target(window, current_admin_entry)
            assert current_entry is entry
            help_action(lambda: QTest.mouseClick(window, Qt.LeftButton, pos=entry_point))
            assert deck.controlsVisible and guide.property("sectionId") == "dialogs"
            assert deck.controlsContext == "Manage PyTrain"
            close_help()
            assert deck.right.workspace.property("manageVisible")
            deck.right.evaluate('window.manageVisible=false')
            # Physical stick presses select a pane, then open its context guide on a second press.
            for side,scope,category in (("left","ACCESSORY","accessories"),("right","ROUTE","routes")):
                deck.focusPane("right" if side=="left" else "left")
                current = deck.left if side=="left" else deck.right
                current.evaluate('window.changeScope("' + scope + '",false);window.accessoryOperatingVisible=false')
                action = DeckAction("focus_" + side,"global",1,"pressed")
                deck._router.handle(action)
                assert deck.focusedPane==side and not deck.controlsVisible
                deck.focusPane(side)
                assert not deck.controlsVisible, "Passive touch focus must remain idempotent"
                help_action(lambda: deck._router.handle(action))
                assert deck.controlsVisible and guide.property("sectionId")==category
                deck._router.handle(action)
                assert deck.controlsVisible, "An already-open guide stays open"
                close_help()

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
    + DECK_RUN
)


@pytest.mark.qt_gui
def test_custom_profile_drives_real_roster_popup_and_help(tmp_path):
    pytest.importorskip("PySide6")
    data = json.loads(DEFAULT_PROFILE.read_text())
    data["ui"] = {"popup": {"close": ["button:16"]}, "catalog": {"select": ["button:3"]}}
    profile_path = tmp_path / "deck-profile.json"
    profile_path.write_text(json.dumps(data))
    scenario = PROFILE_CHILD.replace(
        "full_screen=False)", f"full_screen=False, controller_profile={str(profile_path)!r})"
    )
    result = run_native_program(scenario, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr


@pytest.mark.qt_gui
@pytest.mark.qt_performance
def test_original_real_time_drag_trajectory(monkeypatch, tmp_path):
    import sys

    monkeypatch.setattr(sys.modules[__name__], "PROFILE_CHILD", REALTIME_PROFILE_CHILD)
    test_custom_profile_drives_real_roster_popup_and_help(tmp_path)
