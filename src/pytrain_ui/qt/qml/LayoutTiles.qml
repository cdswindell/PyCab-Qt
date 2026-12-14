import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: root
    required property var controller
    readonly property bool smallRows: typeof layoutSmallRows !== "undefined" && layoutSmallRows
    readonly property real sizeScale: (typeof layoutViewPreferences !== "undefined" ? layoutViewPreferences.scale
        : typeof layoutScaleBy === "undefined" ? 1 : layoutScaleBy) * (smallRows ? 0.75 : 1)
    property bool showTabs: typeof layoutShowTabs === "undefined" ? true : layoutShowTabs
    readonly property bool filterTabsVisible: showTabs && filters.length > 0
    property string sortKey: "tmccId"
    property int stateFilter: -2
    property bool showUnnamed: false
    readonly property string panel: controller.panel
    // Only mixed compact hardware rows need variable heights; other catalogs stay virtualized.
    readonly property bool compactAccessories: smallRows && panel === "accessories"
    readonly property Item activeView: compactAccessories ? compactList : uniformList
    readonly property bool supportsUnnamed: ["power", "switches", "accessories"].includes(panel)
    readonly property var filters: panel === "power" ? ["All", "On", "Off"]
        : panel === "switches" ? ["All", "Thru", "Out"]
        : panel === "routes" ? ["All", "Aligned", "Unset"] : []
    readonly property var rows: controller.rows.filter(row =>
        (panel === "operating" || supportsUnnamed && showUnnamed || row.name && !row.inactive) && (stateFilter === -2 || row.state === stateFilter)
    ).slice().sort((a,b) => sortKey === "tmccId" ? a.tmccId - b.tmccId || a.scope.localeCompare(b.scope)
        : String(a[sortKey] || "").localeCompare(String(b[sortKey] || ""), undefined, {numeric: true}) || a.tmccId - b.tmccId)
    onRowsChanged: if (tileModel) syncTiles()
    Component.onCompleted: syncTiles()
    ListModel { id: tileModel; dynamicRoles: true }
    function syncTiles() {
        // Preserve delegates and the viewport when authoritative state changes.
        for (let index = 0; index < rows.length; ++index) {
            const nextRow = rows[index]
            let existing = index
            while (existing < tileModel.count && tileModel.get(existing).tileKey !== nextRow.key)
                ++existing
            if (existing === tileModel.count)
                tileModel.insert(index, {tileKey: nextRow.key, rowData: nextRow})
            else {
                if (existing !== index)
                    tileModel.move(existing, index, 1)
                tileModel.setProperty(index, "rowData", nextRow)
            }
        }
        if (tileModel.count > rows.length)
            tileModel.remove(rows.length, tileModel.count - rows.length)
    }
    FontMetrics { id: baseNameMetrics; font.pixelSize: (root.smallRows ? 24 : 22) * root.sizeScale }
    FontMetrics { id: nameMetrics; font.pixelSize: root.roadNameSize }
    readonly property real badgeIdSize: (smallRows ? 28 : 38) * sizeScale
    readonly property real badgeRoadSize: (smallRows ? 14 : 18) * sizeScale
    FontMetrics { id: badgeNumberMetrics; font.pixelSize: root.badgeIdSize; font.bold: true }
    FontMetrics { id: badgeRoadMetrics; font.pixelSize: root.badgeRoadSize }
    function roadNumberText(row) { return controller.objectLabel("", String(row.roadNumber || "")).trim() }
    readonly property bool hasRoadNumbers: controller.rows.some(row => roadNumberText(row).length > 0)
    readonly property real badgeWidth: Math.max(48 * sizeScale,
        controller.rows.length ? Math.max(...controller.rows.map(row => badgeNumberMetrics.advanceWidth(String(row.tmccId)))) + 16 * sizeScale : 0,
        controller.rows.length ? Math.max(...controller.rows.map(row => badgeRoadMetrics.advanceWidth(roadNumberText(row)))) + 8 * sizeScale : 0)
    FontMetrics {
        id: stateMetrics
        font.family: Qt.application.font.family
        font.pixelSize: root.stateLabelSize
        font.bold: true
    }
    readonly property bool thumbnails: ["accessories", "operating"].includes(panel)
        && controller.rows.some(row => !!row.imageSource)
    readonly property real measuredNameWidth: controller.rows.length
        ? Math.max(...controller.rows.map(row => baseNameMetrics.advanceWidth((row.name || "Unnamed").slice(0,31))))
        : baseNameMetrics.advanceWidth("North Passenger Terminal to Yar")
    readonly property real minimumTileWidth: measuredNameWidth / (smallRows ? 1 : 2) + badgeWidth + 20 * sizeScale + 9
    // Calculate capacity and text metrics with a possible gutter, avoiding overflow feedback loops.
    readonly property int maximumColumns: Math.min(width < 900 * sizeScale ? 2 : 4,
        Math.max(1, Math.floor((width - 14) / (minimumTileWidth + 6))))
    readonly property int columnCount: Math.min(controller.tileView.preferredColumns, maximumColumns)
    readonly property real nominalTileWidth: (width - 14) / columnCount - 6
    readonly property bool stackedThumbnails: thumbnails && columnCount > 1 && !smallRows
    readonly property real readability: Math.max(0, Math.min(1, (nominalTileWidth / sizeScale - 340) / 280))
    readonly property int roadNameSize: Math.round((smallRows ? 24 : 22 + 16.5 * readability) * sizeScale)
    readonly property int stateLabelSize: Math.round((18 + 6 * readability) * sizeScale)
    readonly property real nameTextHeight: (smallRows ? 1 : 2) * Math.ceil(nameMetrics.height) + 2 * sizeScale
    readonly property real badgeContentHeight: Math.ceil(badgeNumberMetrics.height)
        + (hasRoadNumbers ? Math.ceil(badgeRoadMetrics.height) : 0) + (smallRows ? 0 : 8) * sizeScale
    Item {
        id: summaryMeasurements
        visible: false
        Repeater {
            model: root.rows.filter(row => row.kind === "SENSOR")
            Text {
                required property var modelData
                width: Math.max(1, root.nominalTileWidth - 20 * root.sizeScale)
                text: modelData.stateSummary || ""
                font.family: stateMetrics.font.family
                font.pixelSize: stateMetrics.font.pixelSize
                font.bold: stateMetrics.font.bold
                wrapMode: Text.Wrap
            }
        }
    }
    readonly property real summaryTextHeight: Math.max(0,
        ...Array.from(summaryMeasurements.children).map(item => item.implicitHeight))
    readonly property real baseTileCellHeight: Math.max(
        smallRows ? (44 / 0.75 + 6) * sizeScale : 106 * sizeScale,
        Math.max(nameTextHeight + (stackedThumbnails ? 56 * sizeScale : 0), badgeContentHeight)
            + (smallRows ? 8 : 26) * sizeScale)
    readonly property real tileCellHeight: Math.ceil(baseTileCellHeight
        + (summaryTextHeight > 0 ? summaryTextHeight + 6 * sizeScale : 0))
    readonly property var summaryHeights: {
        const result = {}
        for (const item of summaryMeasurements.children) {
            if (item.modelData)
                result[item.modelData.key] = item.implicitHeight
        }
        return result
    }
    readonly property var rowHeights: {
        const result = []
        for (let index = 0; index < rows.length; ++index) {
            const row = Math.floor(index / columnCount)
            const summary = summaryHeights[rows[index].key] || 0
            const height = Math.ceil(baseTileCellHeight + (summary > 0 ? summary + 6 * sizeScale : 0))
            result[row] = Math.max(result[row] || 0, height)
        }
        return result
    }
    readonly property var rowOffsets: {
        const result = [0]
        for (const height of rowHeights)
            result.push(result[result.length - 1] + height)
        return result
    }
    readonly property real compactContentHeight: Math.max(0,
        rowOffsets[rowOffsets.length - 1] - 6 * sizeScale)
    readonly property bool contentOverflows: (compactAccessories ? compactContentHeight
        : Math.ceil(rows.length / columnCount) * tileCellHeight - 6 * sizeScale) > list.height + 0.5
    onColumnCountChanged: if (list) list.positionViewAtBeginning()
    onPanelChanged: { optionsTab.closeOptions(); stateFilter = -2; list.positionViewAtBeginning() }
    onVisibleChanged: if (!visible) optionsTab.closeOptions()
    spacing: 4
    RowLayout {
        objectName: "layoutSortRow"
        Layout.fillWidth: true
        Repeater {
            model: [{key:"tmccId", label:"TMCC ID"},{key:"name",label:"Name"},{key:"roadNumber",label:"Road #"}]
            CabButton {
                required property var modelData
                enabled: !optionsTab.optionsOpen
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Layout.preferredWidth: 1
                Layout.preferredHeight: Math.max(root.smallRows ? 44 : 0, 56 * root.sizeScale)
                text: modelData.label
                font.pixelSize: 20 * root.sizeScale
                selected: root.sortKey === modelData.key
                activateOnRelease: true
                onClicked: root.sortKey = modelData.key
            }
        }
        CabButton {
            objectName: "layoutOptionsButton"
            visible: !root.filterTabsVisible
            Layout.preferredWidth: 120 * root.sizeScale
            Layout.minimumWidth: 90
            Layout.preferredHeight: Math.max(root.smallRows ? 44 : 0, 56 * root.sizeScale)
            text: "Options"
            font.pixelSize: 20 * root.sizeScale
            activateOnRelease: true
            onClicked: optionsTab.openOptions()
        }
    }
    RowLayout {
        objectName: "layoutTabsRow"
        visible: root.filterTabsVisible
        Layout.fillWidth: true
        spacing: 6
        Flickable {
            id: filterBar
            objectName: "layoutFilterBar"
            enabled: !optionsTab.optionsOpen
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredHeight: visible ? 60 * root.sizeScale + (contentWidth > width ? 12 : 0) : 0
            contentWidth: filterButtons.implicitWidth
            contentHeight: 60 * root.sizeScale
            clip: true
            flickableDirection: Flickable.HorizontalFlick
            ScrollBar.horizontal: ListScrollBar { orientation: Qt.Horizontal; height: 10; width: parent.width; policy: filterBar.contentWidth > filterBar.width ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
            Row {
                id: filterButtons
                spacing: 6
                Repeater {
                    model: root.filters
                    CabPageTab {
                        required property string modelData
                        required property int index
                        objectName: "layoutFilter" + modelData
                        width: 120 * root.sizeScale; height: 60 * root.sizeScale; text: modelData
                        labelPixelSize: 22 * root.sizeScale
                        checked: root.stateFilter === (index === 0 ? -2 : index === 1 ? 1 : 0)
                        onClicked: root.stateFilter = index === 0 ? -2 : index === 1 ? 1 : 0
                    }
                }
            }
        }
        LayoutOptionsTab {
            id: optionsTab
            roster: list
            showTabs: root.showTabs
            onShowTabsToggled: checked => root.showTabs = checked
            showUnnamedVisible: root.supportsUnnamed
            showUnnamed: root.showUnnamed
            maximumColumns: root.maximumColumns
            selectedColumns: root.columnCount
            scale: root.controller.tileView.scale
            onScaleSelected: value => root.controller.tileView.setScale(value)
            smallRows: root.smallRows
            sizeScale: root.sizeScale
            Layout.preferredWidth: 120 * root.sizeScale
            Layout.minimumWidth: 90
            Layout.preferredHeight: 60 * root.sizeScale
            Layout.alignment: Qt.AlignTop
            onShowUnnamedToggled: checked => root.showUnnamed = checked
            onColumnsSelected: count => root.controller.tileView.setPreferredColumns(count)
        }
    }
    // Keep one public view identity while selecting the appropriate internal layout.
    Item {
        id: list
        objectName: "layoutTileGrid"
        enabled: !optionsTab.optionsOpen
        opacity: optionsTab.optionsOpen ? 0.45 : 1
        Layout.fillWidth: true
        Layout.fillHeight: true
        readonly property int count: tileModel.count
        readonly property int columns: root.columnCount
        readonly property real cellWidth: (width - (root.contentOverflows ? 14 : 0)) / columns
        // Uniform cell height remains a baseline; mixed rows expose their individual heights.
        readonly property real cellHeight: root.compactAccessories ? Math.ceil(root.baseTileCellHeight) : root.tileCellHeight
        readonly property real contentY: root.activeView.contentY
        readonly property real contentHeight: root.activeView.contentHeight
        readonly property bool interactive: root.activeView.interactive
        readonly property var rowHeights: root.rowHeights
        function positionViewAtBeginning() { root.activeView.positionViewAtBeginning() }
        function positionViewAtEnd() { root.activeView.positionViewAtEnd() }
        function positionViewAtIndex(index, mode) { root.activeView.positionViewAtIndex(index, mode) }
        function cancelFlick() { root.activeView.cancelFlick() }
        GridView {
            id: uniformList
            anchors.fill: parent
            visible: !root.compactAccessories
            clip: true
            interactive: root.contentOverflows
            cellWidth: list.cellWidth
            cellHeight: root.tileCellHeight
            model: !root.compactAccessories ? tileModel : null
            delegate: tileDelegate
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ListScrollBar {
                objectName: root.compactAccessories ? "" : "layoutTileScrollBar"
                policy: root.contentOverflows ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
            }
        }
        Flickable {
            id: compactList
            anchors.fill: parent
            visible: root.compactAccessories
            clip: true
            interactive: root.contentOverflows
            contentWidth: width
            contentHeight: root.compactContentHeight
            boundsBehavior: Flickable.StopAtBounds
            function positionViewAtBeginning() { contentY = 0 }
            function positionViewAtEnd() { contentY = Math.max(0, contentHeight - height) }
            function positionViewAtIndex(index, mode) {
                if (index < 0 || index >= tileModel.count) return
                const row = Math.floor(index / root.columnCount)
                const top = root.rowOffsets[row]
                const rowHeight = root.rowHeights[row]
                if (!Number.isFinite(top) || !Number.isFinite(rowHeight)) return
                const bottom = top + rowHeight - 6 * root.sizeScale
                let next = contentY
                if (mode === GridView.Beginning) next = top
                else if (mode === GridView.Center) next = (top + bottom - height) / 2
                else if (mode === GridView.End) next = bottom - height
                else if (mode === GridView.Visible) {
                    if (bottom <= contentY || top >= contentY + height) next = top
                } else if (mode === GridView.Contain) {
                    if (top < contentY) next = top
                    else if (bottom > contentY + height) next = bottom - height
                }
                contentY = Math.max(0, Math.min(next, Math.max(0, contentHeight - height)))
            }
            Repeater {
                model: root.compactAccessories ? tileModel : null
                delegate: tileDelegate
            }
            ScrollBar.vertical: ListScrollBar {
                objectName: root.compactAccessories ? "layoutTileScrollBar" : ""
                policy: root.contentOverflows ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
            }
        }
        Label {
            objectName: "layoutNoneFound"
            anchors.centerIn: parent
            visible: list.count === 0
            text: "None Found"
            color: "#b0c5db"
            font.pixelSize: 20
        }
    }
    Component {
        id: tileDelegate
        FunctionButton {
            id: tile
            required property var rowData
            required property int index
            readonly property var modelData: rowData
            objectName: "layoutTile:" + modelData.scope + ":" + modelData.tmccId
            width: list.cellWidth-6
            height: (root.compactAccessories ? (root.rowHeights[Math.floor(index / root.columnCount)]
                || Math.ceil(root.baseTileCellHeight))
                : list.cellHeight) - 6 * root.sizeScale
            Binding on x {
                when: root.compactAccessories
                value: (tile.index % root.columnCount) * list.cellWidth
            }
            Binding on y {
                when: root.compactAccessories
                value: root.rowOffsets[Math.floor(tile.index / root.columnCount)] || 0
            }
            activateOnRelease: true
            activateOnHold: modelData.kind === "ASC2" && !modelData.uncoupler
            property bool holdActive: false
            function releaseHold() {
                if (holdActive) {
                    holdActive = false
                    root.controller.hold(modelData.key, false)
                }
            }
            onClicked: root.controller.activate(modelData.key)
            onGestureHeld: {
                holdActive = true
                root.controller.hold(modelData.key, true)
            }
            onPressedChanged: if (!pressed) releaseHold()
            Component.onDestruction: releaseHold()
            topPadding: (root.smallRows ? 4 : 10) * root.sizeScale
            bottomPadding: topPadding
            leftPadding: topPadding
            rightPadding: topPadding
            readonly property bool routePending: root.panel === "routes"
                && (root.controller.routes.pendingRouteIds || []).indexOf(modelData.tmccId) >= 0
            property color color: modelData.state === 1 ? "#264c40" : modelData.state === 0 ? "#51442f" : "#27343f"
            background: Rectangle {
                radius: 8
                color: tile.color
                border.color: tile.modelData.state === 1 ? "#567d69" : tile.modelData.state === 0 ? "#8b7652" : "#5b6c7d"
                Rectangle {
                    objectName: "layoutRoutePendingGlow:" + tile.modelData.tmccId
                    anchors.fill: parent
                    radius: parent.radius
                    visible: tile.routePending
                    color: "#8fd9ff"
                    opacity: 0
                    SequentialAnimation on opacity {
                        objectName: "layoutRoutePendingAnimation"
                        running: tile.routePending && tile.visible
                        loops: Animation.Infinite
                        NumberAnimation { from: 0; to: 0.3; duration: 300 }
                        NumberAnimation { from: 0.3; to: 0; duration: 300 }
                    }
                }
            }
            readonly property string stateText: routePending ? "Activating" : modelData.state < 0 ? "Unknown" : root.panel === "switches"
                ? modelData.state ? "Thru" : "Out" : root.panel === "routes"
                ? modelData.state ? "Aligned" : "Unset" : modelData.state ? "On" : "Off"
            Accessible.role: Accessible.Button
            Accessible.name: modelData.scope + " " + modelData.tmccId + " " + root.controller.objectLabel(modelData.name, String(modelData.roadNumber || "")) + (modelData.showState === false ? "" : " " + stateText)
                + (modelData.kind === "SENSOR" && modelData.stateSummary ? " " + modelData.stateSummary : "")
            contentItem: GridLayout {
                columns: 3
                rowSpacing: 6 * root.sizeScale
                columnSpacing: 9
                Rectangle {
                    objectName: "layoutTileBadge:" + tile.modelData.key
                    Layout.row: 0
                    Layout.column: 0
                    Layout.rowSpan: root.stackedThumbnails ? 2 : 1
                    Layout.preferredWidth: root.badgeWidth
                    Layout.fillHeight: true
                    radius: 6
                    color: tile.modelData.state === 1 ? "#116947" : tile.modelData.state === 0 ? "#79511c" : "#142631"
                    border.color: "#91a7b5"
                    Column {
                        anchors.centerIn: parent
                        spacing: 0
                        Text {
                            objectName: "layoutTileNumber:" + tile.modelData.key
                            anchors.horizontalCenter: parent.horizontalCenter
                            text: tile.modelData.tmccId
                            color: "#ffffff"
                            font.pixelSize: root.badgeIdSize
                            font.bold: true
                        }
                        Text {
                            objectName: "layoutTileRoadNumber:" + tile.modelData.key
                            anchors.horizontalCenter: parent.horizontalCenter
                            visible: text.length > 0
                            text: root.roadNumberText(tile.modelData)
                            color: "#d4e3ee"
                            font.pixelSize: root.badgeRoadSize
                        }
                    }
                }
                Image {
                    objectName: "layoutThumbnail:" + tile.modelData.key
                    visible: ["accessories","operating"].includes(root.panel) && !!tile.modelData.imageSource
                    Layout.row: 0
                    Layout.column: 1
                    Layout.columnSpan: root.stackedThumbnails ? 2 : 1
                    Layout.alignment: Qt.AlignLeft
                    source: visible ? tile.modelData.imageSource : ""
                    Layout.preferredWidth: visible ? 64 * root.sizeScale : 0
                    Layout.preferredHeight: 50 * root.sizeScale
                    fillMode: Image.PreserveAspectFit
                    asynchronous: true
                }
                Label {
                    objectName: "layoutRoadName:" + tile.modelData.key
                    Layout.row: root.stackedThumbnails ? 1 : 0
                    Layout.column: root.stackedThumbnails ? 1 : 2
                    Layout.columnSpan: root.stackedThumbnails ? 2 : 1
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumWidth: 0
                    Layout.minimumHeight: root.nameTextHeight
                    text: tile.modelData.name || "Unnamed"
                    color: "white"
                    font.pixelSize: root.roadNameSize
                    wrapMode: root.smallRows ? Text.NoWrap : Text.Wrap
                    maximumLineCount: root.smallRows ? 1 : 2
                    elide: Text.ElideRight
                    verticalAlignment: Text.AlignVCenter
                }
                Label {
                    objectName: "layoutTileSummary:" + tile.modelData.key
                    Layout.row: root.stackedThumbnails ? 2 : 1
                    Layout.column: 0
                    Layout.columnSpan: 3
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    visible: text.length > 0
                    text: tile.modelData.kind === "SENSOR" ? tile.modelData.stateSummary || "" : ""
                    color: "#78c9f0"
                    font.family: stateMetrics.font.family
                    font.pixelSize: stateMetrics.font.pixelSize
                    font.bold: stateMetrics.font.bold
                    wrapMode: Text.Wrap
                }
            }
        }
    }
}
