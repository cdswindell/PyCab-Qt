#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Deck locomotive and train Info fields span the pane despite vertical fitting."""

import pytest

from tests.ui.native_deck_support import DECK_RUN, DECK_SETUP, run_native_program


def assert_info_width(details, name, scope, from_roster):
    """Check the original width contract only after independent layout admission."""
    from PySide6.QtCore import QPointF

    left = name.mapToItem(details, QPointF(0, 0)).x()
    right = name.mapToItem(details, QPointF(name.width(), 0)).x()
    assert abs(left) < 1 and abs(right - details.width()) < 1, (scope, from_roster, left, right, details.width())


@pytest.mark.parametrize("actual_width", [239, 240])
def test_original_info_width_assertion_rejects_stable_wrong_geometry(actual_width):
    from unittest.mock import Mock
    from PySide6.QtCore import QPointF

    details, name = Mock(), Mock()
    details.width.return_value = 240
    name.width.return_value = actual_width
    name.mapToItem.side_effect = [QPointF(0, 0), QPointF(actual_width, 0)]
    if actual_width == 240:
        assert_info_width(details, name, "ENGINE", False)
    else:
        with pytest.raises(AssertionError):
            assert_info_width(details, name, "ENGINE", False)
    assert name.mapToItem.call_count == 2


# Native Qt and QML identifiers retain their framework spelling.
# noinspection SpellCheckingInspection
INFO_WIDTH_CHILD = (
    DECK_SETUP
    + r"""
from PySide6.QtQml import QQmlEngine
from tests.ui.native_deck_support import wait_for_native_layout
from tests.ui.test_qt_state_info import InfoPublication, admit_info_view, info_panel
from tests.ui.test_qt_deck_info_width import assert_info_width

def visible_named(item, name):
    if item.objectName() == name and item.isVisible():
        return item
    for child in item.childItems():
        found = visible_named(child, name)
        if found is not None:
            return found
    return None

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        observations = {}
        try:
            window = native_window(app, 'deck')
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            observations = {pane: InfoPublication(pane.controllers["stateInfoController"])
                            for pane in (deck.left, deck.right)}
            for pane in (deck.left, deck.right):
                for scope, address in (("ENGINE", 1), ("TRAIN", 41)):
                    for from_roster in (False, True):
                        pane.evaluate('window.changeScope(' + repr(scope) + ', false)')
                        assert pane.cab.selectAddress(scope, address)
                        pane.evaluate('window.engineCatalogVisible = ' + str(from_roster).lower())
                        if not from_roster:
                            wait_for_native_layout(window, lambda: tuple(visible_named(pane.workspace, name)
                                                   for name in ("cabPageTabs", "locomotiveArtwork")))
                            tabs = visible_named(pane.workspace, "cabPageTabs")
                            artwork = visible_named(pane.workspace, "locomotiveArtwork")
                            original_tabs = tabs.mapToScene(QPointF(0, 0))
                            original_artwork = artwork.mapToScene(QPointF(0, 0))
                        pane.evaluate('window.openStateInfo(' + repr(scope) + ', ' + str(address) + ', '
                                      + str(from_roster).lower() + ')')
                        controller = pane.controllers["stateInfoController"]
                        expected_record = store.get_state(CommandScope[scope], address, create=False)
                        assert expected_record is not None, (scope, address, "The fixture target must already exist")
                        def resolve_info():
                            details = visible_named(pane.workspace, "stateInfoDetails")
                            if details is None:
                                return ()
                            return (info_panel(details, controller), details,
                                    visible_named(pane.workspace, "stateInfoIdentity-name"),
                                    visible_named(pane.workspace, "stateInfoFooter"))
                        admit_info_view(observations[pane], window, pane.workspace, resolve_info,
                                        scope, address, expected_record)
                        if not from_roster:
                            current_tabs = tabs.mapToScene(QPointF(0, 0))
                            current_artwork = artwork.mapToScene(QPointF(0, 0))
                            assert abs(current_tabs.y() - original_tabs.y()) < 1, "Info must not shift the tab strip"
                            assert abs(current_artwork.y() - original_artwork.y()) < 1, "Info must not shift the image"
                        details = visible_named(pane.workspace, "stateInfoDetails")
                        name = visible_named(pane.workspace, "stateInfoIdentity-name")
                        assert details is not None and name is not None
                        assert_info_width(details, name, scope, from_roster)
                        footer = visible_named(pane.workspace, "stateInfoFooter")
                        bottom = name.mapToScene(QPointF(0, name.height())).y()
                        assert bottom <= footer.mapToScene(QPointF(0, 0)).y()
                        pane.evaluate("window.closeStateInfo()")
                        wait_until(lambda: not pane.workspace.property("stateInfoVisible"))
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            for observation in observations.values():
                observation.close()
            app.quit()
    when_native_ready(app, checks,
                      window_query=lambda: native_window(app, 'deck'),
                      on_failure=failures.append)
    return app
"""
    + DECK_RUN
)


@pytest.mark.qt_gui
def test_engine_and_train_info_fields_fill_each_deck_pane_from_tabs_and_rosters():
    result = run_native_program(INFO_WIDTH_CHILD, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    for diagnostic in ("TypeError:", "ReferenceError:", "Binding loop detected", "undefined behavior"):
        assert diagnostic not in result.stderr, result.stderr
