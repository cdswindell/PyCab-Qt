#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Current production-component ownership must precede focused LCS input and paint."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tests.ui.test_qt_lcs_scrolling import close_focused_lcs_resources, focused_lcs_targets


@pytest.mark.parametrize(
    "stage",
    [
        "current",
        "absent",
        "wrong-popup-owner",
        "wrong-controller",
        "wrong-cab",
        "wrong-window",
        "same-owner",
        "same-sender",
    ],
)
def test_focused_transport_keeps_current_distinct_component_and_sender_owners(stage):
    sender, other_sender = object(), object()
    controller = SimpleNamespace(_command_sender=sender)
    cab = SimpleNamespace(request_sender=SimpleNamespace(__self__=sender if stage == "same-sender" else other_sender))
    owner, other_owner = object(), object()
    if stage == "same-owner":
        other_owner = owner
    window = SimpleNamespace()
    panel = SimpleNamespace(
        property=lambda name: {
            "popupOwner": object() if stage == "wrong-popup-owner" else owner,
            "controller": object() if stage == "wrong-controller" else controller,
        }.get(name)
    )
    view = SimpleNamespace(
        parentItem=lambda: other_owner,
        property=lambda _name: object() if stage == "wrong-cab" else cab,
        window=lambda: object() if stage == "wrong-window" else window,
    )
    window.property = lambda name: {
        "configurationPanel": None if stage == "absent" else panel,
        "operatingCab": view,
        "configurationOwner": owner,
        "operatingOwner": other_owner,
    }.get(name)
    display, configure_input, bell_input = Mock(), Mock(), Mock()

    def actions():
        current_panel, current_view = focused_lcs_targets(window, controller, cab)
        display(current_panel, current_view)
        configure_input(current_panel)
        bell_input(current_view)

    if stage == "current":
        actions()
        display.assert_called_once_with(panel, view)
        configure_input.assert_called_once_with(panel)
        bell_input.assert_called_once_with(view)
    else:
        with pytest.raises(AssertionError):
            actions()
        display.assert_not_called()
        configure_input.assert_not_called()
        bell_input.assert_not_called()


def test_owned_focused_cleanup_attempts_all_resources_and_retains_ordinary_failure():
    primary = OSError("first owner")
    actions = [Mock(side_effect=primary), Mock(), Mock(side_effect=RuntimeError("other owner"))]
    with pytest.raises(OSError) as caught:
        close_focused_lcs_resources(actions)
    assert caught.value is primary
    for action in actions:
        action.assert_called_once_with()


@pytest.mark.parametrize("kind", [KeyboardInterrupt, SystemExit])
def test_owned_focused_cleanup_cancellation_precedes_secondary_ordinary_failure(kind):
    cancellation = kind("cancel cleanup")
    actions = [Mock(side_effect=OSError("earlier ordinary")), Mock(side_effect=cancellation), Mock()]
    with pytest.raises(kind) as caught:
        close_focused_lcs_resources(actions)
    assert caught.value is cancellation
    for action in actions:
        action.assert_called_once_with()


@pytest.mark.parametrize("kind", [RuntimeError, KeyboardInterrupt, SystemExit])
def test_owned_focused_cleanup_keeps_original_scenario_outcome(kind):
    primary = kind("original scenario")
    actions = [
        Mock(side_effect=OSError("ordinary cleanup")),
        Mock(side_effect=KeyboardInterrupt("secondary cancel")),
        Mock(),
    ]
    fail_scenario = Mock(side_effect=primary)
    with pytest.raises(kind) as caught:
        try:
            fail_scenario()
        finally:
            close_focused_lcs_resources(actions)
    fail_scenario.assert_called_once_with()
    assert caught.value is primary
    assert primary.__notes__ == [
        "Focused LCS cleanup also failed: OSError",
        "Focused LCS cleanup also failed: KeyboardInterrupt",
    ]
    for action in actions:
        action.assert_called_once_with()
