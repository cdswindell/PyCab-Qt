"""Polling and independent subscriptions use one immutable committed selection."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError
from threading import Barrier
from unittest.mock import Mock

import pytest

from pytrain.protocol.constants import CommandScope
from pytrain_ui import CabSelection, CabSelectionMonitor


def test_polling_snapshot_is_atomic_immutable_and_retained_after_later_changes():
    monitor = CabSelectionMonitor()
    assert monitor.current == CabSelection()
    monitor.report_selection("ENGINE", 37)
    first = monitor.current
    monitor.report_selection("TRAIN", 37)
    assert first == CabSelection(CommandScope.ENGINE, 37, 1)
    assert monitor.current == CabSelection(CommandScope.TRAIN, 37, 2)
    assert (monitor.scope, monitor.tmcc_id) == (CommandScope.TRAIN, 37)
    with pytest.raises(FrozenInstanceError):
        setattr(first, "tmcc_id", 99)


def test_multiple_subscriptions_and_duplicate_callables_unsubscribe_independently():
    monitor = CabSelectionMonitor()
    seen = []
    stop_one = monitor.subscribe(seen.append)
    stop_two = monitor.subscribe(seen.append)
    monitor.report_selection("ENGINE", 37)
    assert seen == [monitor.current, monitor.current]
    stop_one()
    stop_one()
    monitor.report_selection("TRAIN", 8)
    assert len(seen) == 3
    assert seen[-1] == monitor.current
    stop_two()
    monitor.report_selection("SWITCH", 4)
    assert len(seen) == 3
    assert monitor.current.scope is CommandScope.SWITCH


def test_callbacks_can_poll_and_unsubscribe_themselves_without_deadlocking():
    monitor = CabSelectionMonitor()
    seen = []

    def changed(selection):
        assert monitor.current is selection
        seen.append(selection)
        stop()

    stop = monitor.subscribe(changed)
    monitor.report_selection("ENGINE", 37)
    monitor.report_selection("ENGINE", 38)
    assert seen == [CabSelection(CommandScope.ENGINE, 37, 1)]


def test_initial_selection_is_delivered_but_identical_updates_are_suppressed():
    monitor = CabSelectionMonitor()
    callback = Mock()
    monitor.subscribe(callback)
    callback.assert_not_called()
    monitor.report_selection("ENGINE", 0)
    monitor.report_selection("ENGINE", 0)
    callback.assert_called_once_with(CabSelection(CommandScope.ENGINE, None, 1))
    monitor.report_selection("TRAIN", 0)
    assert callback.call_count == 2


def test_failed_callback_is_logged_and_does_not_stop_other_subscribers(caplog):
    monitor = CabSelectionMonitor()
    monitor.subscribe(Mock(side_effect=ValueError("broken callback")))
    healthy = Mock()
    monitor.subscribe(healthy)
    monitor.report_selection("TRAIN", 8)
    healthy.assert_called_once_with(monitor.current)
    assert "broken callback" in caplog.text


@pytest.mark.parametrize("cancellation", [KeyboardInterrupt, SystemExit])
def test_callback_cancellation_propagates(cancellation):
    monitor = CabSelectionMonitor()
    monitor.subscribe(Mock(side_effect=cancellation))
    with pytest.raises(cancellation):
        monitor.report_selection("ENGINE", 37)


def test_non_callable_is_rejected_at_subscription_time():
    with pytest.raises(TypeError, match="callable"):
        CabSelectionMonitor().subscribe(None)


def test_worker_reads_new_snapshot_without_losing_an_earlier_notification():
    monitor = CabSelectionMonitor()
    ready = Barrier(2)

    def worker():
        ready.wait(timeout=5)
        return monitor.wait_for_selection_change(0, timeout=5)

    with ThreadPoolExecutor(max_workers=1) as executor:
        result = executor.submit(worker)
        ready.wait(timeout=5)
        monitor.report_selection("TRAIN", 502)
        assert result.result(timeout=5) is monitor.current
    assert monitor.wait_for_selection_change(0, timeout=0) is monitor.current
    assert monitor.wait_for_selection_change(monitor.current.revision, timeout=0) is None


def test_shutdown_wakes_worker_releases_callbacks_and_supports_a_new_session():
    monitor = CabSelectionMonitor()
    callback = Mock()
    monitor.subscribe(callback)
    monitor.report_selection("ENGINE", 37)
    # Exercise lifecycle ownership without constructing a GUI or network runtime.
    # noinspection PyProtectedMember
    monitor._finish_session()
    assert monitor.current == CabSelection(revision=1)
    assert monitor.wait_for_selection_change(0, timeout=0) is None
    with pytest.raises(RuntimeError, match="closed"):
        monitor.subscribe(callback)
    # noinspection PyProtectedMember
    monitor._begin_session()
    monitor.report_selection("TRAIN", 8)
    callback.assert_called_once_with(CabSelection(CommandScope.ENGINE, 37, 1))
    assert monitor.current == CabSelection(CommandScope.TRAIN, 8, 2)
