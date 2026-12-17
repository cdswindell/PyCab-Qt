//
//  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
//
//  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
//
//  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
//  SPDX-License-Identifier: LGPL-3.0-only
//
import QtQuick
import QtQuick.Controls

// Appearance compatibility for plain keys. All input and gesture handling is
// inherited from FunctionButton, including press/release, hold, repeat, and taps.
FunctionButton {
    id: root

    property real bevelCaptionHeight: 0
    property color selectedAccent: "transparent"
    lowerBevelHeight: buttonFace.lowerDepth
    implicitHeight: 62
    font.pixelSize: 20
    font.bold: true
    normalColor: "transparent"
    selectedColor: "#246aa0"
    topPadding: padding + buttonFace.topDepth
    bottomPadding: padding + buttonFace.lowerDepth
    leftPadding: padding + 8
    rightPadding: leftPadding

    contentItem: BevelCaption {
        objectName: "cabButtonLabel"
        depressed: root.visualPressed
        text: root.text
        font: root.font
        color: root.enabled ? "#ffffff" : "#7d8591"
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        fontSizeMode: Text.HorizontalFit
        minimumPixelSize: Math.max(10, Math.floor(root.font.pixelSize * 0.7))
        elide: Text.ElideRight
    }

    background: ButtonFace {
        id: buttonFace
        beveled: root.beveled
        captionHeight: root.bevelCaptionHeight
        depressed: root.visualPressed
        selected: root.selected
        focused: root.activeFocus
        accent: root.normalColor
        selectedAccent: root.selectedAccent
    }
}
