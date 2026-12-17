#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Layout panes reuse authoritative state, command routing, and the shared runtime."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager, ExitStack
import threading
from types import SimpleNamespace
import weakref
from unittest.mock import Mock, call, patch

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from shiboken6 import isValid

from pytrain.comm.command_listener import CommandDispatcher
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.state_changes import StateChange
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1AuxCommandEnum
from pytrain_ui.qt.layout_config import PANELS, panel_choices
from pytrain_ui.qt.layout_controller import LayoutController
from pytrain_ui.qt import layout_controller as module
from tests.ui.worker_return_receipts import cleanup_owned
from tests.ui.sender_queue_receipts import ExplicitReleaseGate


@pytest.fixture
def application():
    return QCoreApplication.instance() or QCoreApplication([])


@contextmanager
def owned_layouts(application) -> Iterator[Callable[..., LayoutController]]:
    references, retired, workers = [], [], []
    gui_thread = threading.get_ident()
    from pytrain_ui.qt import command_sender, background_tasks, snapshot_loader

    def observed_thread(*args, **kwargs):
        worker = threading.Thread(*args, **kwargs)
        workers.append(worker)
        return worker

    def returned_workers():
        for worker in workers:
            if worker.ident is not None:
                worker.join(1)
                assert not worker.is_alive(), "The actual owned Layout worker did not return"

    def retire_objects():
        assert all(not worker.is_alive() for worker in workers), "Do not retire Qt owners while their work survives"
        for reference in references:
            retiring_controller = reference()
            if retiring_controller is not None and isValid(retiring_controller):
                retiring_controller.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert sorted(retired) == sorted([("layout", gui_thread), ("launch", gui_thread)] * len(references))

    def create(bundle, panels, **options) -> LayoutController:
        controller = LayoutController(bundle, panels, **options)
        controller.setParent(application)
        # Launch is a separate QObject, not a native child in the constructor.
        controller.launch.setParent(controller)
        controller.destroyed.connect(
            lambda: retired.append(("layout", threading.get_ident())), Qt.ConnectionType.DirectConnection
        )
        controller.launch.destroyed.connect(
            lambda: retired.append(("launch", threading.get_ident())), Qt.ConnectionType.DirectConnection
        )
        references.append(weakref.ref(controller))
        return controller

    with ExitStack() as observers:
        for producer in (command_sender, background_tasks, snapshot_loader):
            observers.enter_context(patch.object(producer, "Thread", observed_thread))
        try:
            yield create
        finally:
            controllers = [reference() for reference in references]

            def close_controller(controller):
                if controller is not None and isValid(controller):
                    controller.close()

            def retire_results():
                pump = getattr(application, "_pycab_completion_pump", None)
                if pump is not None and pump.timer.isActive():
                    assert pump.timer.interval() == 5
                    pump.timer.timeout.emit()

            cleanup_owned(
                *(lambda owner=owner: close_controller(owner) for owner in controllers),
                returned_workers,
                retire_results,
                retire_objects,
            )


@pytest.fixture
def create_layout(application):
    with owned_layouts(application) as create:
        yield create


@pytest.fixture
def layout(monkeypatch, application):
    states = {}
    store = Mock(get_all=lambda scope: [state for (kind, _), state in states.items() if kind == scope])
    monkeypatch.setattr(ComponentStateStore, "get", Mock(return_value=store))
    monkeypatch.setattr(
        ComponentStateStore, "get_state", lambda scope, address, create=False: states.get((scope, address))
    )
    monkeypatch.setattr(CommandDispatcher, "get", Mock(return_value=Mock()))
    bundle = {
        name: Mock()
        for name in (
            "accessoryCatalogController",
            "switchOpsController",
            "routeOpsController",
            "managePyTrainController",
            "stateInfoController",
            "lcsConfigController",
            "cabController",
        )
    }
    bundle["accessoryCatalogController"].rows = []
    bundle["accessoryCatalogController"].operatingView.return_value = {}
    bundle["switchOpsController"].rows = []
    bundle["routeOpsController"].rows = []
    with owned_layouts(application) as build_layout:
        controller = build_layout(
            bundle, tuple(PANELS), request_sender=lambda request, **kwargs: request.send(**kwargs)
        )
        yield controller, bundle, states


def power_state(scope, address, on, *, deleted=False):
    return SimpleNamespace(
        scope=scope,
        tmcc_id=address,
        road_name=f"District {address}",
        name="",
        road_number="",
        is_deleted=deleted,
        is_power_district=True,
        is_user_defined=True,
        is_aux_on=on,
        aux1_state=on,
        aux2_state=None,
        aux_state=None,
    )


@pytest.mark.parametrize(
    "value,expected",
    [
        ("Power Districts,Switches,Routes", ("power", "switches", "routes")),
        ("Track Power,Switches,Routes", ("power", "switches", "routes")),
        ("Motors,Accessories", ("motors", "accessories")),
        ("admin,admin", ("admin",)),
        ("Manage PyTrain", ("admin",)),
        ("PyTrain Administration", ("admin",)),
    ],
)
def test_panel_configuration_accepts_existing_names_and_preserves_order(value, expected):
    assert panel_choices(value) == expected


@pytest.mark.parametrize("value", ["", "unknown", "power,,routes"])
def test_invalid_panel_configuration_is_rejected(value):
    with pytest.raises(ValueError):
        panel_choices(value)


def test_base_name_is_read_from_synced_state_and_accents_match_panel(layout):
    controller, _, states = layout
    initial_name = controller.layoutName
    assert initial_name == "PyTrain"
    states[CommandScope.BASE, 0] = SimpleNamespace(base_name="My Layout")
    controller.applyStateChanges({StateChange(CommandScope.BASE, 0)})
    assert controller.layoutName == "My Layout"
    for key, (_, accent) in PANELS.items():
        controller.selectPanel(key)
        assert controller.accent == accent
    assert PANELS["motors"][1] == "#9fe9e2"
    assert {panel["key"]: panel["label"] for panel in controller.choices}["power"] == "Track Power"


@pytest.mark.parametrize("scope", [CommandScope.ACC, CommandScope.TRAIN])
@pytest.mark.parametrize("on", [False, True])
def test_power_districts_include_train_addresses_and_preserve_command_scope(
    layout, monkeypatch, scope: CommandScope, on: bool
):
    controller, _, states = layout
    state = power_state(scope, 7, on)
    states[scope, 7] = state
    controller.refresh()
    assert len(controller.rows) == 1
    row = controller.rows[0]
    assert row["scope"] == scope.name
    assert row["state"] == int(on)
    send = Mock()
    monkeypatch.setattr(module.CommandReq, "build", send)
    if scope == CommandScope.TRAIN:
        requests = []
        monkeypatch.setattr(controller, "_request_sender", requests.append)
        controller.activate(row["key"])
        assert len(requests) == 1
        request = requests[0]
        assert isinstance(request, module.CabIntent)
        assert request.scope == scope and request.address == 7 and request.expected is state
        assert request.method == "set_block_power" and request.args == (not on,)
        send.assert_not_called()
    else:
        controller.activate(row["key"])
        command = TMCC1AuxCommandEnum.AUX2_OPT_ONE if on else TMCC1AuxCommandEnum.AUX1_OPT_ONE
        send.assert_called_once_with(command, 7, scope=scope)
        send.return_value.send.assert_called_once_with(repeat=2)
    assert state.is_aux_on == on, "Sending a command must not fabricate state feedback"


def test_new_deleted_and_unknown_power_states_refresh_without_per_record_watchers(layout):
    controller, _, states = layout
    state = power_state(CommandScope.ACC, 3, False)
    state.aux1_state = None
    states[CommandScope.ACC, 3] = state
    controller.applyStateChanges({StateChange(CommandScope.ACC, 3)})
    assert controller.rows[0]["state"] == -1
    state.is_aux_on = True
    controller.applyStateChanges({StateChange(CommandScope.ACC, 3)})
    assert controller.rows[0]["state"] == 1
    state.is_deleted = True
    controller.applyStateChanges({StateChange(CommandScope.ACC, 3)})
    assert controller.rows == []


@pytest.mark.parametrize("user_defined", [False, True])
def test_power_tiles_use_the_existing_user_defined_flag_instead_of_generated_names(layout, user_defined):
    controller, _, states = layout
    state = power_state(CommandScope.ACC, 3, False)
    state.is_user_defined = user_defined
    state.road_name = "Power District"
    states[CommandScope.ACC, 3] = state
    controller.refresh()
    assert controller.rows[0]["inactive"] is (not user_defined)


@pytest.mark.parametrize("user_defined", [False, True])
def test_accessory_tiles_preserve_the_catalog_user_defined_flag(layout, user_defined):
    controller, bundle, _ = layout
    bundle["accessoryCatalogController"].rows = [
        dict(key="acc:8", kind="ASC2", primaryTmccId=8, roadName="ASC2", roadNumber="8", userDefined=user_defined)
    ]
    controller.selectPanel("accessories")
    assert controller.rows[0]["inactive"] is (not user_defined)


def test_accessory_panel_only_includes_bpc2_asc2_and_sensor(layout):
    controller, bundle, _ = layout
    kinds = ["BPC2", "ASC2", "SENSOR", "TMCC", "AMC2", "OPERATING"]
    bundle["accessoryCatalogController"].rows = [
        dict(key=kind, kind=kind, primaryTmccId=index, roadName=kind, roadNumber="", userDefined=True)
        for index, kind in enumerate(kinds, 1)
    ]
    controller.selectPanel("accessories")
    assert {row["kind"] for row in controller.rows} == {"BPC2", "ASC2", "SENSOR"}


def test_sensor_tiles_reuse_the_catalog_summary_without_a_power_status(layout):
    controller, bundle, states = layout
    summary = "R → L: Sound Horn · L → R: None"
    bundle["accessoryCatalogController"].rows = [
        dict(
            key="irda:50",
            kind="SENSOR",
            primaryTmccId=50,
            roadName="Upper Main West",
            roadNumber="0050",
            userDefined=True,
            stateSummary=summary,
        )
    ]
    states[CommandScope.ACC, 50] = power_state(CommandScope.ACC, 50, True)
    controller.selectPanel("accessories")
    row = controller.rows[0]
    assert row["stateSummary"] == summary
    assert row["showState"] is False
    assert row["state"] == -1


@pytest.mark.parametrize(
    "panel,scope,controller_name",
    [
        ("switches", CommandScope.SWITCH, "switchOpsController"),
        ("routes", CommandScope.ROUTE, "routeOpsController"),
    ],
)
def test_metadata_readbacks_refresh_operation_rows_before_updating_tiles(layout, panel, scope, controller_name):
    controller, bundle, _ = layout
    ops = bundle[controller_name]
    ops.rows = [{"tmccId": 1, "roadName": "Original name", "roadNumber": "0001", "stateText": "UNKNOWN"}]
    controller.selectPanel(panel)
    ops.applyStateChanges.side_effect = lambda _changes: ops.rows[0].update(roadName="Renamed Gantry")
    updates = {StateChange(scope, 1)}
    controller.applyStateChanges(updates)
    ops.applyStateChanges.assert_called_once_with(updates)
    assert controller.rows[0]["name"] == "Renamed Gantry"


@pytest.mark.parametrize(
    "scope,address,expected",
    [(CommandScope.SYNC, 99, True), (CommandScope.SYNC, 98, False), (CommandScope.BASE, 0, False)],
)
def test_sync_notifications_refresh_administration_only_for_the_sync_record(layout, scope, address, expected):
    controller, bundle, _ = layout
    admin = bundle["managePyTrainController"]
    controller.applyStateChanges({StateChange(scope, address)})
    assert admin.refresh.call_count == int(expected)


@pytest.mark.parametrize(
    "panel,scope,state_text,action",
    [
        ("switches", "SWITCH", "THRU", "OUT"),
        ("switches", "SWITCH", "OUT", "THRU"),
        ("routes", "ROUTE", "Aligned", "SET"),
        ("routes", "ROUTE", "Unset", "SET"),
    ],
)
def test_switches_toggle_and_routes_delegate_to_existing_operations(layout, panel, scope, state_text, action):
    controller, bundle, _ = layout
    ops = bundle["switchOpsController" if scope == "SWITCH" else "routeOpsController"]
    ops.rows = [{"tmccId": 4, "roadName": "Yard", "roadNumber": "4", "stateText": state_text}]
    controller.selectPanel(panel)
    controller.activate(controller.rows[0]["key"])
    ops.select.assert_called_once_with(4)
    ops.operate.assert_called_once_with(action)
    assert controller.target == {"scope": scope, "tmccId": 4}


def test_accessory_detail_uses_registry_view_and_releases_holds_on_navigation(layout):
    controller, bundle, _ = layout
    accessories = bundle["accessoryCatalogController"]
    accessories.descriptor.return_value = {"primaryTmccId": 40}
    accessories.operatingView.return_value = {
        "key": "loader",
        "operations": [{"key": "dispense", "imageSource": "smoke-fluid.png"}],
    }
    controller.openAccessory("loader")
    assert controller.detail["operations"][0]["imageSource"] == "smoke-fluid.png"
    assert controller.target == {"scope": "ACC", "tmccId": 40}
    controller.selectPanel("routes")
    accessories.releaseConfiguredHolds.assert_called_once_with("loader")
    assert controller.detail == {}
    assert controller.target == {"scope": "", "tmccId": 0}


def test_deleted_power_record_is_not_operated_from_a_stale_tile(layout, monkeypatch):
    controller, _, states = layout
    state = power_state(CommandScope.ACC, 8, True)
    states[CommandScope.ACC, 8] = state
    controller.refresh()
    state.is_deleted = True
    send = Mock()
    monkeypatch.setattr(module.CommandReq, "build", send)
    controller.activate(controller.rows[0]["key"])
    send.assert_not_called()


# The public command and its module retain their API spelling.
# noinspection SpellCheckingInspection
def test_pycontrols_entry_point_uses_one_runtime_and_supports_size_overrides(monkeypatch):
    from pytrain_ui.qt import pycontrols

    launch = Mock(return_value=0)
    monkeypatch.setitem(vars(pycontrols), "cab_main", launch)
    assert pycontrols.main(["-width", "1600", "-panels", "power,routes", "-panels", "motors"]) == 0
    launch.assert_called_once_with(
        [
            "-layout",
            "-width",
            "1600",
            "-panels",
            "power,routes",
            "-panels",
            "motors",
        ]
    )


def test_motor_feedback_updates_readings_without_rebuilding_board_model(layout):
    controller, bundle, _ = layout
    catalog = bundle["accessoryCatalogController"]
    catalog.rows = [
        dict(key="acc:26", kind="AMC2", primaryTmccId=26, roadName="Wind turbine", roadNumber="26", stateSummary="On")
    ]
    catalog.operatingView.return_value = {"motors": [{"level": 60, "on": True}]}
    controller.selectPanel("motors")
    changed = Mock()
    controller.rowsChanged.connect(changed)
    revision = controller.detailsRevision
    catalog.rows[0]["stateSummary"] = "Off"
    catalog.operatingView.return_value = {"motors": [{"level": 60, "on": False}]}
    controller.refresh()
    changed.assert_not_called()
    assert controller.detailsRevision > revision
    assert controller.motorView("acc:26")["motors"][0] == {"level": 60, "on": False}


def test_roster_hold_releases_original_address_even_after_row_deletion(layout):
    controller, bundle, _ = layout
    catalog = bundle["accessoryCatalogController"]
    catalog.rows = [dict(key="acc:8", kind="ASC2", primaryTmccId=8, roadName="Lights", roadNumber="8", uncoupler=False)]
    controller.selectPanel("accessories")
    controller.hold("acc:8", True)
    catalog.rows = []
    controller.refresh()
    controller.hold("acc:8", False)
    assert catalog.holdQuickAction.call_args_list == [call(8, True), call(8, False)]


def test_hold_removed_during_press_callback_releases_once_without_reacquiring(layout):
    controller, bundle, _ = layout
    catalog = bundle["accessoryCatalogController"]
    catalog.rows = [dict(key="acc:8", kind="ASC2", primaryTmccId=8, roadName="Relay", roadNumber="")]
    controller.selectPanel("accessories")

    def operation_callback(_address, pressed):
        if pressed:
            catalog.rows = []
            controller.refresh()
            controller.hold("acc:8", False)

    catalog.holdQuickAction.side_effect = operation_callback
    controller.hold("acc:8", True)
    assert catalog.holdQuickAction.call_args_list == [call(8, True), call(8, False)]
    controller.releaseRosterHold()
    assert catalog.holdQuickAction.call_args_list == [call(8, True), call(8, False)]


def test_releasing_another_hold_key_does_not_stop_the_active_asc2_key(layout):
    controller, bundle, _ = layout
    catalog = bundle["accessoryCatalogController"]
    catalog.rows = [
        dict(key=f"acc:{address}", kind="ASC2", primaryTmccId=address, roadName="Relay", roadNumber="")
        for address in (8, 9)
    ]
    controller.selectPanel("accessories")
    controller.hold("acc:8", True)
    controller.hold("acc:9", True)
    controller.hold("acc:9", False)
    assert catalog.holdQuickAction.call_args_list == [call(8, True)]
    controller.hold("acc:8", False)
    assert catalog.holdQuickAction.call_args_list == [call(8, True), call(8, False)]


def test_close_continues_cleanup_and_retains_failed_release_for_retry(layout, caplog):
    controller, bundle, _ = layout
    catalog = bundle["accessoryCatalogController"]
    catalog.descriptor.return_value = {"primaryTmccId": 29}
    controller.openAccessory("loader")
    catalog.releaseConfiguredHolds.side_effect = RuntimeError("cannot release")
    controller.close()
    assert "continuing shutdown" in caplog.text
    catalog.releaseConfiguredHolds.side_effect = None
    controller.close()
    assert catalog.releaseConfiguredHolds.call_count == 2
    catalog.reload.reset_mock()
    controller.applyStateChanges({StateChange(CommandScope.ACC, 29)})
    catalog.reload.assert_not_called()


def test_motor_operation_publishes_selected_accessory_target(layout):
    controller, bundle, _ = layout
    catalog = bundle["accessoryCatalogController"]
    catalog.descriptor.return_value = {"primaryTmccId": 26}
    callback = catalog.operated.connect.call_args.args[0]
    callback("acc:26", False)
    assert controller.target == {"scope": "ACC", "tmccId": 26}


@pytest.mark.parametrize(
    "options",
    [
        {"panels": []},
        {"panels": [()]},
        {"panels": [("unknown",)]},
        {"width": 0},
        {"height": 0},
        {"launch_id": 0},
        {"track_id": 100},
    ],
)
def test_invalid_run_layout_options_do_not_create_an_application(options, monkeypatch):
    from pytrain_ui.qt import app

    run = Mock()
    monkeypatch.setattr(app, "_run", run)
    with pytest.raises(ValueError):
        app.run_layout(**options)
    run.assert_not_called()


def test_layout_menu_is_alphabetical_without_changing_the_initial_panel(layout):
    controller, _, _ = layout
    assert controller.panel == "power"
    labels = [choice["label"] for choice in controller.choices]
    assert labels == sorted(labels, key=str.casefold)


@pytest.mark.parametrize("first_screen", ["Routes", "routes", "ROUTES", f" {'Routes'.swapcase()} "])
def test_first_screen_option_selects_the_first_pane_without_reordering_other_panes(monkeypatch, first_screen):
    from pytrain_ui.qt import app
    from pytrain_ui.qt.pycab import QtCabCli

    options = QtCabCli.command_parser().parse_args(["--layout", "--first-screen", first_screen])
    assert options.first_screen == "routes"
    run = Mock(return_value=0)
    monkeypatch.setattr(app, "_run", run)
    assert app.run_layout([("power", "routes"), ("motors", "accessories")], first_screen=options.first_screen) == 0
    assert run.call_args.kwargs["layout_panels"] == (("routes", "power"), ("motors", "accessories"))


@pytest.mark.parametrize("first_screen", ["unknown", "power,routes", "Motors"])
def test_invalid_first_screen_is_rejected_before_creating_qt(first_screen, monkeypatch):
    from pytrain_ui.qt import app

    run = Mock()
    monkeypatch.setattr(app, "_run", run)
    with pytest.raises(ValueError):
        app.run_layout([("power", "routes")], first_screen=first_screen)
    run.assert_not_called()


@pytest.mark.parametrize(
    "number,expected",
    [
        ("0015", "Yard #0015"),
        ("0000", "Yard #0000"),
        ("1", "Yard #0001"),
        ("12345", "Yard #12345"),
        ("", "Yard"),
        (" 0024 ", "Yard #0024"),
        ("NW12", "Yard #NW12"),
    ],
)
def test_object_labels_append_zero_filled_road_numbers_without_changing_identity(layout, number, expected):
    controller, _, _ = layout
    assert controller.objectLabel("Yard", number) == expected


@pytest.mark.parametrize(
    "operations,expected",
    [
        ([], -1),
        ([{"key": "dispense", "control": "latch", "state": "ON"}], -1),
        ([{"key": "power", "control": "momentary", "state": "ON"}], -1),
        ([{"key": "power", "control": "latch", "state": "UNKNOWN"}], -1),
        ([{"key": "power", "control": "latch", "state": "ON"}], 1),
        ([{"label": "Main Power", "control": "command_pair", "state": "OFF"}], 0),
        ([{"label": "POWER", "control": "command_toggle", "state": "ON"}], 1),
        (
            [
                {"key": "power", "control": "latch", "state": "ON"},
                {"label": "Power", "control": "latch", "state": "OFF"},
            ],
            -1,
        ),
    ],
)
def test_operating_roster_requires_one_explicit_power_control(layout, operations, expected):
    controller, bundle, states = layout
    catalog = bundle["accessoryCatalogController"]
    catalog.rows = [
        {"key": "configured:station", "kind": "OPERATING", "primaryTmccId": 30, "roadName": "Station", "roadNumber": ""}
    ]
    catalog.operatingView.return_value = {"operations": operations}
    states[CommandScope.ACC, 30] = power_state(CommandScope.ACC, 30, True)
    controller.selectPanel("operating")
    row = controller.rows[0]
    assert row["state"] == expected
    assert row["showState"] is (expected >= 0)


@pytest.mark.parametrize("prefix", ["-", "--"])
def test_all_qt_startup_options_accept_single_dash_and_legacy_aliases(prefix):
    from pytrain_ui.qt.pycab import QtCabCli

    arguments = []
    values = {
        "layout": None,
        "panels": "Routes,Switches",
        "scale-by": "1.25",
        "columns": "2",
        "first-screen": "routes",
        "windowed": None,
        "launch-id": "40",
        "track-id": "16",
        "width": "480",
        "height": "800",
        "controller-profile": "/profiles/My Deck.json",
    }
    for flag, value in values.items():
        arguments.append(prefix + flag)
        if value is not None:
            arguments.append(value)
    parser = QtCabCli.command_parser()
    options = parser.parse_args(arguments)
    assert options.layout and options.windowed
    assert options.panels == [("routes", "switches")]
    assert options.scale_by == 1.25
    assert options.columns == 2
    assert options.first_screen == "routes"
    assert (options.launch_id, options.track_id) == (40, 16)
    assert (options.width, options.height) == (480, 800)
    assert options.controller_profile == "/profiles/My Deck.json"
    assert parser.parse_args([prefix + "deck"]).deck
    assert "-width WIDTH" in parser.format_help()


def test_layout_all_stop_uses_the_cab_background_delivery_path(layout, monkeypatch):
    controller, bundle, _states = layout
    send = Mock()
    monkeypatch.setattr(module.CommandReq, "send", send)
    controller.halt()
    bundle["cabController"].halt.assert_called_once_with()
    send.assert_not_called()


@pytest.mark.parametrize("kind", ["accessory_power", "train_power"])
def test_layout_delivery_and_close_do_not_wait_for_transport(layout, monkeypatch, kind, create_layout):
    from threading import Event, get_ident

    controller, bundle, states = layout
    controller.close()
    address = 8
    scope = CommandScope.TRAIN if kind == "train_power" else CommandScope.ACC
    states[scope, address] = power_state(scope, address, False)
    entered, release, finished = Event(), ExplicitReleaseGate(), Event()
    packets = []

    def send(request, **kwargs):
        packets.append((request, kwargs, get_ident()))
        entered.set()
        assert release.wait(2)
        finished.set()

    if scope == CommandScope.TRAIN:
        from pytrain.db.engine_state import TrainState
        from pytrain.db.component_state import ComponentState
        from pytrain.pdi.bpc2_req import Bpc2Req
        from pytrain.pdi.constants import Bpc2Action, PdiCommand
        from pytrain.pdi.pdi_req import PdiReq
        from unittest.mock import patch

        state = TrainState()
        with patch.object(ComponentState, "request_config"):
            state.initialize(scope, address)
            state.update(Bpc2Req(address, PdiCommand.BPC2_RX, Bpc2Action.CONFIG, mode=0))
        states[scope, address] = state
        monkeypatch.setattr(PdiReq, "send", send)
    else:
        monkeypatch.setattr(module.CommandReq, "send", send)
    background = create_layout(bundle, ("power",))
    try:
        background.activate(background.property("rows")[0]["key"])
        assert entered.wait(1)
        assert not finished.is_set()
        assert packets[0][0].scope == scope and packets[0][0].address == address
        assert packets[0][1] == ({} if scope == CommandScope.TRAIN else {"repeat": 2})
        assert packets[0][2] != get_ident()
        background.back()
        background.close()
        assert not finished.is_set()
    finally:

        def body_finished():
            assert finished.wait(1)

        def verify_gate():
            assert not release.expired, "The controlled delivery guard expired before explicit release"

        cleanup_owned(release.set, body_finished, background.close, verify_gate)


def test_owned_layout_keeps_native_owner_alive_while_actual_delivery_worker_is_held(layout, application, monkeypatch):
    _controller, bundle, states = layout
    states[CommandScope.ACC, 8] = power_state(CommandScope.ACC, 8, False)
    entered, release = threading.Event(), ExplicitReleaseGate()
    workers, destroyed = [], []
    background = None

    def send(_request, **_kwargs):
        workers.append(threading.current_thread())
        entered.set()
        assert release.wait(2)

    monkeypatch.setattr(module.CommandReq, "send", send)
    try:
        with pytest.raises(AssertionError, match="actual owned Layout worker did not return"):
            with ExitStack() as controlled_join:
                with owned_layouts(application) as create:
                    background = create(bundle, ("power",))
                    background.destroyed.connect(lambda: destroyed.append(True))
                    background.activate(background.rows[0]["key"])
                    assert entered.wait(1)
                    assert len(workers) == 1 and workers[0].is_alive()
                    # Skip only this selected join's waiting, preserving its real live-thread oracle.
                    controlled_join.enter_context(patch.object(workers[0], "join", Mock()))
        assert background is not None and isValid(background)
        assert not destroyed, "Failed worker retirement must prevent QObject deletion"
        assert workers[0].is_alive(), "The counter-control must retain a real held worker"
    finally:

        def retire_worker():
            if workers:
                threading.Thread.join(workers[0], 1)
                assert not workers[0].is_alive()

        def retire_owner():
            if background is not None and isValid(background):
                assert all(not worker.is_alive() for worker in workers)
                background.close()
                background.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

        def verify_gate():
            assert not release.expired

        cleanup_owned(release.set, retire_worker, retire_owner, verify_gate)
