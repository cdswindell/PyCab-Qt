// Copyright (c) 2026 Dave Swindell
// SPDX-License-Identifier: LGPL-3.0-only
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: bar
    objectName: "localVoiceBar"
    property var voice: null
    property string talkPrompt: "Hold F8 to talk"
    readonly property string detail: voice ? [
        voice.recording ? "Listening…" : talkPrompt,
        voice.message || voice.status, voice.timing,
        voice.transcript ? "Heard: " + voice.transcript : ""
    ].filter(function(value) { return value && value.length > 0 }).join(" · ") : ""
    visible: voice !== null && voice.enabled
    height: voice && voice.approvalPending ? 80 : 28
    color: "#162c46"
    Label {
        objectName: "localVoiceTranscript"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: 4
        height: 20
        textFormat: Text.PlainText
        elide: Text.ElideRight
        text: bar.detail
        ToolTip.visible: detailHover.hovered
        ToolTip.text: bar.detail
        HoverHandler { id: detailHover }
    }
    RowLayout {
        visible: bar.voice !== null && bar.voice.approvalPending
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 48
        Button {
            text: "Approve speed increase"
            Layout.fillWidth: true
            onClicked: bar.voice.decide(true)
        }
        Button {
            text: "Decline"
            Layout.fillWidth: true
            onClicked: bar.voice.decide(false)
        }
    }
}
