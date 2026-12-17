#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""BPC2 Train districts expose usable power controls and readback in the real cab."""

import pytest

from tests.ui.native_deck_support import run_native_program


# Native framework and protocol identifiers keep their required API spelling.
# noinspection SpellCheckingInspection
POWER_CAB = r"""
import traceback
from threading import get_ident
from unittest.mock import Mock, patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtQml import QQmlEngine, QQmlExpression
from pytrain.db.component_state import ComponentState
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.pdi.bpc2_req import Bpc2Req
from pytrain.pdi.constants import Bpc2Action, PdiCommand
from pytrain.pdi.pdi_state_store import PdiStateStore
from pytrain.pdi.pdi_req import PdiReq
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt.app import run_cab
from tests.ui.native_deck_support import native_window, visual_named, wait_until, when_native_ready, wait_for_native_target

store = ComponentStateStore.build()
packet = Bpc2Req(Bpc2Req(20, PdiCommand.BPC2_RX, Bpc2Action.CONFIG, mode=0, restore=True).as_bytes)
PdiStateStore().register_pdi_device(packet)
with patch.object(ComponentState, "request_config"):
    store(packet)
engine_state = store.get_state(CommandScope.ENGINE, 1)
engine_state.initialize(CommandScope.ENGINE, 1)
engine_state.comp_data.road_name = "Info ownership control"
failures, completed, commands, delivered = [], [], [], []
real_pdi_send = PdiReq.send


def capture(raw, delay=0):
    if len(raw) > 1 and raw[1] == PdiCommand.BPC2_SET.value:
        commands.append((bytes(raw), delay, get_ident()))


def deliver(request, **options):
    result = real_pdi_send(request, **options)
    if isinstance(request, Bpc2Req) and request.pdi_command == PdiCommand.BPC2_SET:
        delivered.append(request)
    return result


def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            window = native_window(app, "cab")
            workspace = window.property("workspace")
            cab = workspace.property("cabController")
            owner = get_ident()
            assert cab.scope == "TRAIN" and cab.tmccId == 23
            assert cab.isPowerDistrict and cab.powerState == -1
            view = visual_named(workspace, "bpc2PowerDistrictView")
            assert view is not None and view.isVisible(), (workspace.property("activeScope"), workspace.property("engineCatalogVisible"), view, workspace.property("stateInfoVisible"))
            assert not visual_named(workspace, "drivingSliders").isVisible()
            assert not visual_named(workspace, "operatingColumns").isVisible()

            artwork = visual_named(workspace, "bpc2PowerArtwork")
            image_ready = QQmlExpression(QQmlEngine.contextForObject(artwork), artwork, "status === Image.Ready")
            wait_until(lambda: image_ready.evaluate()[0], "The BPC2 artwork did not load at a usable size")
            on_key, _ = wait_for_native_target(window, lambda: visual_named(workspace, "bpc2PowerOn"))
            off_key, _ = wait_for_native_target(window, lambda: visual_named(workspace, "bpc2PowerOff"))
            assert artwork.property("paintedHeight") > 40
            assert artwork.width() <= view.width() * 0.5
            assert abs(on_key.width() - off_key.width()) <= 1
            assert abs(on_key.height() - off_key.height()) <= 1
            for key in (on_key, off_key):
                assert key.property("beveled") and key.property("captionOnBevel")
                assert key.width() >= 70 and key.height() >= 70
                rectangle = key.mapRectToScene(key.boundingRect())
                assert view.mapRectToScene(view.boundingRect()).contains(rectangle)
            assert not visual_named(workspace, "trainLinkedCarBar").isVisible()
            assert not visual_named(workspace, "cabStateTiles").isVisible()
            assert view.property("color").name() == "#16376b"

            for on, name in ((True, "bpc2PowerOn"), (False, "bpc2PowerOff")):
                previous_state = cab.powerState
                button, position = wait_for_native_target(window, lambda: visual_named(workspace, name))
                before = len(commands)
                returned = len(delivered)
                QTest.mouseClick(window, Qt.LeftButton, pos=position)
                wait_until(lambda: len(delivered) > returned, "The real power key did not complete delivery")
                assert len(delivered) == returned + 1 and len(commands) == before + 1
                raw, delay, thread = commands[-1]
                request = Bpc2Req(raw)
                assert request.scope == CommandScope.TRAIN and request.address == 23
                assert request.pdi_command == PdiCommand.BPC2_SET
                assert request.action == Bpc2Action.CONTROL1 and request.state == int(on)
                assert delay == 0 and thread != owner
                assert cab.powerState == previous_state, "Sending must not fabricate device feedback"
                store(Bpc2Req(Bpc2Req(23, PdiCommand.BPC2_RX, Bpc2Action.CONTROL1, state=int(on)).as_bytes))
                wait_until(lambda: cab.powerState == int(on), "Actual BPC2 feedback did not reach the cab")
                assert view.property("color").name() == ("#264c40" if on else "#51442f")

            button, position = wait_for_native_target(window, lambda: visual_named(workspace, "cabInfoTab"))
            QTest.mouseClick(window, Qt.LeftButton, pos=position)
            info = workspace.property("stateInfoController")
            wait_until(lambda: info.model.get("lcsDeviceType") == "BPC2")
            model = info.model
            assert {row["key"] for row in model["identity"]} == {"name", "number"}
            fields = {row["label"]: row["value"] for row in model["lcsConfiguration"]}
            assert fields["Address Type"] == "TRAIN" and fields["Port"] == "4"
            assert fields["Base TMCC ID"] == "20" and fields["Restore on Power-Up"] == "On"
            assert model["live"] == [{"label": "Power", "value": "Off"}]
            assert not model["canClear"]
            def evaluate(source):
                query = QQmlExpression(QQmlEngine.contextForObject(workspace.childItems()[0]), workspace, source)
                value = query.evaluate()
                assert not query.hasError(), query.error().toString()
                return value[0] if isinstance(value, tuple) else value

            evaluate('window.closeStateInfo(); window.changeScope("ACCESSORY",false); '
                     'accessoryCatalog.showUnnamedAccessories=true; accessoryCatalog.typeFilter="BPC2"; '
                     'accessoryCatalog.searchText="23"')
            catalog = workspace.property("accessoryCatalogController")
            train_key = "train:23:BPC2"
            wait_until(lambda: any(row["key"] == train_key for row in catalog.rows))
            assert catalog.selectionTarget(train_key) == {"scope": "TRAIN", "tmccId": 23}
            for size in ("small", "large"):
                evaluate('rowHeightPreferences.setPreferredSize("'+size+'")')
                row_name = "accessoryRosterRow-" + train_key
                row, _ = wait_for_native_target(window, lambda: visual_named(workspace, row_name))
                evaluate('accessoryCatalog.inputRoster.currentIndex=accessoryCatalog.rosterRows.findIndex(row=>row.key==="'+train_key+'")')
                def edit_key():
                    current = visual_named(workspace, row_name)
                    panel = current.property("actionPanel") if current is not None else None
                    return visual_named(panel, "accessoryEditButton") if panel is not None else None
                def action_key(action):
                    current = visual_named(workspace, row_name)
                    panel = current.property("actionPanel") if current is not None else None
                    return next((item for item in panel.childItems() if item.property("action") == action and item.isVisible()), None) if panel is not None else None
                edit, _ = wait_for_native_target(window, edit_key)
                panel = visual_named(workspace, row_name).property("actionPanel")
                actions = {item.property("action"): item for item in panel.childItems()
                           if item.property("action") in {"ON", "OFF"} and item.isVisible()}
                assert set(actions) == {"ON", "OFF"}
                for key in actions.values():
                    assert abs(key.width() - edit.width()) <= 1 and abs(key.height() - edit.height()) <= 1
                for on in (True, False):
                    before, returned = len(commands), len(delivered)
                    button, position = wait_for_native_target(window, lambda: action_key("ON" if on else "OFF"))
                    QTest.mouseClick(window, Qt.LeftButton, pos=position)
                    wait_until(lambda: len(delivered) > returned)
                    assert len(commands) == before + 1 and len(delivered) == returned + 1
                    request = Bpc2Req(commands[-1][0])
                    assert request.action == Bpc2Action.CONTROL1 and request.scope == CommandScope.TRAIN
                    assert request.address == 23 and request.state == int(on)
                    assert commands[-1][2] != owner
                    store(Bpc2Req(Bpc2Req(23, PdiCommand.BPC2_RX, Bpc2Action.CONTROL1, state=int(on)).as_bytes))
                    catalog.reload()
                    wait_until(lambda: any(row["key"] == train_key and any(action["key"] == ("ON" if on else "OFF") and action["selected"]
                                   for action in row["quickActions"]) for row in catalog.rows))
                    wait_until(lambda: cab.powerState == int(on))
            edit, position = wait_for_native_target(window, edit_key)
            QTest.mouseClick(window, Qt.LeftButton, pos=position)
            wait_until(lambda: workspace.property("stateInfoVisible"))
            assert workspace.property("activeScope") == "ACCESSORY"
            assert workspace.property("stateInfoScope") == "TRAIN"
            assert evaluate("accessoryInfo.visible")
            wait_until(lambda: info.model.get("lcsDeviceType") == "BPC2")
            fields = {row["label"]: row["value"] for row in info.model["lcsConfiguration"]}
            assert fields["Address Type"] == "TRAIN" and fields["Port"] == "4"
            # Explicit Engine Info still belongs to the cab when another roster is visible.
            evaluate('window.closeStateInfo(); window.openStateInfo("ENGINE",1,false,"",false)')
            close, _ = wait_for_native_target(window, lambda: visual_named(workspace, "closeStateInfoButton"))
            assert close.isVisible() and close.isEnabled()
            assert not evaluate("accessoryInfo.visible")
            completed.append(True)
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            app.quit()
    when_native_ready(app, checks, window_query=lambda: native_window(app, "cab"), on_failure=failures.append)
    return app


with patch("PySide6.QtGui.QGuiApplication", side_effect=factory), \
     patch("pytrain.comm.command_listener.CommandDispatcher.get", return_value=Mock()), \
     patch("pytrain.protocol.command_req.CommandReq.send", side_effect=AssertionError("Power keys must use BPC2 PDI")), \
     patch("pytrain.comm.comm_buffer.CommBuffer.build", return_value=Mock(enqueue_command=capture)), \
     patch("pytrain.pdi.pdi_req.PdiReq.send", new=deliver), \
     patch("pytrain_ui.qt.session.restore_engine", return_value=None), \
     patch("pytrain_ui.qt.session.save_engine"):
    result = run_cab(CommandScope.TRAIN, 23, [], width=480, height=800, full_screen=False, initial_scope="train", startup_mode="target")
assert result == 0 and not failures and completed == [True]
print("BPC2_TRAIN_CAB_OK", flush=True)
"""


@pytest.mark.qt_gui
@pytest.mark.parametrize("width,height", [(480, 800), (720, 1280)])
def test_train_power_cab_uses_real_keys_worker_delivery_feedback_and_info(width, height):
    program = POWER_CAB.replace("width=480, height=800", f"width={width}, height={height}")
    result = run_native_program(program)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "BPC2_TRAIN_CAB_OK" in result.stdout
    for diagnostic in ("TypeError:", "ReferenceError:", "Binding loop detected", "Unable to assign"):
        assert diagnostic not in result.stderr, result.stderr
