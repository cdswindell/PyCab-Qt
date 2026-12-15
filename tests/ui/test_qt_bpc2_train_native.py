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
from pytrain.db.component_state import ComponentState
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.pdi.bpc2_req import Bpc2Req
from pytrain.pdi.constants import Bpc2Action, PdiCommand
from pytrain.pdi.pdi_state_store import PdiStateStore
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum as Engine
from pytrain_ui.qt.app import run_cab
from tests.ui.native_deck_support import native_window, visual_named, wait_until, when_native_ready, wait_for_native_target

store = ComponentStateStore.build()
packet = Bpc2Req(Bpc2Req(20, PdiCommand.BPC2_RX, Bpc2Action.CONFIG, mode=0, restore=True).as_bytes)
PdiStateStore().register_pdi_device(packet)
with patch.object(ComponentState, "request_config"):
    store(packet)
failures, completed, commands = [], [], []


def capture(request, **options):
    commands.append((request, options, get_ident()))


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

            for on, name in ((True, "bpc2PowerOn"), (False, "bpc2PowerOff")):
                previous_state = cab.powerState
                button, position = wait_for_native_target(window, lambda: visual_named(workspace, name))
                before = len(commands)
                QTest.mouseClick(window, Qt.LeftButton, pos=position)
                wait_until(lambda: len(commands) > before, "The real power key did not deliver its command")
                request, options, thread = commands[-1]
                assert request.scope == CommandScope.TRAIN and request.address == 23
                assert request.command == (Engine.AUX1_OPTION_ONE if on else Engine.AUX2_OPTION_ONE)
                assert options.get("repeat") == 2 and thread != owner
                assert cab.powerState == previous_state, "Sending must not fabricate device feedback"
                store(Bpc2Req(Bpc2Req(23, PdiCommand.BPC2_RX, Bpc2Action.CONTROL1, state=int(on)).as_bytes))
                wait_until(lambda: cab.powerState == int(on), "Actual BPC2 feedback did not reach the cab")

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
     patch("pytrain.protocol.command_req.CommandReq.send", new=capture), \
     patch("pytrain.pdi.pdi_req.PdiReq.send"), \
     patch("pytrain_ui.qt.session.restore_engine", return_value=None), \
     patch("pytrain_ui.qt.session.save_engine"):
    result = run_cab(CommandScope.TRAIN, 23, [], width=480, height=800, full_screen=False, initial_scope="train", startup_mode="target")
assert result == 0 and not failures and completed == [True]
print("BPC2_TRAIN_CAB_OK", flush=True)
"""


@pytest.mark.qt_gui
def test_train_power_cab_uses_real_keys_worker_delivery_feedback_and_info():
    result = run_native_program(POWER_CAB)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "BPC2_TRAIN_CAB_OK" in result.stdout
    for diagnostic in ("TypeError:", "ReferenceError:", "Binding loop detected", "Unable to assign"):
        assert diagnostic not in result.stderr, result.stderr
