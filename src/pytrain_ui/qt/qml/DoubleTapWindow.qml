//
//  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
//
//  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
//
//  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
//  SPDX-License-Identifier: LGPL-3.0-only
//
import QtQuick

Timer {
    id: root

    property bool immediateSingleTap: false
    // Tests may supply an explicit clock without changing the real timer cadence.
    property var timeSource: Date.now
    interval: 400
    property double firstTapTime: 0
    signal singleTap()
    signal doubleTap()

    onTriggered: if (!immediateSingleTap) singleTap()

    function registerTap() {
        const now = timeSource()
        const pending = running
        const elapsed = now - firstTapTime
        // A busy event loop may deliver the next tap before the timer's timeout.
        if (pending && elapsed >= 0 && elapsed <= interval) {
            stop()
            doubleTap()
            return
        }
        firstTapTime = now
        restart()
        if (immediateSingleTap || pending)
            singleTap()
    }
}
