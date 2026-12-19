#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Whole-current snapshot completion excludes prior and component-only receipts."""

from threading import Event

# Test dependencies are declared separately in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest

from tests.ui.native_deck_support import run_native_program
from tests.ui.snapshot_read_receipts import SnapshotReadReceipts


def test_prior_or_wrong_publication_cannot_acknowledge_the_current_request():
    pending = []
    values = [object(), object()]
    receipts = SnapshotReadReceipts(lambda: values.pop(0), pending.append, Event())
    receipts.submit(lambda: receipts.published(receipts.read()))
    receipts.run_inline(pending.pop(0))
    prior = receipts.requests[0]
    assert receipts.worker_complete(prior) and receipts.delivered(prior)
    assert receipts.worker_returned(prior)
    receipts.submit(receipts.read)
    selected = receipts.requests[1]
    assert selected is not prior and not receipts.worker_complete(selected)
    receipts.run_inline(pending.pop(0))
    assert receipts.worker_complete(selected) and not receipts.delivered(selected)
    assert receipts.worker_returned(selected)
    receipts.published(object())
    assert not receipts.delivered(selected)
    receipts.published(selected.result)
    assert receipts.delivered(selected) and receipts.current is None


@pytest.mark.parametrize("phase", ["read", "submit", "worker"])
def test_observed_failure_is_rethrown_and_cannot_be_a_completion(phase):
    failure = ValueError("controlled snapshot failure")

    def fail(*_args):
        raise failure

    pending = []
    receipts = SnapshotReadReceipts(
        fail if phase == "read" else object, fail if phase == "submit" else pending.append, Event()
    )

    def work():
        receipts.read()
        if phase == "worker":
            fail()

    with pytest.raises(ValueError) as caught:
        receipts.submit(work)
        pending.pop(0)()
    assert caught.value is failure and receipts.current is None
    with pytest.raises(AssertionError, match="Observed snapshot request failed: ValueError"):
        receipts.worker_complete(receipts.requests[0])


# Public Qt/PyTrain names keep their framework spelling inside the native probe.
# noinspection SpellCheckingInspection
WHOLE_REQUEST_CHILD = r"""
import sys
from threading import Event, Thread, get_ident
from types import SimpleNamespace
from unittest.mock import patch
from PySide6.QtCore import QCoreApplication, QEvent
from shiboken6 import isValid
from pytrain.db.component_state import ComponentStateDict
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.protocol.constants import CommandScope
from pytrain.pdi.pdi_req import PdiReq
from pytrain_ui.qt import accessory_snapshot as reads
from pytrain_ui.qt.snapshot_loader import SnapshotLoader
from tests.ui.snapshot_read_receipts import SnapshotReadReceipts
app=QCoreApplication([])
main_thread=get_ident()
mode=sys.argv[1]
states=ComponentStateDict(CommandScope.ACC)
state=states[25]
state.update(PdiReq.from_bytes(bytes.fromhex('d1461903190000000202020303010100000000000000000077df')))
store=SimpleNamespace(get_all=lambda scope:list(states.values()) if scope==CommandScope.ACC else [])
original_detach=reads.detached_state
last_entered,last_release=Event(),Event()
last_release.set()
held,release=Event(),Event()
closed_at=[]
def start_scheduled_read():
    assert loader._timer.isActive(), 'The selected refresh did not schedule its actual timer'
    loader._timer.stop()
    loader._timer.timeout.emit()
def detached(value):
    request=receipts.current
    if value is state: request.component_entered.set()
    result=original_detach(value)
    if value is state: request.component_finished.set()
    return result
def occupants(**_kwargs):
    if not last_release.is_set():
        last_entered.set()
        assert last_release.wait(3)
    return []
with patch.object(ComponentStateStore,'get',return_value=store), \
     patch.object(reads,'detached_state',detached), patch.object(reads,'occupants',occupants):
    loader=SnapshotLoader(reads.AccessoryStateSnapshot,app,publish_intermediate=True)
    receipts=SnapshotReadReceipts(loader._read,loader._submit,loader._closed)
    loader._read,loader._submit=receipts.read,receipts.submit
    def published(snapshot):
        assert get_ident()==main_thread
        receipts.published(snapshot)
    loader.ready.connect(published)
    holder=None
    try:
        loader.refresh()
        start_scheduled_read()
        assert len(receipts.requests)==1
        receipts.wait_returned((receipts.requests[0],),timeout=3)
        QCoreApplication.sendPostedEvents(loader,QEvent.MetaCall)
        assert len(receipts.requests)==1 and receipts.worker_returned(receipts.requests[0]) and receipts.delivered(receipts.requests[0])
        prior=receipts.requests[0]
        def hold():
            with state.synchronizer:
                held.set()
                assert release.wait(3)
        holder=Thread(target=hold,daemon=True)
        holder.start()
        assert held.wait(1)
        last_release.clear()
        checkpoint=len(receipts.requests)
        loader.refresh()
        start_scheduled_read()
        assert len(receipts.requests)==checkpoint+1
        assert receipts.requests[-1].component_entered.wait(3)
        assert len(receipts.requests)==checkpoint+1 and receipts.requests[-1].component_entered.is_set()
        selected=receipts.requests[-1]
        assert selected is not prior and receipts.worker_complete(prior) and receipts.delivered(prior)
        assert not selected.component_finished.is_set() and not receipts.worker_complete(selected)
        release.set()
        assert last_entered.wait(3)
        assert last_entered.is_set()
        assert selected.component_finished.is_set()
        assert not selected.read_finished.is_set() and not receipts.worker_complete(selected)
        assert not receipts.delivered(selected)
        if mode=='closed':
            # A real close returns while the selected constructor is still held.
            loader.close()
            closed_at.append(get_ident())
            assert loader._closed.is_set() and not receipts.worker_complete(selected)
        last_release.set()
        receipts.wait_returned((selected,),timeout=3)
        assert receipts.worker_returned(selected)
        # Drain only this loader's already-posted completion calls, after the
        # selected worker returned; no global/unrelated-job quiescence is used.
        QCoreApplication.sendPostedEvents(loader,QEvent.MetaCall)
        if mode=='closed':
            assert closed_at==[main_thread]
            receipts.assert_discarded(selected)
            assert not receipts.delivered(selected)
        else:
            assert receipts.delivered(selected)
            assert not loader._pending and not loader._timer.isActive()
        print('WHOLE_CURRENT_SNAPSHOT_OK',mode,flush=True)
    finally:
        release.set();last_release.set()
        if holder is not None:
            holder.join(1)
            assert not holder.is_alive(), "The controlled state-lock holder must return"
        loader.close()
        receipts.wait_returned(receipts.requests,timeout=3)
        assert all(receipts.worker_returned(request) for request in receipts.requests)
        destroyed=[]
        loader.destroyed.connect(lambda:destroyed.append(get_ident()))
        loader.deleteLater()
        QCoreApplication.sendPostedEvents(loader,QEvent.DeferredDelete)
        assert destroyed==[main_thread] and not isValid(loader)
"""


@pytest.mark.qt_gui
@pytest.mark.parametrize("mode", ["open", "closed"])
def test_real_snapshot_whole_request_requires_exact_delivery_or_closed_discard(mode):
    result = run_native_program(WHOLE_REQUEST_CHILD, arguments=(mode,), timeout=12)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "WHOLE_CURRENT_SNAPSHOT_OK" in result.stdout


def test_synchronous_submitter_cannot_acknowledge_return_from_its_inner_finally():
    before_return = []

    def submit(work):
        work()
        before_return.append(receipts.worker_returned(receipts.requests[0]))

    receipts = SnapshotReadReceipts(object, submit, Event())
    receipts.submit(receipts.read)
    assert before_return == [False]
    assert receipts.worker_returned(receipts.requests[0])


def test_unobserved_manual_call_is_not_mistaken_for_a_returned_inline_executor():
    pending = []
    receipts = SnapshotReadReceipts(object, pending.append, Event())
    receipts.submit(receipts.read)
    pending.pop(0)()
    assert receipts.worker_complete(receipts.requests[0])
    assert not receipts.worker_returned(receipts.requests[0])
    receipts.submit(receipts.read)
    receipts.run_inline(pending.pop(0))
    assert receipts.worker_returned(receipts.requests[1])


@pytest.mark.parametrize("executor_kind", ["thread", "future"])
def test_whole_thread_or_future_return_excludes_its_completed_inner_body(executor_kind):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Thread

    after_body, release = Event(), Event()
    threads, futures = [], []
    executor = ThreadPoolExecutor(max_workers=1) if executor_kind == "future" else None

    def submit(work):
        def target():
            work()
            after_body.set()
            assert release.wait(2), "The selected outer executor must be explicitly released"

        if executor is not None:
            future = executor.submit(target)
            futures.append(future)
            return future
        submitted_worker = Thread(target=target)
        threads.append(submitted_worker)
        submitted_worker.start()
        return None

    receipts = SnapshotReadReceipts(object, submit, Event())
    receipts.submit(receipts.read)
    try:
        assert after_body.wait(1)
        selected = receipts.requests[0]
        assert receipts.worker_complete(selected)
        assert not receipts.worker_returned(selected)
        with pytest.raises(AssertionError, match="whole submitted call did not return"):
            receipts.wait_returned((selected,), timeout=0)
        release.set()
        receipts.wait_returned((selected,), timeout=1)
        if executor is not None:
            futures[0].result(timeout=1)
            assert selected.worker_thread is not None
            assert selected.worker_thread.is_alive(), "The executor thread remains reusable after this job"
            assert receipts.worker_returned(selected), "Future return must not require pool-thread exit"
    finally:
        release.set()
        if executor is not None:
            executor.shutdown(wait=False)
            # Retain and reap the real pool workers without an unbounded shutdown join.
            # noinspection PyProtectedMember
            threads.extend(executor._threads)
        for owned_worker in threads:
            owned_worker.join(1)
            assert not owned_worker.is_alive()
    assert receipts.worker_returned(receipts.requests[0])
    assert all(future.done() for future in futures)


def test_inline_executor_rejects_a_foreign_or_replayed_job():
    pending = []
    receipts = SnapshotReadReceipts(object, pending.append, Event())
    with pytest.raises(AssertionError, match="belong"):
        receipts.run_inline(lambda: None)
    receipts.submit(receipts.read)
    work = pending.pop(0)
    receipts.run_inline(work)
    with pytest.raises(AssertionError, match="already started"):
        receipts.run_inline(work)


def test_failed_inline_work_retires_its_lifetime_without_becoming_successful_data():
    from unittest.mock import Mock

    failure = OSError("selected read failed")
    pending = []
    receipts = SnapshotReadReceipts(Mock(side_effect=failure), pending.append, Event())
    receipts.submit(receipts.read)
    with pytest.raises(OSError) as caught:
        receipts.run_inline(pending.pop(0))
    assert caught.value is failure
    assert receipts.worker_returned(receipts.requests[0])
    with pytest.raises(AssertionError, match="Observed snapshot request failed: OSError"):
        receipts.worker_complete(receipts.requests[0])


@pytest.mark.parametrize("cancelled", [False, True])
def test_completed_or_cancelled_noop_future_does_not_prove_selected_call_return(cancelled):
    from concurrent.futures import Future

    future = Future()
    if cancelled:
        assert future.cancel()
    else:
        future.set_result(None)
    receipts = SnapshotReadReceipts(object, lambda _work: future, Event())
    receipts.submit(receipts.read)
    assert not receipts.worker_returned(receipts.requests[0])
    assert not receipts.worker_complete(receipts.requests[0])
    with pytest.raises(AssertionError, match="selected body did not finish"):
        receipts.wait_returned(receipts.requests, timeout=0)


# Exercise the real scheduler and queued apply seam, without manufacturing results.
# noinspection PyProtectedMember
@pytest.mark.parametrize("fault", ["missing-timer", "missing-apply", None])
def test_capture_sequence_rejects_missing_schedule_or_owner_application(monkeypatch, fault):
    from unittest.mock import Mock
    from PySide6.QtCore import QCoreApplication, QEvent
    from pytrain_ui.qt.snapshot_loader import SnapshotLoader

    application = QCoreApplication.instance() or QCoreApplication([])
    value = object()
    loader = SnapshotLoader(lambda: value, submit=lambda work: work())
    receipts = SnapshotReadReceipts(loader._read, loader._submit, loader._closed)
    loader._read, loader._submit = receipts.read, receipts.submit
    loader.ready.connect(receipts.published)
    if fault == "missing-timer":
        # Replace the real runtime-owned callback at this deliberate test seam.
        # noinspection PyUnresolvedReferences
        monkeypatch.setattr(loader._timer, "start", Mock())
    if fault == "missing-apply":
        assert loader._completed.disconnect(loader._apply) is not False
    loader.refresh()
    try:
        if fault is None:
            receipts.settle(loader)
            assert len(receipts.requests) == 1
            assert receipts.requests[0].result is value
            assert receipts.delivered(receipts.requests[0])
        else:
            with pytest.raises(AssertionError):
                receipts.settle(loader)
            assert not receipts.publications
    finally:
        loader.close()
        QCoreApplication.sendPostedEvents(loader, QEvent.Type.MetaCall)
        assert application is QCoreApplication.instance()
