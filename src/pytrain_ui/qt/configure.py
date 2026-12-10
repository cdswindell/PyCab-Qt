"""Graphical connection, layout, and Raspberry Pi autostart configuration."""

import json
import sys

from ..launch_config import LaunchConfig, install, paths, preview, remove, start


def main() -> int:
    from PySide6.QtWidgets import (
        QApplication,
        QCheckBox,
        QComboBox,
        QDialog,
        QFormLayout,
        QHBoxLayout,
        QLineEdit,
        QMessageBox,
        QPlainTextEdit,
        QScrollArea,
        QWidget,
        QPushButton,
        QVBoxLayout,
    )

    app = QApplication.instance() or QApplication(sys.argv)
    dialog = QDialog()
    dialog.setWindowTitle("Configure PyCab-Qt")
    layout = QVBoxLayout(dialog)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    form_widget = QWidget()
    form = QFormLayout(form_widget)
    scroll.setWidget(form_widget)
    layout.addWidget(scroll)
    fields = {}
    defaults = LaunchConfig()
    saved = paths()["config"]
    if saved.is_file():
        try:
            values = json.loads(saved.read_text())["launch"]
            values["panels"] = tuple(values["panels"])
            defaults = LaunchConfig(**values)
        except (OSError, ValueError, KeyError, TypeError):
            pass
    combos = {
        "mode": ["cab", "deck", "controls"],
        "connection": ["discover", "server", "base"],
        "row_height": ["small", "large"],
    }
    labels = {
        "mode": "Interface",
        "connection": "Connection",
        "address": "Server / Base3 address",
        "tmcc_id": "Initial engine/train address",
        "train": "Start on Train",
        "width": "Width",
        "height": "Height",
        "windowed": "Windowed",
        "panels": "Panes (separate with ;)",
        "first_screen": "First controls panel",
        "scale": "Control scale",
        "columns": "Tile columns",
        "launch_id": "Launch Pad address",
        "track_id": "Track address (optional)",
        "row_height": "Roster row height",
        "profile": "Controller profile path",
        "buttons": "Generate buttons.py launch",
        "interpreter": "Python interpreter",
    }
    for key, label in labels.items():
        value = getattr(defaults, key)
        if key in combos:
            widget = QComboBox()
            widget.addItems(combos[key])
            widget.setCurrentText(str(value))
        elif isinstance(value, bool):
            widget = QCheckBox()
            widget.setChecked(value)
        else:
            text = ";".join(value) if key == "panels" else "" if value is None else str(value)
            widget = QLineEdit(text)
        fields[key] = widget
        form.addRow(label, widget)
    desktop = QCheckBox("Install desktop shortcut")
    desktop.setChecked(True)
    autostart = QCheckBox("Launch automatically at desktop login")
    autostart.setChecked(paths()["autostart"].is_file())
    layout.addWidget(desktop)
    layout.addWidget(autostart)
    output = QPlainTextEdit()
    output.setReadOnly(True)
    output.setMaximumHeight(100)
    layout.addWidget(output)
    actions = QHBoxLayout()
    layout.addLayout(actions)

    def configuration():
        values = {}
        for key, widget in fields.items():
            if key in combos:
                value = widget.currentText()
            elif isinstance(widget, QCheckBox):
                value = widget.isChecked()
            else:
                value = widget.text().strip()
                if key in {"tmcc_id", "width", "height", "columns", "launch_id"}:
                    value = int(value)
                elif key == "track_id":
                    value = int(value) if value else None
                elif key == "scale":
                    value = float(value)
                elif key == "panels":
                    value = tuple(pane.strip() for pane in value.split(";") if pane.strip())
            values[key] = value
        return LaunchConfig(**values)

    def perform(action):
        try:
            if action == "Preview":
                output.setPlainText(preview(configuration()))
            elif action == "Install":
                install(configuration(), desktop=desktop.isChecked(), autostart=autostart.isChecked())
                output.setPlainText("Installed. Existing tool-owned files were backed up.")
            elif action == "Remove":
                remove()
                output.setPlainText("Removed generated files. Backups were retained.")
            elif action == "Start":
                start()
                output.setPlainText("Started the installed launcher.")
        except (OSError, ValueError, TypeError) as exc:
            QMessageBox.warning(dialog, "Configuration", str(exc))

    for title in ("Preview", "Install", "Remove", "Start"):
        button = QPushButton(title)
        button.clicked.connect(lambda _checked=False, action=title: perform(action))
        actions.addWidget(button)
    screen = app.primaryScreen().availableGeometry()
    dialog.resize(min(650, screen.width()), min(800, screen.height()))
    dialog.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
