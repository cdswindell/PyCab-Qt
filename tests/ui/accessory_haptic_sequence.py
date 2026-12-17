#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Test-only ordered accessory publication, display, input and response protocol."""


def accessory_haptic_sequence(*, publication, acknowledge_pane, display_target, subscribe_response, click, response):
    """Keep graphics behind explicit seams; each phase must complete before the next."""
    version = publication()
    assert version is not None, "The selected accessory publication must complete"
    acknowledged = acknowledge_pane(version)
    assert acknowledged == version, "The intended pane must acknowledge the exact accessory publication"
    target = display_target(version)
    assert target is not None, "The current accessory display target must complete"
    disconnect = subscribe_response(version)
    try:
        click(target)
        assert response(version), "The originating accessory input must produce its current response"
    except BaseException as primary:
        try:
            assert disconnect() is not False, "Accessory response subscription must disconnect"
        except BaseException as cleanup:
            primary.add_note("Accessory response cleanup failed: " + type(cleanup).__name__)
        raise
    else:
        assert disconnect() is not False, "Accessory response subscription must disconnect"
    return target


class AccessoryResponseReceipt:
    """A current invocation cannot inherit an earlier or other-pane response."""

    def __init__(self, pane, version, key):
        self.expected = pane, version, key
        self.armed = False
        self.responses = 0

    def begin_input(self):
        self.armed = True

    def observe(self, pane, version, key):
        if self.armed and (pane, version, key) == self.expected:
            self.responses += 1

    @property
    def complete(self):
        return self.responses == 1
