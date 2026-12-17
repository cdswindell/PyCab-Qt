#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Collect periodic native-test diagnostics through Python's synchronized API."""

from __future__ import annotations

import faulthandler
from collections.abc import Callable
from threading import Event, Thread


class PeriodicTracebacks:
    """Retire a Python diagnostic worker without replacing the test's outcome."""

    def __init__(
        self,
        *,
        interval: float = 5,
        repeat: bool = True,
        dump=faulthandler.dump_traceback,
        wait: Callable[[float], bool] | None = None,
    ):
        self._stop = Event()
        self._wait: Callable[[float], bool] = wait if wait is not None else self._stop.wait
        self._interval = interval
        self._repeat = repeat
        self._dump = dump
        self._error = None
        self._thread = Thread(target=self._run, name="Native test diagnostics", daemon=True)

    def _run(self):
        # Unlike dump_traceback_later's native watchdog, this call enters through
        # Python's synchronized all-thread dumping API.
        # noinspection PyBroadException
        try:
            while not self._wait(self._interval):
                self._dump(all_threads=True)
                if not self._repeat:
                    break
        except BaseException as error:
            self._error = error

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, _kind, primary, _traceback):
        error = None
        # The unchanged native-child deadline also bounds diagnostic retirement.
        # noinspection PyBroadException
        try:
            self._stop.set()
            self._thread.join(1)
            if self._thread.is_alive():
                error = RuntimeError("Native diagnostic worker did not retire")
        except BaseException as cleanup_error:
            error = cleanup_error
        if error is None:
            error = self._error
        if error is None:
            return False
        if primary is None:
            raise error
        if isinstance(primary, Exception) and not isinstance(error, Exception):
            raise error from primary
        # Reporting a secondary failure must preserve the active test outcome.
        # noinspection PyBroadException
        try:
            primary.add_note(f"Secondary native diagnostic failure: {error!r}")
        except BaseException:
            pass
        return False


def traceback_program(source: str, *, interval: float, repeat: bool = False) -> str:
    """Own synchronized diagnostic collection inside the existing child deadline."""
    return (
        "from tests.ui.periodic_tracebacks import PeriodicTracebacks\n"
        f"with PeriodicTracebacks(interval={interval!r}, repeat={repeat!r}):\n"
        f"    exec(compile({source!r}, '<native Qt program>', 'exec'))"
    )
