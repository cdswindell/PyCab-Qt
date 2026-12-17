#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Controlled Qt timer boundaries for functional sequence tests without a clock."""

from collections.abc import Callable
from types import SimpleNamespace


# The double deliberately implements the existing Qt timer method names.
# noinspection PyPep8Naming
class ManualTimer:
    """Record scheduling and explicitly deliver a deadline chosen by the test.

    This replaces a timer at its existing construction boundary. It does not
    change production APIs or simulate graphics. A test controls when the
    deadline is delivered instead of guessing when the event loop will run it.
    """

    def __init__(self, owner, events):
        self.owner = owner
        self.events = events
        self.active = False
        self.interval = None
        self.single_shot = False
        self.callbacks: list[Callable[[], None]] = []
        self.timeout = SimpleNamespace(connect=self.connect)

    def connect(self, callback: Callable[[], None]):
        self.callbacks.append(callback)

    def setSingleShot(self, enabled):
        self.single_shot = enabled

    def setInterval(self, interval):
        self.interval = interval

    def isActive(self):
        return self.active

    def start(self):
        self.active = True
        self.events.append(("schedule",))

    def stop(self):
        self.active = False
        self.events.append(("cancel",))

    def fire(self):
        assert self.active, "The test must schedule a deadline before delivering it"
        assert self.callbacks, "The test timer needs a connected deadline receiver"
        if self.single_shot:
            self.active = False
        self.events.append(("deadline",))
        for callback in tuple(self.callbacks):
            callback()
