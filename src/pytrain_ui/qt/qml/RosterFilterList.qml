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

ListView {
    id: root

    required property string selectedKey

    orientation: ListView.Horizontal
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    ScrollBar.horizontal: ListScrollBar {
        objectName: "rosterFilterScrollBar"
        hideWhenNotNeeded: true
        width: root.width
        height: 10
    }

    function revealSelected() {
        if (!visible || width <= 0 || !model)
            return
        const index = model.findIndex(filter => filter.key === selectedKey)
        if (index < 0)
            return
        forceLayout()
        positionViewAtIndex(index, ListView.Contain)
    }

    onVisibleChanged: if (visible) Qt.callLater(revealSelected)
    onWidthChanged: Qt.callLater(revealSelected)
    onModelChanged: Qt.callLater(revealSelected)
    onSelectedKeyChanged: Qt.callLater(revealSelected)
}
