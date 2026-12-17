#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Build a controlled reentrant transition from the actual roster components."""

from pathlib import Path
from collections.abc import Iterable


def has_consecutive_idle_samples(pending_flags: Iterable[bool]) -> bool:
    """Classify a fixed capture without requiring every later frame to stay idle.

    Two consecutive samples must report no pending polish. Later pending work
    does not erase that witnessed pair; this function never requests more frames.
    """
    previous_idle = False
    for pending in pending_flags:
        idle = pending is False
        if previous_idle and idle:
            return True
        previous_idle = idle
    return False


def roster_reentry_qml(cross_window):
    directory = Path("src/pytrain_ui/qt/qml").resolve()
    source = (directory / "OpsView.qml").read_text()
    components = source[
        source.index("    component IconActionButton:") : source.index("    ColumnLayout {\n        id: pageLayout")
    ]
    grid = source[
        source.index("                GridLayout {\n                    id: rowGrid") : source.index(
            "                RosterWrappedTitle {"
        )
    ]
    first = "                        RosterTurnoutButton {\n                            visible:"
    assert grid.count(first) == 2, "The actual turnout row must retain its Thru and Out buttons"
    grid = grid.replace(
        first,
        """                        RosterTurnoutButton {
                            id: diagnosticFirst
                            onWidthChanged: {
                                if (width >= root.rowActionWidth && row.diagnosticActions
                                    && row.diagnosticActions.width > 0)
                                    root.transition(row)
                            }
                            visible:""",
        1,
    )
    edit = "                        RosterEditButton {\n                            largeRow:"
    assert grid.count(edit) == 1
    grid = grid.replace(
        edit,
        """                        RosterEditButton {
                            id: diagnosticEdit
                            largeRow:""",
        1,
    )
    assert grid.count("                        id: rowActions") == 1
    grid = grid.replace(
        "                        id: rowActions",
        """                        id: rowActions
                        objectName: "diagnosticActions"
""",
        1,
    )
    assert grid.count('objectName: "operationsRosterAction"') == 1
    grid = grid.replace('objectName: "operationsRosterAction"', 'objectName: "diagnosticEdit"', 1)
    header = """
import QtQuick
import QtQuick.Window
import QtQuick.Controls
import QtQuick.Layouts
Window {
    width: 720; height: 1324; visible: true
    Item {
        id: root; objectName: "reentryRoot"; x: 8; y: 8; width: 704; height: 1224
        property var controller: ({scope: "SWITCH", pendingRouteIds: []})
        readonly property var rowPreferences: rowHeightPreferences
        readonly property string rowSize: rowPreferences.preferredSize
        readonly property int rowSizeIndex: rowSize === "large" ? 2 : 0
        readonly property bool largeOperationRows: rowSize === "large"
        readonly property int rosterRowHeight: largeOperationRows ? 156 : rowPreferences.rowHeight
        readonly property bool narrowRows: width < 600
        readonly property int rowActionWidth: largeOperationRows ? (narrowRows ? 92 : 108) : 88
        readonly property int rowActionHeight: largeOperationRows ? 64 : rosterRowHeight - 16
        property var rightHandSwitches: ({})
        property int recordCount: 0
        property bool requested: false
        function positionTarget() {
            roster.positionViewAtIndex(6, ListView.Contain)
            roster.forceLayout()
        }
        function transition(row) {
            if (row.rowData.tmccId !== 7 || requested || rowSize !== "large")
                return
            requested = true
            guardHooks.beginWidth()
            try {
                REQUEST
                guardHooks.pumpBeforeReturn()
            } finally {
                guardHooks.endWidth()
            }
        }
""".replace(
        "REQUEST",
        "// Window B makes the sole native request." if cross_window else 'rowPreferences.setPreferredSize("small")',
    )
    footer = """
        ListView {
            id: roster; x: -2; y: 359; width: 708; height: 853; spacing: 6
            model: root.recordCount
            ScrollBar.vertical: ListScrollBar { id: bar; gutterGap: 6 }
            delegate: Rectangle {
                id: row; required property int index; objectName: "diagnosticRow-" + (index + 1)
                readonly property var rowData: ({tmccId: index+1,
                    roadName: "ROW_TITLE", roadNumber: "9999",
                    stateText: "THRU", lcsAssociations: ""})
                readonly property bool isRoute: false
                readonly property bool aligned: true
                readonly property bool unaligned: false
                property alias diagnosticFirst: diagnosticFirst
                property alias diagnosticActions: rowActions
                property alias diagnosticEdit: diagnosticEdit
                width: roster.width - bar.gutterWidth
                height: root.rosterRowHeight
                GRID
            }
        }
    }
}
""".replace("GRID", grid).replace("ROW_TITLE", "W" * 32)
    return (header + components + footer).encode(), directory
