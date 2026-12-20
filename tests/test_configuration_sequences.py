#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Configuration orchestration uses controlled completion and mocked graphics."""

from concurrent.futures import CancelledError, Future
from functools import partial
from threading import Event
from types import SimpleNamespace
from unittest.mock import ANY, Mock, call

import pytest

from pytrain_ui.launch_config import LaunchConfig
from pytrain_ui.qt import configure


@pytest.fixture
def configuration_flow(monkeypatch, tmp_path):
    """Run the real workflow methods without constructing any Qt widgets."""
    calls = Mock()
    future = Future()
    calls.future = Mock(wraps=future)
    # A premature result read must fail immediately instead of blocking the test.
    calls.future.result.side_effect = lambda: future.result(timeout=0)
    calls.executor.submit.return_value = calls.future
    config = LaunchConfig(working_directory=str(tmp_path), installation="package")
    calls.configuration.return_value = config
    startup_file = Mock()
    startup_file.is_file.return_value = False
    locations = {"autostart": startup_file, "launcher": tmp_path / "launch_pycab.bash"}
    calls.install.return_value = locations
    cancel = Event()
    view = Mock(spec=configure.ConfigurationDialog)
    view.configuration = calls.configuration
    view.output = calls.output
    view.executor = calls.executor
    view.timer = calls.timer
    view.running_timer = calls.running_timer
    view.update_test_launcher_state.return_value = False
    view.tabs = calls.tabs
    view.action_buttons = [calls.install_button, calls.close_button]
    view.cancel_check = cancel
    view.pending = None
    view.desktop = Mock()
    view.desktop.isChecked.return_value = False
    view.autostart = Mock()
    view.autostart.isChecked.return_value = False
    view.autostart_installed = False
    view.autostart_status = calls.status
    view.update_autostart_status = partial(configure.ConfigurationDialog.update_autostart_status, view)
    view.touch_input = None
    view.touch_mode = False
    view.processes = calls.processes
    view.close = calls.close
    monkeypatch.setattr(configure, "install", calls.install)
    monkeypatch.setattr(configure.QMessageBox, "warning", calls.warning)
    monkeypatch.setattr(configure.sys, "platform", "linux")
    graphics = Mock(side_effect=AssertionError("Sequence tests must not create a QApplication"))
    monkeypatch.setattr(configure, "QApplication", graphics)
    return SimpleNamespace(
        calls=calls,
        future=future,
        view=view,
        config=config,
        startup=startup_file,
        locations=locations,
        cancel=cancel,
        graphics=graphics,
    )


def start_install(flow):
    configure.ConfigurationDialog.perform(flow.view, "Install launcher")
    assert flow.calls.mock_calls == [
        call.configuration(),
        call.output.setPlainText("Checking the selected Python environment…"),
        call.executor.submit(configure.prepare_install, flow.config, flow.cancel),
        call.install_button.setEnabled(False),
        call.close_button.setEnabled(False),
        call.tabs.setEnabled(False),
        call.timer.start(),
    ]
    assert flow.view.pending == ("Install launcher", flow.config, flow.calls.future)
    flow.calls.reset_mock()


@pytest.mark.parametrize("enabled", [False, True])
def test_install_waits_for_environment_completion_then_publishes_autostart_state(configuration_flow, enabled):
    flow = configuration_flow
    flow.view.autostart.isChecked.return_value = enabled
    flow.startup.is_file.return_value = enabled
    start_install(flow)
    configure.ConfigurationDialog.finish_check(flow.view)
    assert flow.calls.mock_calls == [call.future.done()]
    flow.calls.install.assert_not_called()
    assert flow.view.pending is not None
    flow.calls.reset_mock()
    flow.future.set_result("3.13")
    configure.ConfigurationDialog.finish_check(flow.view)
    status = (
        "Desktop autostart: ENABLED. PyCab will start when you sign in to the desktop."
        if enabled
        else "Desktop autostart: DISABLED. The launcher can still be run manually."
    )
    startup = (
        "Desktop autostart ENABLED: PyCab will start at your next desktop sign-in."
        if enabled
        else "Desktop autostart DISABLED: run the launcher manually."
    )
    assert flow.calls.mock_calls == [
        call.future.done(),
        call.timer.stop(),
        call.future.result(),
        call.install(flow.config, desktop=False, autostart=enabled, dependencies_ready=True),
        call.status.setText(status),
        call.output.setPlainText(
            f"Launcher installed.\n{startup}\n{flow.locations['launcher']}\nPython 3.13.\n"
            "Existing generated files received dated backups."
        ),
        call.install_button.setEnabled(True),
        call.close_button.setEnabled(True),
        call.tabs.setEnabled(True),
    ]
    assert flow.view.pending is None and flow.view.autostart_installed is enabled
    flow.graphics.assert_not_called()


def test_failed_environment_check_shows_error_before_restoring_controls_without_installing(configuration_flow):
    flow = configuration_flow
    start_install(flow)
    flow.future.set_exception(OSError("Python environment unavailable"))
    configure.ConfigurationDialog.finish_check(flow.view)
    assert flow.calls.mock_calls == [
        call.future.done(),
        call.timer.stop(),
        call.future.result(),
        call.warning(flow.view, "Configuration", "Python environment unavailable"),
        call.install_button.setEnabled(True),
        call.close_button.setEnabled(True),
        call.tabs.setEnabled(True),
    ]
    assert flow.view.pending is None
    flow.calls.install.assert_not_called()
    flow.calls.status.setText.assert_not_called()


def test_test_launch_records_child_before_reporting_started_and_restores_controls(configuration_flow):
    flow = configuration_flow
    configure.ConfigurationDialog.perform(flow.view, "Test launcher")
    flow.calls.executor.submit.assert_called_once_with(configure.test_launch, flow.config, flow.cancel)
    process = SimpleNamespace(pid=1234)
    flow.future.set_result(process)
    flow.calls.reset_mock()
    configure.ConfigurationDialog.finish_check(flow.view)
    assert flow.calls.mock_calls == [
        call.future.done(),
        call.timer.stop(),
        call.future.result(),
        call.processes.append(process),
        call.output.setPlainText("Test launch started (PID 1234).\nOutput is sent to stdout and stderr."),
        call.install_button.setEnabled(True),
        call.close_button.setEnabled(True),
        call.tabs.setEnabled(True),
    ]
    assert flow.view.pending is None
    flow.calls.install.assert_not_called()


def test_shutdown_rejects_touch_input_and_cancels_checks_before_executor_shutdown(configuration_flow):
    flow = configuration_flow
    start_install(flow)
    flow.view.touch_input = flow.calls.touch_input
    flow.view.cancel_check = flow.calls.cancel
    flow.calls.cancel.set.side_effect = flow.cancel.set
    configure.ConfigurationDialog.shutdown(flow.view)
    assert flow.calls.mock_calls == [
        call.touch_input.reject(),
        call.timer.stop(),
        call.running_timer.stop(),
        call.cancel.set(),
        call.future.cancel(),
        call.executor.shutdown(wait=False, cancel_futures=True),
    ]
    assert flow.cancel.is_set() and flow.future.cancelled() and flow.view.pending is None
    flow.calls.reset_mock()
    configure.ConfigurationDialog.finish_check(flow.view)
    assert flow.calls.mock_calls == []
    flow.graphics.assert_not_called()


@pytest.mark.parametrize("mode", ["idle", "busy", "keypad"])
def test_registered_interrupt_cancels_work_before_exit_then_restores_handler_and_closes(
    configuration_flow, monkeypatch, mode: str
):
    flow = configuration_flow
    dialog_type = configure.ConfigurationDialog
    view = flow.view
    if mode == "busy":
        start_install(flow)
    view.touch_input = flow.calls.touch_input if mode == "keypad" else None
    view.touch_mode = mode == "keypad"
    view.cancel_check = flow.calls.cancel
    flow.calls.cancel.set.side_effect = flow.cancel.set
    view.shutdown = partial(dialog_type.shutdown, view)
    view.show = flow.calls.show
    view.showMaximized = flow.calls.maximize
    original_handler = object()
    flow.calls.getsignal.return_value = original_handler
    flow.calls.dialog.return_value = view
    flow.calls.signal_timer_factory.return_value = flow.calls.signal_timer
    application = SimpleNamespace(
        exec=flow.calls.event_loop,
        exit=flow.calls.application_exit,
        setWindowIcon=flow.calls.application_icon,
        setApplicationDisplayName=flow.calls.application_name,
    )
    view.windowIcon = flow.calls.window_icon
    application_factory = Mock()
    application_factory.instance.return_value = application

    def event_loop():
        interrupt = flow.calls.signal.call_args.args[1]
        assert callable(interrupt)
        interrupt(configure.signal.SIGINT, None)
        return 130

    flow.calls.event_loop.side_effect = event_loop
    monkeypatch.setattr(configure, "QApplication", application_factory)
    monkeypatch.setattr(configure, "ConfigurationDialog", flow.calls.dialog)
    # Constructor and handler patch targets retain their public API spelling.
    # noinspection SpellCheckingInspection
    monkeypatch.setattr(configure, "QTimer", flow.calls.signal_timer_factory)
    # noinspection SpellCheckingInspection
    monkeypatch.setattr(configure.signal, "getsignal", flow.calls.getsignal)
    monkeypatch.setattr(configure.signal, "signal", flow.calls.signal)
    flow.calls.reset_mock()
    assert configure.main([]) == 130
    shutdown = ([call.touch_input.reject()] if mode == "keypad" else []) + [
        call.timer.stop(),
        call.running_timer.stop(),
        call.cancel.set(),
    ]
    first_shutdown = (
        shutdown
        + ([call.future.cancel()] if mode == "busy" else [])
        + [
            call.executor.shutdown(wait=False, cancel_futures=True),
        ]
    )
    final_shutdown = shutdown + [call.executor.shutdown(wait=False, cancel_futures=True)]
    assert flow.calls.mock_calls == [
        call.application_name("Configure PyCab"),
        call.dialog(),
        call.window_icon(),
        call.application_icon(flow.calls.window_icon.return_value),
        call.getsignal(configure.signal.SIGINT),
        call.signal(configure.signal.SIGINT, ANY),
        call.signal_timer_factory(view),
        call.signal_timer.timeout.connect(ANY),
        call.signal_timer.start(ANY),
        call.show(),
        *([call.maximize()] if mode == "keypad" else []),
        call.event_loop(),
        *first_shutdown,
        call.application_exit(130),
        call.signal_timer.stop(),
        call.signal(configure.signal.SIGINT, original_handler),
        *final_shutdown,
        call.close(),
    ]
    assert flow.cancel.is_set() and view.pending is None
    if mode == "busy":
        assert flow.future.cancelled()
    flow.calls.install.assert_not_called()
    application_factory.assert_not_called()


def test_canceled_preparation_never_installs_launcher_and_restores_controls(configuration_flow):
    flow = configuration_flow
    start_install(flow)
    flow.future.set_exception(CancelledError())
    configure.ConfigurationDialog.finish_check(flow.view)
    flow.calls.install.assert_not_called()
    flow.calls.warning.assert_not_called()
    flow.calls.output.setPlainText.assert_called_once_with("Setup canceled; no launcher was installed.")
    flow.calls.tabs.setEnabled.assert_called_once_with(True)
    assert flow.view.pending is None
