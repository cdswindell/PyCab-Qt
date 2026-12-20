#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Whole-thread retirement and cleanup exception ordering are source-bound."""

from threading import Event
from unittest.mock import Mock

# Test dependencies are declared separately in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest

from tests.ui.worker_return_receipts import CallReturnReceipt, WorkerReturns, observe_call_return, release_and_return


def test_inner_completion_does_not_acknowledge_whole_worker_return():
    inner, release = Event(), Event()
    workers = WorkerReturns()

    def work():
        inner.set()
        assert release.wait(1), "The test must release its owned worker"

    workers.submit(work)
    try:
        assert inner.wait(1)
        with pytest.raises(AssertionError, match="whole worker has not returned"):
            workers.returned(timeout=0)
    finally:
        release_and_return(release, workers)
    workers.returned(timeout=0)


@pytest.mark.parametrize("primary", [ValueError("body"), KeyboardInterrupt(), SystemExit(2)])
@pytest.mark.parametrize("cleanup", [ValueError("cleanup"), KeyboardInterrupt(), SystemExit(3)])
def test_cleanup_keeps_active_cancellation_or_prefers_cleanup_cancellation(primary, cleanup):
    release = Mock()
    workers = Mock(returned=Mock(side_effect=cleanup))
    expected = (
        primary
        if isinstance(primary, (KeyboardInterrupt, SystemExit))
        or not isinstance(cleanup, (KeyboardInterrupt, SystemExit))
        else cleanup
    )
    with pytest.raises(type(expected)) as caught:
        try:
            Mock(side_effect=primary)()
        finally:
            release_and_return(release, workers)
    assert caught.value is expected
    release.set.assert_called_once_with()
    workers.returned.assert_called_once_with()


def test_release_failure_still_attempts_worker_return():
    failure = ValueError("release")
    release = Mock(set=Mock(side_effect=failure))
    workers = Mock()
    with pytest.raises(ValueError) as caught:
        release_and_return(release, workers)
    assert caught.value is failure
    workers.returned.assert_called_once_with()


def test_causal_guard_rejects_owner_wait_without_using_a_latency_threshold():
    from tests.ui.worker_return_receipts import owner_waits_forbidden

    held = Event()
    with owner_waits_forbidden(events=(held,)), pytest.raises(AssertionError, match="must not wait"):
        held.wait(1)


def test_transaction_receipt_requires_actual_post_return_release_and_owner_retirement():
    from PySide6.QtCore import QCoreApplication

    from pytrain_ui.qt.background_tasks import BackgroundTasks
    from tests.ui.worker_return_receipts import TaskResultReceipt

    app = QCoreApplication.instance() or QCoreApplication([])
    entered, release = Event(), Event()
    tasks = BackgroundTasks()
    completed = Mock()

    def work():
        entered.set()
        assert release.wait(2)
        return "selected"

    tasks.submit(work, completed)
    assert entered.wait(1)
    receipt = TaskResultReceipt(tasks)
    assert tasks.thread() == app.thread()
    try:
        assert not receipt.retired()
        # Removing a token alone is not proof that the selected work returned.
        token = receipt.tokens[0]
        job = tasks._jobs.pop(token)
        assert not receipt.retired()
        tasks._jobs[token] = job
        release.set()
        receipt.deliver(timeout=2)
        assert receipt.retired()
        completed.assert_called_once_with("selected", None)
    finally:
        release.set()
        tasks.close()
        receipt.restore()
        tasks._worker.join(1)
        assert not tasks._worker.is_alive()


@pytest.mark.parametrize("cancellation", [KeyboardInterrupt(), SystemExit(8)])
def test_haptic_retirement_attempts_reader_after_writer_cancellation(cancellation):
    from types import SimpleNamespace

    from tests.ui.worker_return_receipts import retire_haptic_output

    writer = Mock(join=Mock(side_effect=cancellation))
    reader = Mock(is_alive=Mock(return_value=False))
    output = SimpleNamespace(close=Mock(), _thread=writer, _reader=reader)
    with pytest.raises(type(cancellation)) as caught:
        try:
            Mock(side_effect=ValueError("body"))()
        finally:
            retire_haptic_output(output)
    assert caught.value is cancellation
    output.close.assert_called_once_with()
    reader.join.assert_called_once_with(1)


def test_transaction_retirement_rejects_other_tokens_and_unreleased_results_and_preserves_foreign_queue():
    from queue import Queue
    from types import SimpleNamespace

    from tests.ui.worker_return_receipts import TaskResultReceipt

    tasks = SimpleNamespace(_jobs={7: object()}, _state=SimpleNamespace(results=Queue()))
    receipt = TaskResultReceipt(tasks)
    other, current = Event(), Event()
    other.set()
    tasks._state.results.put((8, None, None, other))
    tasks._jobs.clear()
    assert not receipt.retired(), "A foreign result cannot retire the selected token"
    with pytest.raises(AssertionError, match="selected result was not queued"):
        receipt.deliver(timeout=0)
    tasks._state.results.put((7, None, None, current))
    assert not receipt.retired(), "Queue insertion precedes the actual worker reference-release fence"
    with pytest.raises(AssertionError, match="references were not released"):
        receipt.deliver(timeout=0)
    current.set()
    assert receipt.retired()
    foreign = Queue()
    tasks._state.results = foreign
    receipt.restore()
    assert tasks._state.results is foreign


def test_selected_nonblocking_probes_and_unrelated_thread_start_are_not_forbidden():
    from threading import Thread

    from tests.ui.worker_return_receipts import owner_waits_forbidden

    held, release, unrelated_done = Event(), Event(), Event()
    selected = Thread(target=lambda: release.wait(1))
    selected.start()
    try:
        with owner_waits_forbidden(events=(held,), workers=(selected,)):
            assert not held.wait(0)
            held.set()
            assert held.wait(1)
            selected.join(0)
            unrelated = Thread(target=unrelated_done.set)
            unrelated.start()
            unrelated.join(1)
            assert not unrelated.is_alive() and unrelated_done.is_set()
            with pytest.raises(AssertionError, match="must not join"):
                selected.join(1)
    finally:
        release.set()
        selected.join(1)
        assert not selected.is_alive()


def test_fast_submission_is_observed_before_the_actual_worker_can_publish():
    from PySide6.QtCore import QCoreApplication
    from pytrain_ui.qt.background_tasks import BackgroundTasks
    from tests.ui.worker_return_receipts import TaskResultReceipt, cleanup_owned

    application = QCoreApplication.instance() or QCoreApplication([])
    tasks = BackgroundTasks()
    assert tasks.thread() == application.thread()
    completed = Mock()
    receipt = TaskResultReceipt(tasks, submit=lambda: tasks.submit(lambda: "fast result", completed))
    try:
        receipt.deliver(timeout=2)
        completed.assert_called_once_with("fast result", None)
        assert receipt.retired()
    finally:
        cleanup_owned(tasks.close, lambda: receipt.close(timeout=2))


def test_noop_submission_is_rejected_and_the_original_result_queue_is_restored():
    from queue import Queue
    from types import SimpleNamespace
    from tests.ui.worker_return_receipts import TaskResultReceipt

    original = Queue()
    tasks = SimpleNamespace(_jobs={}, _state=SimpleNamespace(results=original))
    with pytest.raises(AssertionError, match="did not submit a selected transaction"):
        TaskResultReceipt(tasks, submit=lambda: None)
    assert tasks._state.results is original


@pytest.mark.parametrize("error", [ValueError("submission"), KeyboardInterrupt(), SystemExit(3)])
def test_submission_failure_preserves_identity_and_restores_the_original_queue(error):
    from queue import Queue
    from types import SimpleNamespace
    from tests.ui.worker_return_receipts import TaskResultReceipt

    original = Queue()
    tasks = SimpleNamespace(_jobs={}, _state=SimpleNamespace(results=original))
    with pytest.raises(type(error)) as caught:
        TaskResultReceipt(tasks, submit=Mock(side_effect=error))
    assert caught.value is error
    assert tasks._state.results is original


def test_owner_callback_followup_uses_the_same_real_queue_and_restores_nested_observers():
    from PySide6.QtCore import QCoreApplication
    from pytrain_ui.qt.background_tasks import BackgroundTasks
    from tests.ui.worker_return_receipts import TransactionCalls, cleanup_owned

    application = QCoreApplication.instance() or QCoreApplication([])
    tasks = BackgroundTasks()
    assert tasks.thread() == application.thread()
    original = tasks._state.results
    calls = TransactionCalls(tasks)
    results = []

    def followup(value, error):
        assert error is None and value == "first"
        results.append(value)
        calls.submit(lambda: "second", lambda next_value, next_error: results.append((next_value, next_error)))

    try:
        calls.submit(lambda: "first", followup)
        calls.deliver(timeout=2)
        assert results == ["first", ("second", None)]
        assert len(calls.receipts) == 2 and all(receipt.retired() for receipt in calls.receipts)
        assert tasks._state.results is original
    finally:
        cleanup_owned(tasks.close, calls.restore)
        tasks._worker.join(1)
        assert not tasks._worker.is_alive()


def test_early_target_observation_cannot_acknowledge_the_selected_call_return():
    receipt = CallReturnReceipt()
    workers = WorkerReturns()
    target_seen, release = Event(), Event()
    previous_ramp, selected_ramp = object(), object()
    ramps = [previous_ramp]

    def admit():
        target_seen.set()
        assert release.wait(1), "The test must release its selected admission"
        ramps.append(selected_ramp)
        return selected_ramp

    workers.submit(lambda: receipt.call(admit))
    try:
        assert target_seen.wait(1)
        assert ramps[-1] is previous_ramp
        assert receipt.entered.is_set() and not receipt.returned.is_set()
        with pytest.raises(AssertionError, match="selected whole call has not returned"):
            receipt.result(timeout=0)
    finally:
        release_and_return(release, workers)
    assert receipt.result(timeout=0) is selected_ramp
    assert ramps[-1] is selected_ramp


@pytest.mark.parametrize("error", [ValueError("admission"), KeyboardInterrupt(), SystemExit(2)])
def test_call_return_receipt_preserves_the_exact_error_or_cancellation(error):
    receipt = CallReturnReceipt()
    work = Mock(side_effect=error)
    with pytest.raises(type(error)) as original:
        receipt.call(work)
    assert original.value is error
    assert receipt.entered.is_set() and receipt.returned.is_set()
    with pytest.raises(type(error)) as observed:
        receipt.result(timeout=0)
    assert observed.value is error
    work.assert_called_once_with()


@pytest.mark.parametrize("keys", [(17, 17), (3,), (17, 3)], ids=["repeated", "unexpected", "selected-then-unexpected"])
def test_call_observer_forwards_every_original_call_and_keeps_the_selected_return(keys):
    receipt = CallReturnReceipt()
    values = [object() for _ in keys]
    original = Mock(side_effect=values)
    returned = [observe_call_return({17: receipt}, key, original) for key in keys]
    assert returned == values
    assert original.call_count == len(keys)
    if 17 in keys:
        assert receipt.result(timeout=0) is values[keys.index(17)]
    else:
        assert not receipt.entered.is_set() and not receipt.returned.is_set()
        with pytest.raises(AssertionError, match="selected whole call has not returned"):
            receipt.result(timeout=0)
