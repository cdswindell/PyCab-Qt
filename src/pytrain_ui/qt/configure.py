"""Configure source or PyPI launches using the current directory and Python environment."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import signal
import sys
from threading import Event

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QFont, QTextCharFormat
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QScroller,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .app_icon import tools_icon
from .configuration_input import TouchEntryFilter, TouchInputDialog, validate_entry
from .panel_configuration import PanelConfiguration
from ..launch_config import (
    LaunchConfig,
    check_environment,
    install,
    load_configuration,
    paths,
    preview,
    remove,
    test_launch,
)


class ConfigurationDialog(QDialog):
    """Edit one launch profile without changing the directory that owns runtime files."""

    def __init__(self, *, touch_mode: bool | None = None):
        super().__init__()
        if touch_mode is None:
            if sys.platform.startswith("linux"):
                from pytrain.utils.host_info import HostInfo

                touch_mode = HostInfo().is_pi
            else:
                touch_mode = False
        self.touch_mode = touch_mode
        if self.touch_mode:
            font = self.font()
            font.setPixelSize(max(24, font.pixelSize()))
            self.setFont(font)
            self.setStyleSheet(
                f"QWidget {{ font-size: {font.pixelSize()}px; }}"
                "QLineEdit, QComboBox, QPushButton { min-height: 64px; }"
                "QCheckBox { min-height: 56px; spacing: 12px; }"
                "QCheckBox::indicator { width: 32px; height: 32px; }"
                "QTabBar::tab { min-height: 60px; padding: 0 8px; }"
                "QScrollBar:vertical { width: 28px; }"
                "QScrollBar::handle:vertical { min-height: 64px; }"
                "QComboBox QAbstractItemView::item { min-height: 56px; }"
            )
        self.setWindowTitle("Configure PyCab-Qt")
        self.setWindowIcon(tools_icon())
        self.working_directory = Path.cwd()
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.pending = None
        self.cancel_check = Event()
        self.processes = []
        self.fields = {}
        self.input_filters = []
        self.touch_input = None
        self.action_buttons = []
        defaults = LaunchConfig()
        self.load_warning = ""
        try:
            defaults = load_configuration(self.working_directory)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self.load_warning = f"Could not load the saved profile: {exc}"
        self.defaults = defaults
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        installation = self.add_tab("Setup")
        application_heading = QLabel("Application")
        application_heading.setStyleSheet("font-weight: bold;")
        application_heading.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        application_heading.setIndent(0)
        installation.addRow(application_heading)
        self.add_choice(
            installation,
            "mode",
            "Program",
            [("PyCab", "cab"), ("PyControls", "controls")],
            "controls" if defaults.mode == "controls" else "cab",
        )
        connection_heading = QLabel("Connection")
        connection_heading.setStyleSheet("font-weight: bold; margin-top: 12px;")
        connection_heading.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        connection_heading.setIndent(0)
        installation.addRow(connection_heading)
        connection = installation
        self.add_choice(
            connection,
            "connection",
            "Run As",
            [("PyTrain Client", "client"), ("PyTrain Server", "base")],
            "base" if defaults.connection == "base" else "client",
        )
        self.address_label = QLabel("PyTrain Server IP")
        self.add_text(connection, "address", self.address_label, defaults.address)
        if not self.touch_mode:
            # The shorter Base 3 caption must not shift the shared form column.
            self.address_label.setMinimumWidth(self.address_label.sizeHint().width())
        self.discovery_note = QLabel()
        self.discovery_note.setWordWrap(True)
        note_font = self.discovery_note.font()
        note_font.setItalic(True)
        self.discovery_note.setFont(note_font)
        self.discovery_note.setIndent(10)
        address_field = self.fields["address"]
        address_row, _role = connection.getWidgetPosition(address_field)
        connection.removeWidget(address_field)
        address_group = QVBoxLayout()
        address_group.setContentsMargins(0, 0, 0, 0)
        address_group.setSpacing(2)
        address_group.addWidget(address_field)
        address_group.addWidget(self.discovery_note)
        connection.setLayout(address_row, QFormLayout.ItemRole.FieldRole, address_group)
        connection.setAlignment(self.address_label, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)
        self.add_check(connection, "ser2", "Connect to LCS SER2", defaults.ser2)
        self.serial_port_label = QLabel("SER2 serial port")
        self.serial_baudrate_label = QLabel("SER2 baud rate")
        self.add_text(connection, "port", self.serial_port_label, defaults.port)
        self.add_choice(
            connection,
            "baudrate",
            self.serial_baudrate_label,
            [(str(rate), rate) for rate in (9600, 19200, 38400, 57600, 115200)],
            defaults.baudrate,
        )
        interface = self.add_tab("Options")
        self.options_form = interface
        try:
            self.panel_configuration = PanelConfiguration(
                defaults.panels, defaults.first_screen, touch_mode=self.touch_mode
            )
        except ValueError as exc:
            self.load_warning = f"Could not load the saved panel assignments: {exc}"
            self.panel_configuration = PanelConfiguration(LaunchConfig().panels, touch_mode=self.touch_mode)
        self.fields["panels"] = self.panel_configuration
        interface.addRow(self.panel_configuration)
        self.add_choice(
            interface,
            "initial_scope",
            "Initial scope",
            [
                ("Accessory", "accessory"),
                ("Engine", "engine"),
                ("Route", "route"),
                ("Switch", "switch"),
                ("Train", "train"),
            ],
            defaults.initial_scope or ("train" if defaults.train else "engine"),
        )
        self.add_choice(
            interface,
            "startup_mode",
            "Startup behavior",
            [("Remember last selection", "remember"), ("Open roster", "roster"), ("Open a specified ID", "target")],
            defaults.startup_behavior,
        )
        self.add_text(interface, "tmcc_id", "Initial TMCC ID", defaults.tmcc_id)
        target_note = QLabel(
            "Engine/Train: remember the last target in the selected scope, open its roster, or specify an ID. "
            "An unavailable target opens the roster. Other scopes always open their roster."
        )
        target_note.setWordWrap(True)
        self.cab_options_note = target_note
        interface.addRow(target_note)
        self.add_choice(
            interface, "row_height", "Roster row height", [("Small", "small"), ("Large", "large")], defaults.row_height
        )
        interface.addRow(QLabel("Display size: automatic. macOS keeps its default window dimensions."))
        self.add_text(interface, "width", "Width override (optional)", defaults.width)
        self.add_text(interface, "height", "Height override (optional)", defaults.height)
        self.add_text(interface, "scale", "Interface scale", defaults.scale)
        for key, label in (
            ("columns", "Tile columns"),
            ("launch_id", "Launch Pad address"),
            ("track_id", "Track address (optional)"),
        ):
            value = getattr(defaults, key)
            self.add_text(interface, key, label, value)
        startup_heading = QLabel("Startup")
        startup_heading.setStyleSheet("font-weight: bold; margin-top: 12px;")
        startup_heading.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        startup_heading.setIndent(0)
        installation.addRow(startup_heading)
        integration = installation
        integration.addRow(QLabel("Use this same script manually or at Linux desktop login."))
        self.desktop = QCheckBox("Install desktop shortcut")
        self.desktop.setChecked(sys.platform.startswith("linux"))
        self.autostart = QCheckBox("Start when I sign in to the Linux desktop")
        self.autostart_installed = paths()["autostart"].is_file()
        self.autostart.setChecked(sys.platform.startswith("linux"))
        for widget in (self.desktop, self.autostart):
            widget.setEnabled(sys.platform.startswith("linux"))
            integration.addRow(widget)
        self.autostart_status = QLabel()
        self.autostart_status.setWordWrap(True)
        integration.addRow(self.autostart_status)
        integration.addRow(
            QLabel("Press <b>Install launcher</b> to install the script and apply these startup options.")
        )
        self.autostart.toggled.connect(self.update_autostart_status)
        self.update_autostart_status()
        advanced = self.add_tab("Advanced")
        desktop_window_only = sys.platform == "darwin" or sys.platform.startswith("win")
        self.add_check(advanced, "windowed", "Windowed", defaults.windowed or desktop_window_only)
        self.fields["windowed"].setEnabled(not desktop_window_only)
        self.add_choice(
            advanced,
            "installation",
            "Launch from",
            [
                ("Automatic (recommended)", "auto"),
                ("GitHub source checkout", "source"),
                ("Installed Python package", "package"),
            ],
            defaults.installation,
        )
        self.add_text(advanced, "interpreter", "Python interpreter", defaults.interpreter, browse=True)
        advanced.addRow(QLabel(f"Running Python {sys.version.split()[0]}; the active interpreter is the default."))
        self.add_text(advanced, "custom_buttons", "Custom buttons.py (optional)", defaults.custom_buttons, browse=True)
        advanced.addRow(QLabel("Leave blank for a normal Qt launch. Custom Python is for GPIO or other customization."))
        self.add_check(advanced, "debug", "Debug logging", defaults.debug)
        self.add_check(advanced, "echo", "Echo received commands", defaults.echo)
        self.add_text(advanced, "display_fallback", "Linux DISPLAY fallback", defaults.display_fallback)
        advanced.addRow(QLabel("Used only when neither DISPLAY nor WAYLAND_DISPLAY is set."))
        environment = QPlainTextEdit("\n".join(f"{name}={value}" for name, value in defaults.environment))
        environment.setPlaceholderText("One NAME=value per line; values are literal, not shell expressions.")
        environment.setMaximumHeight(120)
        self.fields["environment"] = environment
        self.enable_touch_entry("environment", environment, "Environment overrides", "multiline")
        advanced.addRow("Environment overrides", environment)
        layout.addWidget(QLabel("Configuration preview"))
        self.directory_summary = (
            f"Working directory: {self.working_directory}\n"
            "Cache, logs, history, and the saved profile stay in this directory.\n"
            "To use another directory, close this tool and run it from there."
        )
        self.output = QTextEdit()
        self.output.setReadOnly(True)
        self.output.setMaximumHeight(120 if self.touch_mode else 180)
        self.update_preview_summary()
        layout.addWidget(self.output)
        actions = QGridLayout() if self.touch_mode else QHBoxLayout()
        for index, title in enumerate(("Preview", "Test launch", "Install launcher", "Remove launcher", "Close")):
            button = QPushButton(title)
            button.clicked.connect(lambda _checked=False, action=title: self.perform(action))
            if self.touch_mode:
                actions.addWidget(button, index // 3, index % 3)
            else:
                actions.addWidget(button)
            self.action_buttons.append(button)
        layout.addLayout(actions)
        for key in ("connection", "mode", "initial_scope", "startup_mode"):
            self.fields[key].currentIndexChanged.connect(self.update_options)
        self.fields["ser2"].toggled.connect(self.update_options)
        for key in ("mode", "connection"):
            self.fields[key].currentIndexChanged.connect(self.update_preview_summary)
        self.fields["address"].textChanged.connect(self.update_preview_summary)
        self.fields["ser2"].toggled.connect(self.update_preview_summary)
        self.panel_configuration.changed.connect(self.update_preview_summary)
        self.update_options()
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.finish_check)
        geometry = QApplication.primaryScreen().availableGeometry()
        if self.touch_mode:
            for label in self.findChildren(QLabel):
                label.setWordWrap(True)
            self.resize(geometry.width(), geometry.height())
        else:
            self.resize(min(760, geometry.width()), min(820, geometry.height()))

    def preview_identity(self):
        application = "PyControls" if self.fields["mode"].currentData() == "controls" else "PyCab"
        server = self.fields["connection"].currentData() == "base"
        role = "PyTrain Server" if server else "PyTrain Client"
        destination = self.fields["address"].text().strip() or "Auto-discover"
        if server and self.fields["ser2"].isChecked():
            destination += "; SER2"
        return f"Application: {application}\nRun as: {role} ({destination})\n{self.directory_summary}"

    def update_preview_summary(self):
        self.set_preview(
            self.preview_identity()
            + f"\nLauncher: {paths(working_directory=self.working_directory)['launcher']}\n"
            + (self.load_warning or "Press Preview below to review what will be configured. Nothing has been changed.")
        )

    def set_preview(self, text):
        """Decorate the directory summary while preserving literal, copyable text."""
        self.output.setPlainText(text)
        document = self.output.document()
        heading_format = QTextCharFormat()
        heading_format.setFontWeight(QFont.Weight.Bold)
        section_gap = self.output.fontMetrics().lineSpacing() / 2
        for label in (
            "Application:",
            "Run as:",
            "Working directory:",
            "Launch from:",
            "Python:",
            "Autostart:",
            "Launcher:",
            "Profile:",
            "Output:",
        ):
            heading = document.find(label)
            if not heading.isNull():
                heading.mergeCharFormat(heading_format)
                block_format = heading.blockFormat()
                block_format.setTopMargin(0 if label == "Application:" else section_gap)
                heading.mergeBlockFormat(block_format)
        instruction = document.find("Press Preview below")
        if not instruction.isNull():
            preview_word = document.find("Preview", instruction.selectionStart())
            preview_word.mergeCharFormat(heading_format)
            block_format = instruction.blockFormat()
            block_format.setTopMargin(section_gap)
            instruction.mergeBlockFormat(block_format)
        script = document.find("#!/bin/sh")
        if not script.isNull():
            block_format = script.blockFormat()
            block_format.setTopMargin(section_gap)
            script.mergeBlockFormat(block_format)
        note_format = QTextCharFormat()
        note_format.setFontItalic(True)
        note_format.setFontPointSize(max(1.0, self.output.fontInfo().pointSizeF() - 2))
        for index, line in enumerate(self.directory_summary.splitlines()[1:]):
            note = document.find(line)
            if note.isNull():
                continue
            note.mergeCharFormat(note_format)
            block_format = note.blockFormat()
            block_format.setLeftMargin(10)
            block_format.setTopMargin(2 if index == 0 else 0)
            note.mergeBlockFormat(block_format)

    def add_tab(self, title):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        if self.touch_mode:
            QScroller.grabGesture(scroll.viewport(), QScroller.ScrollerGestureType.TouchGesture)
        widget = QWidget()
        form = QFormLayout(widget)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        if self.touch_mode:
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
            form.setVerticalSpacing(12)
        scroll.setWidget(widget)
        self.tabs.addTab(scroll, title)
        return form

    def add_choice(self, form, key, label, choices, value):
        widget = QComboBox()
        for text, data in choices:
            widget.addItem(text, data)
        widget.setCurrentIndex(max(0, widget.findData(value)))
        self.fields[key] = widget
        form.addRow(label, widget)

    def add_check(self, form, key, label, value):
        widget = QCheckBox(label)
        widget.setChecked(value)
        self.fields[key] = widget
        form.addRow(widget)

    def add_text(self, form, key, label, value, browse=False):
        widget = QLineEdit("" if value is None else str(value))
        widget.setCursorPosition(0)
        widget.setToolTip(widget.text())
        widget.textChanged.connect(widget.setToolTip)
        self.fields[key] = widget
        numeric = {"tmcc_id", "width", "height", "columns", "launch_id", "track_id"}
        kind = (
            "integer" if key in numeric else "decimal" if key == "scale" else "address" if key == "address" else "text"
        )
        self.enable_touch_entry(key, widget, label, kind)
        if browse:
            row = QHBoxLayout()
            row.addWidget(widget)
            button = QPushButton("Browse…")
            button.clicked.connect(lambda: self.browse_file(key))
            row.addWidget(button)
            form.addRow(label, row)
        else:
            form.addRow(label, widget)

    def enable_touch_entry(self, key, widget, label, kind):
        if not self.touch_mode:
            return
        watched = widget.viewport() if isinstance(widget, QPlainTextEdit) else widget
        entry_filter = TouchEntryFilter(watched)
        entry_filter.requested.connect(lambda: QTimer.singleShot(0, lambda: self.open_touch_entry(key, label, kind)))
        watched.installEventFilter(entry_filter)
        self.input_filters.append(entry_filter)

    def open_touch_entry(self, key, label, kind):
        widget = self.fields[key]
        if self.touch_input is not None or not widget.isEnabled() or self.pending is not None:
            return
        title = label.text() if isinstance(label, QLabel) else label
        value = widget.toPlainText() if isinstance(widget, QPlainTextEdit) else widget.text()

        def validate(text):
            validate_entry(key, text)
            if key == "tmcc_id" and not text.strip():
                raise ValueError("Enter an ID, or cancel and choose a different startup behavior.")

        dialog = TouchInputDialog(title, value, kind, validate, self)
        setter = widget.setPlainText if isinstance(widget, QPlainTextEdit) else widget.setText
        dialog.submitted.connect(setter)
        self.touch_input = dialog

        def dismissed(_result):
            self.touch_input = None
            dialog.deleteLater()

        dialog.finished.connect(dismissed)
        dialog.open()

    def browse_file(self, key):
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Select Python" if key == "interpreter" else "Select buttons.py",
            self.fields[key].text() or str(self.working_directory),
        )
        if filename:
            self.fields[key].setText(filename)
            self.fields[key].setCursorPosition(0)

    def update_autostart_status(self):
        if not sys.platform.startswith("linux"):
            message = "Desktop autostart is available on Linux."
        elif self.autostart.isChecked() != self.autostart_installed:
            current = "enabled" if self.autostart_installed else "disabled"
            requested = "enable" if self.autostart.isChecked() else "disable"
            message = f"Desktop autostart is currently {current}.\nPress Install launcher to {requested} it."
        elif self.autostart_installed:
            message = "Desktop autostart: ENABLED. PyCab will start when you sign in to the desktop."
        else:
            message = "Desktop autostart: DISABLED. The launcher can still be run manually."
        self.autostart_status.setText(message)

    def update_options(self):
        server = self.fields["connection"].currentData() == "base"
        self.address_label.setText("Base 3 IP" if server else "PyTrain Server IP")
        self.discovery_note.setText("Leave blank to discover the " + ("Base 3." if server else "PyTrain Server."))
        self.fields["ser2"].setEnabled(server)
        serial_enabled = server and self.fields["ser2"].isChecked()
        for key in ("port", "baudrate"):
            self.fields[key].setEnabled(serial_enabled)
        self.serial_port_label.setEnabled(serial_enabled)
        self.serial_baudrate_label.setEnabled(serial_enabled)
        controls = self.fields["mode"].currentData() == "controls"
        for key in ("panels", "columns", "launch_id", "track_id"):
            self.options_form.setRowVisible(self.fields[key], controls)
            self.fields[key].setEnabled(controls)
        for key in ("initial_scope", "startup_mode", "tmcc_id", "row_height"):
            self.options_form.setRowVisible(self.fields[key], not controls)
        self.options_form.setRowVisible(self.cab_options_note, not controls)
        for key in ("initial_scope", "row_height"):
            self.fields[key].setEnabled(not controls)
        engine_scope = not controls and self.fields["initial_scope"].currentData() in {"engine", "train"}
        self.fields["startup_mode"].setEnabled(engine_scope)
        self.fields["tmcc_id"].setEnabled(engine_scope and self.fields["startup_mode"].currentData() == "target")

    def configuration(self):
        values = {}
        for key, widget in self.fields.items():
            if key == "panels":
                value = widget.assignments(validate=self.fields["mode"].currentData() == "controls")
            elif isinstance(widget, QComboBox):
                value = widget.currentData()
            elif isinstance(widget, QCheckBox):
                value = widget.isChecked()
            elif key == "environment":
                pairs = []
                for line in widget.toPlainText().splitlines():
                    if not line.strip():
                        continue
                    name, separator, content = line.partition("=")
                    if not separator:
                        raise ValueError("Environment overrides need one NAME=value per line")
                    pairs.append((name.strip(), content))
                value = tuple(pairs)
            else:
                value = widget.text().strip()
                if key in {"columns", "launch_id"}:
                    value = int(value)
                elif key == "tmcc_id":
                    value = int(value) if value and widget.isEnabled() else None
                elif key in {"width", "height", "track_id"}:
                    value = int(value) if value else None
                elif key == "scale":
                    value = float(value)
            values[key] = value
        values["first_screen"] = self.panel_configuration.initial_screen()
        # The GUI always configures Base 3 for server mode, including older profiles.
        values["use_base"] = True
        if values["connection"] != "base":
            values["ser2"] = False
        values["train"] = values["initial_scope"] == "train"
        if (
            values["initial_scope"] not in {"engine", "train"}
            or values["mode"] == "controls"
            or values["startup_mode"] != "target"
        ):
            values["tmcc_id"] = None
        # Preserve legacy generated-buttons profiles without presenting them as the normal workflow.
        return replace(self.defaults, **values, working_directory=str(self.working_directory), profile="")

    def perform(self, action):
        if action == "Close":
            self.close()
            return
        try:
            if action == "Remove launcher":
                answer = QMessageBox.question(
                    self,
                    "Remove launcher",
                    "Remove this tool's launcher and startup entries?\n"
                    "Runtime data and custom Python files will be preserved.",
                )
                if answer == QMessageBox.StandardButton.Yes:
                    remove(working_directory=self.working_directory)
                    self.autostart_installed = paths()["autostart"].is_file()
                    self.autostart.setChecked(self.autostart_installed)
                    self.update_autostart_status()
                    self.output.setPlainText("Removed generated setup. Runtime files and backups were preserved.")
                return
            config = self.configuration()
            if action == "Preview":
                if self.touch_mode:
                    self.output.setMaximumHeight(240)
                destinations = paths(working_directory=config.directory)
                summary = (
                    f"{self.preview_identity()}\n"
                    "Launch from: "
                    f"{'GitHub source checkout' if config.source_install else 'Installed Python package'}\n"
                    f"Python: {config.interpreter}\n"
                    f"Autostart: {'enabled' if self.autostart.isChecked() else 'disabled'}\n"
                    f"Launcher: {destinations['launcher']}\nProfile: {destinations['config']}\n"
                    "Output: stdout and stderr\n"
                )
                self.set_preview(summary + preview(config))
                return
            self.output.setPlainText("Checking the selected Python environment…")
            worker = check_environment if action == "Install launcher" else test_launch
            self.pending = (action, config, self.executor.submit(worker, config, self.cancel_check))
            for button in self.action_buttons:
                button.setEnabled(False)
            self.tabs.setEnabled(False)
            self.timer.start()
        except (OSError, ValueError, TypeError) as exc:
            QMessageBox.warning(self, "Configuration", str(exc))

    def finish_check(self):
        if self.pending is None:
            return
        action, config, future = self.pending
        if not future.done():
            return
        self.timer.stop()
        self.pending = None
        try:
            result = future.result()
            if action == "Install launcher":
                locations = install(config, desktop=self.desktop.isChecked(), autostart=self.autostart.isChecked())
                self.autostart_installed = locations["autostart"].is_file()
                self.update_autostart_status()
                startup = (
                    "Desktop autostart ENABLED: PyCab will start at your next desktop sign-in."
                    if self.autostart_installed
                    else "Desktop autostart DISABLED: run the launcher manually."
                )
                self.output.setPlainText(
                    f"Launcher installed.\n{startup}\n{locations['launcher']}\nPython {result}.\n"
                    "Existing generated files received dated backups."
                )
            else:
                process = result
                self.processes.append(process)
                self.output.setPlainText(
                    f"Test launch started (PID {process.pid}).\nOutput is sent to stdout and stderr."
                )
        except (OSError, ValueError, TypeError) as exc:
            QMessageBox.warning(self, "Configuration", str(exc))
        finally:
            for button in self.action_buttons:
                button.setEnabled(True)
            self.tabs.setEnabled(True)

    def shutdown(self):
        if self.touch_input is not None:
            self.touch_input.reject()
        self.timer.stop()
        self.cancel_check.set()
        if self.pending is not None:
            self.pending[2].cancel()
            self.pending = None
        self.executor.shutdown(wait=False, cancel_futures=True)

    def closeEvent(self, event):
        self.shutdown()
        super().closeEvent(event)


def main(args: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if args is None else args
    if arguments:
        from .configure_cli import main as command_main

        return command_main(arguments)
    app = QApplication.instance() or QApplication([sys.argv[0]])
    dialog = ConfigurationDialog()
    app.setWindowIcon(dialog.windowIcon())

    def interrupt(_signum, _frame):
        dialog.shutdown()
        app.exit(130)

    previous_sigint = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGINT, interrupt)
    # Periodically return from Qt to Python so pending terminal signals are dispatched.
    signal_timer = QTimer(dialog)
    signal_timer.timeout.connect(lambda: None)
    signal_timer.start(100)
    try:
        dialog.show()
        if dialog.touch_mode:
            dialog.showMaximized()
        return app.exec()
    finally:
        signal_timer.stop()
        signal.signal(signal.SIGINT, previous_sigint)
        dialog.shutdown()
        dialog.close()


if __name__ == "__main__":
    raise SystemExit(main())
