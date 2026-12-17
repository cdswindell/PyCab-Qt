"""Separate first-paint core capture control; never an application test."""

import signal

signal.alarm(30)
from tempfile import TemporaryDirectory
from PySide6.QtCore import QSettings

_qualification_settings = TemporaryDirectory(prefix="pycab-native-settings-")
QSettings.setDefaultFormat(QSettings.IniFormat)
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, _qualification_settings.name)
import sys
import traceback
from time import monotonic, sleep
from unittest.mock import Mock, patch
from PySide6.QtCore import QObject, QPointF, QTimer, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.components import ConsistComponent
from pytrain_ui.controls.steam_deck_input import DeckAction
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt.app import run_deck
from tests.ui.native_deck_support import native_window, populate_deck_store, visual_named, wait_until, when_native_ready
from tests.ui.native_row_size_steps import row_size_step

store = populate_deck_store()
failures = []
from tests.ui.native_deck_support import wait_for_native_target as ready_sort_target
from tests.ui.native_sort_activation import click_native_sort_and_wait
from tests.ui.native_accessory_timing import observe_scene, observed_signal, classifier, timer_at
from tests.ui.native_pointer_timing import pointer_event
from tests.ui.native_deck_timing import fire_single_shot, fire_scope_hold
from tests.ui.native_cab_readiness import observe_selected_cab
from PySide6.QtCore import QMetaObject


def sequential_double_tap(window, item, pointer, timer, signal, points, *, current, device=None, before_press=None):
    from PySide6.QtCore import QCoreApplication, QEvent, QTimer
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtTest import QTest
    from PySide6.QtQml import QQmlEngine, QQmlExpression
    import sys

    assert current() is item, "The gesture must start on the current target"
    assert timer.property("interval") == 400
    assert not timer.property("running"), "A previous tap must not contribute to this gesture"
    original_clock = timer.property("timeSource")
    receipts, queued_work = ([], [])

    def received():
        receipts.append(current() is item)

    signal.connect(received)
    try:
        QTimer.singleShot(0, lambda: queued_work.append(True))
        for logical_time, point in zip((10000, 10100), points, strict=True):
            assert current() is item, "The gesture target was replaced"
            expression = QQmlExpression(
                QQmlEngine.contextForObject(timer), timer, "timeSource = () => " + str(logical_time)
            )
            expression.evaluate()
            assert not expression.hasError(), expression.error().toString()
            if before_press is not None:
                before_press()
            for pressed in (True, False):
                if device is None:
                    event_type = QEvent.Type.MouseButtonPress if pressed else QEvent.Type.MouseButtonRelease
                    buttons = Qt.MouseButton.LeftButton if pressed else Qt.MouseButton.NoButton
                    event = QMouseEvent(
                        event_type,
                        QPointF(point),
                        QPointF(window.mapToGlobal(point.toPoint())),
                        Qt.MouseButton.LeftButton,
                        buttons,
                        Qt.KeyboardModifier.NoModifier,
                    )
                    QCoreApplication.sendEvent(window, event)
                else:
                    sequence = QTest.touchEvent(window, device, False)
                    if pressed:
                        sequence.press(0, point.toPoint(), window)
                    else:
                        sequence.release(0, point.toPoint(), window)
                    sequence.commit(False)
                assert pointer.property("pressed") is pressed, "Actual pointer state must follow each event"
                assert queued_work == [], "No event pump may consume the inter-tap interval"
        assert current() is item, "The completed gesture must retain its current target"
        assert receipts == [True], "Exactly one double gesture must originate on the current control"
    finally:
        primary = sys.exception()
        errors = []
        for cleanup in (lambda: signal.disconnect(received), lambda: timer.setProperty("timeSource", original_clock)):
            try:
                if cleanup() is False:
                    raise AssertionError("Gesture observer cleanup was not acknowledged")
            except BaseException as error:
                errors.append(error)
        if errors:
            if primary is None:
                primary = next((error for error in errors if not isinstance(error, Exception)), errors[0])
                raise primary
            cleanup_cancel = next((error for error in errors if not isinstance(error, Exception)), None)
            if isinstance(primary, Exception) and cleanup_cancel is not None:
                try:
                    cleanup_cancel.add_note("Original gesture failure: " + repr(primary))
                except BaseException:
                    pass
                raise cleanup_cancel
            for error in errors:
                try:
                    primary.add_note("Secondary gesture cleanup error: " + repr(error))
                except BaseException:
                    pass


import os
import faulthandler

faulthandler.enable()
faulthandler.dump_traceback_later(5, repeat=True)
from tests.ui.native_deck_support import when_native_ready, wait_for_native_target as ready_accessory_target
from tests.ui.accessory_haptic_sequence import accessory_haptic_sequence, AccessoryResponseReceipt
from tests.ui.native_accessory_timing import observe_scene, observed_signal
from tests.ui.native_pointer_timing import pointer_event
import json
from types import SimpleNamespace

completed = []
from PySide6.QtCore import QSettings, QTemporaryDir
from pytrain_ui.qt import haptics as haptics_module

original_feedback = haptics_module.HapticFeedback


class Output:
    available = True

    def __init__(self):
        self.calls = 0
        self.callback = None

    def set_availability_callback(self, callback):
        self.callback = callback

    def set_available(self, available):
        self.available = available
        if self.callback:
            self.callback()

    def press(self):
        self.calls += 1

    def close(self):
        pass


output = Output()
feedback_offset = [0.0]


def feedback_time():
    return monotonic() + feedback_offset[0]


def advance_feedback():
    feedback_offset[0] += original_feedback.MIN_PRESS_INTERVAL + 0.001


temporary = QTemporaryDir()
settings = QSettings(temporary.path() + "/haptics.ini", QSettings.Format.IniFormat)


def create_feedback(*args, **kwargs):
    kwargs.update(headless=False, output_factory=lambda: output, clock=feedback_time)
    return original_feedback(settings, *args, **kwargs)


haptics_module.HapticFeedback = create_feedback


def descendants(item):
    yield item
    for child in item.childItems():
        yield from descendants(child)


def factory(argv):
    app = QGuiApplication(argv)

    def checks():
        import ctypes
        import json
        from pathlib import Path
        import resource

        status = {}
        for line in Path("/proc/self/status").read_text().splitlines():
            key, _, value = line.partition(":")
            if key in {"VmPeak", "VmSize", "VmHWM", "VmRSS", "RssAnon", "RssFile", "RssShmem", "Threads"}:
                status[key] = value.strip()
        receipt = {
            "diagnostic_control": "deliberate SIGSEGV after actual PyCab first paint; not an application testcase",
            "memory_status": status,
            "smaps_rollup": Path("/proc/self/smaps_rollup").read_text(),
            "coredump_filter": Path("/proc/self/coredump_filter").read_text().strip(),
            "core_limits": resource.getrlimit(resource.RLIMIT_CORE),
            "file_limits": resource.getrlimit(resource.RLIMIT_FSIZE),
        }
        Path(os.environ["CAPTURE_QUALIFICATION_RECEIPT"]).write_text(json.dumps(receipt, indent=2) + "\n")
        print("REPRESENTATIVE_FIRST_PAINT_CAPTURE_READY", flush=True)
        ctypes.string_at(0)
        raise AssertionError("The deliberate diagnostic fault did not terminate the process")

    when_native_ready(
        app,
        checks,
        window_query=lambda: next((w for w in app.allWindows() if w.property("leftPane") is not None), None),
        on_failure=failures.append,
    )
    return app


with (
    patch(
        "pytrain.accessories.configured_accessory.ConfiguredAccessorySet.from_file",
        return_value=SimpleNamespace(configured_all=lambda: []),
    ),
    patch("PySide6.QtGui.QGuiApplication", side_effect=factory),
    patch("pytrain.comm.command_listener.CommandDispatcher.get", return_value=Mock()),
    patch("pytrain.protocol.command_req.CommandReq.send"),
    patch("pytrain.protocol.sequence.ramp_speed_req.RampSpeedReq.send"),
    patch("pytrain.pdi.pdi_req.PdiReq.send"),
    patch("pytrain_ui.qt.session.restore_engine", return_value=None),
    patch("pytrain_ui.qt.session.save_engine"),
    patch("pytrain_ui.qt.deck.SteamDeckInputProvider.start"),
    patch("pytrain_ui.qt.deck.SteamDeckInputProvider.stop") as stop,
):
    result = run_deck(CommandScope.ENGINE, 1, [], full_screen=False)
    stop.assert_called_once_with()
assert result == 0
assert completed == [True], "Haptic native checks did not complete"
sys.exit(1 if failures else 0)
