#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Check real compact PyControls rows and emergency halt at Pi landscape size."""

import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.qt_gui
@pytest.mark.qt_smoke
@pytest.mark.parametrize(
    "show_tabs,scale",
    [(True, 1.0), (False, 1.0), (False, 0.5)],
)
def test_landscape_controls_row_size_keeps_live_tiles_and_halt_usable(
    tmp_path: Path, show_tabs: bool, scale: float
) -> None:
    root = Path(__file__).resolve().parents[2]
    # The isolated native program uses the framework's literal API names.
    # noinspection SpellCheckingInspection
    program = r"""
import sys, traceback
from types import SimpleNamespace
from unittest.mock import Mock, PropertyMock, patch
from PySide6.QtCore import QObject, QPointF, Qt, QSettings
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlEngine
from PySide6.QtTest import QTest
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.command_req import CommandReq
from pytrain.pdi.pdi_req import PdiReq
from pytrain.pdi.bpc2_req import Bpc2Req
from pytrain.pdi.constants import PdiCommand, Bpc2Action
from pytrain_ui.qt.app import run_layout
from tests.ui.native_deck_support import native_window, visual_named, when_native_ready, wait_for_native_layout
store = ComponentStateStore.build()
base = store.get_state(CommandScope.BASE, 0)
for address in range(1, 13):
    state = store.get_state(CommandScope.ACC, address)
    state.initialize(CommandScope.ACC, address)
    state.update(Bpc2Req(address, PdiCommand.BPC2_RX, Bpc2Action.CONTROL3, state=0))
    state.comp_data.road_name = f"Snow Plow Power District {address}"
    state.comp_data.road_number = f"{address:04}"
unnamed = store.get_state(CommandScope.ACC, 13)
unnamed.initialize(CommandScope.ACC, 13)
unnamed.update(Bpc2Req(13, PdiCommand.BPC2_RX, Bpc2Action.CONTROL3, state=0))
failures = []
show_tabs = sys.argv[1] == "True"
scale = float(sys.argv[2])

def app_factory(argv):
    application = QGuiApplication(argv)
    def check():
        try:
            window = native_window(application, "layout")
            content = window.contentItem()
            pane = visual_named(content, "layoutPane0")
            grid = visual_named(pane, "layoutTileGrid")
            stop = visual_named(pane, "layoutAllStop")
            def required_items():
                first = visual_named(pane, "layoutTile:ACC:1")
                second = visual_named(pane, "layoutTile:ACC:2")
                return [pane, grid, stop, first, second] if first is not None and second is not None else None
            wait_for_native_layout(window, required_items)
            assert grid.property("count") == 12
            assert pane.property("smallRows")
            assert stop.isVisible() and stop.isEnabled()
            assert stop.width() >= 64 and stop.height() >= 64
            assert content.contains(stop.mapToScene(QPointF(0, 0)))
            assert content.contains(stop.mapToScene(QPointF(stop.width() - 1, stop.height() - 1)))
            first = visual_named(pane, "layoutTile:ACC:1")
            assert grid.height() >= 200, "Compact headers must leave room for at least two rows"
            assert grid.property("columns") == 2
            assert grid.property("cellHeight") == 54 * scale
            visible_count = 10 if scale == 1 else 12
            def current_visible_rows():
                tiles = [visual_named(pane, f"layoutTile:ACC:{address}")
                         for address in range(1, visible_count + 1)]
                return [grid, *tiles] if all(tile is not None for tile in tiles) else None
            grid, *visible_tiles = wait_for_native_layout(window, current_visible_rows)
            for tile in visible_tiles:
                top = tile.mapToItem(grid, QPointF(0, 0))
                bottom = tile.mapToItem(grid, QPointF(tile.width(), tile.height()))
                assert tile.height() == 50 * scale
                assert top.x() >= 0 and top.y() >= 0
                assert bottom.x() <= grid.width() and bottom.y() <= grid.height(), (
                    "Five complete rows must fit with filter tabs; smaller text must expose more rows")
            gap = visible_tiles[2].mapToItem(grid, QPointF(0, 0)).y() - visible_tiles[0].mapToItem(
                grid, QPointF(0, visible_tiles[0].height())).y()
            assert gap == 4 * scale
            assert visual_named(pane, "layoutTabsRow").isVisible() == show_tabs
            badge = visual_named(first, "layoutTileBadge:ACC:1")
            number = visual_named(badge, "layoutTileNumber:ACC:1")
            assert number.property("text") == "1"
            road = visual_named(badge, "layoutTileRoadNumber:ACC:1")
            assert road.property("text") == "#0001"
            assert road.isVisible()
            number_bottom = number.mapToItem(badge, QPointF(0, number.height())).y()
            road_top = road.mapToItem(badge, QPointF(0, 0)).y()
            assert road_top >= number_bottom
            assert road.mapToItem(badge, QPointF(road.width(), road.height())).y() <= badge.height() + 1
            assert road.width() <= badge.width()
            assert number.y() >= 0 and number.y() + number.height() <= badge.height() + 1
            second = visual_named(pane, "layoutTile:ACC:2")
            assert second.mapToItem(grid, QPointF(0, second.height())).y() <= grid.height(), (
                "Two complete rows must fit without scrolling")
            assert first.height() >= 44 * scale
            name = visual_named(first, "layoutRoadName:ACC:1")
            assert name.property("text") == "Snow Plow Power District 1"
            assert name.height() > 0 and name.width() > 0
            assert name.mapToItem(first, QPointF(0, 0)).y() >= 0
            assert name.mapToItem(first, QPointF(name.width(), name.height())).y() <= first.height() + 1
            controller = QQmlEngine.contextForObject(window).contextProperty("layoutPaneControllers")[0]
            with patch.object(type(controller), "activate") as activate:
                point = first.mapToScene(QPointF(first.width() / 2, first.height() / 2))
                QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point.toPoint())
                activate.assert_called_once_with(controller.property("rows")[0]["key"])
            options_tab = visual_named(pane, "layoutOptionsTab")
            options = options_tab.findChild(QObject, "layoutOptionsPanel")
            assert not options.property("visible")
            entry = options_tab if show_tabs else visual_named(pane, "layoutOptionsButton")
            assert entry.isVisible()
            point = entry.mapToScene(entry.boundingRect().center())
            QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point.toPoint())
            options_content = options.property("contentItem")
            show_unnamed = visual_named(options_content, "layoutShowUnnamed")
            picker = visual_named(options_content, "layoutColumnPicker")
            close = visual_named(options_content, "layoutOptionsCloseButton")
            wait_for_native_layout(window, lambda: [options_content, show_unnamed, picker, close])
            assert options.property("visible")
            increase = visual_named(options_content, "layoutScaleIncrease")
            decrease = visual_named(options_content, "layoutScaleDecrease")
            assert increase.width() >= 48 and increase.height() >= 48
            assert decrease.width() >= 48 and decrease.height() >= 48
            original_height = grid.property("cellHeight")
            point = increase.mapToScene(increase.boundingRect().center())
            QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point.toPoint())
            wait_for_native_layout(window, lambda: [grid, options_content, increase, decrease])
            assert abs(controller.tileView.scale - (scale + 0.1)) < 0.0001
            assert grid.property("cellHeight") > original_height
            point = decrease.mapToScene(decrease.boundingRect().center())
            QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point.toPoint())
            wait_for_native_layout(window, lambda: [grid, options_content])
            assert abs(controller.tileView.scale - scale) < 0.0001
            assert grid.property("cellHeight") == original_height
            assert not grid.isEnabled() and grid.opacity() < 1
            assert options_content.mapToScene(QPointF(0, 0)).y() > stop.mapToScene(QPointF(0, stop.height())).y()
            point = show_unnamed.mapToScene(show_unnamed.boundingRect().center())
            QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point.toPoint())
            wait_for_native_layout(window, lambda: [grid, options_content])
            assert grid.property("count") == 13
            point = picker.mapToScene(picker.boundingRect().center())
            QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point.toPoint())
            def current_option():
                option = visual_named(content, "layoutColumnOption2")
                return [option] if option is not None else None
            option, = wait_for_native_layout(window, current_option)
            point = option.mapToScene(option.boundingRect().center())
            QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point.toPoint())
            wait_for_native_layout(window, lambda: [grid, options_content])
            assert grid.property("columns") == 2
            assert controller.tileView.preferredColumns == 2
            tabs_toggle = visual_named(options_content, "layoutShowTabs")
            point = tabs_toggle.mapToScene(tabs_toggle.boundingRect().center())
            QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point.toPoint())
            wait_for_native_layout(window, lambda: [grid, options_content])
            assert visual_named(pane, "layoutTabsRow").isVisible() != show_tabs
            assert visual_named(pane, "layoutOptionsButton").isVisible() == show_tabs
            with patch.object(type(controller), "halt") as halt:
                point = stop.mapToScene(QPointF(stop.width() / 2, stop.height() / 2))
                QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point.toPoint())
                halt.assert_called_once_with()
            # An emergency press may dismiss the nonmodal panel, so reopen before testing Close.
            options_tab.openOptions()
            wait_for_native_layout(window, lambda: [options_content, close])
            point = close.mapToScene(close.boundingRect().center())
            QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point.toPoint())
            assert not options.property("visible")
            assert grid.isEnabled() and grid.opacity() == 1
            assert grid.property("count") == 13 and grid.property("columns") == 2
            entry = visual_named(pane, "layoutOptionsButton") if show_tabs else options_tab
            point = entry.mapToScene(entry.boundingRect().center())
            QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point.toPoint())
            wait_for_native_layout(window, lambda: [options_content, tabs_toggle])
            point = tabs_toggle.mapToScene(tabs_toggle.boundingRect().center())
            QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point.toPoint())
            wait_for_native_layout(window, lambda: [grid, options_content])
            assert visual_named(pane, "layoutTabsRow").isVisible() == show_tabs
            assert visual_named(pane, "layoutOptionsButton").isVisible() != show_tabs
            options_tab.closeOptions()
            print("LAYOUT_ROW_SIZE_OK")
        except Exception as error:
            traceback.print_exc()
            failures.append(str(error))
        finally:
            application.exit(1 if failures else 0)
    when_native_ready(application, check, window_query=lambda: native_window(application, "layout"),
                      on_failure=failures.append)
    return application

with (
    patch.object(type(base), "base_name", PropertyMock(return_value="Sprucewood Lines")),
    patch("PySide6.QtGui.QGuiApplication", side_effect=app_factory),
    patch("pytrain_ui.qt.tile_view_preferences.QSettings",
          lambda: QSettings("tile-view.ini", QSettings.Format.IniFormat)),
    patch("pytrain_ui.qt.admin_controller.PyTrain.current", return_value=SimpleNamespace(
        is_server=False, server_version=None, admin_exit_requested=False,
        is_synchronized=lambda: True, echo=False, debug=False)),
    patch("pytrain.comm.command_listener.CommandDispatcher.get", return_value=Mock()),
    patch("pytrain.pdi.pdi_listener.PdiDispatcher.is_built", return_value=False),
    patch("pytrain.accessories.configured_accessory.ConfiguredAccessorySet.from_file",
          return_value=SimpleNamespace(configured_all=lambda: [])),
    patch.object(CommandReq, "send"), patch.object(PdiReq, "send"),
):
    code = run_layout([("power", "switches", "routes")], width=800, height=480,
                      full_screen=False, columns=2,
                      show_tabs=show_tabs, scale_by=scale)
assert code == 0 and not failures, failures
"""
    result = subprocess.run(
        [sys.executable, "-c", program, str(show_tabs), str(scale)],
        cwd=tmp_path,
        env=dict(
            os.environ,
            PYTHONPATH=os.pathsep.join((str(root), str(root / "src"))),
            QT_QPA_PLATFORM="offscreen",
            QT_QUICK_BACKEND="software",
            HOME=str(tmp_path / "home"),
            XDG_CONFIG_HOME=str(tmp_path / "config"),
        ),
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "LAYOUT_ROW_SIZE_OK" in result.stdout
