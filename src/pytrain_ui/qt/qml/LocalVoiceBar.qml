// Copyright (c) 2026 Dave Swindell
// SPDX-License-Identifier: LGPL-3.0-only
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: bar
    objectName: "localVoiceBar"
    property var voice: null
    visible: voice !== null && voice.enabled
    height: voice && voice.approvalPending ? 108 : 56
    color: "#162c46"
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 4
        spacing: 4
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 48
            spacing: 8
            Button {
                objectName: "localVoicePushToTalk"
                text: bar.voice && bar.voice.recording ? "Listening…" : "Hold to talk / F8"
                Layout.preferredWidth: 160
                Layout.fillHeight: true
                enabled: bar.voice !== null && (bar.voice.ready || bar.voice.recording)
                onPressed: bar.voice.press()
                onReleased: bar.voice.release()
                onCanceled: bar.voice.cancel()
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0
                Label {
                    Layout.fillWidth: true
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    text: bar.voice ? bar.voice.status + (bar.voice.timing ? " · " + bar.voice.timing : "") : ""
                }
                Label {
                    objectName: "localVoiceTranscript"
                    Layout.fillWidth: true
                    visible: bar.voice !== null && bar.voice.transcript.length > 0
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    text: bar.voice && bar.voice.transcript ? "Heard: " + bar.voice.transcript : ""
                }
                Label {
                    Layout.fillWidth: true
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    text: bar.voice ? bar.voice.message : ""
                }
            }
            Button {
                text: "Cancel"
                Layout.fillHeight: true
                onClicked: bar.voice.cancel()
            }
        }
        RowLayout {
            visible: bar.voice !== null && bar.voice.approvalPending
            Layout.fillWidth: true
            Layout.preferredHeight: 48
            Button {
                text: "Approve speed increase"
                Layout.fillWidth: true
                Layout.fillHeight: true
                onClicked: bar.voice.decide(true)
            }
            Button {
                text: "Decline"
                Layout.fillWidth: true
                Layout.fillHeight: true
                onClicked: bar.voice.decide(false)
            }
        }
    }
}
