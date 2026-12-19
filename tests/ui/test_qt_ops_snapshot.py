#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Switch and Route editors use captured records while live state is busy."""

from threading import Event, Thread, get_ident
from types import SimpleNamespace
from unittest.mock import Mock

# Test dependencies are declared separately in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest

pytest.importorskip("PySide6")

from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.components import RouteComponent
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt import ops_controller as module
from pytrain_ui.qt.ops_controller import OpsController
from pytrain_ui.qt.state_snapshot import detached_state
from tests.ui.test_qt_info_snapshot import PendingSnapshots, require_release
from tests.ui.test_qt_record_transactions import records as records
from tests.ui.worker_return_receipts import TransactionCalls, WorkerReturns, cleanup_owned


@pytest.fixture
def operations(records, monkeypatch):
    app, states = records
    for address in (8, 9):
        route = states[CommandScope.ROUTE][address]
        route.initialize(CommandScope.ROUTE, address)
        route.comp_data.road_name = f"Route {address}"
        route.comp_data.components = [RouteComponent(address, 0)]
        vars(route)["_road_name"] = f"Route {address}"
    monkeypatch.setitem(vars(module), "occupants", lambda **_kwargs: [])
    controllers = [OpsController(scope, background_refresh=True) for scope in (CommandScope.SWITCH, CommandScope.ROUTE)]
    yield app, states, controllers
    for controller in controllers:
        controller.close()


# Preserve the original capture and apply callbacks while scheduling the selected timer.
# noinspection PyProtectedMember
@pytest.fixture
def route_reads(operations):
    app, _states, (_switches, routes) = operations
    pending = PendingSnapshots(routes._loader)

    def publish():
        request = pending.start()
        pending.returned(app, request)
        pending.deliver(request)

    try:
        yield publish
    finally:
        pending.close(app)


# Observe submissions before fast workers can publish their results.
# noinspection PyProtectedMember
@pytest.fixture
def switch_actions(operations, monkeypatch):
    _app, _states, (switches, _routes) = operations
    calls = TransactionCalls(switches._tasks)
    monkeypatch.setattr(switches, "_submit_action", calls.submit)
    try:
        yield calls
    finally:
        cleanup_owned(calls.restore)


def test_detached_route_owns_alignment_and_component_data(operations):
    _app, states, _controllers = operations
    route = states[CommandScope.ROUTE][8]
    vars(route)["_signature"] = {"SW8": True}
    vars(route)["_current_state"] = {"SW8": True}
    view = detached_state(route)
    vars(view)["_current_state"]["SW8"] = False
    view.comp_data.components[0].flags = 1
    assert route.is_aligned
    assert route.components[0].flags == 0
    assert not view.is_aligned


@pytest.mark.parametrize("locked_scope", [CommandScope.SWITCH, CommandScope.ROUTE])
@pytest.mark.parametrize("close_pending", [False, True])
@pytest.mark.parametrize("close_phase", ["read", "delivery"])
def test_switch_and_route_editor_getters_and_drafts_never_wait_for_live_records(
    operations, monkeypatch, locked_scope, close_pending, close_phase
):
    app, states, controllers = operations
    switches, routes = controllers
    state = states[locked_scope][8]
    # The Route reader owns both route and related-switch captures.
    # noinspection PyProtectedMember
    pending = PendingSnapshots(routes._loader)
    held, release, entered, expired = Event(), Event(), Event(), Event()
    capture = module.detached_state
    threads = []
    owner = get_ident()
    changed = Mock()

    def read(value):
        if value is state:
            entered.set()
            threads.append(get_ident())
        return capture(value)

    def hold():
        with state.synchronizer:
            held.set()
            require_release(release, expired, 3)

    monkeypatch.setitem(vars(module), "detached_state", read)
    switches.select(8)
    routes.select(8)
    holder = Thread(target=hold)
    holder.start()
    try:
        assert held.wait(1)
        for _ in range(1000):
            routes.reload()
        selected = pending.start()
        assert entered.wait(1)
        assert not pending.receipts.worker_complete(selected)
        lookup = ComponentStateStore.get_state

        def checked_lookup(*args, **kwargs):
            assert get_ident() != owner, "Editor getters must use captured records"
            return lookup(*args, **kwargs)

        monkeypatch.setattr(ComponentStateStore, "get_state", checked_lookup)
        assert switches.switchRoadName(8) == "Test 8"
        assert switches.switchRoadNumber(8) == "0008"
        assert switches.switchIdentity(8)["exists"]
        assert switches.canProgramSwitchAddress(8)
        assert switches.canClearRecord(8)
        assert switches.lcsBoardDetails(8) == []
        assert routes.openRouteBuilder(8) == ""
        assert routes.routeExists(8)
        assert routes.addRouteComponent("SWITCH", 9) == ""
        routes.setRouteComponentPosition("OUT")
        expected = routes.property("routeComponents")
        assert [row["tmccId"] for row in expected] == [8, 9]
        assert routes.property("routeCandidates")
        assert not pending.receipts.worker_complete(selected)
        # Retain the exact prior snapshot, not a draft value already true.
        # noinspection PyProtectedMember
        previous = routes._read_snapshot
        if close_phase == "delivery":
            release.set()
            pending.returned(app, selected)
            assert pending.results == [(selected.result, None)]
            assert not pending.receipts.delivered(selected)
        if close_pending:
            routes.close()
            routes.changed.connect(changed)
            if close_phase == "read":
                assert not pending.receipts.worker_complete(selected)
        assert not expired.is_set()
        release.set()
        pending.returned(app, selected)
        if pending.results:
            pending.deliver(selected)
        if close_pending:
            pending.receipts.assert_discarded(selected)
            changed.assert_not_called()
            # A completed old result must not replace a closed owner's cache.
            # noinspection PyProtectedMember
            assert routes._read_snapshot is previous
        else:
            assert pending.receipts.delivered(selected)
            # Receipt identity proves the retained draft was checked after apply.
            # noinspection PyProtectedMember
            assert routes._read_snapshot is selected.result
            assert routes.property("routeComponents") == expected
            assert routes.property("routeBuilderDirty")
        assert threads and all(thread != owner for thread in threads)
        assert len(threads) <= 2
    finally:
        release.set()
        holder.join(1)
        assert not holder.is_alive() and not expired.is_set()
        pending.close(app)


def test_related_switch_name_refreshes_open_route_editor_without_changing_its_draft(operations, route_reads):
    app, states, (_switches, routes) = operations
    assert routes.openRouteBuilder(8) == ""
    assert routes.addRouteComponent("SWITCH", 9) == ""
    states[CommandScope.SWITCH][8].comp_data.road_name = "Renamed turnout"
    routes.reload()
    route_reads()
    assert routes.property("routeComponents")[0]["name"] == "Renamed turnout"
    assert [row["tmccId"] for row in routes.property("routeComponents")] == [8, 9]
    assert routes.property("routeBuilderDirty")


def test_address_programming_revalidates_cached_lcs_ownership_in_worker(operations, monkeypatch, switch_actions):
    app, _states, (switches, _routes) = operations
    delivered = Mock()
    monkeypatch.setattr(module.CommandReq, "send", delivered)
    owner = get_ident()
    calls = []

    def owners(_address, **_kwargs):
        calls.append(get_ident())
        assert get_ident() != owner
        return [SimpleNamespace(device=SimpleNamespace(key="asc2"))]

    monkeypatch.setitem(vars(module), "occupants_of", owners)
    finished = Mock()
    switches.editFinished.connect(finished)
    assert switches.programSwitchAddress(8) == ""
    switch_actions.deliver(timeout=2)
    assert finished.call_count == 1
    assert finished.call_args.args == ("address", 8, "This switch address belongs to an ASC2 port.")
    delivered.assert_not_called()
    assert calls and all(thread != owner for thread in calls)


@pytest.mark.parametrize("cleared", [True, False])
def test_clear_uses_captured_identity_and_validates_it_off_qt(operations, monkeypatch, cleared):
    app, states, (switches, _routes) = operations
    owner = get_ident()
    calls = []
    state = states[CommandScope.SWITCH][8]
    clear = Mock(return_value=cleared)
    monkeypatch.setitem(vars(state), "clear", clear)
    lookup = ComponentStateStore.get_state

    def checked_lookup(*args, **kwargs):
        calls.append(get_ident())
        assert get_ident() != owner
        return lookup(*args, **kwargs)

    monkeypatch.setattr(ComponentStateStore, "get_state", checked_lookup)
    finished = Mock()
    busy_transitions = []
    switches.changed.connect(lambda: busy_transitions.append(switches.property("clearBusy")))
    switches.clearFinished.connect(finished)
    workers = WorkerReturns()
    # Capture the separate record-clear submission, not the action task queue.
    # noinspection PyProtectedMember
    monkeypatch.setattr(switches, "_submit_clear", workers.submit)
    assert switches.clearRecord(8) == ""
    workers.returned(timeout=2)
    from PySide6.QtCore import QCoreApplication, QEvent

    QCoreApplication.sendPostedEvents(switches, QEvent.Type.MetaCall)
    assert finished.call_count == 1
    assert finished.call_args.args == (8, "" if cleared else "The record could not be cleared.")
    clear.assert_called_once_with(notify=True, clear_db=True)
    assert True in busy_transitions and busy_transitions[-1] is False
    assert calls and all(thread != owner for thread in calls)
