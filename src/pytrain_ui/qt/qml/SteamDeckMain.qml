//
//  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
//
//  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
//
//  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
//  SPDX-License-Identifier: LGPL-3.0-only
//
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls

ScaledCabWindow {
    id: host
    width: deckWindowWidth
    height: deckWindowHeight
    onActiveChanged: if (!active) deckController.release()
    minimumWidth: 960
    minimumHeight: host.voice && host.voice.enabled ? 696 : 640
    title: "PyTrain — " + (deckController.focusedPane === "left" ? leftWorkspace.activePanelTitle : rightWorkspace.activePanelTitle)
    function searchApplicationRoster(scope, query) {
        return (deckController.focusedPane === "left" ? leftWorkspace : rightWorkspace).searchApplicationRoster(scope, query)
    }
    function selectApplicationTarget(scope, tmccId) {
        return (deckController.focusedPane === "left" ? leftWorkspace : rightWorkspace).selectApplicationTarget(scope, tmccId)
    }
    readonly property var activeTarget: deckController.focusedPane === "left" ? leftWorkspace.activeTarget : rightWorkspace.activeTarget
    readonly property var voice: typeof localVoiceController !== "undefined" ? localVoiceController : null
    property Item leftPane: leftWorkspace
    property Item rightPane: rightWorkspace
    RowLayout {
        anchors.fill: parent
        anchors.bottomMargin: host.voice && host.voice.enabled ? 58 : 0
        spacing: 2
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: deckController.focusedPane === "left" ? "#6bc9f1" : "#243d57"
            CabWorkspace {
                id: leftWorkspace
                objectName: "leftWorkspace"
                anchors.fill: parent
                anchors.margins: 3
                deckPane: true
                inputActive: deckController.focusedPane === "left"
                cabController: leftCabController
                managePyTrainController: leftManagePyTrainController
                stateInfoController: leftStateInfoController
                accessoryCatalogController: leftAccessoryCatalogController
                engineCatalogController: leftEngineCatalogController
                trainLinkController: leftTrainLinkController
                selectedEngineController: leftSelectedEngineController
                switchOpsController: leftSwitchOpsController
                routeOpsController: leftRouteOpsController
                lcsConfigController: leftLcsConfigController
                showCatalogAtStartup: leftShowCatalogAtStartup
            }
            TapHandler {
                gesturePolicy: TapHandler.DragThreshold
                onPressedChanged: if (pressed) deckController.focusPane("left")
            }
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: deckController.focusedPane === "right" ? "#6bc9f1" : "#243d57"
            CabWorkspace {
                id: rightWorkspace
                objectName: "rightWorkspace"
                anchors.fill: parent
                anchors.margins: 3
                deckPane: true
                inputActive: deckController.focusedPane === "right"
                cabController: rightCabController
                managePyTrainController: rightManagePyTrainController
                stateInfoController: rightStateInfoController
                accessoryCatalogController: rightAccessoryCatalogController
                engineCatalogController: rightEngineCatalogController
                trainLinkController: rightTrainLinkController
                selectedEngineController: rightSelectedEngineController
                switchOpsController: rightSwitchOpsController
                routeOpsController: rightRouteOpsController
                lcsConfigController: rightLcsConfigController
                showCatalogAtStartup: rightShowCatalogAtStartup
            }
            TapHandler {
                gesturePolicy: TapHandler.DragThreshold
                onPressedChanged: if (pressed) deckController.focusPane("right")
            }
        }
    }
    DeckControlsHelp {
        controller: deckController
        workspace: deckController.focusedPane === "left" ? leftWorkspace : rightWorkspace
    }
    Rectangle {
        objectName: "localVoiceBar"
        visible: host.voice !== null && host.voice.enabled
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 56
        color: "#162c46"
        RowLayout {
            anchors.fill: parent
            anchors.margins: 4
            spacing: 8
            Button {
                objectName: "localVoicePushToTalk"
                text: host.voice && host.voice.recording ? "Listening…" : "Hold L4 / R4 to talk"
                Layout.preferredWidth: 190
                Layout.fillHeight: true
                enabled: host.voice !== null && (host.voice.ready || host.voice.recording)
                onPressed: host.voice.press()
                onReleased: host.voice.release()
                onCanceled: host.voice.cancel()
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0
                Label {
                    Layout.fillWidth: true
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    text: host.voice ? host.voice.status : ""
                }
                Label {
                    Layout.fillWidth: true
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    text: host.voice ? host.voice.message : ""
                }
            }
            Button {
                text: "Cancel"
                Layout.fillHeight: true
                onClicked: host.voice.cancel()
            }
            Button {
                visible: host.voice !== null && host.voice.approvalPending
                text: "Approve speed increase"
                Layout.fillHeight: true
                onClicked: host.voice.decide(true)
            }
            Button {
                visible: host.voice !== null && host.voice.approvalPending
                text: "Decline"
                Layout.fillHeight: true
                onClicked: host.voice.decide(false)
            }
        }
    }

}
