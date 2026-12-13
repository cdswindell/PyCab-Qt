"""Touch entry applies validated drafts and leaves fields unchanged when canceled."""

import os
from pathlib import Path
import subprocess
import sys

import pytest

from pytrain_ui.qt.configuration_input import validate_entry


@pytest.mark.parametrize(
    "key,value",
    [
        ("tmcc_id", ""),
        ("tmcc_id", "9999"),
        ("track_id", "99"),
        ("width", "1280"),
        ("scale", "1.25"),
        ("address", "192.0.2.10"),
        ("address", "2001:db8::1"),
        ("environment", "NAME=value\nOTHER=two words"),
    ],
)
def test_touch_entry_accepts_valid_values(key, value):
    validate_entry(key, value)


@pytest.mark.parametrize(
    "key,value",
    [
        ("tmcc_id", "10000"),
        ("track_id", "100"),
        ("width", "0"),
        ("columns", "5"),
        ("scale", "nan"),
        ("scale", "0"),
        ("address", "192.0.2.999"),
        ("environment", "BAD NAME=value"),
    ],
)
def test_touch_entry_rejects_invalid_values(key, value):
    with pytest.raises(ValueError):
        validate_entry(key, value)


# The embedded program uses real Qt input and widget API spellings.
# noinspection SpellCheckingInspection
@pytest.mark.qt_gui
def test_touch_fields_open_keypads_and_keyboards_without_a_desktop_input_service(tmp_path: Path):
    root = Path(__file__).resolve().parents[1]
    program = r"""
from pathlib import Path
from PySide6.QtCore import Qt, QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton
from src.pytrain_ui.qt.configure import ConfigurationDialog
app = QApplication([])
dialog = ConfigurationDialog(touch_mode=True)
dialog.resize(720,1180)
dialog.show()
dialog.tabs.setCurrentIndex(1)
startup = dialog.fields["startup_mode"]
startup.setCurrentIndex(startup.findData("target"))
app.processEvents()
def tap(widget):
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton)
    app.processEvents()
def key(caption):
    button = dialog.touch_input.findChild(QPushButton, "touchKey-"+caption)
    assert button is not None and button.isVisible(), caption
    tap(button)
target = dialog.fields["tmcc_id"]
target.setText("12")
tap(target)
assert dialog.touch_input is not None
assert dialog.touch_input.kind == "integer"
assert dialog.touch_input.width() <= 720
key("Clear")
key("3")
key("7")
dialog.touch_input.grab().save(str(Path.cwd()/"tmcc-keypad.png"))
key("Done")
assert target.text() == "37"
assert dialog.touch_input is None
tap(target)
key("Clear")
key("Done")
assert dialog.touch_input is not None
assert dialog.touch_input.error.isVisible()
for character in "99999": key(character)
key("Done")
assert dialog.touch_input is not None
assert dialog.touch_input.error.isVisible()
assert target.text() == "37"
key("Cancel")
assert target.text() == "37"
tap(dialog.fields["windowed"])
width = dialog.fields["width"]
assert width.text() == "" and width.placeholderText().isdigit()
tap(width)
assert dialog.touch_input.editor.text() == width.placeholderText()
key("Cancel")
assert width.text() == ""
touch = QTest.createTouchDevice()
point = target.rect().center()
QTest.touchEvent(target, touch).press(0, point, target).commit()
QTest.touchEvent(target, touch).release(0, point, target).commit()
app.processEvents()
assert dialog.touch_input is not None, "A touchscreen tap must open the keypad"
key("Cancel")
# A drag across the field must not be mistaken for an edit tap.
QTest.mousePress(target,Qt.MouseButton.LeftButton,pos=QPoint(10,10))
QTest.mouseMove(target,QPoint(100,10))
QTest.mouseRelease(target,Qt.MouseButton.LeftButton,pos=QPoint(100,10))
app.processEvents()
assert dialog.touch_input is None
dialog.tabs.setCurrentIndex(0)
app.processEvents()
tap(dialog.fields["address"])
assert dialog.touch_input.kind == "address"
key("Clear")
for character in "192.0.2.10": key(character)
key("Done")
assert dialog.fields["address"].text() == "192.0.2.10"
dialog.tabs.setCurrentIndex(2)
app.processEvents()
tap(dialog.fields["display_fallback"])
assert dialog.touch_input.kind == "text"
key("Clear")
key("a")
key("Shift")
key("B")
key("123 / symbols")
key("/")
key("1")
dialog.touch_input.grab().save(str(Path.cwd()/"text-keyboard.png"))
key("Done")
assert dialog.fields["display_fallback"].text() == "aB/1"
dialog.close()
print("TOUCH_ENTRY_OK")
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
    assert "TOUCH_ENTRY_OK" in result.stdout
