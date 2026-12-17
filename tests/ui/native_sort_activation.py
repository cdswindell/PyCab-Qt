#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Witness one native Name-sort input and its deferred activation."""

import logging
import sys

log = logging.getLogger(__name__)


class SortActivationReceipt:
    """Plain per-invocation identities; no Qt owners or cached model values."""

    def __init__(self, pane, button, bar, expected_key="name"):
        self._pane, self._button, self._bar = pane, button, bar
        self._expected_key = expected_key
        self._armed = False
        self.closed = False
        self._pressed = self._released = self._activated = self._selected = False

    def arm(self):
        assert not self.closed and not self._armed, "A native sort receipt cannot be reused"
        self._armed = True

    def observe(self, event, pane, source, *, pressed=None, key=None):
        if self.closed or not self._armed or pane != self._pane:
            return
        if event == "pressed" and source == self._button:
            if pressed is True:
                self._pressed = True
            elif pressed is False and self._pressed:
                self._released = True
        elif self._released:
            if event == "activated" and source == self._button:
                self._activated = True
            elif event == "selected" and source == self._bar and key == self._expected_key:
                self._selected = True

    @property
    def complete(self):
        return not self.closed and self._pressed and self._released and self._activated and self._selected

    def close(self):
        self.closed = True


def click_native_sort_and_wait(window, pane, button, bar, *, ready, click, wait, disconnect, expected_key="name"):
    """Use the existing native click once; wait for receipts, never model values."""
    button_token, bar_token = id(button), id(bar)
    receipt = SortActivationReceipt(pane, button_token, bar_token, expected_key)
    connections = []

    def pressed_changed():
        if not receipt.closed:
            receipt.observe("pressed", pane, button_token, pressed=button.property("pressed"))

    try:
        connections.append(button.pressedChanged.connect(pressed_changed))
        connections.append(button.clicked.connect(lambda: receipt.observe("activated", pane, button_token)))
        connections.append(bar.selected.connect(lambda key: receipt.observe("selected", pane, bar_token, key=key)))
        current, _point = ready(window, lambda: button)
        assert current is button, "Native readiness substituted another pane's sort control"
        receipt.arm()
        click(button)
        message = "The current native Name sort activation did not complete"
        wait(lambda: receipt.complete, message)
        assert receipt.complete, message
    finally:
        original_error = sys.exception()
        receipt.close()
        cleanup_errors = []
        for connection in reversed(connections):
            try:
                result = disconnect(connection)
                if result is False:
                    raise RuntimeError("Qt did not disconnect the native sort observation")
            except Exception as error:
                cleanup_errors.append(error)
                log.warning("Unable to disconnect a native sort receipt: %s", type(error).__name__)
        if cleanup_errors and original_error is None:
            raise RuntimeError("Unable to retire native sort observations") from cleanup_errors[0]
