#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Each GUI retains its program-specific Qt display name."""

import pytest

from pytrain_ui.qt import application_identity as module


@pytest.mark.parametrize(
    "layout,panel,expected",
    [(False, None, "PyCab"), (True, None, "PyControls"), (False, "routes", "PyRoutes"), (False, "lcs", "PyLCS")],
)
def test_each_program_has_its_own_display_name(layout, panel, expected):
    assert module.application_display_name(layout=layout, standalone_panel=panel) == expected
