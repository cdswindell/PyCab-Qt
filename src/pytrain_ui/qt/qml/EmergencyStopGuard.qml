//
//  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
//
//  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
//
//  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
//  SPDX-License-Identifier: LGPL-3.0-only
//
import QtQuick

// Each input owns its cancellation; no visual-tree traversal or private child lookup.
Connections {
    required property var control
    target: typeof emergencyStopController === "undefined" ? null : emergencyStopController
    function onStopped() { control.cancelInteraction() }
}
