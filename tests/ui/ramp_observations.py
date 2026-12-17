#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Plain-data observations of real ramp admission and release identities."""

from threading import Lock


class RampObservations:
    def __init__(self):
        self._lock = Lock()
        self._admissions = {}
        self._releases = set()

    def admitted(self, address, ramp):
        with self._lock:
            self._admissions[id(ramp)] = (address, ramp)

    def released(self, ramp):
        with self._lock:
            self._releases.add(id(ramp))

    def checkpoint(self, address):
        with self._lock:
            return frozenset(key for key, (target, _) in self._admissions.items() if target == address)

    def completed_after(self, address, checkpoint):
        with self._lock:
            return next(
                (
                    ramp
                    for key, (target, ramp) in self._admissions.items()
                    if target == address and key not in checkpoint and key in self._releases
                ),
                None,
            )
