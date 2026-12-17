#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Shared gear-overlay artwork for PyCab configuration and standalone tools."""

from pathlib import Path


def tools_icon():
    """Load packaged artwork without importing Qt for command-line-only startup."""
    from PySide6.QtGui import QIcon

    return QIcon(str(Path(__file__).with_name("qml") / "pycab-tools.png"))
