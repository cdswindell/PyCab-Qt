#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Admit native checks only inside the selected application's main executor."""

from dataclasses import dataclass
import sys
from weakref import WeakMethod, ref


@dataclass
class _Registration:
    stop: ref
    outcome: str = "pending"


class _MainLoopAdmission:
    def __init__(self, app, executor):
        # Qt's exec is static. Weak bound Python methods avoid an app cycle.
        owner = getattr(executor, "__self__", None)
        self._executor = WeakMethod(executor) if owner is app else lambda: executor
        self.running = False
        self._registrations = []

    def register(self, stop):
        registration = _Registration(ref(stop))
        self._registrations.append(registration)
        return registration

    def execute(self):
        assert not self.running, "The selected native main executor cannot be nested"
        executor = self._executor()
        assert executor is not None, "The selected native main executor was retired"
        self.running = True
        result = None
        try:
            result = executor()
        finally:
            self.running = False
            registrations, self._registrations = self._registrations, []
            cleanup_errors = []
            for registration in registrations:
                stop = registration.stop()
                if stop is not None:
                    try:
                        stop()
                    except Exception as error:
                        cleanup_errors.append(type(error).__name__)
            if cleanup_errors:
                print(f"Native readiness cleanup failed: {cleanup_errors}", file=sys.stderr, flush=True)
        # An original nonzero exit or cancellation remains authoritative.
        if result == 0:
            assert not cleanup_errors, "Native readiness cleanup failed"
            assert all(item.outcome != "pending" for item in registrations), (
                "Native main loop returned before scheduled checks were admitted"
            )
        return result


def mainloop_admission(app):
    """Install once without retaining a bound application executor or Qt object."""
    admission = vars(app).get("_native_mainloop_admission")
    if admission is None:
        admission = _MainLoopAdmission(app, app.exec)
        app._native_mainloop_admission = admission
        app.exec = admission.execute
    return admission
