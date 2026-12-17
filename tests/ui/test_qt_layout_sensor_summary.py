#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Sensor summaries measure the same font they render before checking containment."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.ui.test_qt_layout_native import LAYOUT_CHILD


# QML identifiers and property spellings are the actual production font contract.
# noinspection SpellCheckingInspection
SUMMARY_FONT_CHECK = r"""
                app.setFont(QFont("monospace"))
                settle_geometry(lambda: [summary, sensor_tile])
                if LEGACY_FONT:
                    evaluate(
                        'Array.from(summaryMeasurements.children)'
                        '.filter(item => typeof item.text === "string")[0].font.bold = false', summary)
                    settle_geometry(lambda: [summary, sensor_tile])
                font_receipt = json.loads(evaluate(
                    'JSON.stringify({visible:{family:font.family,actualFamily:fontInfo.family,'
                    'actualPixel:fontInfo.pixelSize,'
                    'bold:font.bold,pixel:font.pixelSize},measured:Array.from(summaryMeasurements.children)'
                    '.filter(item => typeof item.text === "string").map(item => ({family:item.font.family,'
                    'actualFamily:item.fontInfo.family,actualPixel:item.fontInfo.pixelSize,'
                    'bold:item.font.bold,pixel:item.font.pixelSize}))})', summary))
                print("SENSOR_FONT_RECEIPT " + json.dumps(font_receipt), flush=True)
                assert font_receipt["measured"], "Sensor summary measurement must exist"
                assert all(font == font_receipt["visible"] for font in font_receipt["measured"]), (
                    "Sensor summary measurement and rendering must use the same font")
"""


def sensor_font_child(legacy: bool):
    anchor = "                bottom = summary.mapToItem(sensor_tile, QPointF(summary.width(), summary.height()))"
    finish = '                assert "Unknown" not in evaluate("Accessible.name", sensor_tile)'
    assert LAYOUT_CHILD.count(anchor) == LAYOUT_CHILD.count(finish) == 1
    child = "import json\nfrom PySide6.QtGui import QFont\n" + LAYOUT_CHILD.replace(
        anchor, SUMMARY_FONT_CHECK.replace("LEGACY_FONT", repr(legacy)) + anchor
    )
    # Keep the original containment oracles; this focused regression ends after
    # the two-column sensor case rather than continuing unrelated layout actions.
    return child.replace(
        finish, finish + "\n                if columns == 2 and factor == 1.0:\n                    return"
    )


@pytest.mark.qt_gui
@pytest.mark.qt_smoke
@pytest.mark.parametrize("legacy", [False, True], ids=["shared-font", "old-font-negative"])
def test_sensor_summary_measurement_uses_the_rendered_font(legacy: bool):
    result = subprocess.run(
        [sys.executable, "-c", sensor_font_child(legacy), "1"],
        cwd=Path(__file__).resolve().parents[2],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=40,
        check=False,
    )
    receipts = [
        json.loads(line.removeprefix("SENSOR_FONT_RECEIPT "))
        for line in result.stdout.splitlines()
        if line.startswith("SENSOR_FONT_RECEIPT ")
    ]
    assert receipts, result.stdout + result.stderr
    if legacy:
        assert result.returncode == 1, result.stdout + result.stderr
        assert receipts[0]["visible"]["bold"] and not receipts[0]["measured"][0]["bold"]
        assert "Sensor summary measurement and rendering must use the same font" in result.stderr
    else:
        assert result.returncode == 0, result.stdout + result.stderr
        assert len(receipts) == 2
        assert all(receipt["visible"]["bold"] for receipt in receipts)
