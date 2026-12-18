#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Explicit callback delivery verifies snapshot ordering without elapsed-time checks."""

from unittest.mock import Mock

# This test-only dependency is declared in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest
from PySide6.QtCore import QCoreApplication, QObject, Signal
from PySide6.QtTest import QSignalSpy

from tests.ui.native_snapshot_steps import NativeSnapshotSteps, SnapshotStep


class Producer(QObject):
    delivered = Signal()


@pytest.fixture
def sequence_context():
    app = QCoreApplication.instance() or QCoreApplication([])
    owners = []
    yield app, owners
    for owner in owners:
        owner.close()


# Directly delivering the owned callbacks proves ordering without running a clock.
# noinspection PyProtectedMember
def test_snapshot_sequence_returns_before_resuming_and_rejects_stale_receipts(sequence_context):
    app, owners = sequence_context
    producer = Producer(app)
    events, failures = [], []
    ready = [False]
    step = SnapshotStep(lambda: ready[0], (producer.delivered,), request=lambda: events.append("requested"))

    def checks():
        events.append("entered")
        yield step
        events.append("resumed")

    runner = NativeSnapshotSteps(app, checks(), lambda: events.append("completed"), failures.append)
    owners.append(runner)
    runner._advance()
    assert events == ["entered", "requested"]
    runner._wake(SnapshotStep(lambda: True, ()))
    assert events == ["entered", "requested"]
    ready[0] = True
    runner._wake(step)
    assert events == ["entered", "requested"], "Receipt delivery must return before the next scenario step"
    runner._advance()
    assert events == ["entered", "requested", "resumed", "completed"] and not failures
    runner._wake(step)
    assert events == ["entered", "requested", "resumed", "completed"]


# The original three-second watchdog is delivered explicitly, never waited out.
# noinspection PyProtectedMember
def test_missing_snapshot_receipt_fails_and_disconnects_the_actual_producer(sequence_context):
    app, owners = sequence_context
    producer = Producer(app)
    completed, failed = Mock(), Mock()
    finalizers = []

    def checks():
        try:
            yield SnapshotStep(lambda: False, (producer.delivered,))
            pytest.fail("An unfinished producer must not resume the scenario")
        finally:
            finalizers.append("retired")

    runner = NativeSnapshotSteps(app, checks(), completed, failed)
    owners.append(runner)
    spy = QSignalSpy(runner.woken)
    runner._advance()
    assert runner._deadline.interval() == 3000
    runner._expired()
    completed.assert_not_called()
    failed.assert_called_once()
    assert isinstance(failed.call_args.args[0], AssertionError) and finalizers == ["retired"]
    producer.delivered.emit()
    assert spy.count() == 0, "The real producer connection must retire, not merely ignore its delivery"
    runner._expired()
    assert failed.call_count == 1


# Cancellation identity must survive observer retirement.
# noinspection PyProtectedMember
@pytest.mark.parametrize("failure", [ValueError("scenario"), KeyboardInterrupt(), SystemExit(7)])
def test_snapshot_sequence_preserves_scenario_failure_and_cancellation(sequence_context, failure):
    app, owners = sequence_context
    failed = Mock()

    def checks():
        Mock(side_effect=failure)()
        yield SnapshotStep(lambda: True, ())

    runner = NativeSnapshotSteps(app, checks(), pytest.fail, failed)
    owners.append(runner)
    if isinstance(failure, Exception):
        runner._advance()
        assert failed.call_args.args == (failure,)
    else:
        with pytest.raises(type(failure)) as caught:
            runner._advance()
        assert caught.value is failure
        failed.assert_not_called()
    assert not runner._advance_timer.isActive() and not runner._deadline.isActive()


# The completion callback runs after ownership has retired; its error remains primary.
# noinspection PyProtectedMember
def test_completion_callback_failure_is_not_replaced_by_a_retired_reporter(sequence_context):
    app, owners = sequence_context
    failure = ValueError("completion callback")
    failed = Mock()
    runner = NativeSnapshotSteps(app, (item for item in ()), Mock(side_effect=failure), failed)
    owners.append(runner)
    with pytest.raises(ValueError) as caught:
        runner._advance()
    assert caught.value is failure
    failed.assert_not_called()


# Queue the real loader completion before installing the sequence observation.
# noinspection PyProtectedMember
def test_already_queued_snapshot_completion_cannot_lose_its_owner_delivery(sequence_context):
    from PySide6.QtCore import QEvent
    from pytrain_ui.qt.snapshot_loader import SnapshotLoader
    from tests.ui.native_snapshot_steps import snapshot_idle

    app, owners = sequence_context
    value = object()
    loader = SnapshotLoader(lambda: value, app, submit=lambda work: work())
    loader._start()
    assert loader._pending
    resumed, failed = [], []

    def checks():
        yield snapshot_idle((loader,))
        resumed.append(True)

    runner = NativeSnapshotSteps(app, checks(), lambda: None, failed.append)
    owners.append(runner)
    runner._advance()
    assert not resumed and runner._current is not None
    QCoreApplication.sendPostedEvents(loader, QEvent.Type.MetaCall)
    QCoreApplication.sendPostedEvents(runner, QEvent.Type.MetaCall)
    assert runner._current is None, "Owner delivery must acknowledge a completion queued before registration"
    assert not resumed, "The observation must return before resuming scenario assertions"
    runner._advance()
    assert resumed == [True] and not failed
    loader.close()


# Retire every actual connection even when an earlier disconnect reports failure.
# noinspection PyProtectedMember
def test_connection_cleanup_continues_after_a_disconnect_failure(sequence_context, monkeypatch):
    app, owners = sequence_context
    producer = Producer(app)
    retired = []

    def checks():
        try:
            yield SnapshotStep(lambda: False, (producer.delivered, producer.delivered))
        finally:
            retired.append(True)

    runner = NativeSnapshotSteps(app, checks(), lambda: None, lambda _error: None)
    owners.append(runner)
    runner._advance()
    original = QObject.disconnect
    connections = list(runner._connections)
    calls = []

    def disconnect(connection):
        calls.append(connection)
        if connection is connections[0]:
            raise ValueError("selected disconnect failed")
        return original(connection)

    monkeypatch.setattr(QObject, "disconnect", disconnect)
    try:
        with pytest.raises(ValueError, match="selected disconnect failed"):
            runner.close()
        assert calls == connections and retired == [True]
        assert not runner._deadline.isActive() and not runner._advance_timer.isActive()
    finally:
        original(connections[0])
