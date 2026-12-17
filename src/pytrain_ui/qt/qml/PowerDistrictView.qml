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
import QtQuick.Layouts

Rectangle {
    id: root
    required property var cab
    property real topInset: 0
    readonly property real keyHeight: Math.min(160, Math.max(80, (height - topInset) * 0.25))
    color: cab.powerState === 1 ? "#264c40" : cab.powerState === 0 ? "#51442f" : "#16376b"
    radius: 8
    border.color: cab.powerState === 1 ? "#567d69" : cab.powerState === 0 ? "#8b7652" : "#5275a4"

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 12
        anchors.topMargin: root.topInset + 12
        spacing: 10

        Label {
            Layout.fillWidth: true
            text: "Track Power · Lionel LCS BPC2"
            color: "#ffffff"
            font.pixelSize: root.height < 350 ? 18 : 24
            font.bold: true
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
        }
        Image {
            id: artwork
            objectName: "bpc2PowerArtwork"
            Layout.alignment: Qt.AlignHCenter
            Layout.preferredWidth: Math.max(0, (root.width - 24) * 0.5)
            Layout.maximumWidth: Layout.preferredWidth
            Layout.preferredHeight: sourceSize.width > 0 ? Layout.preferredWidth * sourceSize.height / sourceSize.width : 0
            Layout.maximumHeight: Math.max(0, root.height - root.topInset - root.keyHeight - 160)
            Layout.minimumHeight: 0
            source: root.cab.artworkSource
            fillMode: Image.PreserveAspectFit
            asynchronous: true
        }
        Label {
            objectName: "bpc2PowerState"
            Layout.fillWidth: true
            text: root.cab.powerState === 1 ? "On" : root.cab.powerState === 0 ? "Off" : "Unknown"
            color: "#ffffff"
            font.pixelSize: root.height < 350 ? 24 : 32
            font.bold: true
            horizontalAlignment: Text.AlignHCenter
        }
        Label {
            Layout.fillWidth: true
            visible: !root.cab.powerDistrictSupported
            text: "BPC2 requires eight-address Train mode."
            color: "#e1c481"
            font.pixelSize: 18
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.minimumHeight: root.keyHeight
            Layout.preferredHeight: root.keyHeight
            Layout.maximumHeight: root.keyHeight
            spacing: 12
            Repeater {
                model: [true, false]
                FunctionButton {
                    required property bool modelData
                    objectName: modelData ? "bpc2PowerOn" : "bpc2PowerOff"
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    Layout.preferredWidth: 1
                    Layout.fillHeight: true
                    enabled: root.cab.powerDistrictSupported
                    selected: root.cab.powerState === (modelData ? 1 : 0)
                    beveled: true
                    stacked: true
                    trialIcon: modelData ? "power-on" : "power-off"
                    iconSize: Math.min(90, height * 0.52, width * 0.5)
                    font.pixelSize: 24
                    text: modelData ? "On" : "Off"
                    onClicked: root.cab.setBlockPower(modelData)
                }
            }
        }
        Item { Layout.fillHeight: true }
    }
}
