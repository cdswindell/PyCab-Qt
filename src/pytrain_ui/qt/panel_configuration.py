#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Configure side-by-side PyControls panels using named screens."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel, QTabWidget, QVBoxLayout, QWidget

from .configuration_notes import field_with_note, note_label
from .layout_config import PANELS, first_panel, panel_choices


class PanelConfiguration(QWidget):
    """Retain panel drafts while choosing the active panel count and screens."""

    changed = Signal()

    def __init__(self, panels, first_screen="", *, touch_mode=False):
        super().__init__()
        self._touch_mode = touch_mode
        self._saved = [panel_choices(value) for value in panels]
        if len(self._saved) > 4:
            raise ValueError("Choose between 1 and 4 panels")
        self._pages = []
        self._boxes = []
        self._initial = []
        self._orders = []
        self._first_screen = first_panel(first_screen) if first_screen else ""
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        count_row = QHBoxLayout()
        count_row.addWidget(QLabel("Number of panels"))
        self.count_selector = QComboBox()
        self.count_selector.setObjectName("controlsPanelCount")
        for count in range(1, 5):
            self.count_selector.addItem(str(count), count)
        self.count_selector.setCurrentIndex(max(1, len(self._saved)) - 1)
        note = note_label("Panels appear side by side. Choose the screens available in each panel.")
        count_row.addLayout(field_with_note(self.count_selector, note), 1)
        self._layout.addLayout(count_row)
        self.tabs = QTabWidget()
        self.tabs.setObjectName("controlsPanelTabs")
        self._layout.addWidget(self.tabs)
        self.count_selector.currentIndexChanged.connect(self._count_changed)
        self._count_changed()

    def _count_changed(self, *_args):
        count = self.count_selector.currentData()
        while len(self._pages) < count:
            self._add_panel(len(self._pages))
        while self.tabs.count() > count:
            self.tabs.removeTab(self.tabs.count() - 1)
        while self.tabs.count() < count:
            index = self.tabs.count()
            self.tabs.addTab(self._pages[index], f"Panel {index + 1}")
        self.changed.emit()

    def _add_panel(self, index):
        selected = self._saved[index] if index < len(self._saved) else ()
        order = (*selected, *(key for key in PANELS if key not in selected))
        self._orders.append(order)
        group = QWidget()
        group.setObjectName(f"controlsPanel{index + 1}")
        layout = QVBoxLayout(group)
        grid = QGridLayout()
        boxes = {}
        columns = 1 if self._touch_mode else 2
        for position, (key, (label, _accent)) in enumerate(
            sorted(PANELS.items(), key=lambda item: item[1][0].casefold())
        ):
            checkbox = QCheckBox(label)
            checkbox.setObjectName(f"controlsPanel{index + 1}Screen_{key}")
            checkbox.setChecked(key in selected)
            checkbox.toggled.connect(lambda _checked, panel=index: self._choices_changed(panel))
            grid.addWidget(checkbox, position // columns, position % columns)
            boxes[key] = checkbox
        layout.addLayout(grid)
        first_row = QHBoxLayout()
        first_row.addWidget(QLabel("Initially show"))
        first = QComboBox()
        first.setObjectName(f"controlsPanel{index + 1}InitialScreen")
        first_row.addWidget(first)
        layout.addLayout(first_row)
        self._pages.append(group)
        self._boxes.append(boxes)
        self._initial.append(first)
        self._choices_changed(index)
        if index == 0 and self._first_screen:
            selected_index = first.findData(self._first_screen)
            if selected_index >= 0:
                first.setCurrentIndex(selected_index)
        first.currentIndexChanged.connect(lambda _index: self.changed.emit())

    def _choices_changed(self, index):
        first = self._initial[index]
        previous = first.currentData()
        selected = [key for key in self._orders[index] if self._boxes[index][key].isChecked()]
        was_blocked = first.blockSignals(True)
        try:
            first.clear()
            for key in sorted(selected, key=lambda name: PANELS[name][0].casefold()):
                first.addItem(PANELS[key][0], key)
            if selected:
                first.setCurrentIndex(first.findData(previous if previous in selected else selected[0]))
            first.setEnabled(bool(selected))
        finally:
            first.blockSignals(was_blocked)
        self.changed.emit()

    def assignments(self, *, validate=True):
        result = []
        for index in range(self.count_selector.currentData()):
            selected = [key for key in self._orders[index] if self._boxes[index][key].isChecked()]
            if validate and not selected:
                raise ValueError(f"Choose at least one screen for Panel {index + 1}")
            first = self._initial[index].currentData()
            if first in selected:
                selected.remove(first)
                selected.insert(0, first)
            result.append(",".join(selected))
        return tuple(result)

    def initial_screen(self):
        return self._initial[0].currentData() or ""
