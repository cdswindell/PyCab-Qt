#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Current selected Cab publication and independent scene admission for native tests."""


# The test observes the real selected publication and its pending transition.
# noinspection PyProtectedMember
def current_cab_frame(pane, workspace, scope, address):
    from pytrain.protocol.constants import CommandScope
    from PySide6.QtCore import QObject

    if pane.workspace is not workspace:
        return None
    cab = pane.cab
    if (cab.scope, cab.tmccId) != (scope, address) or cab._pending_target is not None:
        return None
    cache = cab.presentation_cache
    frame = cache.get(CommandScope[scope], address)
    adapter = getattr(cab._state_port, "frame", None)
    # CabStateCache deliberately replaces equal snapshots without emitting changed.
    # Match the complete published value and captured live-record identity, not
    # Python allocation identity for a legitimate no-op recapture.
    if frame is None or adapter != frame or adapter.live is not frame.live or cab._snapshot != frame.view:
        return None
    view = workspace.findChild(QObject, "operatingCabView")
    if view is None or view.property("cab") is not cab:
        return None
    return frame


def observe_selected_cab(window, pane, scope, address, items):
    from PySide6.QtCore import QObject
    from tests.ui.native_deck_support import wait_for_native_layout, wait_until

    workspace = pane.workspace

    # QObject is supplied to the actual lookup; the pure publication predicate
    # itself does not import QtQml or retain renderer objects.
    def current():
        if pane.workspace is not workspace:
            return None
        if current_cab_frame(pane, workspace, scope, address) is None:
            return None
        view = workspace.findChild(QObject, "operatingCabView")
        return workspace, view, *items()

    wait_until(lambda: current() is not None, "The selected Cab frame must reach its current controller and QML owner")
    result = wait_for_native_layout(window, current)
    assert current() is not None, "The current Cab owner/publication changed during native display admission"
    return result
