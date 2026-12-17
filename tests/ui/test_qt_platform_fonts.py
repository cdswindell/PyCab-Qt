#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Select installed fixed-width fonts without requesting nonexistent aliases."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from pytrain_ui.qt.app import fixed_font_family


@pytest.mark.parametrize(
    "available,preferred,expected",
    [
        (["Menlo", "Arial"], "Monospace", "Menlo"),
        (["Consolas", "Arial"], "monospace", "Consolas"),
        (["DejaVu Sans Mono", "Arial"], "monospace", "DejaVu Sans Mono"),
        (["Monaco", "Arial"], "Monaco", "Monaco"),
        (["Custom Fixed", "Arial"], "Unknown", "Custom Fixed"),
        (["Arial"], "Monospace", "Default UI"),
        ([], "Monospace", "Default UI"),
    ],
)
def test_font_selection_never_resolves_a_missing_family(available, preferred, expected):
    def is_fixed(family):
        assert family in available, "Querying an absent family triggers Qt's alias search"
        return family != "Arial"

    database = SimpleNamespace(
        families=lambda: available,
        systemFont=Mock(return_value=SimpleNamespace(family=lambda: preferred)),
        SystemFont=SimpleNamespace(FixedFont=object()),
        isFixedPitch=Mock(side_effect=is_fixed),
    )
    assert fixed_font_family(database, "Default UI") == expected
    database.systemFont.assert_called_once_with(database.SystemFont.FixedFont)
