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

ApplicationWindow {
    id: host
    objectName: "standalonePanelWindow"
    width: 720
    height: 1280
    minimumWidth: 320
    minimumHeight: 400
    visibility: startFullscreen ? Window.FullScreen : Window.Windowed
    title: standalonePanel === "routes" ? "PyCab — Routes" : "PyCab — LCS Module Configuration"
    palette.window: "#102858"
    palette.windowText: "#f4f6f8"
    palette.base: "#0a2045"
    palette.text: "#f4f6f8"
    palette.placeholderText: "#acbfd8"
    palette.button: "#344862"
    palette.buttonText: "#ffffff"
    palette.highlight: "#246aa0"
    palette.highlightedText: "#ffffff"
    readonly property var routesView: routeLoader.item
    readonly property var lcsView: lcs
    readonly property bool hasUnsavedChanges: standalonePanel === "lcs" ? lcs.hasUnsavedChanges
        : routesView && (routesView.hasUnsavedRouteChanges || routesView.hasUnsavedLcsChanges)

    function requestExit(action) {
        if (discardChanges.pendingAction)
            return
        if (hasUnsavedChanges) {
            discardChanges.pendingAction = action
            discardChanges.open()
        } else {
            action()
        }
    }
    property bool discardOnClose: false
    onClosing: function(close) {
        if (!discardOnClose && hasUnsavedChanges) {
            close.accepted = false
            requestExit(function() { host.discardOnClose = true; host.close() })
        }
    }

    Item {
        id: surface
        width: host.width / standaloneScaleBy
        height: host.height / standaloneScaleBy
        scale: standaloneScaleBy
        transformOrigin: Item.TopLeft

        Loader {
            id: routeLoader
            objectName: "standaloneRoutesLoader"
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: closeRoutes.top
            anchors.bottomMargin: 8
            active: standalonePanel === "routes"
            sourceComponent: Component {
                OpsView {
                    objectName: "standaloneRoutesView"
                    cabMenuEnabled: false
                    controller: routeOpsController
                    lcsController: lcsConfigController
                    onRouteCloseRequested: host.requestExit(function() { routeLoader.item.cancelTransientPanels() })
                    onCloseRequested: host.close()
                }
            }
        }

        CabButton {
            id: closeRoutes
            objectName: "standaloneCloseRoutes"
            visible: standalonePanel === "routes"
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.margins: 12
            height: 56
            font.pixelSize: 22
            text: "Close"
            activateOnRelease: true
            onClicked: host.close()
        }

        RowLayout {
            id: lcsHeader
            visible: standalonePanel === "lcs"
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.margins: 12
            spacing: 12
            Label {
                Layout.fillWidth: true
                text: "LCS Modules"
                color: "#f4f6f8"
                font.pixelSize: 28
                font.bold: true
            }
            AllStopButton {
                compact: surface.height < 850
                onClicked: routeOpsController.halt()
            }
        }

        LcsConfig {
            id: lcs
            popupOwner: surface
            parent: surface
            controller: lcsConfigController
            editorTop: lcsHeader.y + lcsHeader.height + 12
            onClosed: if (standalonePanel === "lcs") Qt.quit()
            Component.onCompleted: if (standalonePanel === "lcs") open()
        }
    }

    Popup {
        id: discardChanges
        objectName: "discardChangesConfirmation"
        parent: Overlay.overlay
        property var pendingAction: null
        width: Math.min(parent.width - 24, 520)
        x: (parent.width - width) / 2
        y: Math.max(0, (parent.height - height) / 2)
        padding: 16
        modal: true
        focus: true
        closePolicy: Popup.CloseOnEscape
        onClosed: pendingAction = null
        background: Rectangle { color: "#102858"; radius: 12; border.color: "#7094c0" }
        contentItem: ColumnLayout {
            spacing: 12
            Label {
                Layout.fillWidth: true
                text: "Discard Changes?"
                color: "#f4f6f8"
                font.pixelSize: 24
                font.bold: true
            }
            Label {
                Layout.fillWidth: true
                text: "You have unsaved edits."
                color: "#e2edf9"
                font.pixelSize: 18
                wrapMode: Text.WordWrap
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                CabButton {
                    objectName: "standaloneKeepEditing"
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                    text: "Keep Editing"
                    activateOnRelease: true
                    onClicked: discardChanges.close()
                }
                CabButton {
                    objectName: "standaloneDiscardChanges"
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                    text: "Discard"
                    normalColor: "#8d313d"
                    activateOnRelease: true
                    onClicked: {
                        const action = discardChanges.pendingAction
                        discardChanges.close()
                        if (action)
                            action()
                    }
                }
            }
        }
    }

    Shortcut {
        sequence: "Escape"
        onActivated: {
            if (discardChanges.visible)
                discardChanges.close()
            else if (routesView && routesView.controllerClosePopup())
                return
            else
                host.close()
        }
    }
}
