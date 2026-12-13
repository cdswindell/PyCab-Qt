"""Whole-current snapshot completion excludes prior and component-only receipts."""

from threading import Event

import pytest

from tests.ui.native_deck_support import run_native_program
from tests.ui.snapshot_read_receipts import SnapshotReadReceipts


def test_prior_or_wrong_publication_cannot_acknowledge_the_current_request():
    pending = []
    values = [object(), object()]
    receipts = SnapshotReadReceipts(lambda: values.pop(0), pending.append, Event())
    receipts.submit(lambda: receipts.published(receipts.read()))
    pending.pop(0)()
    prior = receipts.requests[0]
    assert receipts.worker_complete(prior) and receipts.delivered(prior)
    receipts.submit(receipts.read)
    selected = receipts.requests[1]
    assert selected is not prior and not receipts.worker_complete(selected)
    pending.pop(0)()
    assert receipts.worker_complete(selected) and not receipts.delivered(selected)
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
from time import monotonic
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
def wait(predicate):
    end=monotonic()+3
    while not predicate() and monotonic()<end:
        app.processEvents()
    assert predicate(), 'Controlled snapshot phase did not complete'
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
        wait(lambda:len(receipts.requests)==1 and receipts.worker_complete(receipts.requests[0])
             and receipts.delivered(receipts.requests[0]))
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
        wait(lambda:len(receipts.requests)==checkpoint+1 and receipts.requests[-1].component_entered.is_set())
        selected=receipts.requests[-1]
        assert selected is not prior and receipts.worker_complete(prior) and receipts.delivered(prior)
        assert not selected.component_finished.is_set() and not receipts.worker_complete(selected)
        release.set()
        wait(last_entered.is_set)
        assert selected.component_finished.is_set()
        assert not selected.read_finished.is_set() and not receipts.worker_complete(selected)
        assert not receipts.delivered(selected)
        if mode=='closed':
            # A real close returns while the selected constructor is still held.
            loader.close()
            closed_at.append(get_ident())
            assert loader._closed.is_set() and not receipts.worker_complete(selected)
        last_release.set()
        wait(lambda:receipts.worker_complete(selected))
        # Drain only this loader's already-posted completion calls, after the
        # selected worker returned; no global/unrelated-job quiescence is used.
        QCoreApplication.sendPostedEvents(loader,QEvent.MetaCall)
        if mode=='closed':
            assert closed_at==[main_thread]
            receipts.assert_discarded(selected)
            assert not receipts.delivered(selected)
        else:
            wait(lambda:receipts.delivered(selected))
            assert not loader._pending and not loader._timer.isActive()
        print('WHOLE_CURRENT_SNAPSHOT_OK',mode,flush=True)
    finally:
        release.set();last_release.set()
        if holder is not None:holder.join(1)
        loader.close()
        wait(lambda:all(request.worker_finished.is_set() for request in receipts.requests))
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
