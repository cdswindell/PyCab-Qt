#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Train-addressed BPC2 districts use power controls across the cached Qt path."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication

from pytrain.comm.command_listener import CommandDispatcher
from pytrain.db.component_state import ComponentState
from pytrain.db.engine_state import TrainState
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.pdi.bpc2_req import Bpc2Req
from pytrain.pdi.base_req import BaseReq
from pytrain.pdi.constants import Bpc2Action, PdiCommand
from pytrain.pdi.pdi_req import PdiReq
from pytrain.pdi.pdi_state_store import PdiStateStore
from pytrain.pdi.pdi_listener import PdiDispatcher
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope
from pytrain_ui.adapters.commands import PyTrainCabCommandAdapter
from pytrain_ui.qt.cab_commands import CabIntent, CabThrottleIntent, CommandCanceled, send_if_current
from pytrain_ui.qt.accessory_controller import AccessoryCatalogController
from pytrain_ui.qt.cab_controller import CabController
from pytrain_ui.qt.cab_snapshot import CabSnapshot, CabStateCache
from pytrain_ui.qt.catalog_controller import EngineCatalogController
from pytrain_ui.qt.layout_controller import LayoutController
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

    monkeypatch.setattr(PdiReq, "send", capture)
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
        decoded = Bpc2Req(packet.as_bytes)
        assert decoded.pdi_command == PdiCommand.BPC2_SET
        assert decoded.action == Bpc2Action.CONTROL1 and decoded.state == int(on)
        assert options == {}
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


@pytest.mark.parametrize("background", [False, True])
def test_power_info_reads_train_memory_in_both_refresh_paths(districts, monkeypatch, background):
    _app, _store = districts
    sent = []
    monkeypatch.setattr(PdiReq, "send", lambda packet: sent.append(packet))
    info = StateInfoController(background_refresh=background)
    try:
        info.openFor("TRAIN", 23, False)
        wait_until(lambda: any(isinstance(packet, BaseReq) for packet in sent))
        queries = [packet for packet in sent if isinstance(packet, BaseReq)]
        assert all(packet.scope == CommandScope.TRAIN and packet.address == 23 for packet in queries)
        assert all(packet.pdi_command == PdiCommand.BASE_MEMORY for packet in queries)
    finally:
        info.close()


def test_power_identity_edits_write_train_record_and_leave_collocated_accessory_unchanged(districts, monkeypatch):
    _app, store = districts
    train = store.query(CommandScope.TRAIN, 23)
    train.initialize(CommandScope.TRAIN, 23)
    accessory = ComponentStateStore.get_state(CommandScope.ACC, 23, create=True)
    accessory.initialize(CommandScope.ACC, 23)
    before = accessory.as_bytes()
    write = Mock()
    monkeypatch.setattr(BaseReq, "process_sync_reqs", write)
    info = StateInfoController(action_submit=lambda work, done: done(work(), None))
    try:
        info.openFor("TRAIN", 23, False)
        assert info.model["inlineIdentity"] and info.model["editable"]
        assert info.saveAccessoryIdentity({"name": "Milk Producer Power District", "number": "0003"})
        write.assert_called_once()
        packets = write.call_args.args[0]
        assert packets[-1] is train
        assert len(packets) == 3
        assert all(packet.scope == CommandScope.TRAIN and packet.address == 23 for packet in packets[:-1])
        assert accessory.as_bytes() == before
    finally:
        info.close()


@pytest.fixture
def power_catalog(districts):
    _app, store = districts
    packet = Bpc2Req(Bpc2Req(22, PdiCommand.BPC2_RX, Bpc2Action.CONFIG, mode=2).as_bytes)
    PdiStateStore().register_pdi_device(packet)
    store(packet)
    requests = []
    sender = Mock()
    sender.submit.side_effect = lambda request, **_options: requests.append(request)
    catalog = AccessoryCatalogController(command_sender=sender)
    try:
        yield catalog, requests, store
    finally:
        catalog.close()


def test_accessory_roster_keeps_train_and_acc_districts_with_the_same_id_separate(power_catalog):
    catalog, _requests, _store = power_catalog
    matches = [row for row in catalog.rows if row["primaryTmccId"] == 23 and row["kind"] == "BPC2"]
    assert {row["targetScope"] for row in matches} == {"TRAIN", "ACC"}
    assert len({row["key"] for row in matches}) == 2
    for row in matches:
        assert catalog.selectionTarget(row["key"]) == {"scope": row["targetScope"], "tmccId": 23}
        assert {action["key"] for action in row["quickActions"]} == {"ON", "OFF"}


@pytest.mark.parametrize("scope,action", [("TRAIN", Bpc2Action.CONTROL1), ("ACC", Bpc2Action.CONTROL3)])
@pytest.mark.parametrize("on", [True, False])
def test_accessory_roster_sends_mode_appropriate_power_without_crossing_namespaces(
    power_catalog, monkeypatch, scope, action, on
):
    catalog, requests, store = power_catalog
    row = next(
        row
        for row in catalog.rows
        if row["primaryTmccId"] == 23 and row["kind"] == "BPC2" and row["targetScope"] == scope
    )
    sent = []
    monkeypatch.setattr(PdiReq, "send", lambda request: sent.append(request.as_bytes))
    catalog.quickActionFor(row["key"], "ON" if on else "OFF")
    assert len(requests) == 1
    requests[0].send()
    assert len(sent) == 1
    decoded = Bpc2Req(sent[0])
    assert decoded.pdi_command == PdiCommand.BPC2_SET and decoded.action == action
    assert decoded.scope == CommandScope[scope] and decoded.address == 23 and decoded.state == int(on)
    assert not store.query(CommandScope.TRAIN, 23).is_aux_on
    assert not store.query(CommandScope.ACC, 23).is_aux_on


def test_accessory_train_feedback_and_toggle_share_the_train_roster_record(power_catalog):
    catalog, requests, store = power_catalog
    store(Bpc2Req(Bpc2Req(23, PdiCommand.BPC2_RX, Bpc2Action.CONTROL1, state=1).as_bytes))
    catalog.reload()
    train = next(row for row in catalog.rows if row["primaryTmccId"] == 23 and row["targetScope"] == "TRAIN")
    acc = next(row for row in catalog.rows if row["primaryTmccId"] == 23 and row["targetScope"] == "ACC")
    assert next(action for action in train["quickActions"] if action["key"] == "ON")["selected"]
    assert not next(action for action in acc["quickActions"] if action["key"] == "ON")["selected"]
    catalog.toggleQuickActionFor(train["key"])
    assert len(requests) == 1 and requests[0].args == (False,)


def test_removed_train_record_cannot_receive_a_queued_accessory_power_command(power_catalog, monkeypatch):
    catalog, requests, store = power_catalog
    row = next(row for row in catalog.rows if row["primaryTmccId"] == 23 and row["targetScope"] == "TRAIN")
    catalog.quickActionFor(row["key"], "ON")
    ComponentStateStore.delete_state(store.query(CommandScope.TRAIN, 23))
    send = Mock()
    monkeypatch.setattr(PdiReq, "send", send)
    with pytest.raises(ValueError, match="removed or replaced"):
        requests[0].send()
    send.assert_not_called()


def test_train_power_feedback_subscription_updates_accessory_rows(districts, monkeypatch):
    _app, store = districts
    dispatcher = Mock()
    monkeypatch.setattr(PdiDispatcher, "is_built", Mock(return_value=True))
    monkeypatch.setattr(PdiDispatcher, "get", Mock(return_value=dispatcher))
    catalog = AccessoryCatalogController(command_sender=Mock())
    callback = next(call.args[0] for call in dispatcher.subscribe.call_args_list if call.args[1] == CommandScope.TRAIN)
    try:
        reply = Bpc2Req(Bpc2Req(23, PdiCommand.BPC2_RX, Bpc2Action.CONTROL1, state=1).as_bytes)
        store(reply)
        callback(reply)
        wait_until(
            lambda: any(
                row["targetScope"] == "TRAIN"
                and row["primaryTmccId"] == 23
                and any(action["key"] == "ON" and action["selected"] for action in row["quickActions"])
                for row in catalog.rows
            )
        )
    finally:
        catalog.close()
    dispatcher.unsubscribe.assert_any_call(callback, CommandScope.TRAIN)


def test_layout_accessory_power_actions_and_opening_preserve_train_selection(power_catalog):
    catalog, _requests, _store = power_catalog
    bundle = {
        "accessoryCatalogController": catalog,
        "cabController": Mock(),
        "engineCatalogController": Mock(),
        "switchOpsController": Mock(),
        "routeOpsController": Mock(),
        "stateInfoController": Mock(),
        "managePyTrainController": Mock(),
    }
    layout = LayoutController(bundle, ("accessories",), request_sender=Mock())
    key = "train:23:BPC2"
    try:
        layout.activate(key)
        assert layout.target == {"scope": "TRAIN", "tmccId": 23}
        layout.openAccessory(key)
        assert layout.target == {"scope": "TRAIN", "tmccId": 23}
        assert layout.detail["targetScope"] == "TRAIN"
    finally:
        layout.close()


@pytest.mark.parametrize("on", [True, False])
def test_layout_power_panel_sends_train_bpc2_wire_packet_without_touching_acc(districts, monkeypatch, on):

    _app, store = districts
    train = store.query(CommandScope.TRAIN, 23)
    accessory = ComponentStateStore.get_state(CommandScope.ACC, 23)
    accessory.initialize(CommandScope.ACC, 23)
    before = accessory.as_bytes()
    bundle = {name: Mock() for name in ("accessoryCatalogController", "switchOpsController", "routeOpsController")}
    bundle["accessoryCatalogController"].rows = []
    bundle["accessoryCatalogController"].operatingView.return_value = {}
    bundle["switchOpsController"].rows = []
    bundle["routeOpsController"].rows = []
    requests = []
    controller = LayoutController(bundle, ("power",), request_sender=requests.append)
    sent = []
    monkeypatch.setattr(PdiReq, "send", lambda request: sent.append(request.as_bytes))
    try:
        store(Bpc2Req(Bpc2Req(23, PdiCommand.BPC2_RX, Bpc2Action.CONTROL1, state=int(not on)).as_bytes))
        controller.refresh()
        row = next(row for row in controller.rows if row["scope"] == "TRAIN" and row["tmccId"] == 23)
        assert row["state"] == int(not on)
        controller.activate(row["key"])
        assert len(requests) == 1 and isinstance(requests[0], CabIntent)
        assert requests[0].expected is train
        requests[0].send()
        assert len(sent) == 1
        packet = Bpc2Req(sent[0])
        assert packet.pdi_command == PdiCommand.BPC2_SET and packet.action == Bpc2Action.CONTROL1
        assert packet.scope == CommandScope.TRAIN and packet.address == 23 and packet.state == int(on)
        assert accessory.as_bytes() == before
        sent.clear()
        with pytest.raises(CommandCanceled):
            send_if_current(requests[0], lambda: False)
        assert not sent
        ComponentStateStore.delete_state(train)
        with pytest.raises(ValueError, match="removed or replaced"):
            requests[0].send()
        assert not sent
    finally:
        controller.close()


def test_layout_train_power_rejects_replacement_since_the_published_snapshot(districts, monkeypatch):

    _app, store = districts
    original = store.query(CommandScope.TRAIN, 23)
    bundle = {name: Mock() for name in ("accessoryCatalogController", "switchOpsController", "routeOpsController")}
    bundle["accessoryCatalogController"].rows = []
    bundle["accessoryCatalogController"].operatingView.return_value = {}
    bundle["switchOpsController"].rows = []
    bundle["routeOpsController"].rows = []
    requests = []
    controller = LayoutController(bundle, ("power",), request_sender=requests.append)
    sent = Mock()
    monkeypatch.setattr(PdiReq, "send", sent)
    try:
        row = next(row for row in controller.rows if row["scope"] == "TRAIN" and row["tmccId"] == 23)
        replacement = TrainState()
        replacement.initialize(CommandScope.TRAIN, 23)
        ComponentStateStore.set_state(CommandScope.TRAIN, 23, replacement)
        controller.activate(row["key"])
        assert len(requests) == 1 and requests[0].expected is original
        with pytest.raises(ValueError, match="removed or replaced"):
            requests[0].send()
        sent.assert_not_called()
    finally:
        controller.close()
