#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Active tiles use captured state while live components are unavailable."""

import ast
from collections.abc import Callable
import os
import subprocess
import sys
from threading import Event, Thread, get_ident
from types import FunctionType, SimpleNamespace
from typing import Any, cast
from unittest.mock import Mock

# Test dependencies are declared separately in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest

pytest.importorskip("PySide6")

from pytrain.db.component_state import ComponentStateDict
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.components import ConsistComponent
from pytrain.db.state_changes import StateChange
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum
from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum
from pytrain_ui.qt import working_set_snapshot as module
from pytrain_ui.qt.selection_controller import SelectedEngineController
from tests.ui.test_qt_info_snapshot import PendingSnapshots, require_release
from tests.ui.snapshot_read_receipts import SnapshotReadReceipts
from tests.ui.test_qt_record_transactions import records as records
from tests.ui.test_qt_cab_snapshot import CAB_CAPTURE_CHILD
from tests.ui.test_qt_train_links import TrainCab


@pytest.fixture
def working_set(records, monkeypatch):
    app, states = records
    monkeypatch.setattr(ComponentStateStore, "is_built", lambda: True)
    states[CommandScope.TRAIN] = ComponentStateDict(CommandScope.TRAIN)
    train = states[CommandScope.TRAIN][41]
    train.initialize(CommandScope.TRAIN, 41)
    train.comp_data.speed = 5
    train.comp_data.consist_comps = [ConsistComponent(8, 1), ConsistComponent(9, 10)]
    cab = TrainCab()
    cab.select("ENGINE", 1)
    cab.selectAddress = Mock(return_value=True)
    # Model the internal cab target hook without starting another live adapter.
    # noinspection PyProtectedMember
    cab._switch_target = Mock(side_effect=lambda scope, address: cab.select(scope.name, address))
    selection = cast(Any, SelectedEngineController(cab, background_refresh=True))
    yield app, states, cab, selection
    selection.close()
    app.processEvents()


# Drive only the selected controller's real scheduled capture and owner callback.
# noinspection PyProtectedMember
@pytest.fixture
def working_reads(working_set):
    app, _states, _cab, selection = working_set
    pending = PendingSnapshots(selection._working_loader)

    def publish():
        request = pending.start()
        pending.returned(app, request)
        pending.deliver(request)

    try:
        yield publish
    finally:
        pending.close(app)


@pytest.mark.parametrize("close_pending", [False, True])
@pytest.mark.parametrize("close_phase", ["read", "delivery"])
def test_working_set_properties_and_navigation_do_not_wait_on_state_condition(
    working_set, monkeypatch, close_pending, close_phase
):
    app, states, cab, selection = working_set
    # Fence this working-set submission rather than an inner component copy.
    # noinspection PyProtectedMember
    pending = PendingSnapshots(selection._working_loader)
    selection.selectEngine(8)
    cab.select("ENGINE", 1)
    held, release, entered, expired = Event(), Event(), Event(), Event()
    original = module.detached_state
    threads = []

    def capture(state, copies):
        if state is states[CommandScope.ENGINE][8]:
            threads.append(get_ident())
            entered.set()
        return original(state, copies)

    def hold():
        with states[CommandScope.ENGINE][8].synchronizer:
            held.set()
            require_release(release, expired, 3)

    monkeypatch.setitem(vars(module), "detached_state", capture)
    holder = Thread(target=hold)
    holder.start()
    changed = Mock()
    selection.selectionChanged.connect(changed)
    try:
        assert held.wait(1)
        for _ in range(1000):
            selection.applyTrainStateChanges(frozenset({StateChange(CommandScope.ENGINE, 8)}))
        selected = pending.start()
        assert entered.wait(1)
        owner = get_ident()
        lookup = ComponentStateStore.get_state

        def forbidden(*args, **kwargs):
            assert get_ident() != owner, "Qt must use the captured working set"
            return lookup(*args, **kwargs)

        monkeypatch.setattr(ComponentStateStore, "get_state", forbidden)
        assert selection.property("count") == 1
        assert selection.property("selectedEngines")[0]["tmccId"] == 41
        selection.dismissTrain(41)
        assert selection.property("selectedEngines")[0]["tmccId"] == 8
        selection.dismissEngine(8)
        selection.selectEngine(9)
        assert selection.selectTrain(41)
        expected_navigation = selection.property("selectedEngines")
        expected_target = cab.scope, cab.tmccId
        assert not pending.receipts.worker_complete(selected)
        # The retained snapshot itself identifies what may be replaced.
        # noinspection PyProtectedMember
        previous = selection._working_snapshot
        if close_phase == "delivery":
            release.set()
            pending.returned(app, selected)
            assert pending.results == [(selected.result, None)]
            assert not pending.receipts.delivered(selected)
        if close_pending:
            selection.close()
            changed.reset_mock()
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
            # noinspection PyProtectedMember
            assert selection._working_snapshot is previous
        else:
            assert pending.receipts.delivered(selected)
            # noinspection PyProtectedMember
            assert selection._working_snapshot is selected.result
        assert selection.property("selectedEngines") == expected_navigation
        assert (cab.scope, cab.tmccId) == expected_target
        assert threads and all(thread != owner for thread in threads)
    finally:
        release.set()
        holder.join(1)
        assert not holder.is_alive() and not expired.is_set()
        pending.close(app)


def test_working_set_refresh_preserves_dismissal_and_applies_membership_and_deletion(working_set, working_reads):
    app, states, cab, selection = working_set
    selection.selectEngine(8)
    selection.selectEngine(9)
    cab.select("ENGINE", 1)
    selection.dismissTrain(41)
    assert [row["tmccId"] for row in selection.property("selectedEngines")] == [8]
    # The Core identity field is the authoritative presentation source.
    # noinspection PyProtectedMember
    states[CommandScope.ENGINE][8]._road_name = "Renamed engine"
    selection.applyTrainStateChanges(frozenset({StateChange(CommandScope.ENGINE, 8)}))
    working_reads()
    assert selection.property("selectedEngines")[0]["roadName"] == "Renamed engine"
    assert [row["tmccId"] for row in selection.property("selectedEngines")] == [8]
    del states[CommandScope.ENGINE][8]
    selection.pruneDeleted()
    working_reads()
    assert selection.property("count") == 0
    assert selection.property("selectedEngines") == []


def test_command_for_new_engine_is_retained_until_captured(working_set, working_reads):
    app, states, _cab, selection = working_set
    state = states[CommandScope.ENGINE][10]
    state.initialize(CommandScope.ENGINE, 10)
    # Set the same Core identity source populated by record feedback.
    # noinspection PyProtectedMember
    state._road_name = "New discovery"
    # Exercise the exact dispatcher boundary used before a discovery refresh.
    # noinspection PyProtectedMember
    selection._engine_command(SimpleNamespace(scope=CommandScope.ENGINE, address=10))
    working_reads()
    assert any(item["tmccId"] == 10 for item in selection.property("selectedEngines"))
    row = next(row for row in selection.property("selectedEngines") if row["tmccId"] == 10)
    assert row["roadName"] == "New discovery" and row["active"]


def test_bluetooth_aliases_share_one_tile_and_unchanged_capture_does_not_reset_view(working_set):
    app, states, cab, selection = working_set
    # No equality-only gate may acknowledge this unchanged-value capture.
    # noinspection PyProtectedMember
    pending = PendingSnapshots(selection._working_loader)
    states[CommandScope.TRAIN][41].comp_data.consist_comps = []
    states[CommandScope.ENGINE][8].comp_data.bt_id = 1234
    states[CommandScope.ENGINE][9].comp_data.bt_id = 1234
    selection.dismissTrain(41)
    selection.selectEngine(8)
    cab.select("ENGINE", 1)
    selection.applyTrainStateChanges(
        frozenset({StateChange(CommandScope.ENGINE, 8), StateChange(CommandScope.ENGINE, 9)})
    )
    first = pending.start()
    try:
        pending.returned(app, first)
        pending.deliver(first)
        assert pending.receipts.delivered(first)
        selection.selectEngine(9)
        cab.select("ENGINE", 1)
        assert [row["tmccId"] for row in selection.property("selectedEngines")] == [9]
        second = pending.start()
        pending.returned(app, second)
        pending.deliver(second)
        assert second is not first and pending.receipts.delivered(second)
        changed = Mock()
        selection.selectionChanged.connect(changed)
        selection.applyTrainStateChanges(frozenset({StateChange(CommandScope.ENGINE, 9)}))
        unchanged = pending.start()
        pending.returned(app, unchanged)
        assert unchanged is not second and not pending.receipts.delivered(unchanged)
        pending.deliver(unchanged)
        assert pending.receipts.delivered(unchanged)
        changed.assert_not_called()
    finally:
        pending.close(app)


# The Cab probe preserves target navigation, opposite-pane input and real paint;
# substitute only the selected working-set reader and its invalidation boundary.
# noinspection SpellCheckingInspection
WORKING_SET_CHILD = (
    CAB_CAPTURE_CHILD.replace("cab_snapshot", "working_set_snapshot")
    .replace(
        "loader=cab.presentation_cache._loader",
        'selection=deck.left.controllers["selectedEngineController"]\n            loader=selection._working_loader',
    )
    .replace("cab.applyStateChanges", "selection.applyTrainStateChanges")
    .replace("Cab capture checks did not complete", "Working-set capture checks did not complete")
)


@pytest.mark.parametrize("source", [CAB_CAPTURE_CHILD, WORKING_SET_CHILD], ids=["cab", "working-set"])
@pytest.mark.parametrize("selected_loader", [False, True], ids=["other-loader", "selected-loader"])
@pytest.mark.parametrize("matching_state", [False, True], ids=["other-state", "selected-state"])
def test_native_capture_admits_only_its_current_loader_and_component(source, selected_loader, matching_state):
    target, unrelated, copies, result = object(), object(), {}, object()
    entered = Event()
    observed = []
    namespace = {"state": target, "entered": entered, "calls": SimpleNamespace(entered=Mock())}
    definition = next(
        node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.FunctionDef) and node.name == "capture"
    )
    # Execute the actual native seam with plain data instead of a display.
    assert isinstance(definition, ast.FunctionDef)
    exec(compile(ast.Module(body=[definition], type_ignores=[]), "<native snapshot capture>", "exec"), namespace)
    extracted = namespace["capture"]
    assert isinstance(extracted, FunctionType)
    capture = cast(Callable[[object, dict], object], extracted)
    value = target if matching_state else unrelated
    receipts = SnapshotReadReceipts(lambda: capture(value, copies), lambda work: work(), Event())
    other = SnapshotReadReceipts(lambda: capture(value, copies), lambda work: work(), Event())

    def detached(actual, actual_copies):
        observed.append((receipts.current, other.current))
        assert actual is value and actual_copies is copies
        return result

    namespace.update(receipts=receipts, original=detached)
    # An older completed selected submission must not admit another loader.
    receipts.submit(receipts.read)
    prior = receipts.requests[0]
    assert receipts.worker_complete(prior)
    entered.clear()
    observed.clear()
    active = receipts if selected_loader else other
    active.submit(active.read)
    request = active.requests[-1]
    assert request is not prior
    assert active.worker_complete(request) and request.result is result
    assert entered.is_set() is (selected_loader and matching_state)
    assert observed == [(request, None) if selected_loader else (None, request)]
    if not selected_loader:
        assert receipts.requests == [prior], "Another loader cannot acknowledge a new selected capture"


@pytest.mark.qt_gui
def test_working_set_capture_keeps_real_deck_input_painting_and_close_responsive():
    result = subprocess.run(
        [sys.executable, "-c", WORKING_SET_CHILD],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=25,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr


def test_pending_discovered_selections_survive_but_do_not_replace_newer_navigation(working_set, working_reads):
    app, states, cab, selection = working_set
    for address in (10, 11):
        state = states[CommandScope.ENGINE][address]
        state.initialize(CommandScope.ENGINE, address)
        selection.selectEngine(address)
    selection.selectEngine(8)
    working_reads()
    assert {10, 11} <= {item["tmccId"] for item in selection.property("selectedEngines")}
    assert cab.scope == "ENGINE" and cab.tmccId == 8
    rows = selection.property("selectedEngines")
    assert next(item for item in rows if item["tmccId"] == 10)["selected"]
    assert next(item for item in rows if item["tmccId"] == 11)["selected"]


@pytest.mark.parametrize(
    "shutdown",
    [
        TMCC1EngineCommandEnum.SHUTDOWN_IMMEDIATE,
        TMCC2EngineCommandEnum.SHUTDOWN_IMMEDIATE,
        TMCC2EngineCommandEnum.SHUTDOWN_DELAYED,
    ],
)
def test_reported_shutdown_removes_active_tile_and_startup_restores_it_without_switching_cab(working_set, shutdown):
    app, states, cab, selection = working_set
    # Apply every current shutdown/rename/startup result before its assertions.
    # noinspection PyProtectedMember
    pending = PendingSnapshots(selection._working_loader)
    try:
        selection.selectEngine(8)
        cab.select("ENGINE", 1)
        selection.dismissTrain(41)
        initial = pending.start()
        pending.returned(app, initial)
        pending.deliver(initial)
        assert pending.receipts.delivered(initial)
        assert any(row["tmccId"] == 8 for row in selection.selectedEngines)
        state = states[CommandScope.ENGINE][8]
        # Model completed Core state feedback without starting command delivery.
        # noinspection PyProtectedMember
        state._start_stop = shutdown
        selection.applyTrainStateChanges(frozenset({StateChange(CommandScope.ENGINE, 8)}))
        shutdown_read = pending.start()
        pending.returned(app, shutdown_read)
        pending.deliver(shutdown_read)
        assert pending.receipts.delivered(shutdown_read)
        assert not any(row["tmccId"] == 8 for row in selection.selectedEngines)
        assert selection.count == 0 and (cab.scope, cab.tmccId) == ("ENGINE", 1)
        state.comp_data.road_name = "Renamed while shut down"
        # Seed the reported identity that a completed Base metadata reply owns.
        vars(state).update(_road_name="Renamed while shut down")
        selection.applyTrainStateChanges(frozenset({StateChange(CommandScope.ENGINE, 8)}))
        renamed = pending.start()
        pending.returned(app, renamed)
        assert renamed is not shutdown_read and not pending.receipts.delivered(renamed)
        captured = renamed.result.get_state(CommandScope.ENGINE, 8)
        assert captured.road_name == "Renamed while shut down" and captured.is_shutdown
        pending.deliver(renamed)
        assert pending.receipts.delivered(renamed)
        assert not any(row["tmccId"] == 8 for row in selection.selectedEngines)
        # A later startup changes eligibility without discarding the remembered identity.
        # noinspection PyProtectedMember
        state._start_stop = TMCC2EngineCommandEnum.START_UP_IMMEDIATE
        selection.applyTrainStateChanges(frozenset({StateChange(CommandScope.ENGINE, 8)}))
        startup_read = pending.start()
        pending.returned(app, startup_read)
        pending.deliver(startup_read)
        assert startup_read is not renamed and pending.receipts.delivered(startup_read)
        assert any(row["tmccId"] == 8 for row in selection.selectedEngines)
        assert (
            next(row for row in selection.selectedEngines if row["tmccId"] == 8)["roadName"]
            == "Renamed while shut down"
        )
        assert (cab.scope, cab.tmccId) == ("ENGINE", 1)
    finally:
        pending.close(app)
