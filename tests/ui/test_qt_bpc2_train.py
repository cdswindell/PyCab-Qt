"""Train-addressed BPC2 districts use power controls across the cached Qt path."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication

from pytrain.comm.command_listener import CommandDispatcher
from pytrain.db.component_state import ComponentState
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.pdi.bpc2_req import Bpc2Req
from pytrain.pdi.constants import Bpc2Action, PdiCommand
from pytrain.pdi.pdi_req import PdiReq
from pytrain.pdi.pdi_state_store import PdiStateStore
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum
from pytrain_ui.adapters.commands import PyTrainCabCommandAdapter
from pytrain_ui.qt.cab_commands import CabIntent, CabThrottleIntent
from pytrain_ui.qt.cab_controller import CabController
from pytrain_ui.qt.cab_snapshot import CabSnapshot, CabStateCache
from pytrain_ui.qt.catalog_controller import EngineCatalogController
from pytrain_ui.qt.state_info_controller import StateInfoController
from tests.ui.native_deck_support import wait_until


def board_packet():
    return Bpc2Req(Bpc2Req(20, PdiCommand.BPC2_RX, Bpc2Action.CONFIG, mode=0, restore=True).as_bytes)


@pytest.fixture
def districts(monkeypatch):
    app = QCoreApplication.instance() or QCoreApplication([])
    monkeypatch.setattr(ComponentStateStore, "_instance", None)
    monkeypatch.setattr(PdiStateStore, "_instance", None)
    monkeypatch.setattr("pytrain.comm.comm_buffer.CommBuffer.is_server", lambda: False)
    monkeypatch.setattr(ComponentState, "request_config", lambda _state, _command: None)
    monkeypatch.setattr(CommandDispatcher, "get", Mock(return_value=Mock()))
    monkeypatch.setattr(PdiReq, "send", Mock())
    monkeypatch.setattr(CommandReq, "send", Mock())
    store = ComponentStateStore.build()
    packet = board_packet()
    PdiStateStore().register_pdi_device(packet)
    store(packet)
    return app, store


def test_roster_and_cached_cab_preserve_power_identity_for_all_ports(districts):
    _app, _store = districts
    catalog = EngineCatalogController()
    try:
        assert [row["tmccId"] for row in catalog.trains] == list(range(20, 28))
        assert all(row["engineType"] == "POWER_DISTRICT" for row in catalog.trains)
        assert all(row["controlTypeLabel"] == "Lionel LCS BPC2" for row in catalog.trains)
        snapshot = CabSnapshot()
        for address in range(20, 28):
            frame = snapshot.frames[(CommandScope.TRAIN, address)]
            adapter = PyTrainCabCommandAdapter(SimpleNamespace(state=frame.state), request_sender=Mock())
            assert adapter.is_power_district
            profile = adapter.control_profile
            assert profile.engine_type == "POWER_DISTRICT" and not profile.has_throttle
            assert profile.analog_modes == ()
            assert not profile.supports_speed_limit and not profile.supports_train_brake
            assert not adapter.supports_action("startup") and not adapter.supports_named("BLOW_HORN_ONE")
    finally:
        catalog.close()


@pytest.mark.parametrize("on", [False, True])
def test_cached_power_intent_waits_for_delivery_and_preserves_selected_terminal(districts, monkeypatch, on):
    app, store = districts
    requests = []
    sent = []

    def capture(request, **send_options):
        sent.append((request, send_options))

    monkeypatch.setattr(CommandReq, "send", capture)
    cache = CabStateCache()
    cab = CabController(CommandScope.TRAIN, 21, presentation_cache=cache, request_sender=requests.append)
    try:
        assert cab.isPowerDistrict and cab.powerDistrictSupported and cab.powerState == -1
        cab.setBlockPower(on)
        assert len(requests) == 1 and isinstance(requests[0], CabIntent)
        assert sent == []
        assert cab.powerState == -1
        assert cab.selectAddress("TRAIN", 22)
        requests[0].send()
        assert len(sent) == 1
        packet, options = sent[0]
        assert packet.address == 21 and packet.scope == CommandScope.TRAIN
        assert packet.command == (
            TMCC2EngineCommandEnum.AUX1_OPTION_ONE if on else TMCC2EngineCommandEnum.AUX2_OPTION_ONE
        )
        assert options == {"repeat": 2}
        assert not store.query(CommandScope.TRAIN, 21).is_aux_on
        reply = Bpc2Req(Bpc2Req(22, PdiCommand.BPC2_RX, Bpc2Action.CONTROL1, state=int(on)).as_bytes)
        store(reply)
        cache.refresh()
        wait_until(lambda: cab.powerState == int(on))
        assert cab.tmccId == 22 and cab.infoModel == [] and cab.analogModes == []
    finally:
        cab.close()
        cache.close()
        app.processEvents()


def test_power_info_has_board_configuration_without_locomotive_fields(districts):
    _app, _store = districts
    info = StateInfoController()
    try:
        info.openFor("TRAIN", 23, False)
        model = info.model
        assert model["lcsDeviceType"] == "BPC2" and not model["canClear"]
        assert {row["key"] for row in model["identity"]} == {"name", "number"}
        fields = {row["label"]: row["value"] for row in model["lcsConfiguration"]}
        assert fields["Base TMCC ID"] == "20" and fields["Port"] == "4"
        assert fields["Address Type"] == "TRAIN" and fields["Restore on Power-Up"] == "On"
        assert model["live"] == [{"label": "Power", "value": "Unknown"}]
        assert model["membership"] == []
    finally:
        info.close()


def test_locomotive_intents_captured_before_config_cannot_operate_a_power_district(districts, monkeypatch):
    _app, store = districts
    state = store.query(CommandScope.TRAIN, 21)
    speed = Mock()
    field = Mock()
    monkeypatch.setattr("pytrain_ui.qt.cab_commands.RampSpeedReq", speed)
    monkeypatch.setattr("pytrain_ui.qt.cab_commands.BaseReq.do_update_field", field)
    CabThrottleIntent(CommandScope.TRAIN, 21, 50, state).send()
    CabIntent(CommandScope.TRAIN, 21, state, "set_speed_limit", (80,)).send()
    speed.assert_not_called()
    field.assert_not_called()


def test_power_adapter_rejects_reserved_train_mode(districts):
    _app, store = districts
    state = store.query(CommandScope.TRAIN, 21)
    adapter = PyTrainCabCommandAdapter(SimpleNamespace(state=state), request_sender=Mock())
    assert adapter.set_block_power(True)
    assert adapter.state.scope == CommandScope.TRAIN
    # A reserved single-address board must not expose ordinary per-address On/Off.
    store(Bpc2Req(Bpc2Req(40, PdiCommand.BPC2_RX, Bpc2Action.CONFIG, mode=1).as_bytes))
    port = SimpleNamespace(state=store.query(CommandScope.TRAIN, 40))
    sent = Mock()
    adapter = PyTrainCabCommandAdapter(port, request_sender=sent)
    assert not adapter.set_block_power(True)
    adapter.set_speed(20)
    adapter.startup()
    sent.assert_not_called()
