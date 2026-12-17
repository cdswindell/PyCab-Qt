#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Consistent compact explanatory notes for launcher configuration fields."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout


def note_label(text=""):
    """Use the same italic, indented treatment for every explanatory note."""
    note = QLabel(text)
    note.setWordWrap(True)
    font = note.font()
    font.setItalic(True)
    note.setFont(font)
    # AlignTop also applies QLabel indentation vertically; keep it horizontal only.
    note.setIndent(10)
    note.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    return note


def field_with_note(field, note):
    """Keep the note next to its field, independent of adjacent button heights."""
    group = QVBoxLayout()
    group.setContentsMargins(0, 0, 0, 0)
    group.setSpacing(1)
    group.setAlignment(Qt.AlignmentFlag.AlignTop)
    group.addWidget(field)
    group.addWidget(note)
    return group
