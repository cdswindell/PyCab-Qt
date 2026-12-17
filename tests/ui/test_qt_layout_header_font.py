#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Compact ALL STOP keeps its requested font without changing its outer hit target."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


# Use actual installed font metrics, production QML, and public Qt API spellings.
# noinspection SpellCheckingInspection
HEADER_FONT_CHILD = r"""
import json, sys, traceback
from importlib.resources import files
from PySide6.QtCore import QUrl, QPointF, Qt
from PySide6.QtGui import QFont, QFontDatabase, QFontInfo, QFontMetricsF, QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from shiboken6 import delete
from tests.ui.native_deck_support import native_window, visual_named, wait_for_native_layout, when_native_ready

QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
available = set(QFontDatabase.families())
candidates = []
for family in ("DejaVu Sans", "Verdana", "Arial Black", "Noto Sans", "Liberation Sans"):
    if family not in available:
        continue
    font = QFont(family)
    font.setPixelSize(22)
    font.setBold(True)
    metrics = QFontMetricsF(font)
    width = max(metrics.horizontalAdvance("ALL"), metrics.horizontalAdvance("STOP"))
    if 64 < width <= 70 and QFontInfo(font).family() == family:
        candidates.append((family, font, width))
assert candidates, "An installed boundary font is required: " + repr(sorted(available))
family, font, measured_width = candidates[0]
app.setFont(font)
legacy = sys.argv[1] == "old-padding"
failures, completed = [], []
engine = QQmlApplicationEngine()
engine.rootContext().setContextProperty("startFullscreen", False)
engine.rootContext().setContextProperty("layoutSmallRows", True)
engine.rootContext().setContextProperty("layoutScaleBy", 1.0)
url = QUrl.fromLocalFile(str(files("pytrain_ui.qt.qml"))).toString()
source = 'import QtQuick\nimport "' + url + '" as Production\n' + r'''
Production.CabWindow {
    id: host
    objectName: "standalonePanelWindow"
    width: 800; height: 480
    property int halts: 0
    QtObject {
        id: model
        property string layoutName: "Railroad"
        property string panel: "power"
        property var detail: ({key: ""})
        property var choices: [{key: "power", label: "Track Power"}]
        function selectPanel(panel) {}
        function halt() { host.halts += 1 }
    }
    Production.LayoutHeader {
        id: header
        objectName: "actualLayoutHeader"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        controller: model
    }
}
'''
def checks():
    try:
        window = native_window(app, "standalone")
        assert isinstance(window, QQuickWindow)
        header = visual_named(window.contentItem(), "actualLayoutHeader")
        stop = visual_named(header, "layoutAllStop")
        label = stop.property("contentItem")
        if legacy:
            stop.setProperty("leftPadding", 8)
        # Observe layout/paint completion, never a desired font size.
        wait_for_native_layout(window, lambda: (header, stop, label))
        expression = QQmlExpression(engine.rootContext(), label,
            "JSON.stringify({pixels:fontInfo.pixelSize,family:fontInfo.family,lineCount:lineCount,"
            "truncated:truncated,width:width,contentWidth:contentWidth})")
        value = expression.evaluate()
        assert not expression.hasError(), expression.error().toString()
        value = value[0] if isinstance(value, tuple) else value
        receipt = json.loads(value)
        receipt.update(selected_family=family, measured_width=measured_width,
                       button_width=stop.width(), padding=stop.property("leftPadding"), legacy=legacy)
        print("ALL_STOP_FONT_RECEIPT " + json.dumps(receipt), flush=True)
        assert stop.width() == 80 and stop.height() >= 72
        assert stop.property("font").pixelSize() == 22
        assert receipt["family"] == family
        assert receipt["pixels"] >= 22, "ALL STOP must retain its requested 22-pixel caption"
        assert receipt["lineCount"] == 2 and not receipt["truncated"]
        assert receipt["contentWidth"] <= receipt["width"]
        point = stop.mapToScene(QPointF(stop.width()/2, stop.height()/2)).toPoint()
        QTest.mouseClick(window, Qt.LeftButton, pos=point)
        assert window.property("halts") == 1
        completed.append(True)
    except BaseException:
        traceback.print_exc()
        failures.append(True)
    finally:
        print("ALL_STOP_FONT_FAILURES", len(failures), flush=True)
        app.exit(1 if failures else 0)

when_native_ready(app, checks, window_query=lambda: native_window(app, "standalone"), on_failure=failures.append)
try:
    engine.loadData(source.encode(), QUrl("file:///layout-header-font-test.qml"))
    assert len(engine.rootObjects()) == 1
    code = app.exec()
finally:
    delete(engine)
if not failures:
    assert completed == [True]
sys.exit(code)
"""


@pytest.mark.qt_gui
@pytest.mark.qt_smoke
@pytest.mark.parametrize("legacy", [False, True], ids=["compact-caption", "old-padding-negative"])
def test_compact_all_stop_keeps_22_pixel_text_for_an_installed_boundary_font(legacy: bool):
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run(
        [sys.executable, "-c", HEADER_FONT_CHILD, "old-padding" if legacy else "current"],
        cwd=root,
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    receipt_line = next(
        (
            line.removeprefix("ALL_STOP_FONT_RECEIPT ")
            for line in result.stdout.splitlines()
            if line.startswith("ALL_STOP_FONT_RECEIPT ")
        ),
        None,
    )
    assert isinstance(receipt_line, str), result.stdout + result.stderr
    receipt = json.loads(receipt_line)
    assert receipt["button_width"] == 80 and 64 < receipt["measured_width"] <= 70
    if legacy:
        assert result.returncode == 1, result.stdout + result.stderr
        assert receipt["padding"] == 8 and receipt["width"] == 64 and receipt["pixels"] < 22
        assert "ALL STOP must retain its requested 22-pixel caption" in result.stderr
        assert "ALL_STOP_FONT_FAILURES 1" in result.stdout
    else:
        assert result.returncode == 0, result.stdout + result.stderr
        assert receipt["padding"] == 4 and receipt["width"] == 72 and receipt["pixels"] >= 22
        assert "ALL_STOP_FONT_FAILURES 0" in result.stdout
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
