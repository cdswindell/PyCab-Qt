import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

CabPageTab {
    id: root
    required property Item roster
    property bool showUnnamedVisible: true
    property bool showUnnamed: false
    property bool showTabs: true
    signal showTabsToggled(bool checked)
    property int maximumColumns: 1
    property int selectedColumns: 1
    property bool smallRows: false
    property real sizeScale: 1
    readonly property bool optionsOpen: options.visible
    signal showUnnamedToggled(bool checked)
    signal columnsSelected(int count)
    function openOptions() { if (roster.visible && enabled) options.open() }
    function closeOptions() { options.close() }
    objectName: "layoutOptionsTab"
    text: "Options"
    checkable: false
    autoExclusive: false
    checked: options.visible
    labelPixelSize: 22 * sizeScale
    onClicked: openOptions()

    Popup {
        id: options
        objectName: "layoutOptionsPanel"
        parent: root.roster.parent
        x: (parent.width - width) / 2
        y: Math.max(0, Math.min(root.roster.y, parent.height - height))
        width: Math.min(360, parent.width)
        height: Math.min(implicitHeight, parent.height)
        padding: root.smallRows ? 12 : 16
        // Only the roster is disabled, leaving the shared emergency header usable.
        modal: false
        dim: false
        focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        onOpened: root.roster.cancelFlick()
        background: Rectangle {
            color: "#102858"
            radius: 10
            border.color: "#7094c0"
        }
        contentItem: ColumnLayout {
            spacing: 6
            Label {
                text: "Options"
                color: "white"
                font.pixelSize: root.smallRows ? 22 : 28
                font.bold: true
            }
            FeedbackCheckBox {
                objectName: "layoutShowTabs"
                text: "Show filter tabs"
                Layout.minimumHeight: 44
                font.pixelSize: root.smallRows ? 18 : 20
                checked: root.showTabs
                onToggled: root.showTabsToggled(checked)
            }
            FeedbackCheckBox {
                objectName: "layoutShowUnnamed"
                text: "Show Unnamed"
                visible: root.showUnnamedVisible
                Layout.minimumHeight: 44
                font.pixelSize: root.smallRows ? 18 : 20
                checked: root.showUnnamed
                onToggled: root.showUnnamedToggled(checked)
            }
            RowLayout {
                Layout.fillWidth: true
                Label {
                    text: "Columns"
                    color: "white"
                    font.pixelSize: root.smallRows ? 18 : 20
                    Layout.fillWidth: true
                }
                FeedbackComboBox {
                    id: columnPicker
                    objectName: "layoutColumnPicker"
                    Layout.preferredWidth: 88
                    Layout.preferredHeight: 44
                    font.pixelSize: root.smallRows ? 18 : 20
                    model: Array.from({length: root.maximumColumns}, (_, index) => index + 1)
                    currentIndex: root.selectedColumns - 1
                    enabled: count > 1
                    Accessible.name: "Tile columns"
                    delegate: ItemDelegate {
                        ButtonHaptics {}
                        required property var modelData
                        objectName: "layoutColumnOption" + modelData
                        width: columnPicker.popup.width
                        height: 44
                        text: String(modelData)
                        font.pixelSize: root.smallRows ? 18 : 20
                    }
                    onActivated: index => {
                        root.columnsSelected(index + 1)
                        currentIndex = Qt.binding(() => root.selectedColumns - 1)
                    }
                }
            }
            CabButton {
                objectName: "layoutOptionsCloseButton"
                Layout.alignment: Qt.AlignHCenter
                Layout.topMargin: 16
                Layout.preferredWidth: 145
                Layout.preferredHeight: root.smallRows ? 44 : 56
                font.pixelSize: root.smallRows ? 20 : 24
                text: "Close"
                activateOnRelease: true
                onClicked: options.close()
            }
        }
    }
}
