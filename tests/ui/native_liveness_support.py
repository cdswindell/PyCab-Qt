#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Separate native scenario liveness guards from elapsed observations."""

from collections.abc import Callable
import json
import sys
from time import monotonic
from weakref import WeakMethod, ref

NATIVE_PROCESS_WATCHDOG_SECONDS = 120


def _selected_callable(application, callback):
    # Qt executors are static; only application-bound Python methods need weakening.
    return WeakMethod(callback) if getattr(callback, "__self__", None) is application else lambda: callback


def guard_selected_mainloop(application, on_timeout: Callable[[], None], *, interval_ms=15000):
    """Start the main-loop guard at actual executor entry, rather than construction."""
    application_ref = ref(application)
    executor_ref = _selected_callable(application, application.exec)
    timeout_ref = _selected_callable(application, on_timeout)

    def execute():
        from PySide6.QtCore import QTimer

        owner, executor = application_ref(), executor_ref()
        assert owner is not None and executor is not None, "The guarded native executor was retired"
        timer = QTimer(owner)
        timer.setSingleShot(True)
        timer.setInterval(interval_ms)

        def expired():
            callback = timeout_ref()
            assert callback is not None, "The native main-loop timeout receiver was retired"
            callback()

        timer.timeout.connect(expired)
        timer.start()
        result = None
        cleanup_errors = []
        try:
            result = executor()
        finally:
            for cleanup in (timer.stop, timer.deleteLater):
                try:
                    cleanup()
                except Exception as error:
                    cleanup_errors.append(type(error).__name__)
            if cleanup_errors:
                print(f"Native main-loop guard cleanup failed: {cleanup_errors}", file=sys.stderr, flush=True)
        if result == 0:
            assert not cleanup_errors, "Native main-loop guard cleanup failed"
        return result

    application.exec = execute


def record_native_elapsed(properties, started_at, *, reference_seconds):
    """Keep the former wall limit observable without making it a functional SLO."""
    elapsed = monotonic() - started_at
    receipt = {
        "native_elapsed_seconds": elapsed,
        "native_reference_seconds": reference_seconds,
        "native_reference_exceeded": elapsed > reference_seconds,
        "native_liveness_watchdog_seconds": NATIVE_PROCESS_WATCHDOG_SECONDS,
    }
    properties.extend(receipt.items())
    print("NATIVE_REFERENCE_DIAGNOSTIC", json.dumps(receipt, sort_keys=True), flush=True)
    return receipt
