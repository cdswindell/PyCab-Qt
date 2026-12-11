"""Exercise the real configuration widgets without starting networking or hardware."""

import os
from pathlib import Path
import subprocess
import sys


# The subprocess isolates QApplication from unit tests that use QCoreApplication.
def test_configuration_dialog_captures_directory_and_exposes_operating_modes(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    program = """
from dataclasses import replace
import json
from pathlib import Path
import sys
from PySide6.QtWidgets import QApplication
from src.pytrain_ui.qt.configure import ConfigurationDialog
from src.pytrain_ui.launch_config import paths
app = QApplication([])
directory = Path.cwd()
# A saved profile must not silently select a stale directory or Python environment.
saved = paths()["config"]
saved.write_text(json.dumps({"launch": {"panels": ["power,routes"],
    "working_directory": "/old/directory", "interpreter": "/old/python", "connection": "base"}}))
dialog = ConfigurationDialog()
dialog.show()
app.processEvents()
config = dialog.configuration()
assert config.directory == directory
assert dialog.directory_label.text() == str(directory)
assert dialog.directory_label.wordWrap()
assert dialog.fields["interpreter"].width() > 300
assert dialog.fields["interpreter"].cursorPosition() == 0
assert config.interpreter == sys.executable
assert config.width is None and config.height is None
assert config.tmcc_id is None
scope = dialog.fields["initial_scope"]
assert [scope.itemText(i) for i in range(scope.count())] == ["Route", "Accessory", "Switch", "Engine", "Train"]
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
    "Installation", "Connection", "Interface", "Startup", "Advanced"]
assert "Install launcher" in [button.text() for button in dialog.action_buttons]
connection = dialog.fields["connection"]
assert [connection.itemText(i) for i in range(connection.count())] == ["PyTrain Client", "PyTrain Server"]
assert dialog.fields["ser2"].isEnabled()
connection.setCurrentIndex(0)
assert not dialog.fields["ser2"].isEnabled()
assert dialog.configuration().connection_args() == ["-client"]
dialog.fields["address"].setText("192.0.2.1")
assert dialog.configuration().connection_args() == ["-server", "192.0.2.1"]
connection.setCurrentIndex(1)
dialog.fields["address"].clear()
assert dialog.configuration().connection_args() == ["-base"]
dialog.fields["ser2"].setChecked(True)
dialog.fields["use_base"].setChecked(False)
assert not dialog.fields["address"].isEnabled()
assert dialog.configuration().connection_args()[0] == "-ser2"
dialog.fields["mode"].setCurrentIndex(1)
assert dialog.fields["panels"].isEnabled()
assert not dialog.fields["tmcc_id"].isEnabled()
dialog.fields["use_base"].setChecked(True)
dialog.perform("Preview")
assert "cd -- " in dialog.output.toPlainText()
assert "src.pytrain_ui.qt.pycab" in dialog.output.toPlainText()
assert not paths()["launcher"].exists()
dialog.grab().save(str(directory / "configuration-preview.png"))
dialog.tabs.setCurrentIndex(2)
app.processEvents()
dialog.grab().save(str(directory / "interface-preview.png"))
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
dialog.resize(720, 1180)
dialog.show()
app.processEvents()
assert dialog.width() == 720
assert dialog.font().pixelSize() >= 24
assert dialog.fields["interpreter"].font().pixelSize() >= 24
assert dialog.directory_label.font().pixelSize() >= 24
assert dialog.fields["interpreter"].height() >= 64
assert dialog.fields["installation"].height() >= 64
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


def test_install_launcher_reports_enabled_and_disabled_autostart(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    program = """
from pathlib import Path
from time import sleep
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from src.pytrain_ui.qt import configure
from src.pytrain_ui.launch_config import paths
app = QApplication([])
with patch("src.pytrain_ui.qt.configure.sys.platform", "linux"), \\
     patch("src.pytrain_ui.qt.configure.check_environment", return_value="3.13"):
    dialog = configure.ConfigurationDialog(touch_mode=False)
    dialog.show()
    app.processEvents()
    assert "DISABLED" in dialog.autostart_status.text()
    dialog.autostart.setChecked(True)
    assert "currently disabled" in dialog.autostart_status.text()
    assert "Install launcher" in dialog.autostart_status.text()
    for enabled in (True, False):
        dialog.autostart.setChecked(enabled)
        dialog.perform("Install launcher")
        for attempt in range(100):
            app.processEvents()
            if dialog.pending is None:
                break
            sleep(.01)
        assert dialog.pending is None
        assert paths()["launcher"].is_file()
        assert paths()["autostart"].is_file() is enabled
        expected = "ENABLED" if enabled else "DISABLED"
        assert expected in dialog.autostart_status.text()
        assert expected in dialog.output.toPlainText()
        assert "Launcher installed." in dialog.output.toPlainText()
    dialog.close()
print("INSTALL_FEEDBACK_OK")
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
            XDG_DATA_HOME=str(tmp_path / "data"),
        ),
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "INSTALL_FEEDBACK_OK" in result.stdout
