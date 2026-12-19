#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Mixed compact Accessories keep ordinary rows dense and Sensor text contained."""

import os
from pathlib import Path
import subprocess
import sys

# Test dependencies are declared separately in tests/requirements.txt.
# noinspection PyPackageRequirements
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
REALTIME_DENSITY_CHECKS = r"""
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
                settle_geometry(lambda: [grid, tiles[0]])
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
            def visible_uniform_indexes(count, columns, content_y, origin_y, view_height, cell_height, gap):
                import math
                assert type(count) is int and count >= 0
                assert type(columns) is int and columns > 0
                assert all(math.isfinite(value) for value in (content_y, origin_y, view_height, cell_height, gap))
                assert view_height > 0 and cell_height > gap >= 0
                # Expected indexes come from the complete model and measured cells,
                # independently of which delegates currently happen to exist.
                return [index for index in range(count)
                        if origin_y + (index // columns) * cell_height < content_y + view_height - .5
                        and origin_y + (index // columns) * cell_height + cell_height - gap > content_y + .5]

            def verify_tile_projection(published, model, delegates, compact):
                expected_keys = [row["key"] for row in published]
                assert len(expected_keys) == len(set(expected_keys))
                assert [row["tileKey"] for row in model] == expected_keys
                assert [row["rowData"] for row in model] == published
                keys = [item["key"] for item in delegates]
                assert keys and len(keys) == len(set(keys))
                for item in delegates:
                    index = item["index"]
                    assert type(index) is int and 0 <= index < len(model)
                    assert item["key"] == expected_keys[index]
                    assert item["rowData"] == published[index]
                    assert item["owned"] is True
                ordered = sorted(delegates, key=lambda item: (item["y"], item["x"]))
                assert [item["index"] for item in ordered] == sorted(item["index"] for item in delegates)
                if compact:
                    assert sorted(keys) == sorted(expected_keys)
                    assert [item["key"] for item in ordered] == expected_keys
                else:
                    assert [item["key"] for item in ordered] == [expected_keys[item["index"]] for item in ordered]

            def required_indexes_present(indexes, by_index):
                return all(index in by_index for index in indexes)

            def published_rows_current(controller_rows, published):
                eligible = [row for row in controller_rows if row.get("name") and not row.get("inactive")]
                expected = {row["key"]: row for row in eligible}
                current = {row["key"]: row for row in published}
                return len(expected) == len(eligible) and len(current) == len(published) and current == expected

            def observe_tile_view(panel, compact, requested_index=None):
                admitted = {}
                def capture():
                    if (pane.property("controller") is not controller
                            or controller.panel != panel or named("layoutTileGrid", pane) is not grid
                            or evaluate("root.controller", grid) is not controller):
                        return None
                    state = json.loads(evaluate("JSON.stringify({panel:root.panel,compact:root.compactAccessories,"
                        "rows:root.rows,typeFilter:root.typeFilter,"
                        "stateFilter:root.stateFilter,model:Array.from({length:tileModel.count},(_,i)=>"
                        "({tileKey:tileModel.get(i).tileKey,rowData:tileModel.get(i).rowData})),"
                        "bound:root.compactAccessories || root.activeView.model===tileModel, "
                        "viewCount:root.compactAccessories ? tileModel.count : root.activeView.count})", grid))
                    # Read the same complete Python property once. Serializing the
                    # QVariantList through QML repeatedly invokes its Python getter.
                    state["controllerRows"] = controller.rows
                    if (state["panel"] != panel or state["compact"] != compact or not state["bound"]
                            or state["typeFilter"] != "ALL" or state["stateFilter"] != -2
                            or state["viewCount"] != len(state["rows"])):
                        return None
                    # These fixtures have named, active rows and All filters. Check the
                    # complete controller publication as well as the actual ListModel.
                    if (not published_rows_current(state["controllerRows"], state["rows"])
                            or [row["rowData"] for row in state["model"]] != state["rows"]):
                        return None
                    active = evaluate("root.activeView", grid)
                    content = active.property("contentItem")
                    measured = {key: active.property(key) for key in ("contentY", "originY", "height")}
                    indexes = list(range(len(state["rows"]))) if compact else visible_uniform_indexes(
                        len(state["rows"]), grid.property("columns"), measured["contentY"], measured["originY"],
                        measured["height"], active.property("cellHeight"), evaluate("root.rowGap", grid))
                    if requested_index is not None and requested_index not in indexes:
                        indexes.append(requested_index)
                    # Admission needs current direct delegates, not a recursive walk
                    # through every offscreen tile's buttons, labels, and artwork.
                    live_tiles = [item for item in content.childItems()
                                  if item.objectName().startswith("layoutTile:")]
                    by_index = {item.property("index"): item for item in live_tiles if item.parentItem() is content}
                    if not compact:
                        by_index = {index: evaluate("itemAtIndex(" + str(index) + ")", active) for index in indexes}
                        by_index = {index: item for index, item in by_index.items() if item is not None}
                    if not required_indexes_present(indexes, by_index):
                        return None
                    graph = dict(state=state,active=active,content=content,indexes=indexes,live=live_tiles,
                                 required=[by_index[index] for index in indexes],measured=measured)
                    admitted["graph"] = graph  # Retain the borrowed current parent graph through layout.
                    return graph
                def current_items():
                    graph = capture()
                    return None if graph is None else [grid, graph["active"], graph["content"], *graph["required"]]
                wait_for_native_layout(window, current_items, timeout=2)
                before = admitted["graph"]
                graph = capture()
                assert graph is not None and graph["active"] is before["active"]
                assert graph["state"] == before["state"] and graph["indexes"] == before["indexes"]
                # Inspect the complete instantiated pool once after the frame boundary,
                # including any misplaced delegate, for the unchanged ownership checks.
                graph["live"] = [item for item in descendants(grid)
                                 if item.objectName().startswith("layoutTile:")]
                return graph

            for panel, compact in (("power", False), ("accessories", True)):
                controller.selectPanel(panel)
                graph = observe_tile_view(panel, compact)
                assert evaluate("root.compactAccessories", grid) == compact
                live_tiles = graph["live"]
                records = [json.loads(evaluate("JSON.stringify({key:modelData.key,index:index,rowData:modelData,"
                           "owned:parent===root.activeView.contentItem,x:x,y:y})", item)) for item in live_tiles]
                verify_tile_projection(graph["state"]["rows"], graph["state"]["model"], records, compact)
                assert all(evaluate("parent === root.activeView.contentItem", item) for item in live_tiles)
                assert sum(item.objectName() == "layoutTileScrollBar" for item in descendants(grid)) == 1
                if not compact:
                    for item in graph["required"]:
                        top = item.mapToItem(graph["active"], QPointF(0, 0)).y()
                        assert top < graph["active"].height() + .5 and top + item.height() > -.5
                    last_index = len(graph["state"]["rows"]) - 1
                    last_key = graph["state"]["rows"][last_index]["key"]
                    # One deliberate reachability action; never retarget until a wanted bound appears.
                    evaluate("positionViewAtIndex(" + str(last_index) + ", GridView.Contain)", grid)
                    graph = observe_tile_view(panel, compact, last_index)
                    last = next(item for item in graph["required"] if evaluate("index", item) == last_index)
                    assert evaluate("modelData.key", last) == last_key
                    assert last.parentItem() is graph["content"]
                    top = last.mapToItem(graph["active"], QPointF(0, 0)).y()
                    assert top >= -.5 and top + last.height() <= graph["active"].height() + .5
            assert not qml_warnings, "\n".join(qml_warnings)
            print("COMPACT_ACCESSORY_DENSITY_OK", large_count, small_count, flush=True)
"""


# Embedded Sensor Track keys and QML property identifiers retain production spelling.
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
            from tests.ui.native_accessory_timing import observe_scene
            for step in range(1, 6):
                destination = origin - QPointF(0, step * 14).toPoint()
                QTest.touchEvent(window, device).move(0, destination, window).commit()
                observe_scene(window)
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
            def visible_uniform_indexes(count, columns, content_y, origin_y, view_height, cell_height, gap):
                import math
                assert type(count) is int and count >= 0
                assert type(columns) is int and columns > 0
                assert all(math.isfinite(value) for value in (content_y, origin_y, view_height, cell_height, gap))
                assert view_height > 0 and cell_height > gap >= 0
                # Expected indexes come from the complete model and measured cells,
                # independently of which delegates currently happen to exist.
                return [index for index in range(count)
                        if origin_y + (index // columns) * cell_height < content_y + view_height - .5
                        and origin_y + (index // columns) * cell_height + cell_height - gap > content_y + .5]

            def verify_tile_projection(published, model, delegates, compact):
                expected_keys = [row["key"] for row in published]
                assert len(expected_keys) == len(set(expected_keys))
                assert [row["tileKey"] for row in model] == expected_keys
                assert [row["rowData"] for row in model] == published
                keys = [item["key"] for item in delegates]
                assert keys and len(keys) == len(set(keys))
                for item in delegates:
                    index = item["index"]
                    assert type(index) is int and 0 <= index < len(model)
                    assert item["key"] == expected_keys[index]
                    assert item["rowData"] == published[index]
                    assert item["owned"] is True
                ordered = sorted(delegates, key=lambda item: (item["y"], item["x"]))
                assert [item["index"] for item in ordered] == sorted(item["index"] for item in delegates)
                if compact:
                    assert sorted(keys) == sorted(expected_keys)
                    assert [item["key"] for item in ordered] == expected_keys
                else:
                    assert [item["key"] for item in ordered] == [expected_keys[item["index"]] for item in ordered]

            def required_indexes_present(indexes, by_index):
                return all(index in by_index for index in indexes)

            def published_rows_current(controller_rows, published):
                eligible = [row for row in controller_rows if row.get("name") and not row.get("inactive")]
                expected = {row["key"]: row for row in eligible}
                current = {row["key"]: row for row in published}
                return len(expected) == len(eligible) and len(current) == len(published) and current == expected

            def observe_tile_view(panel, compact, requested_index=None):
                admitted = {}
                def capture():
                    if (pane.property("controller") is not controller
                            or controller.panel != panel or named("layoutTileGrid", pane) is not grid
                            or evaluate("root.controller", grid) is not controller):
                        return None
                    state = json.loads(evaluate("JSON.stringify({panel:root.panel,compact:root.compactAccessories,"
                        "rows:root.rows,typeFilter:root.typeFilter,"
                        "stateFilter:root.stateFilter,model:Array.from({length:tileModel.count},(_,i)=>"
                        "({tileKey:tileModel.get(i).tileKey,rowData:tileModel.get(i).rowData})),"
                        "bound:root.compactAccessories || root.activeView.model===tileModel, "
                        "viewCount:root.compactAccessories ? tileModel.count : root.activeView.count})", grid))
                    # Read the same complete Python property once. Serializing the
                    # QVariantList through QML repeatedly invokes its Python getter.
                    state["controllerRows"] = controller.rows
                    if (state["panel"] != panel or state["compact"] != compact or not state["bound"]
                            or state["typeFilter"] != "ALL" or state["stateFilter"] != -2
                            or state["viewCount"] != len(state["rows"])):
                        return None
                    # These fixtures have named, active rows and All filters. Check the
                    # complete controller publication as well as the actual ListModel.
                    if (not published_rows_current(state["controllerRows"], state["rows"])
                            or [row["rowData"] for row in state["model"]] != state["rows"]):
                        return None
                    active = evaluate("root.activeView", grid)
                    content = active.property("contentItem")
                    measured = {key: active.property(key) for key in ("contentY", "originY", "height")}
                    indexes = list(range(len(state["rows"]))) if compact else visible_uniform_indexes(
                        len(state["rows"]), grid.property("columns"), measured["contentY"], measured["originY"],
                        measured["height"], active.property("cellHeight"), evaluate("root.rowGap", grid))
                    if requested_index is not None and requested_index not in indexes:
                        indexes.append(requested_index)
                    # Admission needs current direct delegates, not a recursive walk
                    # through every offscreen tile's buttons, labels, and artwork.
                    live_tiles = [item for item in content.childItems()
                                  if item.objectName().startswith("layoutTile:")]
                    by_index = {item.property("index"): item for item in live_tiles if item.parentItem() is content}
                    if not compact:
                        by_index = {index: evaluate("itemAtIndex(" + str(index) + ")", active) for index in indexes}
                        by_index = {index: item for index, item in by_index.items() if item is not None}
                    if not required_indexes_present(indexes, by_index):
                        return None
                    graph = dict(state=state,active=active,content=content,indexes=indexes,live=live_tiles,
                                 required=[by_index[index] for index in indexes],measured=measured)
                    admitted["graph"] = graph  # Retain the borrowed current parent graph through layout.
                    return graph
                def current_items():
                    graph = capture()
                    return None if graph is None else [grid, graph["active"], graph["content"], *graph["required"]]
                wait_for_native_layout(window, current_items, timeout=2)
                before = admitted["graph"]
                graph = capture()
                assert graph is not None and graph["active"] is before["active"]
                assert graph["state"] == before["state"] and graph["indexes"] == before["indexes"]
                # Inspect the complete instantiated pool once after the frame boundary,
                # including any misplaced delegate, for the unchanged ownership checks.
                graph["live"] = [item for item in descendants(grid)
                                 if item.objectName().startswith("layoutTile:")]
                return graph

            for panel, compact in (("power", False), ("accessories", True)):
                controller.selectPanel(panel)
                graph = observe_tile_view(panel, compact)
                assert evaluate("root.compactAccessories", grid) == compact
                live_tiles = graph["live"]
                records = [json.loads(evaluate("JSON.stringify({key:modelData.key,index:index,rowData:modelData,"
                           "owned:parent===root.activeView.contentItem,x:x,y:y})", item)) for item in live_tiles]
                verify_tile_projection(graph["state"]["rows"], graph["state"]["model"], records, compact)
                assert all(evaluate("parent === root.activeView.contentItem", item) for item in live_tiles)
                assert sum(item.objectName() == "layoutTileScrollBar" for item in descendants(grid)) == 1
                if not compact:
                    for item in graph["required"]:
                        top = item.mapToItem(graph["active"], QPointF(0, 0)).y()
                        assert top < graph["active"].height() + .5 and top + item.height() > -.5
                    last_index = len(graph["state"]["rows"]) - 1
                    last_key = graph["state"]["rows"][last_index]["key"]
                    # One deliberate reachability action; never retarget until a wanted bound appears.
                    evaluate("positionViewAtIndex(" + str(last_index) + ", GridView.Contain)", grid)
                    graph = observe_tile_view(panel, compact, last_index)
                    last = next(item for item in graph["required"] if evaluate("index", item) == last_index)
                    assert evaluate("modelData.key", last) == last_key
                    assert last.parentItem() is graph["content"]
                    top = last.mapToItem(graph["active"], QPointF(0, 0)).y()
                    assert top >= -.5 and top + last.height() <= graph["active"].height() + .5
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


@pytest.mark.qt_gui
@pytest.mark.qt_performance
def test_original_real_time_drag_trajectory(monkeypatch):
    import sys

    # Replace the real runtime-owned callback at this deliberate test seam.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(sys.modules[__name__], "DENSITY_CHECKS", REALTIME_DENSITY_CHECKS)
    test_compact_accessories_preserve_density_sensor_content_and_live_scroll()
