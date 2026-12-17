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
    required property var controller
    readonly property bool smallRows: typeof layoutSmallRows !== "undefined" && layoutSmallRows
    readonly property bool showingAccessory: !!controller.detail.key
    property var pendingNavigation: null
    property string loadedAccessoryKey: ""
    Connections {
        target: root.controller
        // Other detail bindings are still being notified. Retire their QML
        // context only after the current signal delivery has finished.
        function onDetailChanged() { Qt.callLater(root.loadAccessory) }
    }
    function loadAccessory() {
        const key = root.controller.detail.key || ""
        if (key === loadedAccessoryKey) return
        // Deliver visibility cancellation while the old component context is alive.
        if (detailLoader.item) detailLoader.item.visible = false
        detailLoader.active = false
        loadedAccessoryKey = key
        detailLoader.active = key !== ""
    }
    signal focused()
    color: "#102858"
    radius: 12
    border.width: smallRows ? 6 : 10
    border.color: controller.panel === "accessories"
        ? root.showingAccessory
            ? controller.rows.find(row => row.key === controller.detail.key)?.categoryAccent || controller.accent
            : tiles.accent
        : controller.accent
    function navigate(action) {
        if ((detailLoader.item && detailLoader.item.hasUnsavedChanges) || lcs.hasUnsavedChanges) {
            pendingNavigation = action
            discard.open()
        } else completeNavigation(action)
    }
    function completeNavigation(action) {
        lcs.close()
        if (detailLoader.item) detailLoader.item.discardChanges()
        action()
    }
    PointHandler { acceptedButtons: Qt.AllButtons; onActiveChanged: if (active) root.focused() }
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.smallRows ? 12 : 20
        spacing: root.smallRows ? 6 : 10
        LayoutHeader { Layout.fillWidth: true; Layout.preferredHeight: implicitHeight; controller: root.controller; navigate: root.navigate }
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            LayoutTiles {
                id: tiles
                anchors.fill: parent
                anchors.topMargin: root.smallRows ? 4 : 10
                visible: !root.showingAccessory && !["motors","admin","launch"].includes(root.controller.panel)
                controller: root.controller
            }
            LayoutMotors { anchors.fill: parent; visible: !root.showingAccessory && root.controller.panel === "motors"; controller: root.controller }
            LayoutAdmin { anchors.fill: parent; visible: !root.showingAccessory && root.controller.panel === "admin"; controller: root.controller }
            LayoutLaunchPad { anchors.fill: parent; visible: !root.showingAccessory && root.controller.panel === "launch"; controller: root.controller }
            Loader {
                id: detailLoader
                anchors.fill: parent
                active: false
                sourceComponent: LayoutAccessory {
                    controller: root.controller
                    navigate: root.navigate
                    onConfigureRequested: address => lcs.openForModule(root.controller.detail.kind === "AMC2" ? "amc2" : "asc2",address,"ACC")
                }
            }
        }
    }
    LcsConfig {
        id: lcs
        popupOwner: root
        parent: root
        controller: root.controller.lcs
        editorTop: 112
        showBoardImage: false
    }
    Dialog {
        id: discard
        objectName: "layoutDiscardChanges"
        title: "Discard Changes?"
        implicitWidth: 340
        width: Math.min(340,root.width-24)
        modal: true
        anchors.centerIn: parent
        closePolicy: Popup.CloseOnEscape
        onRejected: root.pendingNavigation = null
        contentItem: RowLayout {
            spacing: 16
            CabButton { text: "Keep Editing"; implicitWidth: 140; activateOnRelease: true; onClicked: { root.pendingNavigation = null; discard.close() } }
            CabButton { text: "Discard"; implicitWidth: 110; activateOnRelease: true; onClicked: { const action = root.pendingNavigation; root.pendingNavigation = null; discard.close(); if (action) root.completeNavigation(action) } }
        }
    }
}
