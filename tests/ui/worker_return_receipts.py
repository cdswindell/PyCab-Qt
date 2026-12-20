#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Test-owned threads prove whole-call return, without using an inner work flag."""

from collections.abc import Callable
import sys
from threading import Event, Thread
from time import monotonic
from typing import cast


class CallReturnReceipt:
    """Retain a selected call's actual return value before acknowledging completion."""

    def __init__(self):
        self.entered = Event()
        self.returned = Event()
        self.value = None
        self.error = None

    def call(self, work):
        assert not self.entered.is_set(), "A receipt belongs to exactly one selected call"
        self.entered.set()
        try:
            self.value = work()
            return self.value
        except BaseException as error:
            self.error = error
            raise
        finally:
            self.returned.set()

    def result(self, timeout=1):
        assert self.returned.wait(timeout), "The selected whole call has not returned"
        if self.error is not None:
            raise self.error
        return self.value


def observe_call_return(receipts, key, work):
    """Observe one selected return while forwarding extra and unexpected calls."""
    receipt = receipts.get(key)
    if receipt is None or receipt.entered.is_set():
        return work()
    return receipt.call(work)


class WorkerReturns:
    """Retain the actual thread used at a production submission seam."""

    def __init__(self):
        self.workers: list[Thread] = []

    def submit(self, work: Callable[[], None]) -> None:
        worker = Thread(target=work, daemon=True)
        self.workers.append(worker)
        worker.start()

    def returned(self, timeout: float = 1) -> None:
        assert self.workers, "No controlled worker was submitted"
        for worker in self.workers:
            worker.join(timeout)
            assert not worker.is_alive(), "The selected whole worker has not returned"


def release_and_return(release: Event, workers: WorkerReturns) -> None:
    """Always release held work, then retire it; cleanup cancellation is authoritative."""
    _complete_cleanup((release.set, workers.returned))


def _complete_cleanup(operations) -> None:
    primary = sys.exception()
    errors = []
    for operation in operations:
        try:
            operation()
        except BaseException as error:
            errors.append(error)
    cancellation = next((error for error in errors if isinstance(error, (KeyboardInterrupt, SystemExit))), None)
    selected = primary if isinstance(primary, (KeyboardInterrupt, SystemExit)) else cancellation or primary
    if selected is None and errors:
        selected = errors[0]
    if selected is not None:
        for error in errors:
            if error is selected:
                continue
            # Note failures are secondary even if cancellation interrupts reporting.
            # noinspection PyBroadException
            try:
                selected.add_note("Secondary worker cleanup error: " + repr(error))
            except BaseException:
                # A reporting failure must not replace the selected primary/cancellation.
                pass
        if selected is not primary:
            raise selected


def owner_waits_forbidden(*, events=(), workers=()):
    """Reject blocking waits on the selected held work, while allowing probes/startup."""
    from contextlib import contextmanager
    from threading import get_ident
    from unittest.mock import patch

    @contextmanager
    def guard():
        owner = get_ident()
        # Preserve the real unbound APIs; Self annotations need concrete callback signatures.
        original_wait = cast(Callable[[Event, float | None], bool], Event.wait)
        original_join = cast(Callable[[Thread, float | None], None], Thread.join)

        def wait(event: Event, timeout: float | None = None):
            selected = any(event is held for held in events) and not event.is_set()
            assert get_ident() != owner or not selected or timeout is not None and timeout <= 0, (
                "The GUI operation must not wait for the selected worker gate"
            )
            return original_wait(event, timeout)

        def join(thread: Thread, timeout: float | None = None):
            selected = any(thread is held for held in workers) and thread.is_alive()
            assert get_ident() != owner or not selected or timeout is not None and timeout <= 0, (
                "The GUI operation must not join the selected worker"
            )
            return original_join(thread, timeout)

        with patch.object(Event, "wait", wait), patch.object(Thread, "join", join):
            yield

    return guard()


# Observe the actual production transaction queue/ownership boundary.
# noinspection PyProtectedMember
class TaskResultReceipt:
    """Observe the production worker's post-return release and owner retirement."""

    def __init__(self, tasks, *, submit=None):
        # Capture held work, or install the observer before a fast submission.
        self.tasks = tasks
        existing = tuple(tasks._jobs)
        self.tokens = existing if submit is None else ()
        if submit is None:
            assert self.tokens, "No selected transaction was submitted"
        self.released = {}
        self.arrivals = {token: Event() for token in self.tokens}
        original = tasks._state.results
        receipt = self

        class Results:
            # This plain observer reads the original transaction ownership ledger.
            # noinspection PyProtectedMember
            @staticmethod
            def put(item, *args, **kwargs):
                token, _value, _error, released = item
                selected = token in receipt.tokens or token in receipt.tasks._jobs
                if selected:
                    receipt.released[token] = released
                    receipt.arrivals.setdefault(token, Event())
                result = original.put(item, *args, **kwargs)
                if selected:
                    receipt.arrivals[token].set()
                return result

            @staticmethod
            def get_nowait():
                return original.get_nowait()

        self.original = original
        self.observer = Results()
        tasks._state.results = self.observer
        if submit is not None:
            try:
                self.submission_result = submit()
                self.tokens = tuple(token for token in tasks._jobs if token not in existing)
                assert self.tokens, "The observed call did not submit a selected transaction"
                for token in self.tokens:
                    self.arrivals.setdefault(token, Event())
            except BaseException:
                self.restore()
                raise

    def retired(self) -> bool:
        return all(
            token in self.released and self.released[token].is_set() and token not in self.tasks._jobs
            for token in self.tokens
        )

    def restore(self) -> None:
        if self.tasks._state.results is self.observer:
            self.tasks._state.results = self.original

    def deliver(self, timeout=2) -> None:
        """Wait for actual queue publication/reference release, then deliver on Qt."""
        from PySide6.QtCore import QCoreApplication

        deadline = monotonic() + timeout
        for token in self.tokens:
            assert self.arrivals[token].wait(max(0, deadline - monotonic())), "The selected result was not queued"
            assert self.released[token].wait(max(0, deadline - monotonic())), "Worker references were not released"
        if not self.retired():
            application = QCoreApplication.instance()
            assert application is not None
            pump = getattr(application, "_pycab_completion_pump")
            assert pump.timer.isActive(), "The production completion pump was not scheduled"
            pump.timer.timeout.emit()
        assert self.retired(), "The selected transactions were not retired on their owner"

    def close(self, *, timeout=2) -> None:
        def returned_if_closed():
            if self.tasks._state.closed.is_set():
                self.tasks._worker.join(1)
                assert not self.tasks._worker.is_alive(), "The closed transaction worker must return"

        _complete_cleanup((lambda: self.deliver(timeout), self.restore, returned_if_closed))


class TransactionCalls:
    """Observe real submissions before fast work, including owner-triggered follow-ups."""

    def __init__(self, tasks):
        self.tasks = tasks
        self.receipts = []

    def submit(self, work, completed):
        receipt = TaskResultReceipt(self.tasks, submit=lambda: self.tasks.submit(work, completed))
        self.receipts.append(receipt)
        return receipt.submission_result

    def deliver(self, *, timeout=2):
        deadline = monotonic() + timeout
        try:
            index = 0
            while index < len(self.receipts):
                receipt = self.receipts[index]
                receipt.deliver(timeout=max(0, deadline - monotonic()))
                index += 1
        finally:
            self.restore()

    def restore(self):
        _complete_cleanup(tuple(receipt.restore for receipt in reversed(self.receipts)))


def cleanup_owned(*operations) -> None:
    """Attempt every selected owner cleanup with the same cancellation ordering."""
    _complete_cleanup(operations)


# Retire the actual threads owned by this test-created output.
# noinspection PyProtectedMember
def retire_haptic_output(output) -> None:
    """Process-wait acknowledgement precedes the actual writer/reader returns."""

    def returned(worker):
        if worker is not None:
            worker.join(1)
            assert not worker.is_alive(), "The selected haptic thread has not returned"

    cleanup_owned(output.close, lambda: returned(output._thread), lambda: returned(output._reader))
