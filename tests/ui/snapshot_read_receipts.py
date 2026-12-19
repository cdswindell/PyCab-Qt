#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Plain per-submission receipts for real snapshot reads and GUI publication."""

from concurrent.futures import Future
from dataclasses import dataclass, field
from threading import Event, Thread, current_thread, local
from time import monotonic


@dataclass(eq=False)
class SnapshotReadReceipt:
    component_entered: Event = field(default_factory=Event)
    component_finished: Event = field(default_factory=Event)
    read_finished: Event = field(default_factory=Event)
    worker_finished: Event = field(default_factory=Event)
    result: object = None
    error: str | None = None
    submitting_thread: Thread | None = None
    worker_thread: Thread | None = None
    submission: object = None
    inline_returned: bool = False


class SnapshotReadReceipts:
    def __init__(self, read, submit, closed):
        # Operating reads and submit are plain callables, not bound QObjects.
        self._read = read
        self._submit = submit
        self._closed = closed
        self._current = local()
        self.requests: list[SnapshotReadReceipt] = []
        self.publications = []

    @property
    def current(self) -> SnapshotReadReceipt | None:
        return getattr(self._current, "request", None)

    def read(self):
        request = self.current
        assert request is not None, "A snapshot read must belong to its submitted worker"
        try:
            result = self._read()
        except BaseException as error:
            request.error = type(error).__name__
            raise
        request.result = result
        request.read_finished.set()
        return result

    def submit(self, work):
        request = SnapshotReadReceipt(submitting_thread=current_thread())
        self.requests.append(request)

        def execute():
            request.worker_thread = current_thread()
            self._current.request = request
            try:
                work()
            except BaseException as worker_error:
                request.error = type(worker_error).__name__
                raise
            finally:
                del self._current.request
                request.worker_finished.set()

        setattr(execute, "_snapshot_request", request)
        try:
            request.submission = self._submit(execute)
            if request.worker_thread is request.submitting_thread and request.worker_finished.is_set():
                request.inline_returned = True
        except BaseException as error:
            request.error = type(error).__name__
            if request.worker_thread is request.submitting_thread and request.worker_finished.is_set():
                request.inline_returned = True
            raise

    def run_inline(self, work):
        """Execute a manually queued job, witnessing return outside its finally block."""
        request = getattr(work, "_snapshot_request", None)
        assert isinstance(request, SnapshotReadReceipt) and request in self.requests, (
            "The inline job must belong to this observer"
        )
        assert current_thread() is request.submitting_thread, "Execute inline jobs on their submitting owner"
        assert request.worker_thread is None, "The selected inline job was already started"
        try:
            result = work()
        except BaseException:
            request.inline_returned = request.worker_finished.is_set()
            raise
        request.inline_returned = request.worker_finished.is_set()
        assert request.inline_returned, "The inline work did not execute the selected job"
        return result

    def wait_returned(self, requests, *, timeout: float = 2):
        """Acknowledge actual whole calls under one unchanged aggregate guard."""
        deadline = monotonic() + timeout
        for request in requests:
            assert request in self.requests, "The selected request must belong to this observer"
            assert request.worker_finished.wait(max(0, deadline - monotonic())), "The selected body did not finish"
            if isinstance(request.submission, Future):
                try:
                    request.submission.result(timeout=max(0, deadline - monotonic()))
                except TimeoutError as error:
                    if request.submission.done():
                        raise
                    raise AssertionError("The selected whole submitted call did not return") from error
            elif request.worker_thread is not request.submitting_thread:
                assert request.worker_thread is not None
                request.worker_thread.join(max(0, deadline - monotonic()))
            assert self.worker_returned(request), "The selected whole submitted call did not return"

    # Observe the real loader's scheduled callbacks and queued owner application.
    # noinspection PyProtectedMember
    def settle(self, loader, *, timeout: float = 2):
        """Deliver scheduled captures in call order under one aggregate guard."""
        from PySide6.QtCore import QCoreApplication, QEvent, QThread

        assert QThread.currentThread() == loader.thread()
        deadline = monotonic() + timeout
        while loader._timer.isActive() or loader._pending or loader._dirty:
            assert not loader._closed.is_set(), "A closed loader cannot settle a publication"
            if loader._timer.isActive():
                assert not loader._pending
                checkpoint = len(self.requests)
                loader._timer.stop()
                loader._timer.timeout.emit()
                assert len(self.requests) == checkpoint + 1, "The scheduled callback must submit a real capture"
            assert self.requests and loader._pending, "Dirty capture has no scheduled producer"
            request = self.requests[-1]
            self.wait_returned((request,), timeout=max(0, deadline - monotonic()))
            QCoreApplication.sendPostedEvents(loader, QEvent.Type.MetaCall)
            assert not loader._pending, "The real completed call was not applied on its owner"
            assert monotonic() <= deadline, "The capture sequence exceeded its existing guard"

    @staticmethod
    def worker_returned(request):
        """Whole submitted call return is distinct from its final body marker."""
        if not request.worker_finished.is_set():
            return False
        if isinstance(request.submission, Future):
            return request.submission.done()
        if request.worker_thread is request.submitting_thread:
            return request.inline_returned
        return request.worker_thread is not None and not request.worker_thread.is_alive()

    def published(self, snapshot):
        self.publications.append((snapshot, self._closed.is_set()))

    @staticmethod
    def worker_complete(request):
        assert request.error is None, f"Observed snapshot request failed: {request.error}"
        return request.read_finished.is_set() and request.worker_finished.is_set()

    def delivered(self, request):
        return request.read_finished.is_set() and any(snapshot is request.result for snapshot, _ in self.publications)

    def assert_discarded(self, request):
        assert self._closed.is_set(), "Discard requires the observed loader to be closed"
        assert self.worker_complete(request), "Discard cannot acknowledge an unfinished worker"
        assert not any(snapshot is request.result and closed for snapshot, closed in self.publications), (
            "A closed loader must not publish the selected snapshot"
        )
