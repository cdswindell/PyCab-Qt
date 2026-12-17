#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Widget readiness observes actual paint epochs without accepting desired geometry."""

import os
from pathlib import Path
import subprocess
import sys

import pytest


# Literal Qt API names belong to the isolated child program.
# noinspection SpellCheckingInspection
CHILD = r"""
import sys
from PySide6.QtWidgets import QApplication, QPushButton, QWidget
from tests.ui.widget_readiness import wait_for_widget_layout
app = QApplication([])
mode = sys.argv[1]

class Window(QWidget):
    moving = False
    movements = 0
    def paintEvent(self, event):
        if self.moving:
            self.button.move(1 - self.button.x(), 10)
            self.movements += 1
        super().paintEvent(event)

window = Window()
window.resize(240, 180)
window.button = QPushButton("Current control", window)
window.button.resize(120, 40)
window.button.move(10, 10)
try:
    if mode == "hidden":
        try:
            wait_for_widget_layout(window, timeout=.05)
        except AssertionError as error:
            assert "did not settle" in str(error) and "paints=0" in str(error)
        else:
            raise AssertionError("A hidden window must not be admitted")
    else:
        window.show()
        wait_for_widget_layout(window)
        if mode == "moving":
            window.moving = True
            window.repaint()
            assert window.movements > 0, "The instability producer must actually move the control"
            try:
                wait_for_widget_layout(window, timeout=.05)
            except AssertionError as error:
                assert "did not settle" in str(error)
            else:
                raise AssertionError("A moving current layout must not be admitted")
        elif mode == "wrong":
            window.button.move(window.width() + 20, 10)
            wait_for_widget_layout(window)
            assert not window.rect().contains(window.button.geometry()), (
                "Readiness must return independently of the caller's bounds assertion")
        else:
            assert window.rect().contains(window.button.geometry())
finally:
    window.close()
print("WIDGET_LAYOUT_OK")
"""


@pytest.mark.qt_gui
@pytest.mark.parametrize("mode", ["stable", "wrong", "moving", "hidden"])
def test_widget_layout_readiness_requires_stable_current_paints(tmp_path, mode):
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, "-c", CHILD, mode],
        cwd=tmp_path,
        env=dict(os.environ, PYTHONPATH=str(root), QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "WIDGET_LAYOUT_OK" in result.stdout
