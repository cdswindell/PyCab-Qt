#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Run ordered transactions without touching Qt from a worker thread."""

from __future__ import annotations

import logging
from queue import Empty, Queue
from threading import Event, Thread
import weakref

from PySide6.QtCore import QCoreApplication, QObject, Qt, QThread, QTimer, Slot
from shiboken6 import isValid

log = logging.getLogger(__name__)


class _WorkerState:
    """The worker owns only Python synchronization and data queues."""

    def __init__(self) -> None:
        self.closed = Event()
        self.requests = Queue()
        self.results = Queue()

    def close(self) -> None:
        if not self.closed.is_set():
            self.closed.set()
            self.requests.put(None)


def _run(state: _WorkerState) -> None:
    while (request := state.requests.get()) is not None:
        token, work = request
        request = None
        value, error = None, None
        if not state.closed.is_set():
            try:
                value = work()
            except Exception as exc:
                error = exc
                log.warning("Unable to complete GUI transaction: %s", str(exc))
        released = Event()
        state.results.put((token, value, error, released))
        # An exception traceback can also retain the work closure. The GUI must
        # keep its ownership until every worker-local reference has been released.
        work = value = error = None
        released.set()


class _PendingOwner:
    def __init__(self, owner, worker) -> None:
        self.owner = weakref.ref(owner)
        self.worker = worker
        self.jobs = owner._jobs
        self.results = {}


# This plain-Python ledger outlives a deleted Qt owner/application. If a blocked
# job outlives its event loop, retain ownership for later GUI retirement instead
# of making a daemon worker the last owner of a QObject callback or work closure.
_pending: dict[_WorkerState, _PendingOwner] = {}


class _CompletionPump(QObject):
    def __init__(self, application: QCoreApplication) -> None:
        super().__init__(application)
        self.timer = QTimer(self)
        self.timer.setInterval(5)
        self.timer.timeout.connect(self.drain)
        application.aboutToQuit.connect(self.close)

    @Slot()
    def drain(self) -> None:
        for state, pending in list(_pending.items()):
            while True:
                try:
                    token, value, error, released = state.results.get_nowait()
                except Empty:
                    break
                pending.results[token] = (value, error, released)
            for token, result in list(pending.results.items()):
                value, error, released = result
                if not released.is_set():
                    continue
                del pending.results[token]
                job = pending.jobs.pop(token)
                owner = pending.owner()
                if not state.closed.is_set() and owner is not None and isValid(owner):
                    job[1](value, error)
            if not pending.worker.is_alive():
                state.close()
                # Cancellation can exit a worker without producing a result.
                # Empty queued closures here, after the thread has fully exited.
                while True:
                    try:
                        state.requests.get_nowait()
                    except Empty:
                        break
                pending.jobs.clear()
                pending.results.clear()
            if not pending.jobs and not pending.results:
                del _pending[state]
        if not _pending:
            self.timer.stop()

    @Slot()
    def close(self) -> None:
        for state in _pending:
            state.close()
        self.timer.stop()


def _completion_pump() -> _CompletionPump:
    application = QCoreApplication.instance()
    if application is None:
        raise RuntimeError("Background tasks require a Qt application")
    if QThread.currentThread() != application.thread():
        raise RuntimeError("Submit background tasks from the application thread")
    pump = getattr(application, "_pycab_completion_pump", None)
    if pump is None:
        pump = _CompletionPump(application)
        setattr(application, "_pycab_completion_pump", pump)
    return pump


class BackgroundTasks(QObject):
    """Work returns plain data; completion alone may change Qt/controller state.

    Submit and close belong to the owner thread. Work must not access QObjects or
    GUI resources, including through a captured controller. Closing cancels delivery without waiting for
    blocked work; its callbacks retire on the GUI thread after the worker releases
    them. Parent deletion also cancels delivery.
    """

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._state = _WorkerState()
        self._jobs = {}
        self._next_token = 0
        self._worker = None
        state_reference = weakref.ref(self._state)

        def owner_deleted():
            # A bound non-Qt receiver can be partly collected when Qt emits
            # destroyed during cyclic GC. Resolve a weak reference instead.
            state = state_reference()
            if state is not None:
                state.close()

        self.destroyed.connect(owner_deleted, Qt.ConnectionType.DirectConnection)

    def submit(self, work, completed) -> None:
        if self._state.closed.is_set():
            return
        pump = _completion_pump()
        token = self._next_token
        self._next_token += 1
        self._jobs[token] = (work, completed)
        self._state.requests.put((token, work))
        if self._worker is None:
            self._worker = Thread(target=_run, args=(self._state,), name="PyCab record transactions", daemon=True)
            _pending[self._state] = _PendingOwner(self, self._worker)
            self._worker.start()
        elif self._state not in _pending:
            _pending[self._state] = _PendingOwner(self, self._worker)
        if not pump.timer.isActive():
            pump.timer.start()

    def close(self) -> None:
        self._state.close()
