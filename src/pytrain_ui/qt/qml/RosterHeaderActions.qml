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

RowLayout {
    id: root

    required property real headerWidth
    required property real headerSpacing
    required property real stopWidth
    required property font titleFont
    property bool paired: true
    readonly property real buttonWidth: {
        const centeredTitleStart = (headerWidth - titleMetrics.advanceWidth) / 2
        return Math.max(82, Math.floor((centeredTitleStart - spacing) / 2.25))
    }
    readonly property real titleRightMargin: {
        const titleWidth = headerWidth - Layout.preferredWidth - stopWidth - 2 * headerSpacing
        return Math.max(0, Math.min(Layout.preferredWidth - stopWidth, titleWidth - titleMetrics.advanceWidth - 8))
    }

    Layout.fillWidth: false
    Layout.preferredWidth: {
        if (!paired)
            return stopWidth
        // Two equal buttons, their spacing, and a quarter-button gap before the title.
        return 2 * buttonWidth + spacing
    }
    spacing: 6

    TextMetrics {
        id: titleMetrics
        font: root.titleFont
        text: "Accessories  ▾"
    }
}
