"""Mixed compact Accessories keep ordinary rows dense and Sensor text contained."""

import os
from pathlib import Path
import subprocess
import sys

import pytest

from tests.ui.test_qt_layout_native import LAYOUT_CHILD


# Actual QML identifiers and hardware protocol names are retained in this fixture.
# noinspection SpellCheckingInspection
DENSITY_SETUP = r"""
from pytrain.pdi.asc2_req import Asc2Req
from pytrain.pdi.constants import Asc2Action
from pytrain.db.comp_data import AccessoryData
for address in range(60, 76):
    state = store.get_state(CommandScope.ACC, address)
    state.initialize(CommandScope.ACC, address)
    state.comp_data.road_name = f"Relay {address}"
    state.comp_data.road_number = str(address)
for address in (60, 68):
    store.get_state(CommandScope.ACC, address).update(
        Asc2Req(address, PdiCommand.ASC2_RX, Asc2Action.CONFIG, mode=0))
# Assign authoritative names after CONFIG, making Name and TMCC ordering distinct.
for address in range(60, 76):
    metadata = AccessoryData(None, address)
    metadata.road_name = ("Zulu " if address < 68 else "Alpha ") + str(address)
    metadata.road_number = str(address)
    request = BaseReq(address, PdiCommand.BASE_MEMORY, scope=CommandScope.ACC, data_bytes=metadata.as_bytes())
    store.get_state(CommandScope.ACC, address).update(BaseReq(request.as_bytes))
"""


# Readiness observes current measured items; every size and containment oracle follows it.
# noinspection SpellCheckingInspection
DENSITY_CHECKS = r"""
            pane = named("layoutPane0")
            controller = pane.property("controller")
            controller.selectPanel("accessories")
            controller.tileView.setPreferredColumns(2)
            grid = named("layoutTileGrid", pane)
            evaluate("root.showTabs = false", grid)
            settle_geometry("layoutSortRow", "layoutTileGrid", current_options)
            assert window.width() == 800 and window.height() == 480
            assert evaluate("root.smallRows && root.compactAccessories", grid)
            assert grid.property("columns") == 2
            rows = controller.rows
            ordinary = [row for row in rows if row["kind"] == "ASC2"]
            assert len(ordinary) >= 16, rows
            assert any(row["kind"] == "SENSOR" for row in rows)
            tiles = [named("layoutTile:" + row["scope"] + ":" + str(row["tmccId"]), pane)
                     for row in ordinary]
            summary = named("layoutTileSummary:irda:50", pane)
            sensor_tile = summary.parentItem().parentItem()
            sensor_index = json.loads(evaluate("JSON.stringify(root.rows.map(row => row.key))", grid)).index("irda:50")
            evaluate("positionViewAtIndex(" + str(sensor_index) + ", GridView.Contain)", grid)
            settle_geometry(lambda: [grid, sensor_tile, summary])
            sensor_top = sensor_tile.mapToItem(grid, QPointF(0, 0)).y()
            assert sensor_top >= -.5
            assert sensor_top + sensor_tile.height() <= grid.height() + .5
            expected = next(row["stateSummary"] for row in rows if row["kind"] == "SENSOR")
            assert summary.property("text") == expected
            assert summary.isVisible() and not summary.property("truncated")
            assert summary.property("lineCount") >= 2
            assert summary.property("contentHeight") <= summary.height() + 1
            bottom = summary.mapToItem(sensor_tile, QPointF(summary.width(), summary.height()))
            assert bottom.x() <= sensor_tile.width() + 1 and bottom.y() <= sensor_tile.height() + 1
            assert evaluate("font.family === stateMetrics.font.family"
                            " && font.pixelSize === stateMetrics.font.pixelSize"
                            " && font.bold === stateMetrics.font.bold", summary)
            base_height = grid.property("cellHeight") - evaluate("root.rowGap", grid)
            ordered_keys = json.loads(evaluate("JSON.stringify(root.rows.map(row => row.key))", grid))
            ordinary_only = [tile for row, tile in zip(ordinary, tiles)
                             if ordered_keys.index(row["key"]) // 2 != sensor_index // 2]
            assert ordinary_only
            assert all(abs(tile.height() - base_height) <= 1 for tile in ordinary_only), (
                base_height, [tile.height() for tile in ordinary_only])
            assert sensor_tile.height() > base_height, "Only Sensor rows reserve summary height"

            def fully_visible():
                visible_tiles = [item for item in descendants(grid)
                                 if item.objectName().startswith("layoutTile:")]
                return sum(1 for tile in visible_tiles
                           if tile.mapToItem(grid, QPointF(0, 0)).y() >= -0.5
                           and tile.mapToItem(grid, QPointF(0, tile.height())).y() <= grid.height() + 0.5)

            evaluate("positionViewAtBeginning()", grid)
            settle_geometry(lambda: [grid, tiles[0]])
            large_count = fully_visible()
            controller.tileView.setScale(0.7)
            settle_geometry(lambda: [grid, tiles[0]])
            small_count = fully_visible()
            assert small_count > large_count, (large_count, small_count)
            controller.tileView.setScale(1.0)
            evaluate("positionViewAtEnd()", grid)
            settle_geometry(lambda: [grid, tiles[-8]])
            old_y = grid.property("contentY")
            assert old_y > 0
            saved = tiles[-8]
            observed_row = ordinary[-8]
            store.get_state(CommandScope.ACC, observed_row["tmccId"]).update(
                Asc2Req(observed_row["tmccId"], PdiCommand.ASC2_RX, Asc2Action.CONTROL1, values=1))
            controller.applyStateChanges(frozenset({StateChange(CommandScope.ACC, observed_row["tmccId"])}))
            wait_until(lambda: next(row for row in controller.rows
                                    if row["key"] == observed_row["key"])["state"] == 1)
            settle_geometry(lambda: [grid, saved])
            assert next(row for row in controller.rows if row["key"] == observed_row["key"])["state"] == 1
            assert evaluate("modelData.state", saved) == 1
            assert named(saved.objectName(), pane) is saved, "Readback must preserve the live delegate"
            assert abs(grid.property("contentY") - old_y) <= 0.5, "Readback must preserve scroll position"
            # Real scrolling and holds exercise the new Flickable parent rather than only its facade.
            evaluate("positionViewAtBeginning()", grid)
            settle_geometry(lambda: [grid, tiles[0]])
            device = QTest.createTouchDevice()
            origin = grid.mapToScene(QPointF(grid.width() / 2, grid.height() * .75)).toPoint()
            QTest.touchEvent(window, device).press(0, origin, window).commit()
            for step in range(1, 6):
                destination = origin - QPointF(0, step * 14).toPoint()
                QTest.touchEvent(window, device).move(0, destination, window).commit()
                QTest.qWait(20)  # Native drag trajectory pacing, not completion.
            QTest.touchEvent(window, device).release(0, destination, window).commit()
            wait_until(lambda: not evaluate("root.activeView.moving", grid))
            assert grid.property("contentY") > 0, "Touch dragging must scroll compact Accessories"
            evaluate("positionViewAtEnd()", grid)
            settle_geometry(lambda: [grid, saved])
            hold_key = named("layoutHold:" + observed_row["key"], saved)
            point = hold_key.mapToScene(hold_key.boundingRect().center()).toPoint()
            assert 0 <= saved.mapToItem(grid, QPointF(0, 0)).y()
            assert saved.mapToItem(grid, QPointF(0, saved.height())).y() <= grid.height() + .5
            for touch in (False, True):
                checkpoint = len(sent)
                if touch:
                    QTest.touchEvent(window, device).press(0, point, window).commit()
                else:
                    QTest.mousePress(window, Qt.LeftButton, pos=point)
                try:
                    wait_until(lambda: any(isinstance(packet, Asc2Req)
                        and packet.pdi_command == PdiCommand.ASC2_SET
                        and packet.tmcc_id == observed_row["tmccId"] and packet.values == 1
                        for packet in sent[checkpoint:]))
                finally:
                    if touch:
                        QTest.touchEvent(window, device).release(0, point, window).commit()
                    else:
                        QTest.mouseRelease(window, Qt.LeftButton, pos=point)
                wait_until(lambda: any(isinstance(packet, Asc2Req)
                    and packet.pdi_command == PdiCommand.ASC2_SET
                    and packet.tmcc_id == observed_row["tmccId"] and packet.values == 0
                    for packet in sent[checkpoint:]))
                assert hold_key.property("heldKey") == ""

            # The actual Name action moves existing ListModel entries in row-major order.
            sort_row = named("layoutSortRow", pane)
            id_button = next(item for item in descendants(sort_row) if item.property("text") == "TMCC ID")
            click(id_button, wait=0)
            settle_geometry(lambda: [grid, saved])
            assert evaluate("root.sortKey", grid) == "tmccId"
            name_order_before = json.loads(evaluate("JSON.stringify(root.rows.map(row => row.key))", grid))
            name_button = next(item for item in descendants(sort_row) if item.property("text") == "Name")
            click(name_button, wait=0)
            settle_geometry(lambda: [grid, saved])
            assert named(saved.objectName(), pane) is saved
            actual_tiles = [item for item in descendants(grid) if item.objectName().startswith("layoutTile:")]
            actual_keys = [evaluate("modelData.key", tile)
                           for tile in sorted(actual_tiles, key=lambda tile: (tile.y(), tile.x()))]
            expected_keys = json.loads(evaluate("JSON.stringify(root.rows.map(row => row.key))", grid))
            assert evaluate("root.sortKey", grid) == "name"
            assert expected_keys != name_order_before, (
                "Name sorting must actually move this mixed fixture", name_order_before, expected_keys,
                json.loads(evaluate("JSON.stringify(root.rows.map(row => [row.key, row.name]))", grid)))
            assert actual_keys == expected_keys, (actual_keys, expected_keys)
            options = current_options()
            assert options.objectName() == "layoutOptionsButton"
            assert options.parentItem() is named("layoutSortRow", pane)
            open_options()
            assert not grid.isEnabled()
            stop = named("layoutAllStop", pane)
            assert stop.isEnabled() and stop.isVisible()
            options_tab = named("layoutOptionsTab", pane)
            options_popup = options_tab.findChild(QObject, "layoutOptionsPanel")
            options_body = options_popup.property("contentItem")
            assert named("layoutScaleDecrease", options_body).isEnabled()
            close_options()
            assert grid.isEnabled()
            for panel, compact in (("power", False), ("accessories", True)):
                controller.selectPanel(panel)
                settle_geometry("layoutTileGrid", current_options)
                assert evaluate("root.compactAccessories", grid) == compact
                live_tiles = [item for item in descendants(grid)
                              if item.objectName().startswith("layoutTile:")]
                live_keys = [evaluate("modelData.key", item) for item in live_tiles]
                current_keys = json.loads(evaluate("JSON.stringify(root.rows.map(row => row.key))", grid))
                assert live_keys and len(live_keys) == len(set(live_keys)), (panel, live_keys)
                assert sorted(live_keys) == sorted(current_keys), (panel, live_keys, current_keys)
                current_order = [evaluate("modelData.key", item)
                                 for item in sorted(live_tiles, key=lambda item: (item.y(), item.x()))]
                assert current_order == current_keys, (panel, current_order, current_keys)
                assert all(evaluate("parent === root.activeView.contentItem", item) for item in live_tiles)
                assert sum(item.objectName() == "layoutTileScrollBar" for item in descendants(grid)) == 1
            assert not qml_warnings, "\n".join(qml_warnings)
            print("COMPACT_ACCESSORY_DENSITY_OK", large_count, small_count, flush=True)
"""


# The injected setup uses the hardware protocol's exact API names.
# noinspection SpellCheckingInspection
def density_child():
    start = '            panes = [named("layoutPane" + str(index)) for index in range(int(sys.argv[1]))]'
    end = "        except Exception as error:"
    assert LAYOUT_CHILD.count(start) == LAYOUT_CHILD.count(end) == 1
    before, remainder = LAYOUT_CHILD.split(start)
    _, after = remainder.split(end)
    child = "import json\n" + before + DENSITY_CHECKS + end + after
    setup = "registry = AccessoryRegistry.get()"
    assert child.count(setup) == 1
    warning_anchor = 'if (".qml" in message or "TypeError" in message or "ReferenceError" in message'
    assert child.count(warning_anchor) == 1
    child = child.replace(warning_anchor, warning_anchor + ' or "NaN" in message')
    # Only this mixed-density scenario requires the longer Sensor summary.
    sensor_setup = r"""
# This valid longer mode must wrap even with the larger standard touch target.
sensor_state.update(IrdaReq(50, PdiCommand.IRDA_RX, IrdaAction.SEQUENCE,
                           sequence=IrdaSequence.SLOW_SPEED_NORMAL_SPEED))
"""
    return child.replace(setup, DENSITY_SETUP + sensor_setup + setup)


@pytest.mark.qt_gui
@pytest.mark.qt_smoke
def test_compact_accessories_preserve_density_sensor_content_and_live_scroll():
    result = subprocess.run(
        [sys.executable, "-c", density_child(), "1"],
        cwd=Path(__file__).resolve().parents[2],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=40,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.count("COMPACT_ACCESSORY_DENSITY_OK") == 1
