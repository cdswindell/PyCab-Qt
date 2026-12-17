#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Thread-safe functional receipts for a committed input's rendered frame."""

from threading import Lock


class PaintReceipts:
    def __init__(self):
        self._lock = Lock()
        self._committed = 0
        self._synchronized = 0
        self._painted = set()

    def commit(self):
        with self._lock:
            self._committed += 1
            return self._committed

    def synchronized(self):
        with self._lock:
            self._synchronized = self._committed

    def swapped(self):
        with self._lock:
            self._painted.add(self._synchronized)

    def complete(self, generation):
        with self._lock:
            return generation in self._painted
