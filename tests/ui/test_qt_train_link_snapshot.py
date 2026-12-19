#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Train Link membership capture is coalesced, target-stable, and nonblocking."""

from threading import Event, Thread, get_ident
from unittest.mock import Mock

# Test dependencies are declared separately in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QCoreApplication, QEvent

from pytrain.db.component_state import ComponentStateDict
from pytrain.db.components import ConsistComponent
from pytrain.db.state_changes import StateChange
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt import train_link_controller as module
from pytrain_ui.qt.train_link_controller import TrainLinkController
from tests.ui.snapshot_read_receipts import SnapshotReadReceipts
from tests.ui.sender_queue_receipts import ExplicitReleaseGate
from tests.ui.worker_return_receipts import cleanup_owned
from tests.ui.test_qt_record_transactions import records as records
from tests.ui.test_qt_train_links import TrainCab


@pytest.fixture
def membership(records):
    app, states = records
    states[CommandScope.TRAIN] = ComponentStateDict(CommandScope.TRAIN)
    for address, member in ((41, 8), (42, 9)):
        train = states[CommandScope.TRAIN][address]
        train.initialize(CommandScope.TRAIN, address)
        train.comp_data.consist_comps = [ConsistComponent(member, 10)]
    cab = TrainCab()
    controller = TrainLinkController(cab, background_refresh=True)
    yield app, states, cab, controller
    controller.close()


# Observe the actual selected loader; desired roster content is asserted afterward.
# noinspection PyProtectedMember
@pytest.fixture
def membership_reads(membership, monkeypatch):
    app, _states, _cab, controller = membership
    loader = controller._loader
    assert loader is not None
    reads = SnapshotReadReceipts(loader._read, loader._submit, loader._closed)
    # Replace the real runtime-owned callback at this deliberate test seam.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(loader, "_read", reads.read)
    # Replace the real runtime-owned callback at this deliberate test seam.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(loader, "_submit", reads.submit)
    loader.ready.connect(reads.published)
    try:
        yield reads
    finally:

        def returned():
            reads.wait_returned(reads.requests, timeout=2)
            QCoreApplication.sendPostedEvents(None, QEvent.Type.MetaCall)

        def disconnect():
            assert loader.ready.disconnect(reads.published) is not False

        cleanup_owned(controller.close, returned, disconnect)


# The captured current target/result is independent of expected tile text or counts.
# noinspection PyProtectedMember
def settled_membership(_app, controller, reads, checkpoint):
    loader = controller._loader

    # Inspect the actual source ownership fields, independently of expected tile values.
    # noinspection PyProtectedMember
    def applied():
        if loader._pending or loader._dirty or loader._timer.isActive():
            return False
        return any(
            reads.worker_returned(request)
            and reads.worker_complete(request)
            and reads.delivered(request)
            and request.result[0] == controller._membership_target
            and request.result[2] == controller._member_ids
            and request.result[3] == controller._rows
            for request in reads.requests[checkpoint:]
        )

    reads.settle(loader, timeout=2)
    assert applied(), "The selected membership capture must be applied to its owner"


@pytest.mark.parametrize("locked_scope", [CommandScope.TRAIN, CommandScope.ENGINE])
@pytest.mark.parametrize("close_pending", [False, True])
def test_membership_refresh_keeps_input_and_close_free_during_state_lock(
    membership, membership_reads, monkeypatch, locked_scope, close_pending
):
    app, states, cab, controller = membership
    state = states[locked_scope][41 if locked_scope == CommandScope.TRAIN else 8]
    entered, held, release, finished = Event(), Event(), ExplicitReleaseGate(), Event()
    capture = module.detached_state
    threads = []
    owner = get_ident()

    def read(value):
        if value is state:
            entered.set()
            threads.append(get_ident())
        result = capture(value)
        if value is state:
            finished.set()
        return result

    def hold():
        with state.synchronizer:
            held.set()
            assert release.wait(3)

    monkeypatch.setitem(vars(module), "detached_state", read)
    holder = Thread(target=hold)
    holder.start()
    try:
        assert held.wait(1)
        assert [row["tmccId"] for row in controller.property("rows")] == [8]
        for _ in range(1000):
            controller.refresh()
        loader = controller._loader
        assert loader._timer.isActive()
        loader._timer.stop()
        loader._timer.timeout.emit()
        assert entered.wait(2)
        assert not finished.is_set()
        assert [row["tmccId"] for row in controller.property("rows")] == [8]
        if close_pending:
            controller.close()
            changed = Mock()
            controller.changed.connect(changed)
            release.set()
            assert finished.wait(2)
            assert membership_reads.requests
            request = membership_reads.requests[0]
            membership_reads.wait_returned((request,), timeout=2)
            QCoreApplication.sendPostedEvents(None, QEvent.Type.MetaCall)
            app.processEvents()
            membership_reads.assert_discarded(request)
            changed.assert_not_called()
        else:
            cab.select("TRAIN", 42)
            assert controller.property("rows") == []
            release.set()
            settled_membership(app, controller, membership_reads, 0)
            assert [row["tmccId"] for row in controller.property("rows")] == [9]
        assert threads and all(thread != owner for thread in threads)
        assert len(threads) <= 2
    finally:

        def retire_holder():
            holder.join(1)
            assert not holder.is_alive()

        def verify_gate():
            assert not release.expired, "The controlled state lock expired before explicit release"

        cleanup_owned(release.set, retire_holder, verify_gate)


def test_missing_train_notification_cannot_apply_rows_to_a_reentrant_new_target(membership, membership_reads):
    app, states, cab, controller = membership
    unavailable = Mock()
    controller.trainUnavailable.connect(unavailable)
    controller.trainUnavailable.connect(lambda _address: cab.select("TRAIN", 42))
    states[CommandScope.TRAIN].pop(41)
    controller.applyStateChanges(frozenset({StateChange(CommandScope.TRAIN, 41)}))
    settled_membership(app, controller, membership_reads, 0)
    assert [row["tmccId"] for row in controller.property("rows")] == [9]
    unavailable.assert_called_once_with(41)
    assert cab.tmccId == 42


def test_car_identity_and_deletion_are_applied_only_after_completed_worker_reads(membership, membership_reads):
    app, states, _cab, controller = membership
    state = states[CommandScope.ENGINE][8]
    # Model a completed Base identity update, including the reported fields.
    with state.synchronizer:
        vars(state)["_road_name"] = state.comp_data.road_name = "Changed diner"
        vars(state)["_road_number"] = state.comp_data.road_number = "0088"
    controller.applyStateChanges(frozenset({StateChange(CommandScope.ENGINE, 8)}))
    settled_membership(app, controller, membership_reads, 0)
    assert controller.property("rows")[0]["roadName"] == "Changed diner"
    assert controller.property("rows")[0]["roadNumber"] == "0088"
    checkpoint = len(membership_reads.requests)
    states[CommandScope.ENGINE].pop(8)
    controller.applyStateChanges(frozenset({StateChange(CommandScope.ENGINE, 8)}))
    settled_membership(app, controller, membership_reads, checkpoint)
    assert controller.property("rows") == []


def test_validated_car_deletion_removes_the_cached_tile_immediately(membership, membership_reads):
    app, states, _cab, controller = membership
    states[CommandScope.ENGINE].pop(8)
    controller.forgetClearedTarget("ENGINE", 8)
    assert controller.property("rows") == []
    settled_membership(app, controller, membership_reads, 0)
    app.processEvents()
    assert controller.property("rows") == []
