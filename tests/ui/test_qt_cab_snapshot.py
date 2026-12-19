#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Cab presentation and intent capture stay usable while Core work is blocked."""

import gc
from time import monotonic
from threading import Event, Thread, get_ident
from types import SimpleNamespace
from unittest.mock import Mock
from weakref import ref

# Test dependencies are declared separately in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest

from tests.ui.native_deck_support import run_native_program

pytest.importorskip("PySide6")

from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.state_changes import StateChange
from pytrain.protocol.constants import CommandScope
from pytrain_ui.adapters.state import snapshot_from_state
from pytrain_ui.qt import cab_commands as commands_module
from pytrain_ui.qt import cab_controller
from pytrain_ui.qt import cab_snapshot as snapshot_module
from pytrain_ui.qt.cab_commands import CabIntent, CabThrottleIntent
from pytrain_ui.qt.cab_controller import CabController
from pytrain_ui.qt.command_sender import QueuedCommandSender
from tests.ui.delivery_support import DeliveryRecorder
from tests.ui.test_qt_cab_selection import DelayedStateAdapter
from tests.ui.test_qt_deck import BUTTON_CHILD, DECK_CHILD
from tests.ui.test_qt_info_snapshot import PendingSnapshots, require_release
from tests.ui.test_qt_record_transactions import records as records


@pytest.fixture
def captured_cab(records):
    app, states = records
    sender = QueuedCommandSender(coalesce_throttles=False)
    cab = CabController(CommandScope.ENGINE, 8, request_sender=sender.submit, background_refresh=True)
    yield app, states, cab, sender
    cab.close()
    sender.close()
    app.processEvents()


def test_captured_cab_matches_live_view_and_owns_computed_inputs(captured_cab):
    _app, states, cab, _sender = captured_cab
    frame = cab.presentation_cache.get(CommandScope.ENGINE, 8)
    assert frame.view == snapshot_from_state(states[CommandScope.ENGINE][8])
    assert frame.state is not states[CommandScope.ENGINE][8]
    assert frame.state.comp_data is not states[CommandScope.ENGINE][8].comp_data
    assert cab.tmccId == 8 and cab.scope == "ENGINE"
    assert cab.property("speedMax") == frame.view.speed_max
    assert cab.property("infoModel") and cab.property("actionModel")


@pytest.mark.parametrize("close_pending", [False, True])
@pytest.mark.parametrize("close_phase", ["read", "delivery"])
def test_cab_queries_navigation_car_setup_and_close_do_not_wait_for_component(
    captured_cab, monkeypatch, close_pending: bool, close_phase: str
):
    app, states, cab, _sender = captured_cab
    # Keep this cache's worker return and owner application independently controlled.
    # noinspection PyProtectedMember
    pending = PendingSnapshots(cab.presentation_cache._loader)
    held, release, entered, expired = Event(), Event(), Event(), Event()
    threads = []
    original = snapshot_module.detached_state

    def capture(state, copies):
        if state is states[CommandScope.ENGINE][8]:
            entered.set()
            threads.append(get_ident())
        return original(state, copies)

    def hold():
        with states[CommandScope.ENGINE][8].synchronizer:
            held.set()
            require_release(release, expired, 3)
            # Seed reported identity without starting Base readback services.
            vars(states[CommandScope.ENGINE][8]).update(_road_name="Current capture")

    monkeypatch.setitem(vars(snapshot_module), "detached_state", capture)
    holder = Thread(target=hold)
    holder.start()
    car = None
    try:
        assert held.wait(1)
        for _ in range(1000):
            cab.applyStateChanges(frozenset({StateChange(CommandScope.ENGINE, 8)}))
        selected = pending.start()
        assert entered.wait(1)
        owner = get_ident()
        lookup = ComponentStateStore.get_state

        def forbidden(*args, **kwargs):
            assert get_ident() != owner, "Qt must read the cab cache"
            return lookup(*args, **kwargs)

        monkeypatch.setattr(ComponentStateStore, "get_state", forbidden)
        metadata = cab.metaObject()
        for index in range(metadata.propertyCount()):
            assert metadata.property(index).read(cab) is not None or metadata.property(index).name() == "parent"
        assert cab.selectAddress("ENGINE", 9) and cab.tmccId == 9
        assert cab.restoreScope("ENGINE")
        car = CabController(
            CommandScope.ENGINE,
            8,
            request_sender=Mock(),
            presentation_cache=cab.presentation_cache,
        )
        assert car.tmccId == 8 and car.property("infoModel")
        car.close()
        assert not pending.receipts.worker_complete(selected)
        previous = cab.presentation_cache.snapshot
        if close_phase == "delivery":
            release.set()
            pending.returned(app, selected)
            assert pending.results == [(selected.result, None)]
            assert cab.presentation_cache.snapshot is previous
        if close_pending:
            cab.close()
            if close_phase == "read":
                assert not pending.receipts.worker_complete(selected)
        assert not expired.is_set(), "The owner must return before the controlled barrier expires"
        release.set()
        pending.returned(app, selected)
        if pending.results:
            pending.deliver(selected)
        if close_pending:
            pending.receipts.assert_discarded(selected)
            assert cab.presentation_cache.snapshot is previous
        else:
            assert pending.receipts.delivered(selected)
            assert cab.presentation_cache.snapshot is selected.result
            frame = cab.presentation_cache.get(CommandScope.ENGINE, 8)
            assert frame.state.road_name == "Current capture"
            assert cab.tmccId == 9 and cab.scope == "ENGINE"
        assert threads and all(thread != owner for thread in threads)
    finally:
        release.set()
        holder.join(1)
        assert not holder.is_alive()
        assert not expired.is_set()
        if car is not None:
            car.close()
        pending.close(app)


def test_cab_preparation_is_ordered_off_owner_and_keeps_captured_target(captured_cab, monkeypatch):
    app, states, cab, _sender = captured_cab
    # Observe accepted command completion without changing the shared fixture API.
    original_sender = cab.request_sender
    deliveries = DeliveryRecorder(original_sender)
    cab.request_sender = deliveries.submit
    # The initial port already captured the original sender at construction.
    # noinspection PyProtectedMember
    cab._command_port._sender = deliveries.submit
    entered, release = Event(), Event()
    calls, threads = [], []
    original = commands_module.PyTrainCabStateAdapter

    def adapter(scope, address, **kwargs):
        threads.append(get_ident())
        if address == 8:
            entered.set()
            assert release.wait(2)
        return original(scope, address, **kwargs)

    def perform(_adapter, key):
        calls.append((_adapter.state.tmcc_id, key))
        return True

    monkeypatch.setitem(vars(commands_module), "PyTrainCabStateAdapter", adapter)
    monkeypatch.setattr(commands_module.PyTrainCabCommandAdapter, "perform", perform)

    def returned():
        deadline = monotonic() + 2
        for item in deliveries.admitted:
            assert item.completed.wait(max(0, deadline - monotonic()))

    try:
        cab.triggerAction("reset")
        assert entered.wait(1)
        assert cab.selectAddress("ENGINE", 9)
        cab.triggerAction("reset")
        app.processEvents()
        assert not calls and all(not item.completed.is_set() for item in deliveries.admitted)
        assert len(deliveries.admitted) == 2
        release.set()
        returned()
        assert all(
            item.completion_count == 1 and item.error_type is None and item.callback_error_type is None
            for item in deliveries.admitted
        )
        assert calls == [(8, "reset"), (9, "reset")]
        assert threads and all(thread != get_ident() for thread in threads)
        assert states[CommandScope.ENGINE][8] is not states[CommandScope.ENGINE][9]
    finally:
        release.set()
        returned()
        cab.request_sender = original_sender
        # Restore only the current command port after accepted work retired.
        # noinspection PyProtectedMember
        cab._command_port._sender = original_sender


def test_delayed_intent_rejects_replaced_record(captured_cab, monkeypatch):
    _app, states, cab, _sender = captured_cab
    expected = cab.presentation_cache.get(CommandScope.ENGINE, 8).live
    intent = CabIntent(CommandScope.ENGINE, 8, expected, "bell", ())
    replacement = SimpleNamespace(is_deleted=False)
    monkeypatch.setattr(ComponentStateStore, "get_state", lambda *_args, **_kwargs: replacement)
    with pytest.raises(ValueError, match="removed or replaced"):
        intent.send()
    assert expected is states[CommandScope.ENGINE][8]


def test_throttle_preparation_failure_does_not_abandon_target_worker(captured_cab, monkeypatch, caplog):
    app, states, _cab, _ordinary = captured_cab
    sender = QueuedCommandSender()
    delivered, idle = Event(), Event()
    threads = []
    # Observe the actual target worker reentering its queue after cleanup.
    # noinspection PyProtectedMember
    original_wait = sender._lock.wait_for

    def await_next(predicate, timeout=None):
        if not sender.throttle_pending(CommandScope.ENGINE, 8):
            idle.set()
        return original_wait(predicate, timeout)

    monkeypatch.setitem(vars(sender._lock), "wait_for", await_next)

    def build(address, speed, scope):
        threads.append(get_ident())
        assert (scope, address, speed) == (CommandScope.ENGINE, 8, 12)
        return SimpleNamespace(send=lambda **_kwargs: delivered.set())

    monkeypatch.setitem(vars(commands_module), "RampSpeedReq", build)
    try:
        sender.submit(CabThrottleIntent(CommandScope.ENGINE, 8, 11, object()))
        assert idle.wait(2)
        assert "Unable to prepare Deck throttle intent" in caplog.text
        idle.clear()
        sender.submit(CabThrottleIntent(CommandScope.ENGINE, 8, 12, states[CommandScope.ENGINE][8]))
        assert idle.wait(2)
        assert delivered.is_set() and not sender.throttle_pending(CommandScope.ENGINE, 8)
        assert threads and all(thread != get_ident() for thread in threads)
    finally:
        sender.close()


def test_missing_new_target_waits_for_capture_without_creating_core_state(captured_cab):
    app, states, cab, _sender = captured_cab
    new = states[CommandScope.ENGINE][10]
    new.initialize(CommandScope.ENGINE, 10)
    # Observe the scheduled capture before selecting the absent cached target.
    # noinspection PyProtectedMember
    pending = PendingSnapshots(cab.presentation_cache._loader)
    try:
        assert cab.selectAddress("ENGINE", 10)
        selected = pending.start()
        pending.returned(app, selected)
        pending.deliver(selected)
        assert cab.tmccId == 10
    finally:
        pending.close(app)
    assert cab.scope == "ENGINE"


def test_retirement_callbacks_do_not_own_the_qt_cab(records, monkeypatch):
    _app, _states = records
    from pytrain_ui.qt.retirement import RetirementWorkers

    from pytrain_ui.qt import retirement as retirement_module

    retirement_threads = []
    original_thread = retirement_module.Thread

    def observed_thread(*args, **kwargs):
        captured_worker = original_thread(*args, **kwargs)
        retirement_threads.append(captured_worker)
        return captured_worker

    monkeypatch.setitem(vars(retirement_module), "Thread", observed_thread)
    retirement = RetirementWorkers()
    monkeypatch.setitem(vars(cab_controller), "retirements", retirement)
    entered, release = Event(), Event()
    ports = []

    def adapter(scope, address):
        port = DelayedStateAdapter(scope, address)
        subscribe = port.subscribe

        def listen(callback):
            unsubscribe = subscribe(callback)

            def retire():
                entered.set()
                assert release.wait(2)
                unsubscribe()

            return retire

        port.subscribe = listen
        ports.append(port)
        return port

    monkeypatch.setitem(vars(cab_controller), "PyTrainCabStateAdapter", adapter)
    cab = CabController(CommandScope.ENGINE, 8)
    owner = ref(cab)
    try:
        cab.close()
        assert entered.wait(1)
        del cab
        gc.collect()
        assert owner() is None, "Retirement must not destroy the Qt cab on its worker"
        assert ports[0].listener is not None
    finally:
        release.set()
        deadline = monotonic() + 2
        assert retirement_threads
        for worker in retirement_threads:
            worker.join(max(0, deadline - monotonic()))
            assert not worker.is_alive()
        assert retirement.pending_count == 0
        assert ports[0].listener is None


# noinspection SpellCheckingInspection
CAB_CAPTURE_CHILD = (
    BUTTON_CHILD[: BUTTON_CHILD.index("def factory(argv):")]
    + r"""
from threading import Event,Thread
from PySide6.QtCore import QCoreApplication,QEvent,QObject,Signal
from tests.ui.native_snapshot_steps import SnapshotScenario,SnapshotStep,snapshot_idle
from PySide6.QtQml import QQmlEngine
from pytrain.db.state_changes import StateChange
from pytrain_ui.qt import cab_snapshot
from tests.ui.snapshot_read_receipts import SnapshotReadReceipts
from tests.ui.test_qt_info_snapshot import require_release
class CaptureCalls(QObject):
    entered=Signal()
applications=[]
completed=[]
def factory(argv):
    app=QGuiApplication(argv)
    applications.append(app)
    def checks():
        window=native_window(app,'deck')
        held,release,entered,expired=Event(),Event(),Event(),Event()
        holder=None
        receipts=None
        calls=CaptureCalls()
        try:
            deck=QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            cab=deck.left.cab
            loader=cab.presentation_cache._loader
            yield snapshot_idle((loader,))
            receipts=SnapshotReadReceipts(loader._read,loader._submit,loader._closed)
            loader._read,loader._submit=receipts.read,receipts.submit
            loader.ready.connect(receipts.published)
            state=store.get_state(CommandScope.ENGINE,1)
            original=cab_snapshot.detached_state
            def capture(value,copies):
                if value is state and receipts.current is not None:
                    entered.set()
                    calls.entered.emit()
                return original(value,copies)
            def hold():
                with state.synchronizer:
                    held.set()
                    require_release(release,expired,8)
            with patch.object(cab_snapshot,"detached_state",capture):
                holder=Thread(target=hold)
                holder.start()
                assert held.wait(1)
                cab.applyStateChanges(frozenset({StateChange(CommandScope.ENGINE,1)}))
                yield SnapshotStep(entered.is_set,(calls.entered,))
                assert len(receipts.requests)==1
                selected=receipts.requests[0]
                assert not receipts.worker_complete(selected)
                assert cab.selectAddress("ENGINE",2) and cab.tmccId==2
                other=visual_named(deck.right.workspace,"scopeButton-ROUTE")
                QTest.mouseClick(window,Qt.LeftButton,pos=other.mapToScene(other.boundingRect().center()).toPoint())
                assert deck.right.workspace.property("activeScope")=="ROUTE"
                assert not window.grabWindow().isNull() and not receipts.worker_complete(selected)
                window.close()
                assert not expired.is_set(), "Close must not wait for the barrier watchdog"
                assert not receipts.worker_complete(selected)
                closed_before_release=loader._closed.is_set()
                release.set()
                receipts.wait_returned((selected,),timeout=3)
                QCoreApplication.sendPostedEvents(loader,QEvent.MetaCall)
                if loader._closed.is_set():
                    receipts.assert_discarded(selected)
                    if closed_before_release: assert not receipts.delivered(selected)
                else:
                    assert receipts.delivered(selected)
                assert cab.tmccId==2
            completed.append(True)
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            release.set()
            if holder is not None:
                holder.join(1)
                assert not holder.is_alive()
                assert not expired.is_set()
            if receipts is not None:
                receipts.wait_returned(receipts.requests,timeout=3)
            window.close()
            app.quit()
    when_native_ready(app,lambda:SnapshotScenario(checks()),window_query=lambda:native_window(app,'deck'),on_failure=failures.append)
    return app
"""
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :].replace(
        "assert result == 0",
        'assert result == 0\nassert completed == [True], "Cab capture checks did not complete"',
    )
)


@pytest.mark.qt_gui
def test_cab_capture_keeps_real_deck_input_painting_and_close_responsive():
    result = run_native_program(CAB_CAPTURE_CHILD, timeout=25)
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
