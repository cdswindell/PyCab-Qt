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
    minimumHeight: 640
    title: "PyTrain — " + (deckController.focusedPane === "left" ? leftWorkspace.activePanelTitle : rightWorkspace.activePanelTitle)
    function selectApplicationTarget(scope, tmccId) {
        return (deckController.focusedPane === "left" ? leftWorkspace : rightWorkspace).selectApplicationTarget(scope, tmccId)
    }
    readonly property var activeTarget: deckController.focusedPane === "left" ? leftWorkspace.activeTarget : rightWorkspace.activeTarget
    property Item leftPane: leftWorkspace
    property Item rightPane: rightWorkspace
    RowLayout {
        anchors.fill: parent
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
}
