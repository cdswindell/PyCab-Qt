//
//  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
//
//  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
//
//  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
//  SPDX-License-Identifier: LGPL-3.0-only
//
import QtQuick

Rectangle {
    // Render inside an existing background without changing the field's geometry.
    required property bool conflicted
    objectName: "externalEditConflictTint"
    anchors.fill: parent
    visible: conflicted
    color: "#a12d37"
    opacity: 0.8
    radius: 4
    border.width: 2
    border.color: "#ffb0b5"
}
