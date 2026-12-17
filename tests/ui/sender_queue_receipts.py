#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""An exact public-submission fence for the normal command FIFO in native tests."""

from math import isfinite
from threading import Event


class _NormalFence:
    command = None

    def __init__(self):
        self.sent_count = 0

    def send(self, **_kwargs):
        self.sent_count += 1


def finish_normal_queue(sender, *, timeout=1.0):
    """Retire earlier normal requests; this does not claim the worker thread exited."""
    if not isfinite(timeout) or timeout <= 0:
        raise ValueError("The command FIFO requires a finite positive failure watchdog")
    completed = Event()
    errors = []
    fence = _NormalFence()

    def returned(error):
        errors.append(error)
        completed.set()

    sender.submit(fence, on_complete=returned)
    assert completed.wait(timeout), "The exact current normal-queue fence did not complete"
    assert fence.sent_count == 1, "The original queued fence must actually execute exactly once"
    assert len(errors) == 1 and errors[0] is None, ("The queue fence was rejected or failed", errors)


class ExplicitReleaseGate:
    """A bounded failure guard can never masquerade as an intended fixture release."""

    def __init__(self):
        self._released = Event()
        self.expired = False

    def wait(self, timeout):
        if not isfinite(timeout) or timeout <= 0:
            raise ValueError("The release gate requires a finite positive failure watchdog")
        released = self._released.wait(timeout)
        if not released:
            self.expired = True
        return released

    def set(self):
        self._released.set()

    def clear(self):
        self._released.clear()

    def is_set(self):
        return self._released.is_set()
