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

CabPageTab {
    id: root
    required property Item roster
    property bool scaleOnly: false
    property bool showUnnamedVisible: true
    property bool showUnnamed: false
    property bool showTabs: true
    signal showTabsToggled(bool checked)
    property int maximumColumns: 1
    property int selectedColumns: 1
    // Keep the model stable: replacing a ComboBox model resets its current index.
    ListModel { id: columnChoices }
    function syncColumnChoices() {
        if (!columnChoices) return
        while (columnChoices.count < maximumColumns)
            columnChoices.append({number: columnChoices.count + 1})
        if (columnChoices.count > maximumColumns)
            columnChoices.remove(maximumColumns, columnChoices.count - maximumColumns)
    }
    onMaximumColumnsChanged: syncColumnChoices()
    Component.onCompleted: syncColumnChoices()
    property bool smallRows: false
    property real sizeScale: 1
    property real scale: 1
    signal scaleSelected(real value)
    readonly property bool optionsOpen: options.visible
    signal showUnnamedToggled(bool checked)
    signal columnsSelected(int count)
    function openOptions() { if (roster.visible && enabled) options.open() }
    function closeOptions() { options.close() }
    objectName: "layoutOptionsTab"
    text: "Options"
    checkable: false
    autoExclusive: false
    checked: options.visible
    labelPixelSize: 22 * sizeScale
    onClicked: openOptions()

    Popup {
        id: options
        objectName: "layoutOptionsPanel"
        parent: root.roster.parent
        x: (parent.width - width) / 2
        y: Math.max(0, Math.min(root.roster.y, parent.height - height))
        width: Math.min(360, parent.width)
        height: Math.min(implicitHeight, parent.height)
        padding: root.smallRows ? 12 : 16
        // Only the roster is disabled, leaving the shared emergency header usable.
        modal: false
        dim: false
        focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        onOpened: if (typeof root.roster.cancelFlick === "function") root.roster.cancelFlick()
        background: Rectangle {
            color: "#102858"
            radius: 10
            border.color: "#7094c0"
        }
        contentItem: ScrollView {
            id: settingsScroll
            implicitHeight: settingsColumn.implicitHeight
            contentWidth: availableWidth
            contentHeight: settingsColumn.implicitHeight
            clip: true
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            ColumnLayout {
                id: settingsColumn
                width: settingsScroll.availableWidth
                spacing: 6
                Label {
                    text: "Options"
                    color: "white"
                    font.pixelSize: root.smallRows ? 22 : 28
                    font.bold: true
                }
                FeedbackCheckBox {
                    objectName: "layoutShowTabs"
                    visible: !root.scaleOnly
                    text: "Display Filter Tabs"
                    Layout.minimumHeight: 44
                    font.pixelSize: root.smallRows ? 18 : 20
                    checked: root.showTabs
                    onToggled: root.showTabsToggled(checked)
                }
                FeedbackCheckBox {
                    objectName: "layoutShowUnnamed"
                    text: "Show Unnamed"
                    visible: root.showUnnamedVisible && !root.scaleOnly
                    Layout.minimumHeight: 44
                    font.pixelSize: root.smallRows ? 18 : 20
                    checked: root.showUnnamed
                    onToggled: root.showUnnamedToggled(checked)
                }
                RowLayout {
                    visible: !root.scaleOnly
                    Layout.fillWidth: true
                    Label {
                        text: "Columns"
                        color: "white"
                        font.pixelSize: root.smallRows ? 18 : 20
                        Layout.fillWidth: true
                    }
                    FeedbackComboBox {
                        id: columnPicker
                        objectName: "layoutColumnPicker"
                        Layout.preferredWidth: 88
                        Layout.preferredHeight: 44
                        font.pixelSize: root.smallRows ? 18 : 20
                        model: columnChoices
                        textRole: "number"
                        currentIndex: Math.min(root.selectedColumns, count) - 1
                        enabled: count > 1
                        Accessible.name: "Tile columns"
                        delegate: ItemDelegate {
                            ButtonHaptics {}
                            required property int number
                            objectName: "layoutColumnOption" + number
                            width: columnPicker.popup.width
                            height: 44
                            text: String(number)
                            font.pixelSize: root.smallRows ? 18 : 20
                        }
                        onActivated: index => {
                            root.columnsSelected(index + 1)
                            currentIndex = Qt.binding(() => Math.min(root.selectedColumns, count) - 1)
                        }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    Label {
                        text: "Text Scaling"
                        color: "white"
                        font.pixelSize: 18
                        Layout.fillWidth: true
                    }
                    RowLayout {
                        objectName: "layoutScaleSpinner"
                        spacing: 4
                        Accessible.role: Accessible.SpinBox
                        Accessible.name: "Text Scaling " + Number(root.scale).toFixed(1)
                        CabButton {
                            objectName: "layoutScaleDecrease"
                            Accessible.name: "Decrease text scaling"
                            text: "−"
                            font.pixelSize: 26
                            Layout.preferredWidth: 52
                            Layout.minimumWidth: 52
                            Layout.preferredHeight: 48
                            Layout.minimumHeight: 48
                            enabled: root.scale > 0.1
                            activateOnRelease: true
                            onClicked: root.scaleSelected(Math.max(0.1, Math.round((root.scale - 0.1) * 10) / 10))
                        }
                        Label {
                            objectName: "layoutScaleValue"
                            text: Number(root.scale).toFixed(1)
                            color: "white"
                            font.pixelSize: 20
                            Layout.preferredWidth: 52
                            horizontalAlignment: Text.AlignHCenter
                        }
                        CabButton {
                            objectName: "layoutScaleIncrease"
                            Accessible.name: "Increase text scaling"
                            text: "+"
                            font.pixelSize: 26
                            Layout.preferredWidth: 52
                            Layout.minimumWidth: 52
                            Layout.preferredHeight: 48
                            Layout.minimumHeight: 48
                            activateOnRelease: true
                            onClicked: root.scaleSelected(Math.round((root.scale + 0.1) * 10) / 10)
                        }
                    }
                }
                CabButton {
                    objectName: "layoutOptionsCloseButton"
                    Layout.alignment: Qt.AlignHCenter
                    Layout.topMargin: 16
                    Layout.preferredWidth: 145
                    Layout.preferredHeight: root.smallRows ? 44 : 56
                    font.pixelSize: root.smallRows ? 20 : 24
                    text: "Close"
                    activateOnRelease: true
                    onClicked: options.close()
                }
            }
        }
    }
}
