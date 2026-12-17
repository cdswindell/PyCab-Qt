#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Only actual filter tabs reserve a separate Options tab row."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.ui.test_qt_layout_native import LAYOUT_CHILD


# These are actual QML property names and native input helpers.
# noinspection SpellCheckingInspection
OPTIONS_CHECKS = r"""
            for panel, has_filters in [
                ("accessories", True), ("operating", False), ("power", True),
                ("switches", True), ("routes", True),
            ]:
                controller.selectPanel(panel)
                inline_options = named("layoutOptionsButton", pane)
                evaluate("root.showTabs = true", inline_options)
                for display_tabs in (True, False):
                    evaluate("root.showTabs = " + str(display_tabs).lower(), inline_options)
                    settle_geometry("layoutSortRow", "layoutTileGrid")
                    tabs = named("layoutTabsRow", pane)
                    tab = named("layoutOptionsTab", pane)
                    expected_tabs = display_tabs and has_filters
                    assert tabs.isVisible() == expected_tabs, (panel, display_tabs)
                    assert inline_options.isVisible() == (not expected_tabs), (panel, display_tabs)
                    assert evaluate("root.smallRows", inline_options)
                    if not expected_tabs:
                        assert inline_options.parentItem() is named("layoutSortRow", pane)
                        assert inline_options.height() >= 44
                    open_options()
                    assert tab.property("optionsOpen")
                    assert not grid.isEnabled() and grid.opacity() < 1
                    settings = tab.findChild(QObject, "layoutOptionsPanel").property("contentItem")
                    previous_scale = controller.tileView.scale
                    click(named("layoutScaleIncrease", settings))
                    assert controller.tileView.scale == round(previous_scale + 0.1, 1)
                    click(named("layoutScaleDecrease", settings))
                    assert controller.tileView.scale == previous_scale
                    close_options()
                    assert not tab.property("optionsOpen") and grid.isEnabled()
                    print("OPTIONS_PLACEMENT", panel, display_tabs, expected_tabs, flush=True)
            assert not qml_warnings, "\n".join(qml_warnings)
            return
"""


@pytest.mark.qt_gui
@pytest.mark.qt_smoke
def test_options_button_joins_sort_controls_when_no_filter_tabs_are_displayed():
    anchor = "            sort_bottom = sort_row.mapToScene(QPointF(0, sort_row.height())).y()"
    assert LAYOUT_CHILD.count(anchor) == 1
    child = LAYOUT_CHILD.replace(anchor, OPTIONS_CHECKS + anchor)
    result = subprocess.run(
        [sys.executable, "-c", child, "1"],
        cwd=Path(__file__).resolve().parents[2],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=40,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.count("OPTIONS_PLACEMENT ") == 10
