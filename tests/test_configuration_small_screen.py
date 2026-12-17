#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Check launcher setup geometry and interaction on short and portrait Pi displays."""

import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.qt_gui
@pytest.mark.parametrize(
    "width,height",
    [pytest.param(800, 430, marks=pytest.mark.qt_smoke), (1024, 540), (720, 1180)],
)
def test_touch_configuration_keeps_settings_and_actions_accessible(tmp_path: Path, width: int, height: int) -> None:
    root = Path(__file__).resolve().parents[1]
    # Use literal framework API names in the isolated native Qt program.
    # noinspection SpellCheckingInspection
    program = r"""
import sys
from types import SimpleNamespace
from unittest.mock import Mock, patch
from PySide6.QtCore import QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from src.pytrain_ui.qt.configure import ConfigurationDialog
from tests.ui.widget_readiness import wait_for_widget_layout
app = QApplication([])
width, height = map(int, sys.argv[1:])
compact = height < 600
geometry = QRect(0, 0, width, height)
screen = SimpleNamespace(availableGeometry=Mock(return_value=geometry), size=Mock(return_value=geometry.size()))
# These are Pi display contracts even when the native test runs on macOS.
# Replace only this module binding; never mutate the process-wide sys.platform.
with patch("src.pytrain_ui.qt.configure.QApplication.primaryScreen", return_value=screen), \
     patch("src.pytrain_ui.qt.app.sys", SimpleNamespace(platform="linux")):
    dialog = ConfigurationDialog(touch_mode=True)
    dialog.full_screen_radio.setChecked(True)  # Pi fullscreen default, independent of the test host.
assert screen.size.call_count > 0, "Pi fullscreen defaults must use the real QScreen.size contract"
dialog.show()
wait_for_widget_layout(dialog)
assert dialog.size().width() == width
assert dialog.size().height() == height
assert dialog.compact_screen == compact
assert dialog.preview_toggle.isVisible() == compact
assert dialog.output.isVisible() != compact
assert dialog.font().pixelSize() == (18 if compact else 24)
assert dialog.tabs.height() >= (height * 0.65 if compact else height * 0.4)
assert len({button.y() for button in dialog.action_buttons}) == (1 if compact else 2)
for button in dialog.action_buttons:
    assert button.isVisible() and button.height() >= (44 if compact else 64)
    top_left = button.mapTo(dialog, button.rect().topLeft())
    bottom_right = button.mapTo(dialog, button.rect().bottomRight())
    assert dialog.rect().contains(top_left) and dialog.rect().contains(bottom_right)
for first, second in zip(dialog.action_buttons, dialog.action_buttons[1:]):
    assert not first.geometry().intersects(second.geometry())
for index, names in ((0, ("mode", "address")), (1, ("row_height",)),
                     (2, ("interpreter", "scale", "echo", "environment"))):
    dialog.tabs.setCurrentIndex(index)
    wait_for_widget_layout(dialog)
    scroll = dialog.tabs.widget(index)
    assert scroll.horizontalScrollBar().maximum() == 0
    for name in names:
        field = dialog.fields[name]
        scroll.ensureWidgetVisible(field)
        wait_for_widget_layout(dialog)
        center = field.mapTo(scroll.viewport(), field.rect().center())
        assert field.isVisible() and scroll.viewport().rect().contains(center), name
if compact:
    original_height = dialog.tabs.height()
    QTest.mouseClick(dialog.preview_toggle, Qt.MouseButton.LeftButton)
    wait_for_widget_layout(dialog)
    assert dialog.output.isVisible() and dialog.preview_toggle.isChecked()
    assert dialog.tabs.height() < original_height
    QTest.mouseClick(dialog.preview_toggle, Qt.MouseButton.LeftButton)
    wait_for_widget_layout(dialog)
    assert not dialog.output.isVisible()
    assert dialog.tabs.height() == original_height
    preview_button = next(button for button in dialog.action_buttons if button.text() == "Preview")
    QTest.mouseClick(preview_button, Qt.MouseButton.LeftButton)
    wait_for_widget_layout(dialog)
    assert dialog.output.isVisible() and dialog.preview_toggle.isChecked()
    assert "#!/bin/sh" in dialog.output.toPlainText()
    assert dialog.output.height() <= 96
    assert dialog.tabs.height() >= 120
    assert dialog.height() == height
    for button in dialog.action_buttons:
        assert dialog.rect().contains(button.mapTo(dialog, button.rect().bottomRight()))
dialog.close()
print("SCREEN_CONFIGURATION_OK")
"""
    result = subprocess.run(
        [sys.executable, "-c", program, str(width), str(height)],
        cwd=tmp_path,
        env=dict(
            os.environ,
            PYTHONPATH=str(root),
            QT_QPA_PLATFORM="offscreen",
            HOME=str(tmp_path / "home"),
            XDG_CONFIG_HOME=str(tmp_path / "config"),
        ),
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "SCREEN_CONFIGURATION_OK" in result.stdout
