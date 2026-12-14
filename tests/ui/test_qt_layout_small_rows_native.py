"""Check real compact PyControls rows and emergency halt at Pi landscape size."""

import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.qt_gui
@pytest.mark.qt_smoke
@pytest.mark.parametrize("row_size", ["small", "large"])
def test_landscape_controls_row_size_keeps_live_tiles_and_halt_usable(tmp_path: Path, row_size: str) -> None:
    root = Path(__file__).resolve().parents[2]
    # The isolated native program uses the framework's literal API names.
    # noinspection SpellCheckingInspection
    program = r"""
import sys, traceback
from types import SimpleNamespace
from unittest.mock import Mock, PropertyMock, patch
from PySide6.QtCore import QPointF, Qt, QSettings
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
for address in range(1, 7):
    state = store.get_state(CommandScope.ACC, address)
    state.initialize(CommandScope.ACC, address)
    state.update(Bpc2Req(address, PdiCommand.BPC2_RX, Bpc2Action.CONTROL3, state=0))
    state.comp_data.road_name = f"Snow Plow Power District {address}"
    state.comp_data.road_number = f"{address:05}"
failures = []
row_size = sys.argv[1]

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
            assert grid.property("count") == 6
            assert pane.property("smallRows") == (row_size == "small")
            assert stop.isVisible() and stop.isEnabled()
            assert stop.width() >= 64 and stop.height() >= 64
            assert content.contains(stop.mapToScene(QPointF(0, 0)))
            assert content.contains(stop.mapToScene(QPointF(stop.width() - 1, stop.height() - 1)))
            first = visual_named(pane, "layoutTile:ACC:1")
            if row_size == "small":
                assert grid.height() >= 200, "Compact headers must leave room for at least two rows"
                assert grid.property("cellHeight") <= 120
                second = visual_named(pane, "layoutTile:ACC:2")
                assert second.mapToItem(grid, QPointF(0, second.height())).y() <= grid.height(), (
                    "Two complete rows must fit without scrolling")
                assert first.height() >= 44
                name = visual_named(first, "layoutRoadName:ACC:1")
                assert name.height() > 0 and name.width() > 0
                assert name.mapToItem(first, QPointF(0, 0)).y() >= 0
                assert name.mapToItem(first, QPointF(name.width(), name.height())).y() <= first.height() + 1
                controller = QQmlEngine.contextForObject(window).contextProperty("layoutPaneControllers")[0]
                with patch.object(type(controller), "activate") as activate:
                    point = first.mapToScene(QPointF(first.width() / 2, first.height() / 2))
                    QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point.toPoint())
                    activate.assert_called_once_with(controller.property("rows")[0]["key"])
                with patch.object(type(controller), "halt") as halt:
                    point = stop.mapToScene(QPointF(stop.width() / 2, stop.height() / 2))
                    QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point.toPoint())
                    halt.assert_called_once_with()
            else:
                assert grid.property("cellHeight") > 120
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
                      full_screen=False, columns=1, row_height=row_size)
assert code == 0 and not failures, failures
"""
    result = subprocess.run(
        [sys.executable, "-c", program, row_size],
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
