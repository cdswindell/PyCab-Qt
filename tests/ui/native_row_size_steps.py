#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Return native row-size transitions to the real application dispatcher."""

from dataclasses import dataclass
from types import GeneratorType
from typing import Callable
from weakref import ref

from PySide6.QtCore import QObject, QTimer, Qt, Slot
from shiboken6 import isValid


@dataclass(frozen=True)
class RowSizeStep:
    preferences: ref
    size: str


def row_size_step(preferences, size):
    """Yield this intent; resumption follows completion, never a desired-value wait."""
    return RowSizeStep(ref(preferences), size)


@dataclass(frozen=True)
class RowSizeUiStep(RowSizeStep):
    activate: Callable[[], object]


def row_size_ui_step(preferences, size, activate):
    """Perform the real UI action once, then await its own issued intent."""
    return RowSizeUiStep(ref(preferences), size, activate)


class NativeRowSizeSteps(QObject):
    def __init__(self, application, steps, completed, failed):
        super().__init__(application)
        self._steps = steps
        self._completed = completed
        self._failed = failed
        self._current = None
        self._request_issued = False
        self._ui_revision = None
        self._ui_tokens = set()
        self._connection = None
        self._closed = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._advance)
        self._timer.start(0)

    def _disconnect(self):
        connection, self._connection = self._connection, None
        if connection is not None:
            assert QObject.disconnect(connection) is not False, "The native step observation must disconnect"

    # This test-only observer uses the existing private primitive revision,
    # rather than adding a production generation API solely for the harness.
    # noinspection PyProtectedMember
    @Slot()
    def _state_changed(self):
        if self._closed or self._current is None or not self._request_issued:
            return
        failed = self._failed
        try:
            preferences = self._current.preferences()
            assert preferences is not None and isValid(preferences), "The row-size transition owner was retired"
            if isinstance(self._current, RowSizeUiStep):
                assert preferences._guard._revision == self._ui_revision, (
                    "The current native row-size intent was replaced"
                )
            if preferences.pending:
                return
            assert not preferences.changeStatus, preferences.changeStatus
            assert preferences.preferredSize == self._current.size, "The completed row-size intent was not applied"
            self._disconnect()
            self._current = None
            self._request_issued = False
            self._timer.start(0)
        except Exception as error:
            self._report(error, failed)
        except BaseException as primary:
            self._close_after_primary(primary)
            raise

    def _close_after_primary(self, primary):
        try:
            self.close()
        except BaseException as cleanup:
            primary.add_note("Native step cleanup failed: " + type(cleanup).__name__)

    def _report(self, error, failed=None):
        callback = self._failed if failed is None else failed
        self._close_after_primary(error)
        if callback is None:
            raise error
        try:
            callback(error)
        except BaseException as reporting:
            error.add_note("Native step failure reporting failed: " + type(reporting).__name__)
            raise error from None

    # Existing private token/revision primitives witness retirement/admission;
    # the test driver never forces retirement or publishes a replacement intent.
    # noinspection PyProtectedMember
    @Slot()
    def _advance(self):
        if self._closed:
            return
        failed = self._failed
        try:
            if self._current is None:
                try:
                    step = next(self._steps)
                except StopIteration:
                    completed = self._completed
                    self.close()
                    completed()
                    return
                assert isinstance(step, RowSizeStep), "Native checks yielded an unsupported transition"
                self._current = step
                self._request_issued = False
                self._ui_revision = None
                self._ui_tokens = set()
                if isinstance(step, RowSizeUiStep):
                    preferences = step.preferences()
                    assert preferences is not None and isValid(preferences), "The row-size transition owner was retired"
                    self._ui_tokens = set(preferences._guard._tokens)
                # Let the generator's construction/assertion callback RETURN
                # before initiating the intent in its own short dispatcher turn.
                self._timer.start(0)
                return
            step = self._current
            preferences = step.preferences()
            assert preferences is not None and isValid(preferences), "The row-size transition owner was retired"
            if isinstance(step, RowSizeUiStep):
                # A previous long test callback can retain the bounded observer
                # backlog until its deferred retirements run normally. Do not
                # click a disabled/busy selector, retry the action, or force DD.
                guard = preferences._guard
                if guard._saturated or self._ui_tokens.intersection(guard._tokens):
                    self._timer.start(0)
                    return
                revision = guard._revision
                self._connection = preferences.guardChanged.connect(
                    self._state_changed, Qt.ConnectionType.QueuedConnection
                )
                step.activate()
                assert guard._revision == revision + 1, "The native row-size action did not issue exactly one intent"
                self._ui_revision = guard._revision
                self._request_issued = True
            else:
                self._request_issued = True
                self._connection = preferences.guardChanged.connect(
                    self._state_changed, Qt.ConnectionType.QueuedConnection
                )
                preferences.setPreferredSize(step.size)
        except Exception as error:
            self._report(error, failed)
            return
        except BaseException as primary:
            self._close_after_primary(primary)
            raise
        # The state observer owns its reporting boundary; do not report a
        # reporter failure again through this caller.
        self._state_changed()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        steps, self._steps = self._steps, None
        self._current = None
        self._request_issued = False
        self._ui_revision = None
        self._ui_tokens.clear()
        self._completed = self._failed = None
        errors = []

        def attempt(action):
            try:
                action()
            except BaseException as error:
                errors.append(error)

        attempt(self._timer.stop)
        attempt(self._disconnect)
        if isinstance(steps, GeneratorType):
            attempt(steps.close)
        attempt(self.deleteLater)
        if errors:
            primary = errors[0]
            for secondary in errors[1:]:
                primary.add_note("Native step cleanup also failed: " + type(secondary).__name__)
            raise primary


def finish_component_row_size(preferences, *, _loop_factory=None):
    """Complete a direct component driver's already-returned native UI action.

    These standalone harnesses do not run app.exec. Enter a real Qt loop after
    the native click/setter has returned; never force deferred-delete events or
    use this helper from an application's still-active checks callback.
    """
    from PySide6.QtCore import QCoreApplication, QEventLoop, QThread

    assert QThread.currentThread().loopLevel() == 0, "Component transitions require an outside-callback driver"
    if preferences.pending:
        loop = (QEventLoop if _loop_factory is None else _loop_factory)(QCoreApplication.instance())
        deadline = connection = timeout_connection = None
        expired = []
        retired = False

        def state_changed():
            if retired:
                return
            if not preferences.pending:
                loop.quit()

        def timed_out():
            if retired:
                return
            expired.append(True)
            loop.quit()

        primary = None
        try:
            deadline = QTimer(loop)
            deadline.setSingleShot(True)
            connection = preferences.guardChanged.connect(state_changed, Qt.ConnectionType.QueuedConnection)
            timeout_connection = deadline.timeout.connect(timed_out)
            deadline.start(4000)
            loop.exec()
            assert not expired, "The component row-size transition did not finish"
        except BaseException as error:
            primary = error
        finally:
            # Disconnect cannot retract a Qt call already queued for delivery.
            retired = True

        def disconnect(current):
            if current is not None:
                assert QObject.disconnect(current) is not False, "The component transition observation must disconnect"

        errors = []
        for action in (
            lambda: deadline.stop() if deadline is not None else None,
            lambda: disconnect(connection),
            lambda: disconnect(timeout_connection),
            loop.deleteLater,
        ):
            try:
                action()
            except BaseException as error:
                errors.append(error)
        if primary is None and errors:
            primary = errors.pop(0)
        if primary is not None:
            for cleanup in errors:
                primary.add_note("Component row-size cleanup failed: " + type(cleanup).__name__)
            raise primary
    assert not preferences.pending and not preferences.changeStatus, preferences.changeStatus
