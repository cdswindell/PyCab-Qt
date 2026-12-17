//
//  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
//
//  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
//
//  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
//  SPDX-License-Identifier: LGPL-3.0-only
//
import QtQuick

// Observe accepted row gestures without adding another input handler or command path.
Connections {
    id: root
    property var acceptsTap: null
    property bool holdEnabled: false
    property bool held: false

    function pulse(position) {
        if (acceptsTap && !acceptsTap(position))
            return
        if (typeof hapticFeedback !== "undefined" && hapticFeedback)
            hapticFeedback.press()
    }
    function onPressedChanged() {
        if (target && target.pressed)
            held = false
    }
    function onLongPressed() {
        held = true
        if (holdEnabled)
            pulse(target.point.position)
    }
    function onTapped(point) {
        if (!held)
            pulse(point.position)
    }
}
