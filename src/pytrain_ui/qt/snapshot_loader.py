"""Coalesce expensive reads and deliver plain snapshots on Qt's owner thread."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
import logging
from threading import Event, Thread

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot

from .background_tasks import BackgroundTasks

log = logging.getLogger(__name__)


def start_snapshot(work: Callable[[], None]) -> None:
    Thread(target=work, name="PyCab snapshot", daemon=True).start()


def _capture_snapshot(read):
    try:
        return read(), None
    except Exception as error:
        return None, error


class SnapshotLoader(QObject):
    """Keep one read in flight and at most one follow-up for an invalidation burst.

    The read callback must return detached data and never mutate Qt/UI state.
    Live streams may publish each completed capture before the dirty follow-up,
    avoiding starvation under continuous feedback. Target/draft readers keep
    invalidation filtering unless they supply their own identity fences.
    Each default reader reuses its own daemon worker and Qt-owned completion
    broker. Refresh and result application belong to the owner thread. Closing discards
    late results without joining a reader that may be waiting for a state lock.
    """

    ready = Signal(object)
    _completed = Signal(object, object)

    def __init__(
        self,
        read: Callable[[], object],
        parent: QObject | None = None,
        *,
        submit: Callable[[Callable[[], None]], None] | None = None,
        publish_intermediate: bool = False,
    ) -> None:
        super().__init__(parent)
        self._read = read
        self._publish_intermediate = publish_intermediate
        self._submit = submit
        self._tasks = None
        self._closed = Event()
        self._pending = False
        self._dirty = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._start)
        self._completed.connect(self._apply, Qt.ConnectionType.QueuedConnection)

    @Slot()
    def refresh(self) -> None:
        if self._closed.is_set():
            return
        self._dirty = True
        if not self._pending and not self._timer.isActive():
            self._timer.start()

    @Slot()
    def _start(self) -> None:
        if self._closed.is_set() or self._pending:
            return
        self._dirty = False
        self._pending = True
        if self._submit is None:
            try:
                # A dedicated daemon is reused for this loader; unrelated readers
                # never queue behind its blocked capture. Completion retires on Qt.
                if self._tasks is None:
                    self._tasks = BackgroundTasks(self)
                self._tasks.submit(partial(_capture_snapshot, self._read), self._apply_capture)
            except Exception:
                self._pending = False
                if self._tasks is not None:
                    self._tasks.close()
                    self._tasks.deleteLater()
                    self._tasks = None
                log.exception("Unable to start GUI snapshot reader")
            return

        def work() -> None:
            value, error = None, None
            try:
                value = self._read()
            except Exception as exc:
                error = exc
            if not self._closed.is_set():
                try:
                    self._completed.emit(value, error)
                except RuntimeError:
                    log.debug("Discarding snapshot after Qt shutdown")

        try:
            self._submit(work)
        except Exception:
            self._pending = False
            log.exception("Unable to start GUI snapshot reader")

    @Slot(object, object)
    def _apply_capture(self, capture, error):
        value, read_error = capture if error is None else (None, error)
        self._apply(value, read_error)

    @Slot(object, object)
    def _apply(self, value: object, error: Exception | None) -> None:
        self._pending = False
        if self._closed.is_set():
            return
        if error is None:
            if not self._dirty or self._publish_intermediate:
                # Live streams need progress even when another update arrives
                # during every read. Consumers still fence target/draft identity.
                self.ready.emit(value)
        else:
            log.warning("Unable to refresh GUI snapshot: %s", error)
        if self._dirty:
            self.refresh()

    def close(self) -> None:
        self._closed.set()
        self._timer.stop()
        if self._tasks is not None:
            self._tasks.close()


class SnapshotChanges:
    """Exchange invalidation identifiers without holding a lock during capture."""

    def __init__(self):
        from threading import Lock

        self._lock = Lock()
        self._changes = frozenset()

    def add(self, changes=None):
        with self._lock:
            self._changes = None if changes is None or self._changes is None else self._changes | frozenset(changes)

    def take(self):
        with self._lock:
            changes, self._changes = self._changes, frozenset()
        return changes
