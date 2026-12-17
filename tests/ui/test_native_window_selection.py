#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Native admission selects an owned presentation, rather than a popup."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tests.ui.native_deck_support import native_window


def window(*, visible=True, name="", **properties):
    candidate = Mock()
    candidate.isVisible.return_value = visible
    candidate.objectName.return_value = name
    candidate.property.side_effect = properties.get
    return candidate


@pytest.mark.parametrize(
    ("kind", "properties", "name"),
    [
        ("deck", {"leftPane": object()}, ""),
        ("cab", {"workspace": object()}, ""),
        ("layout", {"focusedPane": 0}, ""),
        ("standalone", {}, "standalonePanelWindow"),
    ],
)
def test_owned_window_is_selected_after_unrelated_visible_and_hidden_windows(kind, properties, name):
    owner = window(name=name, **properties)
    application = SimpleNamespace(allWindows=lambda: [window(), window(visible=False, name=name, **properties), owner])
    assert native_window(application, kind) is owner


def test_missing_owner_does_not_fall_back_to_an_unrelated_visible_popup():
    application = SimpleNamespace(allWindows=lambda: [window(workspace=object())])
    assert native_window(application, "deck") is None


def test_ambiguous_visible_owners_fail_instead_of_arbitrarily_selecting_one():
    application = SimpleNamespace(allWindows=lambda: [window(leftPane=object()), window(leftPane=object())])
    with pytest.raises(AssertionError, match="Multiple visible deck scenario owners"):
        native_window(application, "deck")


def test_unknown_presentation_cannot_silently_select_a_window():
    application = SimpleNamespace(allWindows=Mock())
    with pytest.raises(ValueError, match="Unknown native scenario window kind"):
        native_window(application, "unknown")
    application.allWindows.assert_not_called()
