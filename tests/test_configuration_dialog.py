"""Exercise the real configuration widgets without starting networking or hardware."""

import os
from pathlib import Path
import subprocess
import sys

import pytest


# The subprocess isolates QApplication from unit tests that use QCoreApplication.
@pytest.mark.qt_gui
@pytest.mark.qt_smoke
def test_configuration_dialog_captures_directory_and_exposes_operating_modes(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    # Literal Qt and configuration API field names retain their framework spelling.
    # noinspection SpellCheckingInspection
    program = r"""
from dataclasses import replace
import json
from pathlib import Path
import sys
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QLabel, QPushButton
from src.pytrain_ui.qt.configure import ConfigurationDialog
from src.pytrain_ui.launch_config import paths
app = QApplication([])
directory = Path.cwd()
# A saved profile must not silently select a stale directory or Python environment.
saved = paths()["config"]
saved.write_text(json.dumps({"launch": {"panels": ["power,routes"],
    "working_directory": "/old/directory", "interpreter": "/old/python",
    "connection": "base", "mode": "controls", "use_base": False}}))
dialog = ConfigurationDialog()
dialog.show()
app.processEvents()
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
assert headings["Application"].x() == headings["Connection"].x()
assert all(label.indent() == 0 for label in headings.values())
assert all(label.alignment() & Qt.AlignmentFlag.AlignLeft for label in headings.values())
assert installation.widget().layout().labelForField(mode).text() == "Program"
assert advanced.isAncestorOf(dialog.fields["installation"])
assert not installation.isAncestorOf(dialog.fields["installation"])
assert advanced.widget().layout().labelForField(dialog.fields["installation"]).text() == "Launch from"
assert dialog.fields["installation"].currentData() == "auto"
assert [mode.itemText(i) for i in range(mode.count())] == ["PyCab", "PyControls"]
assert mode.currentData() == "controls" and config.mode == "controls"
assert mode.isVisible()
assert advanced.isAncestorOf(dialog.fields["interpreter"])
assert not installation.isAncestorOf(dialog.fields["interpreter"])
assert not dialog.fields["interpreter"].isVisible()
dialog.tabs.setCurrentIndex(2)
app.processEvents()
assert dialog.fields["interpreter"].isVisible()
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
scope.setCurrentIndex(scope.findData("train"))
assert not dialog.fields["tmcc_id"].isEnabled()
startup = dialog.fields["startup_mode"]
assert startup.currentData() == "remember"
startup.setCurrentIndex(startup.findData("target"))
assert dialog.fields["tmcc_id"].isEnabled()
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
app.processEvents()
assert dialog.discovery_note.font().italic()
assert dialog.discovery_note.indent() > 0
note_gap = dialog.discovery_note.y() - dialog.fields["address"].geometry().bottom() - 1
assert 0 <= note_gap <= 4
setup_keys = ("mode", "connection", "address", "port", "baudrate")
server_offsets = {key: dialog.fields[key].x() for key in setup_keys}
connection.setCurrentIndex(0)
app.processEvents()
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
app.processEvents()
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
app.processEvents()
cab_keys = ("initial_scope", "startup_mode", "tmcc_id", "row_height")
controls_keys = ("columns", "launch_id", "track_id")
shared_keys = ("width", "height", "scale")
assert advanced.isAncestorOf(dialog.fields["windowed"])
for key in controls_keys:
    assert dialog.fields[key].isVisible()
    assert dialog.options_form.labelForField(dialog.fields[key]).isVisible()
for key in cab_keys:
    assert not dialog.fields[key].isVisible()
    assert not dialog.options_form.labelForField(dialog.fields[key]).isVisible()
assert not dialog.cab_options_note.isVisible()
assert dialog.panel_configuration.isVisible()
assert all(dialog.fields[key].isVisible() for key in shared_keys)
controls_panels = dialog.panel_configuration.assignments()
dialog.fields["mode"].setCurrentIndex(0)
app.processEvents()
assert all(dialog.fields[key].isVisible() for key in cab_keys)
assert dialog.cab_options_note.isVisible()
assert not dialog.panel_configuration.isVisible()
assert all(dialog.fields[key].isVisible() and dialog.fields[key].isEnabled() for key in shared_keys)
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
assert "Launch from: GitHub source checkout" in dialog.output.toPlainText()
assert "\n\nWorking directory:" not in dialog.output.toPlainText()
assert "\n\nLaunch from:" not in dialog.output.toPlainText()
assert "\n\nAutostart:" not in dialog.output.toPlainText()
for label in ("Launch from:", "Python:", "Autostart:", "Launcher:", "Profile:", "Output:"):
    heading = dialog.output.document().find(label)
    assert heading.charFormat().fontWeight() == QFont.Weight.Bold
    assert heading.blockFormat().topMargin() == dialog.output.fontMetrics().lineSpacing() / 2
assert f"Working directory: {directory}" in dialog.output.toPlainText()
assert "Cache, logs, history" in dialog.output.toPlainText()
assert "cd -- " in dialog.output.toPlainText()
assert "src.pytrain_ui.qt.pycab" in dialog.output.toPlainText()
assert not paths()["launcher"].exists()
dialog.grab().save(str(directory / "configuration-preview.png"))
dialog.tabs.setCurrentIndex(1)
app.processEvents()
dialog.grab().save(str(directory / "options-preview.png"))
dialog.close()
print("CONFIGURATION_DIALOG_OK")
"""
    # A minimal checkout makes installation detection independent of the real user's directory.
    source = tmp_path / "src/pytrain_ui/qt/pycab.py"
    source.parent.mkdir(parents=True)
    source.touch()
    result = subprocess.run(
        [sys.executable, "-c", program],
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
app.processEvents()
assert dialog.width() == 720
assert dialog.font().pixelSize() >= 24
assert dialog.fields["interpreter"].font().pixelSize() >= 24
assert dialog.output.font().pixelSize() >= 24
assert dialog.fields["mode"].isVisible()
assert dialog.fields["mode"].height() >= 64
dialog.tabs.setCurrentIndex(2)
app.processEvents()
assert dialog.fields["interpreter"].isVisible()
assert dialog.fields["installation"].isVisible()
assert dialog.fields["installation"].height() >= 64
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
    app.processEvents()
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
def test_windowed_setting_is_advanced_and_forced_only_on_mac_and_windows(tmp_path: Path, platform_name: str) -> None:
    root = Path(__file__).resolve().parents[1]
    # Framework platform names and widget APIs retain their public spelling.
    # noinspection SpellCheckingInspection
    program = r"""
import sys
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from src.pytrain_ui.qt import configure
app = QApplication([])
platform_name = sys.argv[1]
with patch.object(configure.sys, "platform", platform_name):
    dialog = configure.ConfigurationDialog(touch_mode=False)
dialog.show()
app.processEvents()
advanced = dialog.tabs.widget(next(i for i in range(dialog.tabs.count()) if dialog.tabs.tabText(i) == "Advanced"))
windowed = dialog.fields["windowed"]
assert advanced.isAncestorOf(windowed)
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
    assert windowed.isEnabled() != forced
    assert dialog.configuration().windowed == forced
if not forced:
    windowed.setChecked(True)
    assert dialog.configuration().windowed
    windowed.setChecked(False)
    assert not dialog.configuration().windowed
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
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QGroupBox
from src.pytrain_ui.launch_config import paths
from src.pytrain_ui.qt.configure import ConfigurationDialog
from src.pytrain_ui.qt.panel_configuration import PanelConfiguration
app = QApplication([])
paths()["config"].write_text(json.dumps({"launch": {"mode": "controls",
    "panels": ["routes,switches", "power,operating"], "first_screen": "Switches"}}))
dialog = ConfigurationDialog(touch_mode=sys.argv[1] == "True")
dialog.resize(720, 1180)
dialog.show()
dialog.tabs.setCurrentIndex(1)
app.processEvents()
editor = dialog.panel_configuration
count = editor.count_selector
assert count.currentData() == 2
assert editor.assignments() == ("switches,routes", "power,operating")
assert dialog.configuration().first_screen == "switches"
first_group = editor.findChild(QGroupBox, "controlsPanel1")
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
editor.findChild(QCheckBox, "controlsPanel3Screen_launch").click()
editor.findChild(QCheckBox, "controlsPanel3Screen_routes").click()
first = editor.findChild(QComboBox, "controlsPanel3InitialScreen")
first.setCurrentIndex(first.findData("routes"))
assert editor.assignments()[2] == "routes,launch"
count.setCurrentIndex(count.findData(1))
assert dialog.configuration().panels == ("switches,routes",)
count.setCurrentIndex(count.findData(3))
assert editor.assignments()[2] == "routes,launch"
second_group = editor.findChild(QGroupBox, "controlsPanel2")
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
# Existing valid profiles with more panels must remain loadable.
larger = PanelConfiguration(("routes",) * 4)
assert larger.count_selector.currentData() == 4
assert len(larger.assignments()) == 4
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
