#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""A row-size yield completes only after returning through the selected executor."""

from types import SimpleNamespace
from typing import Callable

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QObject, QTimer, Signal

from tests.ui.native_deck_support import when_native_ready
from tests.ui.native_row_size_steps import NativeRowSizeSteps, row_size_step, row_size_ui_step


# This graphics-free double implements Qt's exact readiness method names.
# noinspection PyPep8Naming
class ReadyWindow(QObject):
    frameSwapped = Signal()

    @staticmethod
    def isVisible():
        return True

    @staticmethod
    def isExposed():
        return True

    @staticmethod
    def isSceneGraphInitialized():
        return True

    def update(self):
        self.frameSwapped.emit()


class Preferences(QObject):
    guardChanged = Signal()

    def __init__(self, application, events, complete):
        super().__init__(application)
        self.pending = False
        self.preferredSize = "large"
        self.changeStatus = ""
        self.events = events
        self.complete = complete

    # The adapter deliberately calls the production Qt slot spelling.
    # noinspection PyPep8Naming
    def setPreferredSize(self, size):
        self.events.append("requested")
        self.pending = True
        self.guardChanged.emit()
        if self.complete:

            def committed():
                self.events.append("committed")
                self.preferredSize = size
                self.pending = False
                self.guardChanged.emit()

            QTimer.singleShot(0, committed)


@pytest.fixture
def native_steps():
    application = QCoreApplication.instance() or QCoreApplication([])
    previous_exec = vars(application).get("exec")
    previous_admission = vars(application).pop("_native_mainloop_admission", None)
    if previous_exec is not None:
        del application.exec
    window = ReadyWindow(application)
    owners = [window]
    try:
        yield SimpleNamespace(application=application, window=window, owners=owners)
    finally:
        if previous_exec is not None:
            application.exec = previous_exec
        elif "exec" in vars(application):
            del application.exec
        if previous_admission is not None:
            application._native_mainloop_admission = previous_admission
        else:
            vars(application).pop("_native_mainloop_admission", None)
        for owner in owners:
            owner.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def schedule(context, checks, failures):
    when_native_ready(
        context.application,
        checks,
        window_query=lambda: context.window,
        on_failure=failures.append,
    )


def test_yield_preserves_order_and_completion_after_real_dispatch(native_steps):
    application = native_steps.application
    events, failures = [], []
    preferences = Preferences(application, events, True)
    native_steps.owners.append(preferences)

    def checks():
        try:
            events.append("before")
            yield row_size_step(preferences, "small")
            events.append("after")
            assert not preferences.pending and preferences.preferredSize == "small"
        finally:
            events.append("closed")
            application.quit()

    schedule(native_steps, checks, failures)
    assert application.exec() == 0
    assert not failures
    assert events == ["before", "requested", "committed", "after", "closed"]


@pytest.mark.parametrize("exit_code", [0, 1])
def test_executor_return_cannot_acknowledge_or_resume_unfinished_steps(native_steps, exit_code: int):
    application = native_steps.application
    events, failures = [], []
    preferences = Preferences(application, events, False)
    native_steps.owners.append(preferences)

    def checks():
        try:
            events.append("before")
            yield row_size_step(preferences, "small")
            events.append("unexpected-resumption")
        finally:
            events.append("closed")

    preferences.guardChanged.connect(lambda: QTimer.singleShot(0, lambda: application.exit(exit_code)))
    schedule(native_steps, checks, failures)
    if exit_code == 0:
        with pytest.raises(AssertionError, match="returned before scheduled checks"):
            application.exec()
    else:
        assert application.exec() == 1, "The selected executor's nonzero result remains authoritative"
    preferences.pending = False
    preferences.preferredSize = "small"
    preferences.guardChanged.emit()
    application.processEvents()
    assert events == ["before", "requested", "closed"]
    assert not failures


def test_rejected_row_intent_fails_instead_of_resuming(native_steps):
    application = native_steps.application
    events, failures = [], []
    preferences = Preferences(application, events, False)
    native_steps.owners.append(preferences)

    def reject():
        preferences.changeStatus = "deliberately rejected current intent"
        preferences.pending = False

    preferences.guardChanged.connect(reject)

    def checks():
        try:
            yield row_size_step(preferences, "small")
            events.append("unexpected-resumption")
        finally:
            events.append("closed")

    schedule(native_steps, checks, failures)
    assert application.exec() == 1
    assert len(failures) == 1 and "deliberately rejected current intent" in failures[0]
    assert events == ["requested", "closed"]


# Directly exercising cancellation avoids asking Qt to print/swallow a Python
# BaseException. The adapter must retire its timer and propagate it unchanged.
# noinspection PyProtectedMember
def test_genuine_step_cancellation_closes_iterator_and_propagates(native_steps):
    events, failures = [], []

    def steps():
        try:
            yield from ()
            raise KeyboardInterrupt("cancel current steps")
        finally:
            events.append("closed")

    runner = NativeRowSizeSteps(native_steps.application, steps(), lambda: events.append("completed"), failures.append)
    with pytest.raises(KeyboardInterrupt, match="cancel current steps"):
        runner._advance()
    assert events == ["closed"] and not failures
    assert runner._closed and not runner._timer.isActive()


# Queued signals survive disconnect; the previous completed request must not
# acknowledge a new step before that new intent has even been initiated.
# noinspection PyProtectedMember
def test_previous_publication_cannot_complete_a_yielded_but_unissued_step(native_steps):
    application = native_steps.application
    events, failures = [], []
    preferences = Preferences(application, events, False)
    native_steps.owners.append(preferences)

    def steps():
        yield row_size_step(preferences, "small")
        events.append("first-completed")
        yield row_size_step(preferences, "small")
        events.append("unexpected-second-completion")

    runner = NativeRowSizeSteps(application, steps(), lambda: events.append("completed"), failures.append)
    try:
        runner._advance()
        runner._timer.stop()
        runner._advance()
        preferences.pending = False
        preferences.preferredSize = "small"
        runner._state_changed()
        runner._timer.stop()
        runner._advance()
        runner._timer.stop()
        assert runner._current is not None and not runner._request_issued
        runner._state_changed()
        assert runner._current is not None and not runner._request_issued
        assert events == ["requested", "first-completed"] and not failures
    finally:
        runner.close()


# The narrow UI adapter observes the private real-guard admission revision;
# this plain double deliberately exposes only those primitive observations.
# noinspection PyProtectedMember
def ui_preferences(context, events):
    preferences = Preferences(context.application, events, False)
    preferences._guard = SimpleNamespace(_revision=0, _saturated=False, _tokens=set())
    context.owners.append(preferences)
    return preferences


# noinspection PyProtectedMember
@pytest.mark.parametrize("complete_before_return", [False, True])
def test_ui_step_awaits_its_single_real_action_without_resubmitting_setter(native_steps, complete_before_return):
    application = native_steps.application
    events, failures = [], []
    preferences = ui_preferences(native_steps, events)

    def activate():
        events.append("native-action")
        # The picker click can pump an old queued change before its option
        # actually issues a request. Neither notification can resume the step.
        preferences.guardChanged.emit()
        application.processEvents()
        assert "after" not in events and not failures
        preferences._guard._revision += 1
        preferences.pending = True
        preferences.guardChanged.emit()

        def commit():
            events.append("ui-committed")
            preferences.preferredSize = "small"
            preferences.pending = False
            preferences.guardChanged.emit()

        if complete_before_return:
            commit()
            application.processEvents()
            assert "after" not in events and not failures
        else:
            QTimer.singleShot(0, commit)
        events.append("action-return")

    def checks():
        try:
            events.append("before")
            yield row_size_ui_step(preferences, "small", activate)
            events.append("after")
        finally:
            events.append("closed")
            application.quit()

    schedule(native_steps, checks, failures)
    assert application.exec() == 0
    assert not failures
    middle = ["ui-committed", "action-return"] if complete_before_return else ["action-return", "ui-committed"]
    assert events == ["before", "native-action", *middle, "after", "closed"]


@pytest.mark.parametrize("missing_target", [False, True])
def test_ui_step_without_admission_fails_instead_of_completing(native_steps, missing_target):
    application = native_steps.application
    events, failures = [], []
    preferences = ui_preferences(native_steps, events)
    if not missing_target:
        preferences.preferredSize = "small"  # An old matching value is not new UI admission.

    def activate():
        events.append("native-action")
        if missing_target:
            raise StopIteration("missing native selector")

    def checks():
        try:
            yield row_size_ui_step(preferences, "small", activate)
            events.append("unexpected-resumption")
        finally:
            events.append("closed")

    schedule(native_steps, checks, failures)
    assert application.exec() == 1
    assert len(failures) == 1
    assert ("missing native selector" if missing_target else "did not issue exactly one intent") in failures[0]
    assert events == ["native-action", "closed"]


# Queued prior signals and saturation retirement cannot initiate/retry the actual
# UI action or acknowledge it before the current request has been observed.
# noinspection PyProtectedMember
@pytest.mark.parametrize("replaced", [False, True])
@pytest.mark.parametrize("saturated", [False, True])
def test_ui_step_waits_for_retirement_and_rejects_prior_publication(native_steps, replaced, saturated):
    events, failures = [], []
    preferences = ui_preferences(native_steps, events)
    preferences._guard._saturated = saturated
    preferences._guard._tokens = {31}

    def activate():
        events.append("native-action")
        preferences._guard._revision += 1
        preferences.pending = True

    def steps():
        yield row_size_ui_step(preferences, "small", activate)
        events.append("after")

    runner = NativeRowSizeSteps(native_steps.application, steps(), lambda: events.append("completed"), failures.append)
    try:
        runner._advance()
        runner._timer.stop()
        runner._advance()
        runner._timer.stop()
        runner._state_changed()
        assert not events and not runner._request_issued
        preferences._guard._saturated = False
        # A new dispatch token cannot be mistaken for the still-active prior
        # callback, nor must it prevent the current UI action from initiating.
        preferences._guard._tokens = {32}
        runner._advance()
        runner._timer.stop()
        runner._state_changed()
        assert events == ["native-action"] and runner._current is not None
        preferences.preferredSize = "small"
        preferences.pending = False
        if replaced:
            preferences._guard._revision += 1
        runner._state_changed()
        runner._timer.stop()
        runner._advance()
        if replaced:
            assert events == ["native-action"] and len(failures) == 1
            assert "current native row-size intent was replaced" in str(failures[0])
        else:
            assert events == ["native-action", "after", "completed"] and not failures
    finally:
        runner.close()


# Direct calls keep deliberate callback faults out of Qt's exception printer.
# noinspection PyProtectedMember
def test_completed_callback_failure_reports_the_original_once_after_close(native_steps):
    primary = RuntimeError("original completed callback failure")
    failures = []

    def completed():
        raise primary

    runner = NativeRowSizeSteps(native_steps.application, (item for item in ()), completed, failures.append)
    native_steps.owners.append(runner)
    runner._advance()
    assert failures == [primary]
    assert runner._closed and not runner._timer.isActive()
    assert runner._steps is None and runner._completed is None and runner._failed is None


# noinspection PyProtectedMember
@pytest.mark.parametrize("fault", ["false", "raise"])
def test_step_close_attempts_generator_and_releases_callbacks_after_disconnect_fault(
    native_steps, monkeypatch, fault: str
):
    from tests.ui import native_row_size_steps as module

    events = []

    def steps():
        try:
            yield object()
        finally:
            events.append("generator-closed")

    iterator = steps()
    next(iterator)
    runner = NativeRowSizeSteps(native_steps.application, iterator, lambda: None, lambda _error: None)
    native_steps.owners.append(runner)
    connection = object()
    runner._connection = connection

    def disconnect(current):
        assert current is connection
        events.append("disconnect")
        if fault == "raise":
            raise RuntimeError("controlled disconnect failure")
        return False

    monkeypatch.setattr(module, "QObject", SimpleNamespace(disconnect=disconnect))
    with pytest.raises((AssertionError, RuntimeError)):
        runner.close()
    assert events == ["disconnect", "generator-closed"]
    assert runner._connection is None and runner._steps is None and runner._current is None
    assert runner._completed is None and runner._failed is None and not runner._timer.isActive()
    runner.close()
    runner._advance()
    runner._state_changed()
    assert events == ["disconnect", "generator-closed"], "Closed observations must not resume or repeat cleanup"


# noinspection PyProtectedMember
def test_step_cancellation_survives_secondary_disconnect_failure(native_steps, monkeypatch):
    from tests.ui import native_row_size_steps as module

    primary = KeyboardInterrupt("original generator cancellation")
    events = []

    def steps():
        try:
            yield from ()
            raise primary
        finally:
            events.append("generator-closed")

    failures = []
    runner = NativeRowSizeSteps(native_steps.application, steps(), lambda: None, failures.append)
    native_steps.owners.append(runner)
    runner._connection = object()

    def disconnect(_connection):
        raise RuntimeError("secondary disconnect failure")

    monkeypatch.setattr(module, "QObject", SimpleNamespace(disconnect=disconnect))
    with pytest.raises(KeyboardInterrupt) as caught:
        runner._advance()
    assert caught.value is primary and not failures
    assert primary.__notes__ == ["Native step cleanup failed: RuntimeError"]
    assert events == ["generator-closed"]
    assert runner._closed and runner._steps is None and runner._failed is None


# noinspection PyProtectedMember
def test_step_close_keeps_first_failure_and_attempts_every_owned_cleanup_stage(native_steps, monkeypatch):
    from tests.ui import native_row_size_steps as module

    events = []
    primary = RuntimeError("original timer cleanup failure")

    def steps():
        try:
            yield object()
        finally:
            events.append("generator-close")
            raise ValueError("secondary generator cleanup failure")

    iterator = steps()
    next(iterator)
    runner = NativeRowSizeSteps(native_steps.application, iterator, lambda: None, lambda _error: None)
    native_steps.owners.append(runner)
    runner._connection = object()
    runner._ui_revision, runner._ui_tokens = 9, {31}
    stop, delete = runner._timer.stop, runner.deleteLater

    def timer_stop():
        events.append("timer-stop")
        stop()
        raise primary

    def disconnect(_connection):
        events.append("disconnect")
        return False

    def delete_later():
        events.append("delete-later")
        delete()
        raise KeyError("secondary deferred cleanup failure")

    monkeypatch.setattr(runner._timer, "stop", timer_stop)
    monkeypatch.setattr(module, "QObject", SimpleNamespace(disconnect=disconnect))
    monkeypatch.setattr(runner, "deleteLater", delete_later)
    with pytest.raises(RuntimeError) as caught:
        runner.close()
    assert caught.value is primary
    assert events == ["timer-stop", "disconnect", "generator-close", "delete-later"]
    assert primary.__notes__ == [
        "Native step cleanup also failed: AssertionError",
        "Native step cleanup also failed: ValueError",
        "Native step cleanup also failed: KeyError",
    ]
    assert runner._steps is None and runner._current is None and runner._connection is None
    assert (
        runner._failed is None and runner._completed is None and runner._ui_revision is None and not runner._ui_tokens
    )
    # The injected always-raising cleanup is bypassed by the real closed flag.
    # noinspection PyUnreachableCode
    runner.close()
    # noinspection PyUnreachableCode
    assert len(events) == 4


# noinspection PyProtectedMember
def test_step_error_reporting_retains_original_when_cleanup_and_reporter_both_fail(native_steps, monkeypatch):
    from tests.ui import native_row_size_steps as module

    primary = RuntimeError("original completed callback failure")
    reported = []

    def completed():
        raise primary

    def failed(error):
        reported.append(error)
        raise KeyError("secondary failure reporter error")

    def disconnect(_connection):
        raise ValueError("secondary disconnect failure")

    runner = NativeRowSizeSteps(native_steps.application, (item for item in ()), completed, failed)
    native_steps.owners.append(runner)
    # Successful close first makes completed raise; a second close is idempotent.
    with pytest.raises(RuntimeError) as caught:
        runner._advance()
    assert caught.value is primary and reported == [primary]
    assert primary.__notes__ == ["Native step failure reporting failed: KeyError"]
    assert runner._closed and runner._steps is None and runner._failed is None
    # An ordinary error with a live connection keeps that primary over cleanup failure too.
    original = AssertionError("original step failure")
    runner = NativeRowSizeSteps(native_steps.application, (item for item in ()), lambda: None, reported.append)
    native_steps.owners.append(runner)
    runner._connection = object()
    monkeypatch.setattr(module, "QObject", SimpleNamespace(disconnect=disconnect))
    runner._report(original)
    assert reported[-1] is original and original.__notes__ == ["Native step cleanup failed: ValueError"]
    assert runner._closed and runner._connection is None


# Direct cancellation also covers the queued-state callback's exception boundary.
# noinspection PyProtectedMember
def test_state_observation_cancellation_is_not_replaced_by_disconnect_error(native_steps, monkeypatch):
    from tests.ui import native_row_size_steps as module

    primary = KeyboardInterrupt("original state callback cancellation")
    failures = []

    def preferences():
        raise primary

    runner = NativeRowSizeSteps(native_steps.application, (item for item in ()), lambda: None, failures.append)
    native_steps.owners.append(runner)
    runner._current = SimpleNamespace(preferences=preferences)
    runner._request_issued = True
    runner._connection = object()

    def disconnect(_connection):
        raise RuntimeError("secondary disconnect error")

    monkeypatch.setattr(module, "QObject", SimpleNamespace(disconnect=disconnect))
    with pytest.raises(KeyboardInterrupt) as caught:
        runner._state_changed()
    assert caught.value is primary and not failures
    assert primary.__notes__ == ["Native step cleanup failed: RuntimeError"]
    assert runner._closed and runner._current is None and runner._connection is None


# This QObject-backed loop double leaves display/dispatcher choreography explicit.
# noinspection PyProtectedMember
@pytest.mark.parametrize("fault", ["none", "false", "raise", "cancellation"])
def test_component_loop_cleans_both_connections_and_preserves_primary(native_steps, monkeypatch, fault: str):
    from shiboken6 import isValid
    from tests.ui import native_row_size_steps as module

    events, loops, retired = [], [], []
    preferences = Preferences(native_steps.application, [], False)
    native_steps.owners.append(preferences)
    preferences.pending = True
    primary = KeyboardInterrupt("original component cancellation")
    actual_disconnect: Callable[[object], bool] = module.QObject.disconnect

    # Exact Qt event-loop method spelling is required by the injected seam.
    # noinspection PyPep8Naming
    class ComponentLoop(QObject):
        @staticmethod
        def exec():
            events.append("exec")
            if fault == "cancellation":
                raise primary
            preferences.pending = False
            preferences.guardChanged.emit()
            QCoreApplication.processEvents()
            return 0

        @staticmethod
        def quit():
            events.append("quit")

        def deleteLater(self):
            events.append("delete-later")
            super().deleteLater()

    def factory(parent):
        assert parent is native_steps.application
        owned_loop = ComponentLoop(parent)
        owned_loop.destroyed.connect(lambda *_arguments: retired.append(True))
        loops.append(owned_loop)
        return owned_loop

    def disconnect(connection):
        events.append("disconnect")
        result = actual_disconnect(connection)
        if events.count("disconnect") == 1:
            if fault == "false":
                return False
            if fault in {"raise", "cancellation"}:
                raise ValueError("secondary component disconnect failure")
        return result

    monkeypatch.setattr(module, "QObject", SimpleNamespace(disconnect=disconnect))
    try:
        if fault == "none":
            module.finish_component_row_size(preferences, _loop_factory=factory)
        elif fault == "cancellation":
            with pytest.raises(KeyboardInterrupt) as caught:
                module.finish_component_row_size(preferences, _loop_factory=factory)
            assert caught.value is primary
            assert primary.__notes__ == ["Component row-size cleanup failed: ValueError"]
        else:
            with pytest.raises((AssertionError, ValueError)):
                module.finish_component_row_size(preferences, _loop_factory=factory)
        assert events[-3:] == ["disconnect", "disconnect", "delete-later"]
        before = list(events)
        preferences.guardChanged.emit()
        QCoreApplication.processEvents()
        assert events == before, "A retired component observation must not receive later publications"
    finally:
        for loop in loops:
            if isValid(loop):
                # A failed assertion in this test must still retire its own native graph.
                QObject.deleteLater(loop)
                QCoreApplication.sendPostedEvents(loop, QEvent.Type.DeferredDelete)
    assert retired == [True]


def test_component_registration_failure_still_retires_its_owned_loop(native_steps):
    from shiboken6 import isValid
    from tests.ui import native_row_size_steps as module

    primary = RuntimeError("original component registration failure")
    loops, events, retired = [], [], []

    def connect(*_args):
        events.append("connect")
        raise primary

    preferences = SimpleNamespace(pending=True, changeStatus="", guardChanged=SimpleNamespace(connect=connect))

    # Preserve the Qt method spelling at this owned dispatcher seam.
    # noinspection PyPep8Naming
    class ComponentLoop(QObject):
        def exec(self):
            raise AssertionError("A failed registration must not enter its dispatcher")

        def quit(self):
            raise AssertionError("An unregistered dispatcher cannot receive a completion")

        def deleteLater(self):
            events.append("delete-later")
            super().deleteLater()

    def factory(parent):
        assert parent is native_steps.application
        owned_loop = ComponentLoop(parent)
        owned_loop.destroyed.connect(lambda *_args: retired.append(True))
        loops.append(owned_loop)
        return owned_loop

    try:
        with pytest.raises(RuntimeError) as caught:
            module.finish_component_row_size(preferences, _loop_factory=factory)
        assert caught.value is primary and events == ["connect", "delete-later"]
    finally:
        for loop in loops:
            if isValid(loop):
                QObject.deleteLater(loop)
                QCoreApplication.sendPostedEvents(loop, QEvent.Type.DeferredDelete)
    assert retired == [True]


# noinspection PyProtectedMember
def test_nested_state_failure_is_reported_once_when_reporter_raises(native_steps, monkeypatch):
    preferences = Preferences(native_steps.application, [], False)
    native_steps.owners.append(preferences)
    monkeypatch.setattr(preferences, "setPreferredSize", lambda _size: None)
    reported = []

    def steps():
        yield row_size_step(preferences, "small")

    def failed(error):
        reported.append(error)
        raise KeyError("reporter failure")

    runner = NativeRowSizeSteps(native_steps.application, steps(), lambda: None, failed)
    native_steps.owners.append(runner)
    runner._advance()
    runner._timer.stop()
    with pytest.raises(AssertionError, match="completed row-size intent was not applied") as caught:
        runner._advance()
    assert reported == [caught.value]
    assert caught.value.__notes__ == ["Native step failure reporting failed: KeyError"]
    assert runner._closed and runner._failed is None and runner._current is None


@pytest.mark.parametrize("queued", ["state", "timeout"])
def test_component_callback_queued_before_return_is_inert_after_retirement(native_steps, monkeypatch, queued: str):
    from shiboken6 import isValid
    from tests.ui import native_row_size_steps as module

    events, loops, timeout_callbacks = [], [], []

    def timer_factory(parent):
        timer = QTimer(parent)

        def connect(callback):
            timeout_callbacks.append(callback)
            return timer.timeout.connect(callback)

        return SimpleNamespace(
            setSingleShot=timer.setSingleShot,
            timeout=SimpleNamespace(connect=connect),
            start=timer.start,
            stop=timer.stop,
        )

    if queued == "timeout":
        monkeypatch.setattr(module, "QTimer", timer_factory)

    class ComponentPreferences(QObject):
        guardChanged = Signal()
        changeStatus = ""
        pending_value = True

        @property
        def pending(self):
            events.append("pending-query")
            return self.pending_value

    preferences = ComponentPreferences(native_steps.application)
    native_steps.owners.append(preferences)

    # Match the real owned event loop's Qt method spelling.
    # noinspection PyPep8Naming
    class ComponentLoop(QObject):
        @staticmethod
        def exec():
            preferences.pending_value = False
            if queued == "state":
                preferences.guardChanged.emit()
            else:
                assert len(timeout_callbacks) == 1
                # Queue the connected callable itself before disconnect, not a
                # later signal emission which disconnect could simply suppress.
                QTimer.singleShot(0, timeout_callbacks[0])
            events.append("executor-return")
            return 0

        @staticmethod
        def quit():
            events.append("quit")

        def deleteLater(self):
            events.append("delete-later")
            super().deleteLater()

    def factory(parent):
        owned_loop = ComponentLoop(parent)
        loops.append(owned_loop)
        return owned_loop

    try:
        module.finish_component_row_size(preferences, _loop_factory=factory)
        before = list(events)
        QCoreApplication.processEvents()
        assert events == before, "Queued retired callbacks must not query preferences or quit the old loop"
        assert "executor-return" in events and "delete-later" in events and "quit" not in events
    finally:
        for loop in loops:
            if isValid(loop):
                QObject.deleteLater(loop)
                QCoreApplication.sendPostedEvents(loop, QEvent.Type.DeferredDelete)
