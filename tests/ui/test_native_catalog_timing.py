#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Automatic snapshot admission rejects old, held, unapplied and dirty reads."""

from threading import RLock
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tests.ui.native_catalog_timing import NativeCatalogReads, applied_catalog
from tests.ui.native_deck_timing import finish_throttle_delivery


# These source-bound controls populate the actual observer's private application collaborator.
# noinspection PyProtectedMember
@pytest.mark.parametrize("fault", ["old", "held", "undelivered", "unapplied", "dirty", "pending", "timer"])
def test_current_catalog_requires_post_mutation_whole_return_publication_and_application(fault):
    result = object()
    owner = Mock()
    owner._read_snapshot = object() if fault == "unapplied" else result
    request = SimpleNamespace(result=result)
    reads = SimpleNamespace(
        requests=[request],
        worker_returned=lambda _: fault != "held",
        delivered=lambda _: fault != "undelivered",
        worker_complete=lambda _: True,
    )
    loader = SimpleNamespace(
        _pending=fault == "pending", _dirty=fault == "dirty", _timer=SimpleNamespace(isActive=lambda: fault == "timer")
    )
    observer = object.__new__(NativeCatalogReads)
    observer.records = {owner: (loader, reads)}
    observer._applied = applied_catalog
    assert not observer.current(owner, 1 if fault == "old" else 0)


# The control constructs the actual observer state without starting a worker.
# noinspection PyProtectedMember
def test_exact_current_automatic_publication_is_accepted():
    result = object()
    owner = Mock()
    owner._read_snapshot = result
    request = SimpleNamespace(result=result)
    reads = SimpleNamespace(
        requests=[request], worker_returned=lambda _: True, delivered=lambda _: True, worker_complete=lambda _: True
    )
    loader = SimpleNamespace(_pending=False, _dirty=False, _timer=SimpleNamespace(isActive=lambda: False))
    observer = object.__new__(NativeCatalogReads)
    observer.records = {owner: (loader, reads)}
    observer._applied = applied_catalog
    assert observer.current(owner, 0)


def test_catalog_full_payload_cannot_admit_stale_operating_data():
    owner = SimpleNamespace(engines=[{"tmccId": 1}], trains=[], typeFilters=[], operatingStates={"ENGINE:1": 20})
    assert not applied_catalog(owner, (owner.engines, [], [], {"ENGINE:1": 19}))
    assert applied_catalog(owner, (owner.engines, [], [], {"ENGINE:1": 20}))


@pytest.mark.parametrize("map_name", ["_throttles", "_inflight_throttles"])
def test_canceled_throttle_flag_cannot_claim_actual_send_retirement(monkeypatch, map_name):
    from tests.ui import native_deck_support

    key = (object(), 8)
    sender = SimpleNamespace(_lock=RLock(), _throttles={}, _inflight_throttles={}, throttle_pending=lambda *_: False)
    getattr(sender, map_name)[key] = object()

    def assert_current(predicate, _message):
        assert predicate(), "The actual send still owns its queue/finally receipt"

    monkeypatch.setattr(native_deck_support, "wait_until", assert_current)
    with pytest.raises(AssertionError):
        finish_throttle_delivery(sender, *key)
    getattr(sender, map_name).clear()
    finish_throttle_delivery(sender, *key)


@pytest.mark.parametrize("scope,address", [("OTHER", 8), ("ENGINE", 9)])
def test_unrelated_invalidation_cannot_acknowledge_selected_mutation(scope, address):
    owner = Mock()
    observer = object.__new__(NativeCatalogReads)
    observer.pending = {owner: {"scope": "ENGINE", "address": 8, "checkpoint": 0, "applied": False}}
    observer.records = {owner: (None, SimpleNamespace(requests=[object()]))}
    observer.invalidated(owner, [SimpleNamespace(scope=scope, address=address)])
    assert observer.pending[owner]["applied"] is False
    observer.invalidated(owner, [SimpleNamespace(scope="ENGINE", address=8)])
    assert observer.pending[owner]["applied"] is True
    assert observer.pending[owner]["checkpoint"] == 1


@pytest.mark.parametrize("class_name", ["ObservedCatalog", "ObservedOps"])
def test_actual_registered_invalidation_wrapper_delegates_on_gui_thread_before_receipt(class_name):
    import ast
    from threading import Thread
    from PySide6.QtCore import QObject, QCoreApplication, QThread, Qt, Signal, Slot
    from tests.ui.test_qt_switch_filters import FILTER_CHILD
    from tests.ui.worker_return_receipts import cleanup_owned

    app = QCoreApplication.instance() or QCoreApplication([])
    ledger = []

    class Base(QObject):
        # Registered production Qt slot spelling must remain exact.
        # noinspection PyPep8Naming
        @Slot(object)
        def applyStateChanges(self, changes):
            assert QThread.currentThread() is app.thread()
            ledger.append(("base", changes))

    def applied(receiver, changes):
        assert receiver.thread() is app.thread()
        assert ledger == [("base", changes)]
        ledger.append(("receipt", changes))

    namespace = {
        "OriginalCatalog": Base,
        "OriginalOps": Base,
        "Slot": Slot,
        "catalog_reads": SimpleNamespace(invalidated=applied),
    }
    node = next(n for n in ast.parse(FILTER_CHILD).body if isinstance(n, ast.ClassDef) and n.name == class_name)
    exec(
        compile(ast.Module(body=[node], type_ignores=[]), "<actual registered invalidation observer>", "exec"),
        namespace,
    )
    owner = namespace[class_name]()

    class Producer(QObject):
        ready = Signal(object)

    producer = Producer()
    producer.ready.connect(owner.applyStateChanges, Qt.QueuedConnection)
    worker = Thread(target=lambda: producer.ready.emit(frozenset({"selected"})))
    worker.start()
    try:
        worker.join(1)
        assert not worker.is_alive() and ledger == []
        app.processEvents()
        assert ledger == [("base", frozenset({"selected"})), ("receipt", frozenset({"selected"}))]
    finally:
        cleanup_owned(lambda: worker.join(1), lambda: producer.ready.disconnect(owner.applyStateChanges))


@pytest.mark.parametrize("current", [False, True])
def test_distinct_loader_and_application_collaborators_keep_exact_result_guard(current):
    from threading import Event

    class Owner:
        def __init__(self):
            self.live_loader = SimpleNamespace(
                _read=Mock(),
                _submit=Mock(),
                _closed=Event(),
                _pending=False,
                _dirty=False,
                _timer=SimpleNamespace(isActive=lambda: False),
                ready=Mock(),
            )

        @property
        def _loader(self):
            raise AssertionError("The wrong loader must never be consulted")

    owner = Owner()
    seen = []
    result = object()

    def applied(receiver, snapshot):
        seen.append((receiver, snapshot))
        return current

    original_read = owner.live_loader._read
    observer = NativeCatalogReads(
        owners={"ACC": (owner,), "IRDA": (owner,)}, loader_for=lambda selected: selected.live_loader, applied=applied
    )
    try:
        assert list(observer.records) == [owner], "One actual shared owner must be observed only once"
        loader, _original_reads = observer.records[owner]
        request = SimpleNamespace(result=result)
        reads = SimpleNamespace(
            requests=[request], worker_returned=lambda _: True, delivered=lambda _: True, worker_complete=lambda _: True
        )
        observer.records[owner] = (loader, reads)
        assert observer.current(owner, 0) is current
        assert seen == [(owner, result)]
    finally:
        observer.close()
        assert owner.live_loader._read is original_read


@pytest.mark.parametrize("fault", ["false", "interrupt", "exit"])
def test_observer_disconnect_failure_keeps_all_original_callbacks_and_cancellation(fault):
    from threading import Event

    owners, originals = [], []
    for _ in range(3):
        owner = Mock()
        loader = SimpleNamespace(
            _read=Mock(),
            _submit=Mock(),
            _closed=Event(),
            _pending=False,
            _dirty=False,
            _timer=SimpleNamespace(isActive=lambda: False),
            ready=Mock(),
        )
        owner._loader = loader
        loader.ready.disconnect.return_value = True
        owners.append(owner)
        originals.append((loader._read, loader._submit))
    observer = NativeCatalogReads(owners={"ENGINE": tuple(owners)})
    failure = KeyboardInterrupt() if fault == "interrupt" else SystemExit(7)
    if fault == "false":
        owners[1]._loader.ready.disconnect.return_value = False
    else:
        owners[1]._loader.ready.disconnect.side_effect = failure
    with pytest.raises(AssertionError if fault == "false" else type(failure)) as caught:
        observer.close()
    if fault != "false":
        assert caught.value is failure
    for owner, (read, submit) in zip(owners, originals, strict=True):
        assert owner._loader._read is read and owner._loader._submit is submit
        owner._loader.ready.disconnect.assert_called_once()
