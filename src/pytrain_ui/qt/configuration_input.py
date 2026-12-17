#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Touch entry for the configuration tool, independent of desktop keyboard services."""

from collections.abc import Callable

from ..launch_config import tmcc_id_range

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
)


class TouchEntryFilter(QObject):
    """Open entry on a completed tap, never merely on focus or a scrolling drag."""

    requested = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.press_position = None
        self.dragged = False

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            self.press_position = event.position()
            self.dragged = False
        elif event.type() == QEvent.Type.MouseMove and self.press_position is not None:
            self.dragged = (
                self.dragged
                or (event.position() - self.press_position).manhattanLength() >= QApplication.startDragDistance()
            )
        elif event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            tapped = (
                self.press_position is not None
                and not self.dragged
                and watched.isEnabled()
                and (event.position() - self.press_position).manhattanLength() < QApplication.startDragDistance()
                and watched.rect().contains(event.position().toPoint())
            )
            self.press_position = None
            if tapped:
                self.requested.emit()
        return False


class TouchInputDialog(QDialog):
    """Edit a draft with a keypad or keyboard; apply only after successful validation."""

    submitted = Signal(str)

    def __init__(self, title: str, value: str, kind: str, validate: Callable[[str], None], parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.kind = kind
        self.validate = validate
        self.uppercase = False
        self.page = "numeric" if kind in {"integer", "decimal", "address"} else "letters"
        screen = self.screen().availableGeometry()
        self.key_height = 42 if screen.height() < 600 else 64
        font_size = 18 if screen.height() < 600 else 24
        self.setStyleSheet(
            f"QWidget {{ font-size: {font_size}px; }}QPushButton, QLineEdit {{ min-height: {self.key_height}px; }}"
        )
        layout = QVBoxLayout(self)
        self.editor = QPlainTextEdit(value) if kind == "multiline" else QLineEdit(value)
        if kind == "multiline":
            self.editor.setFixedHeight(self.key_height * 2)
        else:
            self.editor.setMinimumHeight(self.key_height)
            self.editor.returnPressed.connect(self.submit)
        self.editor.setObjectName("touchInputDraft")
        layout.addWidget(self.editor)
        if kind in {"text", "multiline", "address"}:
            modes = QHBoxLayout()
            for caption, page in (("ABC", "letters"), ("123 / symbols", "symbols")):
                modes.addWidget(self.button(caption, lambda selected=page: self.set_page(selected)))
            if kind == "address":
                modes.addWidget(self.button("IP keypad", lambda: self.set_page("numeric")))
            layout.addLayout(modes)
        self.keyboard = QGridLayout()
        self.keyboard.setSpacing(4)
        layout.addLayout(self.keyboard)
        self.error = QLabel()
        self.error.setObjectName("touchInputError")
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color: #b02020;")
        self.error.hide()
        layout.addWidget(self.error)
        footer = QHBoxLayout()
        for title, callback in (("Cancel", self.reject), ("Clear", self.editor.clear), ("Done", self.submit)):
            footer.addWidget(self.button(title, callback))
        layout.addLayout(footer)
        self.rebuild_keys()
        self.editor.selectAll()
        self.editor.setFocus()
        self.resize(min(680, screen.width() - 24), min(self.sizeHint().height(), screen.height() - 32))
        self.move(screen.center() - self.rect().center())

    def button(self, text, callback):
        button = QPushButton(text)
        button.setObjectName("touchKey-" + text)
        button.setAutoDefault(False)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setMinimumWidth(0)
        button.setFixedHeight(self.key_height)
        button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        button.clicked.connect(lambda _checked=False: callback())
        return button

    def text(self) -> str:
        return self.editor.toPlainText() if self.kind == "multiline" else self.editor.text()

    def insert(self, value):
        if self.kind == "multiline":
            self.editor.insertPlainText(value)
        else:
            self.editor.insert(value)
        self.editor.setFocus()
        self.error.hide()

    def backspace(self):
        if self.kind == "multiline":
            cursor = self.editor.textCursor()
            cursor.deletePreviousChar()
            self.editor.setTextCursor(cursor)
        else:
            self.editor.backspace()
        self.editor.setFocus()

    def set_page(self, page):
        self.page = page
        self.rebuild_keys()

    def shift(self):
        self.uppercase = not self.uppercase
        self.rebuild_keys()

    def rebuild_keys(self):
        while self.keyboard.count():
            widget = self.keyboard.takeAt(0).widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        if self.page == "numeric":
            rows = ["789", "456", "123"]
            for row, values in enumerate(rows):
                for column, value in enumerate(values):
                    self.keyboard.addWidget(
                        self.button(value, lambda character=value: self.insert(character)), row, column
                    )
            left = "." if self.kind in {"decimal", "address"} else "Clear"
            self.keyboard.addWidget(
                self.button(left, lambda: self.insert(".") if left == "." else self.editor.clear()), 3, 0
            )
            self.keyboard.addWidget(self.button("0", lambda: self.insert("0")), 3, 1)
            self.keyboard.addWidget(self.button("Backspace", self.backspace), 3, 2)
            return
        if self.page == "letters":
            rows = ["qwertyuiop", "asdfghjkl", "zxcvbnm"]
        else:
            rows = ["1234567890", "!@#$%^&*()", "-_=+[]{}\\|", ".,:;/'\"?`~"]
        for row, values in enumerate(rows):
            for column, value in enumerate(values):
                value = value.upper() if self.uppercase else value
                self.keyboard.addWidget(self.button(value, lambda character=value: self.insert(character)), row, column)
        last = len(rows)
        self.keyboard.addWidget(self.button("Lowercase" if self.uppercase else "Shift", self.shift), last, 0, 1, 2)
        self.keyboard.addWidget(self.button("Space", lambda: self.insert(" ")), last, 2, 1, 4)
        self.keyboard.addWidget(self.button("Backspace", self.backspace), last, 6, 1, 4)
        if self.kind == "multiline":
            self.keyboard.addWidget(self.button("New line", lambda: self.insert("\n")), last + 1, 0, 1, 10)

    def submit(self):
        value = self.text()
        try:
            self.validate(value)
        except ValueError as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        self.submitted.emit(value)
        self.accept()


def validate_entry(key: str, value: str, *, scope: str = "engine") -> None:
    """Validate individual fields before committing a touch-entry draft."""
    from ipaddress import ip_address
    from math import isfinite
    import os
    from pathlib import Path
    import re

    value = value.strip()
    required = {"columns", "launch_id", "scale", "interpreter", "port", "panels"}
    if not value:
        if key in required:
            raise ValueError("Enter a value before pressing Done.")
        return
    ranges = {
        "tmcc_id": tmcc_id_range(scope),
        "launch_id": (1, 99),
        "track_id": (1, 99),
        "columns": (1, 4),
        "width": (1, None),
        "height": (1, None),
    }
    if key in ranges:
        minimum, maximum = ranges[key]
        try:
            number = int(value)
        except ValueError as exc:
            raise ValueError("Enter a whole number.") from exc
        if number < minimum or maximum is not None and number > maximum:
            raise ValueError(f"Enter {minimum}–{maximum}." if maximum else "Enter a positive whole number.")
    elif key == "scale":
        try:
            number = float(value)
        except ValueError as exc:
            raise ValueError("Enter a positive scale, such as 1.0 or 1.25.") from exc
        if not isfinite(number) or number <= 0:
            raise ValueError("Enter a positive scale, such as 1.0 or 1.25.")
    elif key == "address":
        try:
            ip_address(value)
        except ValueError as exc:
            raise ValueError("Enter a valid IP address, or clear it for discovery.") from exc
    elif key in {"interpreter", "custom_buttons"}:
        if not Path(value).is_absolute() or not Path(value).is_file():
            raise ValueError("Select an existing file using its full path.")
        if key == "interpreter" and not os.access(value, os.X_OK):
            raise ValueError("Select an executable Python interpreter.")
    elif key == "environment":
        for line in value.splitlines():
            if not line.strip():
                continue
            name, separator, _ = line.partition("=")
            if not separator or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name.strip()):
                raise ValueError("Use one NAME=value per line.")
