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

CabWindow {
    id: host
    width: layoutWindowWidth
    height: layoutWindowHeight
    minimumWidth: 320
    minimumHeight: 320
    property int focusedPane: 0
    readonly property var activeTarget: layoutPaneControllers[focusedPane].target
    title: "PyTrain — " + layoutPaneControllers[focusedPane].layoutName
    RowLayout {
        anchors.fill: parent
        anchors.margins: 4
        spacing: 8
        Repeater {
            model: layoutPaneControllers
            LayoutPane {
                required property var modelData
                required property int index
                objectName: "layoutPane" + index
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredWidth: 1
                Layout.minimumWidth: 0
                controller: modelData
                onFocused: host.focusedPane = index
            }
        }
    }
}
