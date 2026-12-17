#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Exercise the real configuration widgets without starting networking or hardware."""

import os
from pathlib import Path
import subprocess
import sys

import pytest


# The subprocess isolates QApplication from unit tests that use QCoreApplication.
@pytest.mark.qt_gui
@pytest.mark.qt_smoke
@pytest.mark.parametrize("platform_name", ["darwin", "linux"])
def test_configuration_dialog_captures_directory_and_exposes_operating_modes(
    tmp_path: Path, platform_name: str
) -> None:
    root = Path(__file__).resolve().parents[1]
    # Literal Qt and configuration API field names retain their framework spelling.
    # noinspection SpellCheckingInspection
    program = r"""
from dataclasses import replace
from unittest.mock import patch
import json
from pathlib import Path
import sys
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QLabel, QPushButton
from src.pytrain_ui.qt.configure import ConfigurationDialog
from src.pytrain_ui.launch_config import paths
from tests.ui.widget_readiness import wait_for_widget_layout
app = QApplication([])
directory = Path.cwd()
# A saved profile must not silently select a stale directory or Python environment.
saved = paths()["config"]
saved.write_text(json.dumps({"launch": {"panels": ["power,routes"],
    "working_directory": "/old/directory", "interpreter": "/old/python",
    "connection": "base", "mode": "controls", "use_base": False, "installation": "package"}}))
with patch("src.pytrain_ui.qt.configure.sys.platform", sys.argv[1]):
    dialog = ConfigurationDialog(touch_mode=False)
dialog.show()
wait_for_widget_layout(dialog)
config = dialog.configuration()
assert config.directory == directory
assert "use_base" not in dialog.fields
assert config.use_base is True
assert dialog.output.toPlainText().startswith(
    f"Application: PyControls\nRun as: PyTrain Server (Auto-discover)\nWorking directory: {directory}")
assert f"Working directory: {directory}" in dialog.output.toPlainText()
assert "Cache, logs, history, and the saved profile stay in this directory." in dialog.output.toPlainText()
assert "close this tool and run it from there" in dialog.output.toPlainText()
assert dialog.output.isReadOnly()
assert f"Launcher: {paths()['launcher']}" in dialog.output.toPlainText()
assert not dialog.windowIcon().isNull()
def check_directory_decoration():
    document = dialog.output.document()
    for label in ("Application:", "Run as:", "Working directory:"):
        heading = document.find(label)
        assert heading.charFormat().fontWeight() == QFont.Weight.Bold
        expected_gap = 0 if label == "Application:" else dialog.output.fontMetrics().lineSpacing() / 2
        assert heading.blockFormat().topMargin() == expected_gap
    path = document.find(str(directory))
    assert path.charFormat().fontWeight() < QFont.Weight.Bold
    explanation = document.find("Cache, logs, history, and the saved profile stay in this directory.")
    assert explanation.charFormat().fontItalic()
    assert explanation.charFormat().fontPointSize() == dialog.output.fontInfo().pointSizeF() - 2
    assert explanation.blockFormat().leftMargin() > 0
    assert 0 < explanation.blockFormat().topMargin() <= 2
check_directory_decoration()
assert "Press Preview below to review what will be configured." in dialog.output.toPlainText()
prompt = dialog.output.document().find("Press Preview below")
preview_word = dialog.output.document().find("Preview", prompt.selectionStart())
assert preview_word.charFormat().fontWeight() == QFont.Weight.Bold
installation = dialog.tabs.widget(0)
advanced = dialog.tabs.widget(2)
mode = dialog.fields["mode"]
assert installation.isAncestorOf(mode)
headings = {label.text(): label for label in installation.findChildren(QLabel)
            if label.text() in {"Application", "Connection", "Startup"}}
assert set(headings) == {"Application", "Connection", "Startup"}
assert str(paths()["launcher"]) not in {label.text() for label in installation.findChildren(QLabel)}
assert installation.isAncestorOf(dialog.desktop)
assert installation.isAncestorOf(dialog.autostart)
startup_notes = [label for label in installation.findChildren(QLabel)
    if label is dialog.autostart_status or label.text() in {
        "Use this same script manually or at Linux desktop login.",
        "Press <b>Install launcher</b> to install the script and apply these startup options."}]
assert len(startup_notes) == 3
assert dialog.autostart_status in startup_notes
if sys.argv[1] == "linux":
    assert dialog.autostart_status.text().startswith("Desktop autostart is currently disabled.")
else:
    assert dialog.autostart_status.text() == "Desktop autostart is available on Linux."
startup_notes.sort(key=lambda label: label.y())
assert all(note.font().italic() for note in startup_notes)
for previous, following in zip(startup_notes, startup_notes[1:]):
    assert following.y() - previous.geometry().bottom() - 1 == 3
assert headings["Application"].x() == headings["Connection"].x()
assert all(label.indent() == 0 for label in headings.values())
assert all(label.alignment() & Qt.AlignmentFlag.AlignLeft for label in headings.values())
assert installation.widget().layout().labelForField(mode).text() == "Program"
assert "installation" not in dialog.fields
assert config.installation == "auto" and config.source_install
assert "Execution environment: GitHub source checkout" in dialog.output.toPlainText()
assert f"Python: {sys.executable}" in dialog.output.toPlainText()
assert [mode.itemText(i) for i in range(mode.count())] == ["PyCab", "PyControls"]
assert mode.currentData() == "controls" and config.mode == "controls"
preview_button = next(button for button in dialog.action_buttons if button.text() == "Preview")
assert dialog.test_launcher_button.text() == "Test launcher"
with patch("src.pytrain_ui.qt.configure.running_application", return_value=4321) as running:
    assert dialog.update_test_launcher_state()
    assert not dialog.test_launcher_button.isEnabled()
    assert preview_button.isEnabled()
    assert "PyControls is already running" in dialog.test_launcher_button.toolTip()
    running.assert_called_with("controls")
    with patch.object(dialog.executor, "submit") as submit:
        dialog.perform("Test launcher")
        submit.assert_not_called()
    running.return_value = None
    assert not dialog.update_test_launcher_state()
    assert dialog.test_launcher_button.isEnabled()
    dialog.pending = object()
    dialog.update_test_launcher_state()
    assert not dialog.test_launcher_button.isEnabled()
    dialog.pending = None
    dialog.update_test_launcher_state()
assert mode.isVisible()
assert advanced.isAncestorOf(dialog.fields["interpreter"])
assert not installation.isAncestorOf(dialog.fields["interpreter"])
assert not dialog.fields["interpreter"].isVisible()
dialog.tabs.setCurrentIndex(2)
wait_for_widget_layout(dialog)
assert dialog.fields["interpreter"].isVisible()
assert dialog.interpreter_note.text() == (
    f"Running Python {sys.version.split()[0]}; the active interpreter is the default.")
assert dialog.interpreter_note.font().italic()
assert dialog.interpreter_note.alignment() & Qt.AlignmentFlag.AlignVCenter
assert not dialog.interpreter_note.alignment() & Qt.AlignmentFlag.AlignTop
assert dialog.interpreter_note.isVisible()
interpreter_label = next(label for label in advanced.findChildren(QLabel) if label.text() == "Python interpreter")
interpreter_row, _ = advanced.widget().layout().getWidgetPosition(interpreter_label)
advanced_form = advanced.widget().layout()
interpreter_row_layout = advanced_form.itemAt(interpreter_row, advanced_form.ItemRole.FieldRole).layout()
interpreter_group = interpreter_row_layout.itemAt(0).layout()
assert interpreter_group.spacing() == 1
assert dialog.interpreter_note.x() == dialog.fields["interpreter"].x()
assert 0 <= dialog.interpreter_note.y() - dialog.fields["interpreter"].geometry().bottom() - 1 <= 1
assert dialog.interpreter_note.y() < dialog.fields["scale"].y()
assert any(label.text() == "Run at launch" for label in advanced.findChildren(QLabel))
assert dialog.custom_buttons_note.text() == (
    "Python files only; runs when PyCab launches. Used for GPIO integrations.")
assert dialog.custom_buttons_note.font().italic()
assert dialog.custom_buttons_note.alignment() & Qt.AlignmentFlag.AlignVCenter
assert not dialog.custom_buttons_note.isVisible()
mode.setCurrentIndex(mode.findData("cab"))
assert dialog.custom_buttons_note.isVisible()
wait_for_widget_layout(dialog)
buttons_label = next(label for label in advanced.findChildren(QLabel) if label.text() == "Run at launch")
buttons_row, _ = advanced.widget().layout().getWidgetPosition(buttons_label)
buttons_row_layout = advanced_form.itemAt(buttons_row, advanced_form.ItemRole.FieldRole).layout()
buttons_group = buttons_row_layout.itemAt(0).layout()
assert buttons_group.spacing() == 1
assert dialog.custom_buttons_note.x() == dialog.fields["custom_buttons"].x()
assert 0 <= dialog.custom_buttons_note.y() - dialog.fields["custom_buttons"].geometry().bottom() - 1 <= 1
mode.setCurrentIndex(mode.findData("controls"))
assert not dialog.custom_buttons_note.isVisible()
wait_for_widget_layout(dialog)
echo, debug = dialog.fields["echo"], dialog.fields["debug"]
assert echo.y() < debug.y()
assert not echo.isChecked() and not debug.isEnabled() and not debug.isChecked()
echo.setChecked(True)
assert debug.isEnabled()
debug.setChecked(True)
assert dialog.configuration().debug
assert "-debug" in dialog.configuration().command() and "-echo" in dialog.configuration().command()
echo.setChecked(False)
assert not debug.isEnabled() and not debug.isChecked()
assert "-debug" not in dialog.configuration().command()
assert dialog.environment_label.text() == "Additional Environment Variables"
display_label = dialog.display_fallback_label
display_note = dialog.display_fallback_note
display_field = dialog.fields["display_fallback"]
assert display_label.mapTo(advanced.widget(), display_label.rect().topLeft()).x() == (
    dialog.environment_label.mapTo(advanced.widget(), dialog.environment_label.rect().topLeft()).x())
assert display_note.font().italic() and display_note.indent() > 0
assert display_note.alignment() & Qt.AlignmentFlag.AlignVCenter
assert display_note.y() >= display_field.y() + display_field.height()
assert display_note.x() == display_field.x()
environment_gap = dialog.fields["environment"].y() - (
    dialog.environment_label.y() + dialog.environment_label.height())
assert environment_gap == 1
assert dialog.environment_label.height() == dialog.environment_label.fontMetrics().height()
assert dialog.environment_label.x() == dialog.fields["environment"].x()
assert any(button.text() == "Browse…" for button in advanced.findChildren(QPushButton))
assert dialog.fields["interpreter"].width() > 300
dialog.tabs.setCurrentIndex(0)
mode.setCurrentIndex(mode.findData("cab"))
assert dialog.configuration().mode == "cab"
assert dialog.output.toPlainText().startswith("Application: PyCab\nRun as: PyTrain Server (Auto-discover)\n")
assert dialog.fields["interpreter"].cursorPosition() == 0
assert config.interpreter == sys.executable
assert config.width is None and config.height is None
assert config.tmcc_id is None
scope = dialog.fields["initial_scope"]
assert [scope.itemText(i) for i in range(scope.count())] == ["Accessory", "Engine", "Route", "Switch", "Train"]
for scope_name, maximum in (("engine",9999), ("train",9999), ("switch",99), ("route",99), ("accessory",99)):
    scope.setCurrentIndex(scope.findData(scope_name))
    validator = dialog.fields["tmcc_id"].validator()
    assert validator.bottom() == 1 and validator.top() == maximum
    assert dialog.fields["tmcc_id"].placeholderText() == f"1–{maximum}"
scope.setCurrentIndex(scope.findData("train"))
assert not dialog.fields["tmcc_id"].isEnabled()
startup = dialog.fields["startup_mode"]
assert startup.currentData() == "remember"
startup.setCurrentIndex(startup.findData("target"))
assert dialog.fields["tmcc_id"].isEnabled()
for invalid_id in ("0", "10000"):
    dialog.fields["tmcc_id"].setText(invalid_id)
    assert not dialog.fields["tmcc_id"].hasAcceptableInput()
    try:
        dialog.configuration()
    except ValueError as error:
        assert "1–9999" in str(error)
    else:
        raise AssertionError("An invalid Train ID must be rejected before launcher generation")
dialog.fields["tmcc_id"].setText("41")
assert dialog.configuration().tmcc_id == 41
assert dialog.configuration().initial_scope == "train"
scope.setCurrentIndex(scope.findData("route"))
assert not dialog.fields["tmcc_id"].isEnabled()
dialog.fields["tmcc_id"].setText("not a number")
assert dialog.configuration().tmcc_id is None
scope.setCurrentIndex(scope.findData("engine"))
dialog.fields["tmcc_id"].clear()
startup.setCurrentIndex(startup.findData("roster"))
assert dialog.configuration().tmcc_id is None
assert dialog.fields["mode"].count() == 2
assert [dialog.tabs.tabText(i) for i in range(dialog.tabs.count())] == [
    "Setup", "Options", "Advanced"]
assert "Install launcher" in [button.text() for button in dialog.action_buttons]
connection = dialog.fields["connection"]
assert installation.isAncestorOf(connection)
assert installation.isAncestorOf(dialog.fields["address"])
assert installation.isAncestorOf(dialog.fields["port"])
assert [connection.itemText(i) for i in range(connection.count())] == ["PyTrain Client", "PyTrain Server"]
assert dialog.fields["ser2"].isEnabled()
wait_for_widget_layout(dialog)
assert dialog.discovery_note.font().italic()
assert dialog.discovery_note.indent() > 0
note_gap = dialog.discovery_note.y() - dialog.fields["address"].geometry().bottom() - 1
assert 0 <= note_gap <= 4
setup_keys = ("mode", "connection", "address", "port", "baudrate")
server_offsets = {key: dialog.fields[key].x() for key in setup_keys}
connection.setCurrentIndex(0)
wait_for_widget_layout(dialog)
assert {key: dialog.fields[key].x() for key in setup_keys} == server_offsets
assert dialog.discovery_note.font().italic()
assert dialog.discovery_note.text() == "Leave blank to discover the PyTrain Server."
assert dialog.address_label.text() == "PyTrain Server IP"
assert "Run as: PyTrain Client" in dialog.output.toPlainText()
assert not dialog.fields["ser2"].isEnabled()
assert not dialog.serial_port_label.isEnabled()
assert not dialog.serial_baudrate_label.isEnabled()
assert dialog.configuration().connection_args() == ["-client"]
dialog.fields["address"].setText("192.0.2.1")
assert "Run as: PyTrain Client (192.0.2.1)" in dialog.output.toPlainText()
assert dialog.configuration().connection_args() == ["-server", "192.0.2.1"]
connection.setCurrentIndex(1)
wait_for_widget_layout(dialog)
assert {key: dialog.fields[key].x() for key in setup_keys} == server_offsets
assert dialog.discovery_note.font().italic()
assert dialog.discovery_note.text() == "Leave blank to discover the Base 3."
assert dialog.address_label.text() == "Base 3 IP"
dialog.fields["address"].clear()
assert dialog.configuration().connection_args() == ["-base"]
dialog.fields["ser2"].setChecked(True)
assert dialog.serial_port_label.isEnabled()
assert dialog.serial_baudrate_label.isEnabled()
dialog.fields["ser2"].setChecked(False)
assert not dialog.serial_port_label.isEnabled()
assert not dialog.serial_baudrate_label.isEnabled()
dialog.fields["ser2"].setChecked(True)
assert dialog.fields["address"].isEnabled()
assert dialog.configuration().connection_args() == ["-base", "-ser2", "-port", "/dev/ttyUSB0", "-baudrate", "9600"]
assert "Run as: PyTrain Server (Auto-discover; SER2)" in dialog.output.toPlainText()
dialog.fields["ser2"].setChecked(False)
assert dialog.configuration().connection_args() == ["-base"]
assert "Run as: PyTrain Server (Auto-discover)" in dialog.output.toPlainText()
dialog.fields["ser2"].setChecked(True)
dialog.fields["mode"].setCurrentIndex(1)
dialog.tabs.setCurrentIndex(1)
wait_for_widget_layout(dialog)
cab_keys = ("initial_scope", "startup_mode", "tmcc_id", "row_height")
controls_keys = ("columns", "launch_id", "track_id")
assert dialog.fields["show_tabs"].isVisible()
dialog.fields["show_tabs"].setChecked(False)
assert not dialog.configuration().show_tabs
assert "-hide-tabs" in dialog.configuration().command()
dialog.fields["show_tabs"].setChecked(True)
assert "-show-tabs" in dialog.configuration().command()
shared_keys = ("width", "height")
assert advanced.isAncestorOf(dialog.fields["scale"])
assert dialog.tabs.widget(1).isAncestorOf(dialog.fields["windowed"])
assert not advanced.isAncestorOf(dialog.fields["windowed"])
width_label = dialog.window_dimensions.layout().labelForField(dialog.fields["width"])
height_label = dialog.window_dimensions.layout().labelForField(dialog.fields["height"])
assert 0 < width_label.x() <= 48
assert width_label.x() == height_label.x()
assert dialog.window_dimensions.y() >= dialog.fields["windowed"].y() + dialog.fields["windowed"].height()
for key in controls_keys:
    assert dialog.fields[key].isVisible()
    assert dialog.options_form.labelForField(dialog.fields[key]).isVisible()
for key in cab_keys:
    assert not dialog.fields[key].isVisible()
    field_label = dialog.tmcc_id_label if key == "tmcc_id" else dialog.options_form.labelForField(dialog.fields[key])
    assert not field_label.isVisible()
assert not dialog.cab_options_note.isVisible()
assert dialog.panel_configuration.isVisible()
assert all(dialog.fields[key].isVisible() for key in shared_keys)
controls_panels = dialog.panel_configuration.assignments()
dialog.fields["mode"].setCurrentIndex(0)
wait_for_widget_layout(dialog)
assert all(dialog.fields[key].isVisible() for key in cab_keys)
assert not dialog.fields["show_tabs"].isVisible()
assert dialog.cab_options_note.isVisible()
assert dialog.cab_options_note.font().italic()
assert dialog.cab_options_note.x() == dialog.fields["tmcc_id"].x()
assert 0 <= dialog.cab_options_note.y() - dialog.fields["tmcc_id"].geometry().bottom() - 1 <= 1
assert dialog.display_size_note.font().italic()
assert dialog.autostart_status.font().italic()
assert not dialog.panel_configuration.isVisible()
assert all(dialog.fields[key].isVisible() for key in shared_keys)
assert dialog.fields["scale"].isEnabled()
assert dialog.fields["scale"].text() == "1.0"
dialog.fields["scale"].setText("1.25")
assert dialog.configuration().scale == 1.25
assert "-scale-by" in dialog.configuration().command()
for key in controls_keys:
    assert not dialog.fields[key].isVisible()
    assert not dialog.options_form.labelForField(dialog.fields[key]).isVisible()
startup.setCurrentIndex(startup.findData("target"))
dialog.fields["tmcc_id"].setText("42")
assert dialog.configuration().tmcc_id == 42
dialog.fields["mode"].setCurrentIndex(1)
assert dialog.configuration().tmcc_id is None
assert dialog.fields["tmcc_id"].text() == "42"
assert dialog.panel_configuration.assignments() == controls_panels
dialog.fields["mode"].setCurrentIndex(0)
assert dialog.configuration().tmcc_id == 42
dialog.fields["mode"].setCurrentIndex(1)
assert dialog.fields["panels"].isEnabled()
assert not dialog.fields["tmcc_id"].isEnabled()
dialog.perform("Preview")
check_directory_decoration()
assert "Application: PyControls" in dialog.output.toPlainText()
assert "Run as: PyTrain Server" in dialog.output.toPlainText()
assert "Execution environment: GitHub source checkout" in dialog.output.toPlainText()
assert "\n\nWorking directory:" not in dialog.output.toPlainText()
assert "\n\nExecution environment:" not in dialog.output.toPlainText()
assert "\n\nAutostart:" not in dialog.output.toPlainText()
for label in ("Execution environment:", "Python:", "Autostart:", "Launcher:", "Profile:", "Output:"):
    heading = dialog.output.document().find(label)
    assert heading.charFormat().fontWeight() == QFont.Weight.Bold
    assert heading.blockFormat().topMargin() == dialog.output.fontMetrics().lineSpacing() / 2
assert f"Working directory: {directory}" in dialog.output.toPlainText()
assert "Cache, logs, history" in dialog.output.toPlainText()
assert "cd -- " in dialog.output.toPlainText()
assert "src.pytrain_ui.qt.pycab" in dialog.output.toPlainText()
assert not paths()["launcher"].exists()
source_marker = directory / "src/pytrain_ui/qt/pycab.py"
source_marker.unlink()
dialog.perform("Preview")
assert not dialog.configuration().source_install
assert "Execution environment: Installed Python package" in dialog.output.toPlainText()
assert "src.pytrain_ui.qt.pycab" not in dialog.output.toPlainText()
source_marker.touch()
dialog.perform("Preview")
assert dialog.configuration().source_install
dialog.grab().save(str(directory / "configuration-preview.png"))
dialog.tabs.setCurrentIndex(1)
wait_for_widget_layout(dialog)
dialog.grab().save(str(directory / "options-preview.png"))
dialog.close()
print("CONFIGURATION_DIALOG_OK")
"""
    # A minimal checkout makes installation detection independent of the real user's directory.
    source = tmp_path / "src/pytrain_ui/qt/pycab.py"
    source.parent.mkdir(parents=True)
    source.touch()
    result = subprocess.run(
        [sys.executable, "-c", program, platform_name],
        cwd=tmp_path,
        env=dict(
            os.environ,
            PYTHONPATH=str(root),
            QT_QPA_PLATFORM="offscreen",
            XDG_CONFIG_HOME=str(tmp_path / "config"),
            HOME=str(tmp_path / "home"),
        ),
        text=True,
        capture_output=True,
        check=False,
        timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "CONFIGURATION_DIALOG_OK" in result.stdout


# The child process isolates the real Qt widgets from unit tests using QCoreApplication.
@pytest.mark.qt_gui
def test_pi_touch_configuration_uses_readable_controls_at_portrait_resolution(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    program = """
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from src.pytrain_ui.qt.configure import ConfigurationDialog
from tests.ui.widget_readiness import wait_for_widget_layout
app = QApplication([])
with patch("src.pytrain_ui.qt.configure.sys.platform", "linux"), \
     patch("pytrain.utils.host_info.HostInfo", return_value=SimpleNamespace(is_pi=True)):
    dialog = ConfigurationDialog()
assert dialog.touch_mode
assert dialog.desktop.isChecked()
assert dialog.autostart.isChecked()
assert dialog.desktop.isEnabled() and dialog.autostart.isEnabled()
dialog.resize(720, 1180)
dialog.show()
wait_for_widget_layout(dialog)
assert dialog.width() == 720
assert dialog.font().pixelSize() >= 24
assert dialog.fields["interpreter"].font().pixelSize() >= 24
assert dialog.output.font().pixelSize() >= 24
assert dialog.fields["mode"].isVisible()
assert dialog.fields["mode"].height() >= 64
dialog.tabs.setCurrentIndex(2)
wait_for_widget_layout(dialog)
assert dialog.fields["interpreter"].isVisible()
assert "installation" not in dialog.fields
assert "Execution environment: Installed Python package" in dialog.output.toPlainText()
assert dialog.fields["interpreter"].height() >= 64
dialog.tabs.setCurrentIndex(0)
bar = dialog.tabs.tabBar()
assert bar.tabRect(bar.count()-1).right() < bar.width()
for button in dialog.action_buttons:
    assert button.height() >= 64
    assert button.mapTo(dialog, button.rect().bottomRight()).y() < dialog.height()
assert len({button.y() for button in dialog.action_buttons}) == 2
for index in range(dialog.tabs.count()):
    dialog.tabs.setCurrentIndex(index)
    wait_for_widget_layout(dialog)
    dialog.grab().save(str(Path.cwd() / f"pi-tab-{index}.png"))
dialog.close()
print("TOUCH_CONFIGURATION_OK")
"""
    result = subprocess.run(
        [sys.executable, "-c", program],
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
        timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "TOUCH_CONFIGURATION_OK" in result.stdout


@pytest.mark.qt_gui
@pytest.mark.parametrize("platform_name", ["darwin", "win32", "linux"])
def test_display_mode_radios_are_options_and_full_screen_is_disabled_on_mac_and_windows(
    tmp_path: Path, platform_name: str
) -> None:
    root = Path(__file__).resolve().parents[1]
    # Framework platform names and widget APIs retain their public spelling.
    # noinspection SpellCheckingInspection
    program = r"""
import sys
from unittest.mock import patch
from PySide6.QtWidgets import QApplication, QRadioButton
from src.pytrain_ui.qt import configure
from tests.ui.widget_readiness import wait_for_widget_layout
app = QApplication([])
platform_name = sys.argv[1]
with patch.object(configure.sys, "platform", platform_name):
    dialog = configure.ConfigurationDialog(touch_mode=False)
dialog.show()
wait_for_widget_layout(dialog)
advanced = dialog.tabs.widget(next(i for i in range(dialog.tabs.count()) if dialog.tabs.tabText(i) == "Advanced"))
windowed = dialog.fields["windowed"]
options = dialog.tabs.widget(next(i for i in range(dialog.tabs.count()) if dialog.tabs.tabText(i) == "Options"))
assert options.isAncestorOf(windowed) and not advanced.isAncestorOf(windowed)
assert isinstance(windowed, QRadioButton) and isinstance(dialog.full_screen_radio, QRadioButton)
assert options.isAncestorOf(dialog.full_screen_radio)
assert windowed.text() == "Windowed" and dialog.full_screen_radio.text() == "Full Screen"
forced = platform_name in {"darwin", "win32"}
linux = platform_name == "linux"
setup = dialog.tabs.widget(0)
for checkbox in (dialog.desktop, dialog.autostart):
    assert setup.isAncestorOf(checkbox)
    assert checkbox.isChecked() == linux
    assert checkbox.isEnabled() == linux
for mode in ("cab", "controls"):
    selector = dialog.fields["mode"]
    selector.setCurrentIndex(selector.findData(mode))
    assert windowed.isChecked() == forced
    assert windowed.isEnabled()
    assert dialog.full_screen_radio.isEnabled() != forced
    assert dialog.full_screen_radio.isChecked() != forced
    assert dialog.configuration().windowed == forced
    assert dialog.configuration().full_screen != forced
if not forced:
    windowed.setChecked(True)
    assert dialog.configuration().windowed
    dialog.fields["width"].setText("900")
    assert dialog.configuration().width == 900
    dialog.full_screen_radio.setChecked(True)
    assert not dialog.configuration().windowed
    assert dialog.configuration().full_screen
    assert dialog.configuration().width is None and dialog.configuration().height is None
    assert not dialog.fields["width"].isEnabled() and not dialog.fields["height"].isEnabled()
    assert "-full-screen" in dialog.configuration().command()
    windowed.setChecked(True)
    assert not dialog.full_screen_radio.isChecked()
    assert dialog.fields["width"].isEnabled() and dialog.fields["height"].isEnabled()
    assert dialog.fields["width"].text() == "900"
    assert "-windowed" in dialog.configuration().command()
dialog.close()
print("WINDOWED_SETTING_OK")
"""
    result = subprocess.run(
        [sys.executable, "-c", program, platform_name],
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
        timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "WINDOWED_SETTING_OK" in result.stdout


@pytest.mark.qt_gui
@pytest.mark.parametrize("touch_mode", [False, True])
def test_controls_panel_editor_assigns_screens_and_preserves_hidden_panel_drafts(
    tmp_path: Path, touch_mode: bool
) -> None:
    root = Path(__file__).resolve().parents[1]
    # The isolated native program uses literal Qt and configuration API names.
    # noinspection SpellCheckingInspection
    program = r"""
import json
from pathlib import Path
import sys
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QWidget
from src.pytrain_ui.launch_config import paths
from src.pytrain_ui.qt.configure import ConfigurationDialog
from src.pytrain_ui.qt.panel_configuration import PanelConfiguration
from tests.ui.widget_readiness import wait_for_widget_layout
app = QApplication([])
paths()["config"].write_text(json.dumps({"launch": {"mode": "controls",
    "panels": ["routes,switches", "power,operating"], "first_screen": "Switches"}}))
dialog = ConfigurationDialog(touch_mode=sys.argv[1] == "True")
dialog.resize(720, 1180)
dialog.show()
dialog.tabs.setCurrentIndex(1)
wait_for_widget_layout(dialog)
editor = dialog.panel_configuration
count = editor.count_selector
assert count.currentData() == 2
assert [count.itemData(i) for i in range(count.count())] == [1, 2, 3, 4]
assert editor.tabs.count() == 2
assert [editor.tabs.tabText(i) for i in range(2)] == ["Panel 1", "Panel 2"]
assert editor.assignments() == ("switches,routes", "power,operating")
assert dialog.configuration().first_screen == "switches"
first_group = editor.findChild(QWidget, "controlsPanel1")
captions = [box.text() for box in first_group.findChildren(QCheckBox)]
assert captions == sorted(captions, key=str.casefold)
count.setCurrentIndex(count.findData(3))
try:
    dialog.configuration()
except ValueError as error:
    assert "Panel 3" in str(error)
else:
    raise AssertionError("A visible panel needs at least one screen")
count.setCurrentIndex(count.findData(2))
assert len(dialog.configuration().panels) == 2
count.setCurrentIndex(count.findData(3))
assert editor.tabs.count() == 3
editor.tabs.setCurrentIndex(2)
editor.findChild(QCheckBox, "controlsPanel3Screen_launch").click()
editor.findChild(QCheckBox, "controlsPanel3Screen_routes").click()
first = editor.findChild(QComboBox, "controlsPanel3InitialScreen")
first.setCurrentIndex(first.findData("routes"))
assert editor.assignments()[2] == "routes,launch"
count.setCurrentIndex(count.findData(1))
assert dialog.configuration().panels == ("switches,routes",)
assert editor.tabs.count() == 1
count.setCurrentIndex(count.findData(3))
assert editor.assignments()[2] == "routes,launch"
editor.tabs.setCurrentIndex(1)
second_group = editor.findChild(QWidget, "controlsPanel2")
for checkbox in second_group.findChildren(QCheckBox):
    if checkbox.isChecked(): checkbox.click()
try:
    dialog.configuration()
except ValueError as error:
    assert "Panel 2" in str(error)
else:
    raise AssertionError("An empty panel must not generate a launcher")
editor.findChild(QCheckBox, "controlsPanel2Screen_power").click()
expected = ("switches,routes", "power", "routes,launch")
assert dialog.configuration().panels == expected
mode = dialog.fields["mode"]
mode.setCurrentIndex(mode.findData("cab"))
assert not editor.isVisible()
mode.setCurrentIndex(mode.findData("controls"))
assert editor.isVisible() and editor.assignments() == expected
command = dialog.configuration().command(paths()["buttons"])
assert command.count("-panels") == 3
assert [command[i + 1] for i, word in enumerate(command) if word == "-panels"] == list(expected)
count.setCurrentIndex(count.findData(4))
assert editor.tabs.count() == 4
assert [editor.tabs.tabText(i) for i in range(4)] == [f"Panel {i}" for i in range(1, 5)]
editor.tabs.setCurrentIndex(3)
editor.findChild(QCheckBox, "controlsPanel4Screen_power").click()
expected_four = (*expected, "power")
assert editor.assignments() == expected_four
count.setCurrentIndex(count.findData(1))
assert editor.tabs.count() == 1
count.setCurrentIndex(count.findData(4))
assert editor.tabs.count() == 4 and editor.assignments() == expected_four
assert dialog.configuration().command().count("-panels") == 4
try:
    PanelConfiguration(("routes",) * 5)
except ValueError as error:
    assert "4 panels" in str(error)
else:
    raise AssertionError("The editor must limit configuration to four panels")
# A saved four-panel configuration must reopen with four separate tabs.
larger = PanelConfiguration(("routes",) * 4)
assert larger.count_selector.currentData() == 4
assert len(larger.assignments()) == 4
assert larger.tabs.count() == 4
larger.close()
dialog.close()
print("PANEL_CONFIGURATION_OK")
"""
    result = subprocess.run(
        [sys.executable, "-c", program, str(touch_mode)],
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
    assert "PANEL_CONFIGURATION_OK" in result.stdout


@pytest.mark.qt_gui
def test_display_defaults_follow_device_and_program_without_freezing_automatic_sizing(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    # The isolated program exercises real Qt fields against controlled display geometry.
    # noinspection SpellCheckingInspection
    program = r"""
from types import SimpleNamespace
from unittest.mock import patch
from PySide6.QtCore import QRect, QSize
from PySide6.QtWidgets import QApplication
from src.pytrain_ui.qt import configure
from tests.ui.widget_readiness import wait_for_widget_layout
app = QApplication([])
screen = SimpleNamespace(size=lambda: QSize(1024, 768), availableGeometry=lambda: QRect(0, 0, 1024, 720))
cases = [
    ("darwin", False, False, (720, 1280), (800, 480)),
    ("win32", False, False, (1024, 720), (1024, 720)),
    ("linux", False, False, (1024, 720), (1024, 720)),
    ("linux", True, False, (1024, 720), (1024, 720)),
    ("linux", False, True, (1280, 800), (1024, 720)),
]
for platform_name, pi, deck, cab_size, controls_size in cases:
    with patch.object(configure.sys, "platform", platform_name), \
         patch.object(configure.QApplication, "primaryScreen", return_value=screen), \
         patch("pytrain.utils.host_info.HostInfo", return_value=SimpleNamespace(is_pi=pi)), \
         patch("pytrain.utils.host_info.is_steam_deck", return_value=deck):
        dialog = configure.ConfigurationDialog(touch_mode=False)
        mode = dialog.fields["mode"]
        width, height = dialog.fields["width"], dialog.fields["height"]
        for key, expected in (("cab", cab_size), ("controls", controls_size)):
            mode.setCurrentIndex(mode.findData(key))
            assert (width.placeholderText(), height.placeholderText()) == tuple(map(str, expected))
            assert width.text() == height.text() == ""
            config = dialog.configuration()
            assert config.width is None and config.height is None
            assert "-width" not in config.command() and "-height" not in config.command()
            active_size = expected if platform_name != "linux" else (
                (1280, 800) if deck and key == "cab" else (1024, 768))
            assert f"{active_size[0]} × {active_size[1]}" in dialog.display_size_note.text()
            assert dialog.window_dimensions.layout().labelForField(width).text() == "Width"
            assert dialog.window_dimensions.layout().labelForField(height).text() == "Height"
        dialog.fields["windowed"].setChecked(True)
        width.setText("900")
        mode.setCurrentIndex(mode.findData("cab"))
        assert width.text() == "900"
        assert width.placeholderText() == str(cab_size[0])
        assert dialog.configuration().width == 900 and dialog.configuration().height is None
        width.clear()
        dialog.fields["windowed"].setChecked(True)
        expected = cab_size if deck or platform_name == "darwin" else (1024, 720)
        assert (width.placeholderText(), height.placeholderText()) == tuple(map(str, expected))
        assert dialog.configuration().width is None and dialog.configuration().height is None
        dialog.close()
print("DISPLAY_DEFAULTS_OK")
"""
    result = subprocess.run(
        [sys.executable, "-c", program],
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
    assert "DISPLAY_DEFAULTS_OK" in result.stdout


@pytest.mark.qt_gui
def test_home_launcher_populates_fields_and_keeps_parse_notes_in_preview(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    # Framework names in the isolated native child retain their API spelling.
    # noinspection SpellCheckingInspection
    program = r"""
from pathlib import Path
import shlex
import sys
from PySide6.QtWidgets import QApplication
from src.pytrain_ui.launch_config import paths
from src.pytrain_ui.qt.configure import ConfigurationDialog
home = Path.home()
work = Path.cwd() / "saved runtime"
work.mkdir()
source = work / "src/pytrain_ui/qt/pycab.py"
source.parent.mkdir(parents=True)
source.touch()
gpio = work / "gpio.py"
gpio.write_text("pass")
home.mkdir(parents=True)
locations = paths(home, work)
locations["autostart"].parent.mkdir(parents=True)
locations["autostart"].touch()
locations["launcher"].write_text(
    "cd -- " + shlex.quote(str(work)) + " || exit 1\n"
    + "exec " + shlex.quote(sys.executable)
    + " -m src.pytrain_ui.qt.pycab -layout -panels routes,power -columns 3"
    + " -launch-id 52 -width 920 -height 660 -windowed -scale-by 1.5"
    + " -server 192.0.2.9 -buttons_file gpio.py -echo -debug -unrecognized value\n")
from tests.ui.widget_readiness import wait_for_widget_layout
app = QApplication([])
dialog = ConfigurationDialog(touch_mode=False)
assert dialog.working_directory == work
assert dialog.fields["mode"].currentData() == "controls"
assert dialog.fields["address"].text() == "192.0.2.9"
assert dialog.fields["width"].text() == "920" and dialog.fields["height"].text() == "660"
assert dialog.fields["scale"].text() == "1.5"
assert dialog.fields["columns"].text() == "3" and dialog.fields["launch_id"].text() == "52"
assert dialog.fields["custom_buttons"].text() == str(gpio)
assert dialog.fields["echo"].isChecked() and dialog.fields["debug"].isChecked()
assert dialog.panel_configuration.assignments() == ("routes,power",)
assert dialog.autostart.isChecked() and not dialog.desktop.isChecked()
assert "unrecognized" in dialog.output.toPlainText()
assert str(locations["launcher"]) in dialog.output.toPlainText()
dialog.perform("Preview")
assert "unrecognized" in dialog.output.toPlainText()
assert "Execution environment: GitHub source checkout" in dialog.output.toPlainText()
dialog.close()
print("HOME_LAUNCHER_DEFAULTS_OK")
"""
    result = subprocess.run(
        [sys.executable, "-c", program],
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
    assert "HOME_LAUNCHER_DEFAULTS_OK" in result.stdout
