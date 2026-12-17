#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Current view publication, actual popup phases, and retired QObject receipts."""

import json
import sys
from typing import Any

from tests.ui.native_accessory_timing import observe_scene, observed_signal
from tests.ui.native_deck_support import wait_until
from tests.ui.native_input_timing import (
    event_fence,
    popup_transition,
    retire_button,
    timer_at,
    wait_count,
    controlled_timers,
    button_timers,
)

__all__ = [
    "VIEW_SETUP",
    "observe_scene",
    "observed_signal",
    "popup_transition",
    "event_fence",
    "retire_button",
    "timer_at",
    "wait_count",
    "retire_owner",
    "roster_binding",
    "controlled_timers",
    "button_timers",
]

VIEW_SETUP = r"""
from tests.ui.native_view_timing import (observe_scene, observed_signal, popup_transition,
    event_fence, retire_button, timer_at, wait_count, retire_owner, roster_binding, controlled_timers, button_timers)
"""


# Reporting is secondary to the actual body or cleanup cancellation.
# noinspection PyBroadException
def _note(primary, secondary):
    try:
        primary.add_note(f"Secondary native view cleanup: {secondary!r}")
    except BaseException:
        pass


def retire_owner(owner: Any, action):
    from shiboken6 import isValid

    assert isValid(owner)
    retired = []

    def delivered(*_arguments):
        retired.append(True)

    owner.destroyed.connect(delivered)
    try:
        action()
        wait_until(lambda: bool(retired), "The originating QObject did not retire")
        assert retired == [True] and not isValid(owner)
    finally:
        primary = sys.exception()
        try:
            if isValid(owner):
                assert owner.destroyed.disconnect(delivered) is not False
        except BaseException as error:
            if primary is None or (isinstance(primary, Exception) and not isinstance(error, Exception)):
                if primary is not None:
                    _note(error, primary)
                raise
            _note(primary, error)


def roster_binding(payload: str):
    state = json.loads(payload)
    if (
        not isinstance(state, dict)
        or state.get("sourceCurrent") is not True
        or type(state.get("active")) is not int
        or state.get("active") != 0
    ):
        return False
    controller, rows, model = (state.get(key) for key in ("controllerRows", "rows", "model"))
    if not all(isinstance(records, list) for records in (controller, rows, model)):
        return False
    if rows != model:
        return False
    mappings = []
    for records in (controller, rows):
        if any(not isinstance(record, dict) or not isinstance(record.get("key"), str) for record in records):
            return False
        mapping = {record["key"]: record for record in records}
        if len(mapping) != len(records):
            return False
        mappings.append(mapping)
    return mappings[0] == mappings[1]
