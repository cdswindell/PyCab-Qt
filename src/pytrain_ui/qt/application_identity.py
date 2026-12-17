#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Program display names without changing the existing Qt settings namespace."""


def application_display_name(*, layout=False, standalone_panel=None):
    if layout:
        return "PyControls"
    return {"routes": "PyRoutes", "lcs": "PyLCS"}.get(standalone_panel, "PyCab")
