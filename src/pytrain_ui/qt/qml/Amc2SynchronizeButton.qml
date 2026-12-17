//
//  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
//
//  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
//
//  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
//  SPDX-License-Identifier: LGPL-3.0-only
//
import QtQuick

CabButton {
    id: root
    required property var controller
    required property string accessoryKey
    property var motorReadings: []
    readonly property var runningSpeeds: [0, 1].map(index => {
        const reading = motorReadings[index]
        return reading && reading.on ? reading.level : 0
    })
    PanelMetrics { id: metrics }
    enabled: motorReadings.length === 2 && runningSpeeds[0] !== runningSpeeds[1]
    text: "Synchronize"
    font.pixelSize: 22
    implicitWidth: 240
    implicitHeight: metrics.footerActionHeight(font.pixelSize)
    activateOnRelease: true
    onClicked: controller.synchronizeAmc2Motors(accessoryKey)
}
