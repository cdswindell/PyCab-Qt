#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Local row-height preferences shared by cab rosters and the LCS module inventory."""

from PySide6.QtCore import QObject, Property, QSettings, Signal, Slot


class RowHeightPreferences(QObject):
    """Remember a roster row size without changing other control sizes."""

    changed = Signal()
    guardChanged = Signal()
    SETTINGS_KEY = "cab/row_height"
    ROW_HEIGHTS = {"small": 76, "large": 132}

    def __init__(self, settings: QSettings | None = None, parent: QObject | None = None):
        super().__init__(parent)
        self._guard = None
        self._settings = settings if settings is not None else QSettings()
        value = self._settings.value(self.SETTINGS_KEY, "small")
        self._preferred_size = value if isinstance(value, str) and value in self.ROW_HEIGHTS else "small"
        if value == "medium":
            self._settings.setValue(self.SETTINGS_KEY, "small")
            self._settings.sync()

    @Property(str, notify=changed)
    def preferredSize(self) -> str:
        return self._preferred_size

    @Property(int, notify=changed)
    def rowHeight(self) -> int:
        return self.ROW_HEIGHTS[self._preferred_size]

    @Property(bool, notify=guardChanged)
    def pending(self) -> bool:
        return self._guard is not None and self._guard.pending

    @Property(str, notify=guardChanged)
    def changeStatus(self) -> str:
        return self._guard.status if self._guard is not None else ""

    def prepare_runtime(self, application) -> None:
        """End the explicit synchronous bootstrap before constructing QML hosts."""
        from .row_size_guard import RowSizeGuard

        if self._guard is not None:
            raise RuntimeError("Row-height runtime was already prepared")
        self._guard = RowSizeGuard(self, application)
        self._guard.stateChanged.connect(self.guardChanged)

    def start_runtime(self, windows) -> None:
        if self._guard is None:
            raise RuntimeError("Row-height runtime has not been prepared")
        self._guard.start(windows)

    @Slot(QObject)
    def registerHost(self, window) -> None:
        if self._guard is not None:
            self._guard.register(window)

    @Slot(str, QObject)
    def requestPreferredSize(self, size: str, window) -> None:
        self._validate_size(size)
        if self._guard is None:
            raise RuntimeError("The row-height selector requires a runtime host")
        self._guard.request(size, window, require_owner=True)

    def close(self) -> None:
        if self._guard is not None:
            self._guard.close()

    @staticmethod
    def _validate_size(size: str) -> None:
        if not isinstance(size, str) or size not in RowHeightPreferences.ROW_HEIGHTS:
            raise ValueError("The row height must be small or large")

    @Slot(str)
    def setPreferredSize(self, size: str) -> None:
        self._validate_size(size)
        if self._guard is not None:
            self._guard.request(size)
        else:
            self._apply_size(size)

    def _apply_size(self, size: str) -> None:
        if size == self._preferred_size:
            return
        self._preferred_size = size
        self._settings.setValue(self.SETTINGS_KEY, size)
        self._settings.sync()
        self.changed.emit()
