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

TextField {
    id: root
    property Item popupOwner: null
    signal touchKeyboardFinished()

    placeholderTextColor: "#acbfd8"
    property string keyboardTitle: "Search"
    property bool keyboardModal: true
    property bool titleCaseEnabled: false
    property real keyboardBottomMargin: 8
    readonly property alias keyboardOpen: keyboard.visible
    readonly property alias keyboardDirty: keyboard.hasUnsavedChanges

    function closeTouchKeyboard() {
        keyboard.close()
    }

    property bool touchKeyboardEnabled: Qt.platform.os === "linux"
    // Open on a deliberate tap, not when focus is restored after closing.
    TapHandler {
        onTapped: if (root.touchKeyboardEnabled && !keyboard.visible) keyboard.openFor(root)
    }
    readonly property SearchKeyboard touchKeyboard: SearchKeyboard {
        popupOwner: root.popupOwner || root
        id: keyboard
        title: root.keyboardTitle
        titleCaseEnabled: root.titleCaseEnabled
        modal: root.keyboardModal
        keyboardInset: root.keyboardBottomMargin
        onFinished: root.touchKeyboardFinished()
    }
    onVisibleChanged: if (!visible) keyboard.close()
}
