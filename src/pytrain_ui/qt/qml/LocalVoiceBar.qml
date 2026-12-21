// Copyright (c) 2026 Dave Swindell
// SPDX-License-Identifier: LGPL-3.0-only
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: bar
    objectName: "localVoiceBar"
    property var voice: null
    property bool compact: false
    property string talkPrompt: "Hold F8 to talk"
    readonly property string detail: voice ? [
        voice.recording ? "Listening…" : talkPrompt,
        voice.message || voice.status, voice.timing,
        voice.transcript ? "Heard: " + voice.transcript : ""
    ].filter(function(value) { return value && value.length > 0 }).join(" · ") : ""
    visible: voice !== null && voice.enabled
    height: (compact ? 28 : 96) + (voice && voice.approvalPending ? 52 : 0)
    color: "#162c46"
    Button {
        id: talkButton
        objectName: "localVoicePushToTalk"
        visible: !bar.compact
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.margins: 8
        width: Math.min(220, bar.width * 0.28)
        height: 80
        text: bar.voice && bar.voice.recording ? "Listening…" : "Hold to talk / F8"
        enabled: bar.voice !== null && (bar.voice.ready || bar.voice.recording) && !bar.voice.approvalPending
        onPressed: bar.voice.press()
        onReleased: bar.voice.release()
        onCanceled: bar.voice.cancel()
    }
    Button {
        id: cancelButton
        objectName: "localVoiceCancel"
        visible: !bar.compact
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: 8
        width: Math.min(140, bar.width * 0.18)
        height: 80
        text: "Cancel"
        onClicked: if (bar.voice) bar.voice.cancel()
    }
    Label {
        objectName: "localVoiceTranscript"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.leftMargin: bar.compact ? 4 : talkButton.width + 16
        anchors.rightMargin: bar.compact ? 4 : cancelButton.width + 16
        anchors.topMargin: bar.compact ? 4 : 8
        height: bar.compact ? 20 : 80
        textFormat: Text.PlainText
        elide: Text.ElideRight
        wrapMode: bar.compact ? Text.NoWrap : Text.Wrap
        maximumLineCount: bar.compact ? 1 : 4
        text: bar.compact ? bar.detail : (bar.voice ? [
            bar.voice.status + (bar.voice.timing ? " · " + bar.voice.timing : ""),
            bar.voice.transcript ? "Heard: " + bar.voice.transcript : "",
            bar.voice.message
        ].filter(function(value) { return value && value.length > 0 }).join("\n") : "")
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
