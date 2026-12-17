//
//  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
//
//  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
//
//  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
//  SPDX-License-Identifier: LGPL-3.0-only
//
import QtQuick

CabButton {
    property bool largeRow: false
    text: "✎"
    Accessible.name: "Edit"
    font.pixelSize: largeRow ? 36 : 24
    activateOnRelease: true
}
