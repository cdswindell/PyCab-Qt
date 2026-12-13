"""A row-size yield completes only after returning through the selected executor."""

from types import SimpleNamespace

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
def test_executor_return_cannot_acknowledge_or_resume_unfinished_steps(native_steps, exit_code):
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
