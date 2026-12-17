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
    id: root
    required property int delta
    property QtObject relativeInput: null
    // Finger drift inside a fixed control must not terminate a held rate.
    holdWithinBounds: false
    pointerGesturePolicy: TapHandler.DragThreshold
    boundedPointer: true
    pointerDragThreshold: Math.ceil(Math.sqrt(width * width + height * height))
    onPointerInsideChanged: if (relativeInput && commandPressed && !pointerInside && isPointerPressed()) cancelInteraction()
    onClicked: if (relativeInput)
        relativeInput.press(root, delta, isPointerPressed() || keyboardPressed)
    onReleased: if (relativeInput) relativeInput.release(root)
    onPressCanceled: if (relativeInput) relativeInput.cancel()
}
