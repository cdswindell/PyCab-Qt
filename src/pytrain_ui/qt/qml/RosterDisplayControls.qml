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

ColumnLayout {
    id: root
    property var preferences: null
    property string objectPrefix: "roster"
    property bool showUnnamedVisible: true
    property bool showUnnamed: false
    signal showUnnamedToggled(bool checked)

    objectName: objectPrefix + "DisplayControls"
    Layout.fillWidth: true
    spacing: 8

    FeedbackCheckBox {
        objectName: root.objectPrefix + "ShowUnnamed"
        visible: root.showUnnamedVisible
        Layout.alignment: Qt.AlignLeft
        Layout.preferredHeight: 48
        text: "Show Unnamed"
        leftPadding: 0
        font.pixelSize: 26
        checked: root.showUnnamed
        onToggled: root.showUnnamedToggled(checked)
    }
    RosterRowHeightControl {
        objectPrefix: root.objectPrefix
        preferences: root.preferences
        labelPixelSize: 26
        pickerPixelSize: 24
        pickerWidth: 176
    }
}
