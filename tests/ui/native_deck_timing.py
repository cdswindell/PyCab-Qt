#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Selected production timer and pointer-producer ordering for Deck fixtures."""


def fire_single_shot(timer):
    from PySide6.QtCore import QMetaObject, Qt

    assert timer.property("repeat") is False
    assert timer.property("running"), "Only the currently armed producer may expire"
    assert timer.setProperty("running", False) is not False
    assert not timer.property("running")
    assert QMetaObject.invokeMethod(timer, "triggered", Qt.ConnectionType.DirectConnection)


def fire_scope_hold(control):
    from PySide6.QtCore import QMetaObject, Qt
    from tests.ui.native_accessory_timing import objects

    assert control.property("pressed") and not control.property("interactionCanceled")
    handlers = [
        item
        for item in objects(control)
        if item.metaObject().indexOfSignal("longPressed()") >= 0 and item.property("pressed")
    ]
    assert len(handlers) == 1, "The actual current mouse/touch producer must own this press"
    handler = handlers[0]
    assert handler.property("longPressThreshold") == 0.45
    assert QMetaObject.invokeMethod(handler, "longPressed", Qt.ConnectionType.DirectConnection)
    assert control.property("holdTriggered")


# These exact maps are the original sender's finally/queue ownership receipts.
# noinspection PyProtectedMember
def finish_throttle_delivery(sender, scope, address):
    from tests.ui.native_deck_support import wait_until

    key = (scope, address)

    # Observe the exact actual sender queue/finally fields under their own lock.
    # noinspection PyProtectedMember
    def retired():
        with sender._lock:
            return key not in sender._throttles and key not in sender._inflight_throttles

    wait_until(retired, "The selected canceled throttle delivery did not retire")
    assert retired()
