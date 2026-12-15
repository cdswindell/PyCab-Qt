import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: root
    required property var cab
    property real topInset: 0
    color: "#16376b"
    radius: 8
    border.color: "#5275a4"

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 12
        anchors.topMargin: root.topInset + 12
        spacing: 12

        Label {
            Layout.fillWidth: true
            text: "Track Power · Lionel LCS BPC2"
            color: "#ffffff"
            font.pixelSize: 24
            font.bold: true
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
        }
        Image {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            Layout.maximumHeight: 320
            source: root.cab.artworkSource
            fillMode: Image.PreserveAspectFit
            asynchronous: true
        }
        Label {
            objectName: "bpc2PowerState"
            Layout.fillWidth: true
            text: root.cab.powerState === 1 ? "On" : root.cab.powerState === 0 ? "Off" : "Unknown"
            color: root.cab.powerState === 1 ? "#73d38a" : "#ffffff"
            font.pixelSize: 32
            font.bold: true
            horizontalAlignment: Text.AlignHCenter
        }
        Label {
            Layout.fillWidth: true
            visible: !root.cab.powerDistrictSupported
            text: "BPC2 requires eight-address Train mode."
            color: "#e1c481"
            font.pixelSize: 18
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(140, Math.max(72, root.height * 0.25))
            Layout.minimumHeight: 72
            spacing: 12
            Repeater {
                model: [true, false]
                CabButton {
                    required property bool modelData
                    objectName: modelData ? "bpc2PowerOn" : "bpc2PowerOff"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    enabled: root.cab.powerDistrictSupported
                    selected: root.cab.powerState === (modelData ? 1 : 0)
                    text: modelData ? "On" : "Off"
                    contentItem: Column {
                        spacing: 6
                        PowerIcon {
                            anchors.horizontalCenter: parent.horizontalCenter
                            width: 40
                            height: width
                            powerOn: modelData
                        }
                        Label {
                            width: parent.width
                            text: modelData ? "On" : "Off"
                            color: "#ffffff"
                            font.pixelSize: 24
                            font.bold: true
                            horizontalAlignment: Text.AlignHCenter
                        }
                    }
                    onClicked: root.cab.setBlockPower(modelData)
                }
            }
        }
    }
}
