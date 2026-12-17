//
//  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
//
//  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
//
//  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
//  SPDX-License-Identifier: LGPL-3.0-only
//
import QtQuick

ManagePanel {
    id: root
    required property var controller
    layoutMode: true
    controlScale: typeof layoutViewPreferences !== "undefined" ? layoutViewPreferences.scale
        : typeof layoutScaleBy === "undefined" ? 1 : layoutScaleBy
    admin: controller.admin
    cab: controller.cab
    onAccessoriesRequested: controller.accessories.reload()
    onImagesRequested: {
        controller.cab.refreshArtwork()
        controller.accessories.reload()
    }
}
