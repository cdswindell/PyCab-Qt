#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Configure source or PyPI launches using the current directory and Python environment."""

from concurrent.futures import CancelledError, ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import signal
import sys
from threading import Event

from PySide6.QtCore import QLocale, QTimer, Qt
from PySide6.QtGui import QFont, QIntValidator, QTextCharFormat
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QButtonGroup,
    QRadioButton,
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
    QSizePolicy,
    QTabWidget,
    QToolButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .app import display_dimensions
from .app_icon import tools_icon
from .configuration_input import TouchEntryFilter, TouchInputDialog, validate_entry
from .configuration_notes import field_with_note, note_label
from .configuration_processes import running_application
from .panel_configuration import PanelConfiguration
from ..launcher_defaults import load_gui_defaults
from ..launch_config import (
    LaunchConfig,
    prepare_install,
    install,
    legacy_startup_notice,
    paths,
    preview,
    remove,
    test_launch,
    tmcc_id_range,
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
        from pytrain.utils.host_info import is_steam_deck

        self.device_is_deck = is_steam_deck()
        self.touch_mode = touch_mode
        geometry = QApplication.primaryScreen().availableGeometry()
        self.compact_screen = bool(self.touch_mode and geometry.height() < 600)
        if self.touch_mode:
            font = self.font()
            font.setPixelSize(18 if self.compact_screen else max(24, font.pixelSize()))
            self.setFont(font)
            control_height = 44 if self.compact_screen else 64
            choice_height = 40 if self.compact_screen else 56
            indicator_size = 24 if self.compact_screen else 32
            tab_height = 40 if self.compact_screen else 60
            self.setStyleSheet(
                f"QWidget {{ font-size: {font.pixelSize()}px; }}"
                f"QLineEdit, QComboBox, QPushButton {{ min-height: {control_height}px; }}"
                f"QCheckBox, QRadioButton {{ min-height: {choice_height}px; spacing: 12px; }}"
                f"QCheckBox::indicator, QRadioButton::indicator {{ width: {indicator_size}px; "
                f"height: {indicator_size}px; }}"
                f"QTabBar::tab {{ min-height: {tab_height}px; padding: 0 8px; }}"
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
        loaded = load_gui_defaults(self.working_directory)
        defaults = loaded.config
        self.working_directory = defaults.directory
        self.defaults_source = loaded.launcher
        self.load_warning = "\n".join(loaded.warnings)
        self.defaults = defaults
        layout = QVBoxLayout(self)
        if self.compact_screen:
            layout.setContentsMargins(8, 6, 8, 6)
            layout.setSpacing(4)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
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
        self.add_check(installation, "voice", "Enable local voice (Mac)", defaults.voice)
        self.fields["voice"].setEnabled(sys.platform == "darwin")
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
        self.discovery_note = note_label()
        address_field = self.fields["address"]
        address_row, _role = connection.getWidgetPosition(address_field)
        connection.removeWidget(address_field)
        connection.setLayout(
            address_row, QFormLayout.ItemRole.FieldRole, field_with_note(address_field, self.discovery_note)
        )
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
        self.cab_options_note = note_label(
            "Engine/Train: remember the last target in the selected scope, open its roster, or specify an ID. "
            "An unavailable target opens the roster. Other scopes always open their roster."
        )
        self.tmcc_id_label = QLabel("Initial TMCC ID")
        self.add_text(interface, "tmcc_id", self.tmcc_id_label, defaults.tmcc_id, note=self.cab_options_note)
        self.add_choice(
            interface, "row_height", "Roster row height", [("Small", "small"), ("Large", "large")], defaults.row_height
        )
        self.add_check(interface, "show_tabs", "Display Filter Tabs", defaults.show_tabs)
        self.display_size_note = note_label()
        desktop_window_only = sys.platform == "darwin" or sys.platform.startswith("win")
        display_options = QWidget()
        display_layout = QVBoxLayout(display_options)
        display_layout.setContentsMargins(0, 0, 0, 0)
        display_layout.setSpacing(2)
        self.full_screen_radio = QRadioButton("Full Screen")
        windowed = QRadioButton("Windowed")
        self.display_mode_group = QButtonGroup(self)
        self.display_mode_group.addButton(self.full_screen_radio)
        self.display_mode_group.addButton(windowed)
        self.fields["windowed"] = windowed
        self.full_screen_radio.setEnabled(not desktop_window_only)
        windowed_default = desktop_window_only or defaults.windowed or defaults.full_screen is False
        windowed.setChecked(windowed_default)
        self.full_screen_radio.setChecked(not windowed_default)
        display_layout.addWidget(self.full_screen_radio)
        display_layout.addSpacing(8)
        display_layout.addWidget(windowed)
        self.window_dimensions = QWidget()
        dimensions_form = QFormLayout(self.window_dimensions)
        dimensions_form.setContentsMargins(32, 0, 0, 0)
        dimensions_form.setVerticalSpacing(4)
        dimensions_form.setFormAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        dimensions_form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.add_text(dimensions_form, "width", "Width", defaults.width)
        self.add_text(dimensions_form, "height", "Height", defaults.height)
        display_layout.addLayout(field_with_note(self.window_dimensions, self.display_size_note))
        interface.addRow(display_options)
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
        startup_options = QVBoxLayout()
        startup_options.setContentsMargins(0, 0, 0, 0)
        startup_options.setSpacing(1)
        self.desktop = QCheckBox("Install desktop shortcut")
        self.desktop.setChecked(loaded.desktop if loaded.desktop is not None else sys.platform.startswith("linux"))
        self.autostart = QCheckBox("Start when I sign in to the Linux desktop")
        self.autostart_installed = paths()["autostart"].is_file()
        self.autostart.setChecked(
            loaded.autostart if loaded.autostart is not None else sys.platform.startswith("linux")
        )
        for widget in (self.desktop, self.autostart):
            widget.setEnabled(sys.platform.startswith("linux"))
            startup_options.addWidget(widget)
        startup_options.addWidget(note_label("Use this same script manually or at Linux desktop login."))
        self.autostart_status = note_label()
        startup_options.addSpacing(2)
        startup_options.addWidget(self.autostart_status)
        startup_options.addSpacing(2)
        startup_options.addWidget(
            note_label("Press <b>Install launcher</b> to install the script and apply these startup options.")
        )
        integration.addRow(startup_options)
        self.autostart.toggled.connect(self.update_autostart_status)
        self.update_autostart_status()
        advanced = self.add_tab("Advanced")
        self.interpreter_note = note_label(
            f"Running Python {sys.version.split()[0]}; the active interpreter is the default."
        )
        self.add_text(
            advanced,
            "interpreter",
            "Python interpreter",
            defaults.interpreter,
            browse=True,
            note=self.interpreter_note,
        )
        self.add_text(advanced, "scale", "Interface scale", defaults.scale)
        self.custom_buttons_note = note_label(
            "Python files only; runs when PyCab launches. Used for GPIO integrations."
        )
        self.add_text(
            advanced,
            "custom_buttons",
            "Run at launch",
            defaults.custom_buttons,
            browse=True,
            note=self.custom_buttons_note,
        )
        self.add_check(advanced, "echo", "Echo received commands", defaults.echo)
        self.add_check(advanced, "debug", "Debug logging", defaults.debug)
        self.fields["echo"].toggled.connect(self.update_logging_options)
        self.update_logging_options()
        display_section = QWidget()
        display_form = QFormLayout(display_section)
        display_form.setContentsMargins(0, 0, 0, 0)
        display_form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        display_form.setFormAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        display_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.display_fallback_label = QLabel("Linux DISPLAY fallback")
        self.add_text(display_form, "display_fallback", self.display_fallback_label, defaults.display_fallback)
        self.display_fallback_note = note_label("Used only when neither DISPLAY nor WAYLAND_DISPLAY is set.")
        display_field = self.fields["display_fallback"]
        display_form.removeWidget(display_field)
        display_form.setLayout(
            0, QFormLayout.ItemRole.FieldRole, field_with_note(display_field, self.display_fallback_note)
        )
        advanced.addRow(display_section)
        environment = QPlainTextEdit("\n".join(f"{name}={value}" for name, value in defaults.environment))
        environment.setPlaceholderText("One NAME=value per line; values are literal, not shell expressions.")
        environment.setMaximumHeight(120)
        self.fields["environment"] = environment
        self.environment_label = QLabel("Additional Environment Variables")
        self.environment_label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.enable_touch_entry("environment", environment, self.environment_label.text(), "multiline")
        environment_group = QVBoxLayout()
        environment_group.setContentsMargins(0, 0, 0, 0)
        environment_group.setSpacing(1)
        environment_group.setAlignment(Qt.AlignmentFlag.AlignTop)
        environment_group.addWidget(self.environment_label)
        environment_group.addWidget(environment)
        advanced.addRow(environment_group)
        self.preview_toggle = QToolButton()
        self.preview_toggle.setText("Configuration preview")
        self.preview_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.preview_toggle.setCheckable(True)
        self.preview_toggle.setVisible(self.compact_screen)
        self.preview_toggle.toggled.connect(self.set_preview_expanded)
        layout.addWidget(self.preview_toggle)
        if not self.compact_screen:
            layout.addWidget(QLabel("Configuration preview"))
        self.directory_summary = (
            f"Working directory: {self.working_directory}\n"
            "Cache, logs, history, and the saved profile stay in this directory.\n"
            + (
                "The working directory was read from the existing launcher."
                if self.defaults_source
                else "To use another directory, close this tool and run it from there."
            )
        )
        self.output = QTextEdit()
        self.output.setReadOnly(True)
        self.output.setMaximumHeight(96 if self.compact_screen else 120 if self.touch_mode else 180)
        self.update_preview_summary()
        layout.addWidget(self.output)
        self.set_preview_expanded(not self.compact_screen or bool(self.load_warning))
        actions = QGridLayout() if self.touch_mode and not self.compact_screen else QHBoxLayout()
        for index, title in enumerate(("Preview", "Test launcher", "Install launcher", "Remove launcher", "Close")):
            button = QPushButton(title)
            button.clicked.connect(lambda _checked=False, action=title: self.perform(action))
            if self.touch_mode and not self.compact_screen:
                actions.addWidget(button, index // 3, index % 3)
            else:
                actions.addWidget(button)
            self.action_buttons.append(button)
            if title == "Test launcher":
                self.test_launcher_button = button
        layout.addLayout(actions)
        self.running_timer = QTimer(self)
        self.running_timer.setInterval(1000)
        self.running_timer.timeout.connect(self.update_test_launcher_state)
        self.running_timer.start()
        self.update_test_launcher_state()
        self.fields["mode"].currentIndexChanged.connect(self.update_test_launcher_state)
        for key in ("connection", "mode", "initial_scope", "startup_mode"):
            self.fields[key].currentIndexChanged.connect(self.update_options)
        self.fields["ser2"].toggled.connect(self.update_options)
        self.fields["windowed"].toggled.connect(self.update_display_dimensions)
        for key in ("mode", "connection"):
            self.fields[key].currentIndexChanged.connect(self.update_preview_summary)
        self.fields["address"].textChanged.connect(self.update_preview_summary)
        self.fields["interpreter"].textChanged.connect(self.update_preview_summary)
        self.fields["ser2"].toggled.connect(self.update_preview_summary)
        self.panel_configuration.changed.connect(self.update_preview_summary)
        self.update_options()
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.finish_check)
        if self.touch_mode:
            for label in self.findChildren(QLabel):
                label.setWordWrap(True)
            self.resize(geometry.width(), geometry.height())
        else:
            self.resize(min(760, geometry.width()), min(820, geometry.height()))

    def set_preview_expanded(self, expanded):
        """Give short displays settings space while keeping results accessible."""
        self.output.setVisible(expanded)
        self.preview_toggle.setChecked(expanded)
        self.preview_toggle.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)

    def preview_identity(self):
        application = "PyControls" if self.fields["mode"].currentData() == "controls" else "PyCab"
        server = self.fields["connection"].currentData() == "base"
        role = "PyTrain Server" if server else "PyTrain Client"
        destination = self.fields["address"].text().strip() or "Auto-discover"
        if server and self.fields["ser2"].isChecked():
            destination += "; SER2"
        source = f"\nDefaults from: {self.defaults_source}" if self.defaults_source else ""
        return f"Application: {application}\nRun as: {role} ({destination})\n{self.directory_summary}{source}"

    def execution_summary(self):
        config = replace(self.defaults, installation="auto", working_directory=str(self.working_directory))
        environment = "GitHub source checkout" if config.source_install else "Installed Python package"
        return f"Execution environment: {environment}\nPython: {self.fields['interpreter'].text().strip()}\n"

    def update_preview_summary(self):
        self.set_preview(
            self.preview_identity()
            + "\n"
            + self.execution_summary()
            + f"Launcher: {paths(working_directory=self.working_directory)['launcher']}\n"
            + (self.load_warning or "Press Preview below to review what will be configured. Nothing has been changed.")
        )

    def set_preview(self, text):
        """Decorate the directory summary while preserving literal, copyable text."""
        if self.load_warning and self.load_warning not in text:
            text += "\nLauncher notes: " + self.load_warning
        legacy_notice = legacy_startup_notice()
        if legacy_notice:
            text += "\n" + legacy_notice
        self.output.setPlainText(text)
        document = self.output.document()
        heading_format = QTextCharFormat()
        heading_format.setFontWeight(QFont.Weight.Bold)
        section_gap = self.output.fontMetrics().lineSpacing() / 2
        for label in (
            "Application:",
            "Run as:",
            "Working directory:",
            "Execution environment:",
            "Defaults from:",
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
            block_format.setTopMargin(1 if index == 0 else 0)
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
            form.setRowWrapPolicy(
                QFormLayout.RowWrapPolicy.WrapLongRows if self.compact_screen else QFormLayout.RowWrapPolicy.WrapAllRows
            )
            form.setVerticalSpacing(6 if self.compact_screen else 12)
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

    def add_text(self, form, key, label, value, browse=False, note=None):
        widget = QLineEdit("" if value is None else str(value))
        widget.setCursorPosition(0)
        widget.setToolTip(widget.text())
        widget.textChanged.connect(widget.setToolTip)
        self.fields[key] = widget
        if key in {"tmcc_id", "launch_id", "track_id"}:
            validator = QIntValidator(1, 9999 if key == "tmcc_id" else 99, widget)
            locale = validator.locale()
            locale.setNumberOptions(locale.numberOptions() | QLocale.NumberOption.RejectGroupSeparator)
            validator.setLocale(locale)
            widget.setValidator(validator)
        numeric = {"tmcc_id", "width", "height", "columns", "launch_id", "track_id"}
        kind = (
            "integer" if key in numeric else "decimal" if key == "scale" else "address" if key == "address" else "text"
        )
        self.enable_touch_entry(key, widget, label, kind)
        if browse:
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            if note is not None:
                row.addLayout(field_with_note(widget, note), 1)
            else:
                row.addWidget(widget, 1)
            button = QPushButton("Browse…")
            button.clicked.connect(lambda: self.browse_file(key))
            row.addWidget(button, 0, Qt.AlignmentFlag.AlignTop)
            form.addRow(label, row)
        elif note is not None:
            form.addRow(label, field_with_note(widget, note))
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
        if key in {"width", "height"} and not value:
            value = widget.placeholderText()

        def validate(text):
            validate_entry(key, text, scope=self.fields["initial_scope"].currentData())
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
            "Select Python" if key == "interpreter" else "Select Python file to run at launch",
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

    def update_logging_options(self):
        enabled = self.fields["echo"].isChecked()
        self.fields["debug"].setEnabled(enabled)
        if not enabled:
            self.fields["debug"].setChecked(False)

    def update_display_dimensions(self):
        """Show launch-time defaults without saving them as fixed overrides."""
        controls = self.fields["mode"].currentData() == "controls"
        screen = QApplication.primaryScreen()
        deck = self.device_is_deck and not controls
        width, height = display_dimensions(screen, layout=controls, deck=deck)
        for key, value in (("width", width), ("height", height)):
            self.fields[key].setPlaceholderText(str(value))
        windowed = self.fields["windowed"].isChecked()
        self.window_dimensions.setEnabled(windowed)
        if windowed:
            self.display_size_note.setText(
                f"Automatic window size: {width} × {height}. Leave blank to use these defaults."
            )
        else:
            width, height = display_dimensions(screen, layout=controls, deck=deck, fullscreen=True)
            self.display_size_note.setText(f"Full screen size: {width} × {height}.")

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
        voice_available = sys.platform == "darwin" and not controls
        self.fields["voice"].setEnabled(voice_available)
        if not voice_available:
            self.fields["voice"].setChecked(False)
        self.custom_buttons_note.setVisible(not controls)
        for key in ("panels", "columns", "launch_id", "track_id", "show_tabs"):
            self.options_form.setRowVisible(self.fields[key], controls)
            self.fields[key].setEnabled(controls)
        for key in ("initial_scope", "startup_mode", "tmcc_id", "row_height"):
            row_field = self.tmcc_id_label if key == "tmcc_id" else self.fields[key]
            self.options_form.setRowVisible(row_field, not controls)
        self.cab_options_note.setVisible(not controls)
        self.fields["initial_scope"].setEnabled(not controls)
        self.fields["row_height"].setEnabled(not controls)
        scope = self.fields["initial_scope"].currentData()
        minimum, maximum = tmcc_id_range(scope)
        self.fields["tmcc_id"].validator().setRange(minimum, maximum)
        self.fields["tmcc_id"].setPlaceholderText(f"{minimum}–{maximum}")
        engine_scope = not controls and scope in {"engine", "train"}
        self.fields["startup_mode"].setEnabled(engine_scope)
        self.fields["tmcc_id"].setEnabled(engine_scope and self.fields["startup_mode"].currentData() == "target")
        self.update_display_dimensions()

    def configuration(self):
        values = {}
        for key, widget in self.fields.items():
            if key == "panels":
                value = widget.assignments(validate=self.fields["mode"].currentData() == "controls")
            elif isinstance(widget, QComboBox):
                value = widget.currentData()
            elif isinstance(widget, (QCheckBox, QRadioButton)):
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
                if key in {"tmcc_id", "launch_id", "track_id"} and widget.isEnabled():
                    validate_entry(key, value, scope=self.fields["initial_scope"].currentData())
                if key in {"columns", "launch_id"}:
                    value = int(value)
                elif key == "tmcc_id":
                    value = int(value) if value and widget.isEnabled() else None
                elif key in {"width", "height"}:
                    value = int(value) if value and self.fields["windowed"].isChecked() else None
                elif key == "track_id":
                    value = int(value) if value else None
                elif key == "scale":
                    value = float(value)
            values[key] = value
        values["full_screen"] = self.full_screen_radio.isChecked()
        if values["full_screen"]:
            values["width"] = values["height"] = None
        values["first_screen"] = self.panel_configuration.initial_screen()
        # The GUI always configures Base 3 for server mode, including older profiles.
        values["use_base"] = True
        values["installation"] = "auto"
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

    def update_test_launcher_state(self):
        mode = self.fields["mode"].currentData()
        pid = running_application(mode)
        application = "PyControls" if mode == "controls" else "PyCab"
        self.test_launcher_button.setEnabled(pid is None and self.pending is None)
        self.test_launcher_button.setToolTip(
            f"{application} is already running (PID {pid}). Close it before testing the launcher."
            if pid is not None
            else "Start the application with these launcher settings."
        )
        return pid is not None

    def perform(self, action):
        if action == "Test launcher" and self.update_test_launcher_state():
            return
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
                    self.set_preview_expanded(True)
                    self.output.setPlainText("Removed generated setup. Runtime files and backups were preserved.")
                return
            config = self.configuration()
            if action == "Preview":
                if self.touch_mode and not self.compact_screen:
                    self.output.setMaximumHeight(240)
                self.set_preview_expanded(True)
                destinations = paths(working_directory=config.directory)
                summary = (
                    f"{self.preview_identity()}\n"
                    f"{self.execution_summary()}"
                    f"Autostart: {'enabled' if self.autostart.isChecked() else 'disabled'}\n"
                    f"Launcher: {destinations['launcher']}\nProfile: {destinations['config']}\n"
                    "Output: stdout and stderr\n"
                )
                self.set_preview(summary + preview(config))
                return
            self.set_preview_expanded(True)
            self.output.setPlainText("Checking the selected Python environment…")
            worker = prepare_install if action == "Install launcher" else test_launch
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
                locations = install(
                    config,
                    desktop=self.desktop.isChecked(),
                    autostart=self.autostart.isChecked(),
                    dependencies_ready=True,
                )
                self.autostart_installed = locations["autostart"].is_file()
                self.update_autostart_status()
                startup = (
                    "Desktop autostart ENABLED: PyCab will start at your next desktop sign-in."
                    if self.autostart_installed
                    else "Desktop autostart DISABLED: run the launcher manually."
                )
                migration = ""
                if "legacy_autostart_backup" in locations:
                    migration = (
                        "\nLegacy Tk autostart disabled. Old script preserved.\n"
                        f"Legacy startup backup: {locations['legacy_autostart_backup']}"
                    )
                self.output.setPlainText(
                    f"Launcher installed.\n{startup}\n{locations['launcher']}\nPython {result}.\n"
                    "Existing generated files received dated backups." + migration
                )
            else:
                process = result
                self.processes.append(process)
                self.output.setPlainText(
                    f"Test launch started (PID {process.pid}).\nOutput is sent to stdout and stderr."
                )
        except CancelledError:
            self.output.setPlainText("Setup canceled; no launcher was installed.")
        except (OSError, ValueError, TypeError) as exc:
            QMessageBox.warning(self, "Configuration", str(exc))
        finally:
            for button in self.action_buttons:
                button.setEnabled(True)
            self.tabs.setEnabled(True)
            self.update_test_launcher_state()

    def shutdown(self):
        if self.touch_input is not None:
            self.touch_input.reject()
        self.timer.stop()
        self.running_timer.stop()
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
    app.setApplicationDisplayName("Configure PyCab")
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
