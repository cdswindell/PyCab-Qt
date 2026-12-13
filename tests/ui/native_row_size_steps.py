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
        if self._connection is not None:
            QObject.disconnect(self._connection)
            self._connection = None

    # This test-only observer uses the existing private primitive revision,
    # rather than adding a production generation API solely for the harness.
    # noinspection PyProtectedMember
    @Slot()
    def _state_changed(self):
        if self._closed or self._current is None or not self._request_issued:
            return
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
            self._report(error)
        except BaseException:
            self.close()
            raise

    def _report(self, error):
        failed = self._failed
        self.close()
        failed(error)

    # Existing private token/revision primitives witness retirement/admission;
    # the test driver never forces retirement or publishes a replacement intent.
    # noinspection PyProtectedMember
    @Slot()
    def _advance(self):
        if self._closed:
            return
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
            self._state_changed()
        except Exception as error:
            self._report(error)
        except BaseException:
            self.close()
            raise

    def close(self):
        if self._closed:
            return
        self._closed = True
        self._timer.stop()
        self._disconnect()
        steps, self._steps = self._steps, None
        self._current = None
        self._request_issued = False
        self._completed = self._failed = None
        try:
            if isinstance(steps, GeneratorType):
                steps.close()
        finally:
            self.deleteLater()


def finish_component_row_size(preferences):
    """Complete a direct component driver's already-returned native UI action.

    These standalone harnesses do not run app.exec. Enter a real Qt loop after
    the native click/setter has returned; never force deferred-delete events or
    use this helper from an application's still-active checks callback.
    """
    from PySide6.QtCore import QCoreApplication, QEventLoop, QThread

    assert QThread.currentThread().loopLevel() == 0, "Component transitions require an outside-callback driver"
    if preferences.pending:
        loop = QEventLoop(QCoreApplication.instance())
        deadline = QTimer(loop)
        deadline.setSingleShot(True)
        expired = []

        def state_changed():
            if not preferences.pending:
                loop.quit()

        def timed_out():
            expired.append(True)
            loop.quit()

        connection = preferences.guardChanged.connect(state_changed, Qt.ConnectionType.QueuedConnection)
        timeout_connection = deadline.timeout.connect(timed_out)
        deadline.start(4000)
        try:
            loop.exec()
            assert not expired, "The component row-size transition did not finish"
        finally:
            deadline.stop()
            QObject.disconnect(connection)
            QObject.disconnect(timeout_connection)
            loop.deleteLater()
    assert not preferences.pending and not preferences.changeStatus, preferences.changeStatus
