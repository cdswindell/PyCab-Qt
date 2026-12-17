#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Accessory type tabs, momentary keys, Sensor alignment, and live display settings."""

import os
from pathlib import Path
import subprocess
import sys

import pytest

from tests.ui.test_qt_layout_accessory_density import DENSITY_SETUP
from tests.ui.test_qt_layout_native import LAYOUT_CHILD

from tests.ui.native_view_timing import VIEW_SETUP


# These identifiers name actual QML controls and hardware protocol types.
# noinspection SpellCheckingInspection
ACCESSORY_CHECKS = r"""
            pane = named("layoutPane0")
            controller = pane.property("controller")
            controller.selectPanel("accessories")
            controller.tileView.setPreferredColumns(2)
            grid = named("layoutTileGrid", pane)
            settle_geometry("layoutSortRow", "layoutTileGrid", current_options)
            kinds = set(CONFIGURED_KINDS)
            assert {row["kind"] for row in controller.rows} == kinds, controller.rows
            assert all(row["kind"] not in {"TMCC", "AMC2", "OPERATING"} for row in controller.rows)

            def keys():
                return json.loads(evaluate("JSON.stringify(root.rows.map(row => row.key))", grid))

            def displayed_tabs():
                return json.loads(evaluate("JSON.stringify(root.filters.map(filter => filter.key))", grid))

            expected_tabs = ["ALL"] + [kind for kind in ("BPC2", "ASC2", "SENSOR") if kind in kinds] if kinds else []
            assert displayed_tabs() == expected_tabs
            assert not any(item.objectName() == "layoutFilterTMCC" for item in descendants(pane))
            all_keys = keys()
            for kind in ("BPC2", "ASC2", "SENSOR"):
                if kind not in kinds:
                    assert not any(item.objectName() == "layoutFilter" + kind for item in descendants(pane))
                    continue
                phase("accessory-type-check", kind)
                tab = named("layoutFilter" + kind, pane)
                assert tab.property("subLabel") == ("IRDA" if kind == "SENSOR" else kind)
                row = next(row for row in controller.rows if row["kind"] == kind)
                assert evaluate("String(subLabelColor)", tab) == row["categoryAccent"]
                click(tab, wait=0)
                settle_geometry("layoutTileGrid", current_options)
                assert keys() == [row["key"] for row in controller.rows if row["kind"] == kind]
                assert evaluate("String(border.color)", pane) == row["categoryAccent"]
                for tile in [item for item in descendants(grid) if item.objectName().startswith("layoutTile:")]:
                    assert evaluate("modelData.kind", tile) == kind
                    assert evaluate("String(background.border.color)", tile) == row["categoryAccent"]
                open_options()
                options_tab = named("layoutOptionsTab", pane)
                options_popup = options_tab.findChild(QObject, "layoutOptionsPanel")
                settings = options_popup.property("contentItem")
                assert any(item.property("text") == "Text Scaling" for item in descendants(settings))
                click(named("layoutShowTabs", settings), wait=0)
                settle_geometry("layoutTileGrid", current_options)
                assert evaluate("root.typeFilter", grid) == "ALL"
                assert keys() == all_keys, "Hiding type tabs must restore every eligible accessory"
                assert current_options().objectName() == "layoutOptionsButton"
                click(named("layoutShowTabs", settings), wait=0)
                close_options()
                assert displayed_tabs() == expected_tabs

            if "SENSOR" in kinds:
                click(named("layoutFilterSENSOR", pane), wait=0)
                summary = named("layoutTileSummary:irda:50", pane)
                tile = summary.parentItem().parentItem()
                name = named("layoutRoadName:irda:50", tile)
                image = named("layoutThumbnail:irda:50", tile)
                badge = named("layoutTileBadge:irda:50", tile)
                settle_geometry(lambda: [tile, name, summary, image, badge])
                def text_top(label):
                    spare = label.height() - label.property("contentHeight")
                    alignment = int(evaluate("Number(verticalAlignment)", label))
                    offset = spare / 2 if alignment == Qt.AlignVCenter else spare if alignment == Qt.AlignBottom else 0
                    return label.mapToItem(tile, QPointF(0, offset)).y()

                name_top = text_top(name)
                name_bottom = name_top + name.property("contentHeight")
                summary_top = text_top(summary)
                summary_bottom = summary_top + summary.property("contentHeight")
                assert 0 <= summary_top - name_bottom <= 4 * evaluate("root.sizeScale", grid) + 1
                assert abs(name.mapToItem(tile, QPointF(0, 0)).x() - summary.mapToItem(tile, QPointF(0, 0)).x()) <= 1
                assert name.mapToItem(tile, QPointF(0, 0)).x() >= image.mapToItem(tile, QPointF(image.width(), 0)).x()
                text_center = (name_top + summary_bottom) / 2
                for visual in (image, badge):
                    assert abs(text_center - visual.mapToItem(tile, QPointF(0, visual.height() / 2)).y()) <= 1.5, (
                        text_center, visual.objectName(), visual.mapToItem(tile, QPointF(0, visual.height() / 2)).y(),
                        name_top, name_bottom, summary_top, summary_bottom,
                        tile.height(), name.height(), summary.height())
                assert not summary.property("truncated")
                assert summary.property("contentHeight") <= summary.height() + 1
                assert summary_bottom <= tile.height() + 1

            if "ASC2" in kinds:
                click(named("layoutFilterASC2", pane), wait=0)
                row = next(row for row in controller.rows if row["kind"] == "ASC2")
                key, address = row["key"], row["tmccId"]
                tile = named("layoutTile:" + row["scope"] + ":" + str(address), pane)
                hold = named("layoutHold:" + key, tile)
                settle_geometry(lambda: [grid, tile, hold])
                assert hold.isVisible() and hold.width() >= 48
                assert abs(hold.mapToItem(tile, QPointF(hold.width(), 0)).x() - (tile.width() - 1)) <= 1
                assert named("functionButtonGestureDecorator", hold).isVisible()

                def packets(checkpoint):
                    return [packet.values for packet in sent[checkpoint:] if isinstance(packet, Asc2Req)
                            and packet.pdi_command == PdiCommand.ASC2_SET and packet.tmcc_id == address]

                from tests.ui.delivery_support import DeliveryRecorder
                from tests.ui.test_qt_relative_throttles import current_deliveries, finish_deliveries
                sender = controller.accessories._command_sender
                recorder = DeliveryRecorder(sender.submit)
                def finish_phase(checkpoint):
                    current = current_deliveries(recorder.admitted, checkpoint,
                        lambda request: isinstance(request, Asc2Req) and request.pdi_command == PdiCommand.ASC2_SET
                        and request.tmcc_id == address)
                    finish_deliveries(current, waiter=lambda predicate, _message: wait_until(predicate))

                with patch.object(sender, "submit", recorder.submit):
                    device = QTest.createTouchDevice()
                    point = hold.mapToScene(hold.boundingRect().center()).toPoint()
                    for touch in (False, True):
                        checkpoint = len(sent)
                        delivery_checkpoint = len(recorder.admitted)
                        if touch:
                            QTest.touchEvent(window, device).press(0, point, window).commit()
                        else:
                            QTest.mousePress(window, Qt.LeftButton, pos=point)
                        finish_phase(delivery_checkpoint)
                        assert packets(checkpoint) == [1]
                        assert hold.property("heldKey") == key
                        if touch:
                            QTest.touchEvent(window, device).release(0, point, window).commit()
                        else:
                            QTest.mouseRelease(window, Qt.LeftButton, pos=point)
                        finish_phase(delivery_checkpoint)
                        assert packets(checkpoint) == [1, 0]
                        assert hold.property("heldKey") == ""
                        assert packets(checkpoint) == [1, 0], "The Hold key must not also toggle its tile"

                    # This is the input duration of a sustained body press, not a completion wait.
                    checkpoint = len(sent)
                    delivery_checkpoint = len(recorder.admitted)
                    body = tile.mapToScene(QPointF(hold.x() / 2, tile.height() / 2)).toPoint()
                    expected_toggle = (
                        0 if next(row for row in controller.rows if row["key"] == key)["state"] == 1 else 1)
                    with observed_signal(tile.gestureHeld) as body_hold:
                        QTest.mousePress(window, Qt.LeftButton, pos=body)
                        assert evaluate("isPointerPressed()", tile), "The tile body must receive its own pointer press"
                        body_hold.wait()
                    assert packets(checkpoint) == [], "The tile body must not start a momentary hold"
                    QTest.mouseRelease(window, Qt.LeftButton, pos=body)
                    try:
                        finish_phase(delivery_checkpoint)
                        assert packets(checkpoint) == [expected_toggle]
                    except AssertionError:
                        raise AssertionError(("body-toggle", packets(checkpoint), expected_toggle,
                            next(row for row in controller.rows if row["key"] == key),
                            evaluate("JSON.stringify({pressed,holdTriggered,interactionCanceled})", tile)))
                    assert packets(checkpoint) == [expected_toggle]

                    checkpoint = len(sent)
                    delivery_checkpoint = len(recorder.admitted)
                    QTest.mousePress(window, Qt.LeftButton, pos=point)
                    finish_phase(delivery_checkpoint)
                    assert packets(checkpoint) == [1]
                    evaluate("cancelInteraction()", hold)
                    finish_phase(delivery_checkpoint)
                    assert packets(checkpoint) == [1, 0]
                    QTest.mouseRelease(window, Qt.LeftButton, pos=point)
                    assert packets(checkpoint) == [1, 0]

                    checkpoint = len(sent)
                    delivery_checkpoint = len(recorder.admitted)
                    QTest.mousePress(window, Qt.LeftButton, pos=point)
                    finish_phase(delivery_checkpoint)
                    assert packets(checkpoint) == [1]
                    controller.selectPanel("power")
                    finish_phase(delivery_checkpoint)
                    assert packets(checkpoint) == [1, 0]
                    QTest.mouseRelease(window, Qt.LeftButton, pos=point)
                    assert packets(checkpoint) == [1, 0], "Navigation must release the original Hold key once"
                    controller.selectPanel("accessories")

            if "SENSOR" in kinds:
                click(named("layoutFilterSENSOR", pane), wait=0)
                loader = controller.accessories._loader
                def current_catalog_idle():
                    return not loader._pending and not loader._dirty and not loader._timer.isActive()

                with observed_signal(loader.ready) as publication:
                    ComponentStateStore.delete_state(sensor_state)
                    controller.accessories.reload()
                    def publication_admitted():
                        return bool(publication.events) and current_catalog_idle()
                    wait_until(publication_admitted)
                assert all(row["kind"] != "SENSOR" for row in controller.rows)
                settle_geometry("layoutTileGrid", current_options)
                assert "SENSOR" not in displayed_tabs()
                assert evaluate("root.typeFilter", grid) == "ALL", "A removed module type must return to All"

            # The picker must follow the effective grid, including changes to its available model.
            controller.selectPanel("routes")
            evaluate("root.showTabs = true", grid)
            click(named("layoutFilterAligned", pane), wait=0)
            open_options()
            options_tab = named("layoutOptionsTab", pane)
            options_popup = options_tab.findChild(QObject, "layoutOptionsPanel")
            settings = options_popup.property("contentItem")
            click(named("layoutShowTabs", settings), wait=0)
            assert evaluate("root.stateFilter", grid) == -2, "Hiding state tabs must also return to All"
            assert set(keys()) == {row["key"] for row in controller.rows}
            picker = named("layoutColumnPicker", pane)
            for width in (1920, 320, 800):
                window.setWidth(width)
                settle_geometry(lambda: [grid, picker])
                assert picker.property("currentText") == str(grid.property("columns")), (
                    width, picker.property("currentText"), grid.property("columns"))
            close_options()
            assert not qml_warnings, "\n".join(qml_warnings)
            print("ACCESSORY_FILTERS_HOLD_OK", CONFIGURED_KINDS, flush=True)
"""


def accessory_child(kinds):
    start = '            panes = [named("layoutPane" + str(index)) for index in range(int(sys.argv[1]))]'
    end = "        except Exception as error:"
    assert LAYOUT_CHILD.count(start) == LAYOUT_CHILD.count(end) == 1
    before, remainder = LAYOUT_CHILD.split(start)
    _, after = remainder.split(end)
    child = (
        VIEW_SETUP + "import json\nfrom pytrain.pdi.asc2_req import Asc2Req\nCONFIGURED_KINDS = " + repr(kinds) + "\n"
    )
    child += before + ACCESSORY_CHECKS + end + after
    if "BPC2" not in kinds:
        begin = child.index("for address in range(1, 19):")
        finish = child.index("for address in (1, 2):", begin)
        child = child[:begin] + child[finish:]
    if "SENSOR" not in kinds:
        begin = child.index("sensor_state = store.get_state(CommandScope.IRDA, 50)")
        finish = child.index("registry = AccessoryRegistry.get()", begin)
        child = child[:begin] + "sensor_state = None\n" + child[finish:]
    if "ASC2" in kinds:
        anchor = "registry = AccessoryRegistry.get()"
        assert child.count(anchor) == 1
        child = child.replace(anchor, DENSITY_SETUP + anchor)
    return child


@pytest.mark.qt_gui
@pytest.mark.qt_smoke
@pytest.mark.parametrize("kinds", [("BPC2", "ASC2", "SENSOR"), ("ASC2",), ("SENSOR",), ()])
def test_accessory_tabs_hold_sensor_alignment_and_display_settings(kinds):
    result = subprocess.run(
        [sys.executable, "-c", accessory_child(kinds), "1"],
        cwd=Path(__file__).resolve().parents[2],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=40,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.count("ACCESSORY_FILTERS_HOLD_OK") == 1
