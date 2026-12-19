#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Readonly Info capture and engine draft discovery never wait on Qt."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event, Thread, get_ident
from unittest.mock import Mock

# Test dependencies are declared separately in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest

from tests.ui.native_deck_support import run_native_program

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from pytrain.controls.lcs_device_registry import AMC2
from pytrain.controls.lcs_id_map import LcsOccupant
from pytrain.db.component_state import ComponentStateDict
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.components import ConsistComponent
from pytrain.pdi.base_req import BaseReq
from pytrain.pdi.pdi_req import PdiReq
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt import state_info_controller as module
from pytrain_ui.qt.state_info_controller import StateInfoController
from pytrain_ui.qt.state_snapshot import detached_state
from tests.ui.snapshot_read_receipts import SnapshotReadReceipts
from tests.ui.worker_return_receipts import TransactionCalls, TaskResultReceipt, WorkerReturns, cleanup_owned
from tests.ui.test_qt_deck import BUTTON_CHILD, DECK_CHILD
from tests.ui.test_qt_record_transactions import records as records


def require_release(release, expired, timeout):
    """Record a controlled barrier expiry for the owner before failing its worker."""
    if not release.wait(timeout):
        expired.set()
        raise AssertionError("The controlled snapshot must be explicitly released")


@pytest.mark.parametrize("accepted", [False, True])
def test_snapshot_release_barrier_reports_expiry_without_a_wall_clock_wait(accepted):
    release, expired = Mock(), Event()
    release.wait.return_value = accepted
    if accepted:
        require_release(release, expired, 8)
    else:
        with pytest.raises(AssertionError, match="must be explicitly released"):
            require_release(release, expired, 8)
    release.wait.assert_called_once_with(8)
    assert expired.is_set() is (not accepted)


# The tests control only the selected loader's submission/result boundary.
# noinspection PyProtectedMember
class PendingSnapshots:
    """Keep whole-worker return separate from explicit owner-thread delivery."""

    def __init__(self, loader):
        self.loader = loader
        self.results = []
        self.receipts = SnapshotReadReceipts(loader._read, loader._submit, loader._closed)
        loader._read, loader._submit = self.receipts.read, self.receipts.submit
        loader.ready.connect(self.receipts.published)
        loader._completed.disconnect(loader._apply)
        results = self.results

        def queued(value, error):
            results.append((value, error))

        loader._completed.connect(queued, Qt.ConnectionType.DirectConnection)

    def start(self):
        assert not self.loader._pending
        assert self.loader._timer.isActive(), "The actual snapshot refresh did not schedule its timer"
        self.loader._timer.stop()
        checkpoint = len(self.receipts.requests)
        self.loader._timer.timeout.emit()
        assert len(self.receipts.requests) == checkpoint + 1
        return self.receipts.requests[checkpoint]

    def returned(self, _app, request):
        self.receipts.wait_returned((request,), timeout=2)
        assert request.read_finished.is_set() and request.worker_finished.is_set()
        assert self.receipts.worker_returned(request)

    def deliver(self, request):
        assert self.receipts.worker_complete(request)
        assert self.receipts.worker_returned(request)
        value, error = self.results.pop(0)
        assert value is request.result and error is None
        self.loader._apply(value, error)

    def close(self, _app):
        self.loader.close()
        self.receipts.wait_returned(self.receipts.requests, timeout=2)
        assert all(self.receipts.worker_complete(request) for request in self.receipts.requests)
        while self.results:
            value, error = self.results.pop(0)
            assert error is None
            self.loader._apply(value, error)


def test_component_snapshot_owns_nested_data_and_its_condition(records):
    _app, states = records
    state = states[CommandScope.ENGINE][8]
    view = detached_state(state)
    assert view is not state and view.synchronizer is not state.synchronizer
    assert view.comp_data is not state.comp_data
    view.comp_data.road_name = "Presentation copy"
    assert state.comp_data.road_name == "Test 8"
    train = ComponentStateDict(CommandScope.TRAIN)[41]
    train.initialize(CommandScope.TRAIN, 41)
    train.comp_data.consist_comps = [ConsistComponent(8, 1)]
    copied = detached_state(train)
    copied.comp_data.consist_comps.append(ConsistComponent(9, 10))
    assert [item.tmcc_id for item in train.comp_data.consist_comps] == [8]
    assert [item.tmcc_id for item in copied.comp_data.consist_comps] == [8, 9]


@pytest.mark.parametrize("scope,kind", [("ENGINE", ""), ("ACC", "TMCC")])
def test_background_info_publishes_same_model_as_inline_reader(records, scope, kind):
    app, _states = records
    inline = StateInfoController()
    background = StateInfoController(background_refresh=True)
    # Observe the real loader scheduled by opening this view.
    # noinspection PyProtectedMember
    pending = PendingSnapshots(background._snapshot_loader)
    try:
        inline.openFor(scope, 8, False, kind)
        expected = dict(inline.property("model"))
        background.openFor(scope, 8, False, kind)
        request = pending.start()
        pending.returned(app, request)
        pending.deliver(request)
        assert background.property("model") == expected
        assert background.needsEngineRecord(8) is False
        assert background.needsEngineRecord(7) is True
        assert background.accessoryAddressStatus(8) == "existing"
    finally:
        inline.shutdown()
        background.shutdown()
        pending.close(app)


@pytest.mark.parametrize("close_pending", [False, True])
@pytest.mark.parametrize("close_phase", ["read", "delivery"])
def test_info_open_draft_discovery_and_close_do_not_wait_for_state_lock(
    records, monkeypatch, close_pending: bool, close_phase: str
):
    app, states = records
    controller = StateInfoController(background_refresh=True)
    # Observe this reader, not unrelated availability work.
    # noinspection PyProtectedMember
    pending = PendingSnapshots(controller._snapshot_loader)
    held, release, entered, expired = Event(), Event(), Event(), Event()
    threads = []
    original = module.detached_state
    ready = Mock()
    controller.recordReady.connect(ready)

    def capture(state):
        if state is states[CommandScope.ENGINE][8]:
            threads.append(get_ident())
            entered.set()
        return original(state)

    monkeypatch.setitem(vars(module), "detached_state", capture)

    def hold():
        with states[CommandScope.ENGINE][8].synchronizer:
            held.set()
            require_release(release, expired, 2)

    holder = Thread(target=hold)
    holder.start()
    try:
        assert held.wait(1)
        controller.openFor("ENGINE", 8, True)
        selected = pending.start()
        assert entered.wait(1)
        assert not pending.receipts.worker_complete(selected)
        assert controller.property("model")["status"] == "Loading…"
        assert not controller.needsEngineRecord(8)
        assert controller.accessoryAddressStatus(8) == "existing"
        if close_phase == "delivery":
            release.set()
            pending.returned(app, selected)
            assert pending.results == [(selected.result, None)]
            assert not pending.receipts.delivered(selected)
        if close_pending:
            controller.shutdown()
            if close_phase == "read":
                assert not pending.receipts.worker_complete(selected)
        else:
            controller.openFor("ENGINE", 9, False)
        assert not expired.is_set(), "The owner must return before the controlled barrier expires"
        release.set()
        pending.returned(app, selected)
        if pending.results:
            pending.deliver(selected)
        assert not pending.receipts.delivered(selected)
        if close_pending:
            pending.receipts.assert_discarded(selected)
            assert controller.property("model") == {}
        else:
            current = pending.start()
            pending.returned(app, current)
            assert current is not selected
            pending.deliver(current)
            assert pending.receipts.delivered(current)
            assert controller.property("model")["tmccId"] == 9
            assert controller.property("model")["identity"]
        ready.assert_not_called()
        assert threads and all(thread != get_ident() for thread in threads)
    finally:
        release.set()
        holder.join(1)
        assert not holder.is_alive()
        assert not expired.is_set()
        controller.shutdown()
        pending.close(app)


def test_stale_read_cannot_overwrite_a_newer_engine_draft_edit(records):
    app, _states = records
    controller = StateInfoController(background_refresh=True)
    # The exact captured result is held after return, before owner publication.
    # noinspection PyProtectedMember
    pending = PendingSnapshots(controller._snapshot_loader)
    try:
        controller.openFor("ENGINE", 7, True)
        initial = pending.start()
        pending.returned(app, initial)
        pending.deliver(initial)
        assert controller.property("model")["editable"]
        assert controller.edit("name", "First draft")
        controller.refresh(False)
        selected = pending.start()
        pending.returned(app, selected)
        # This is the actual reader context, not an arbitrary stand-in model.
        # noinspection PyProtectedMember
        assert isinstance(selected.result, module._InfoReadContext)
        assert selected.result.model["identity"][0]["value"] == "First draft"
        assert not pending.receipts.delivered(selected)
        assert controller.edit("name", "Newest draft")
        # Exercise the controller's stale-read revision guard even when a result
        # has already passed the loader's coalescing boundary.
        before_stale_delivery = dict(controller.property("model"))
        pending.loader.ready.emit(selected.result)
        assert pending.receipts.delivered(selected)
        assert controller.property("model") == before_stale_delivery
        pending.deliver(selected)
        current = pending.start()
        pending.returned(app, current)
        pending.deliver(current)
        assert current is not selected and pending.receipts.delivered(current)
        assert controller.property("model")["identity"][0]["value"] == "Newest draft"
        assert controller.property("model")["unsaved"] and controller.property("model")["creating"]
    finally:
        controller.shutdown()
        pending.close(app)


@pytest.mark.parametrize("closed", [False, True])
def test_queued_info_result_cannot_replace_a_different_or_closed_view(records, closed):
    app, _states = records
    controller = StateInfoController(background_refresh=True)
    # Hold an actual result from the prior view at the owner callback boundary.
    # noinspection PyProtectedMember
    pending = PendingSnapshots(controller._snapshot_loader)
    try:
        controller.openFor("ENGINE", 8, False)
        selected = pending.start()
        pending.returned(app, selected)
        # This is the actual reader context, not an arbitrary stand-in model.
        # noinspection PyProtectedMember
        assert isinstance(selected.result, module._InfoReadContext)
        assert selected.result.model["tmccId"] == 8
        if closed:
            controller.shutdown()
        else:
            controller.openFor("ENGINE", 9, False)
        before = dict(controller.property("model"))
        # The controller guard must reject the stale result even if it has
        # already passed the loader's invalidation boundary.
        # noinspection PyProtectedMember
        controller._apply_info(selected.result)
        assert controller.property("model") == before
        pending.deliver(selected)
        if closed:
            pending.receipts.assert_discarded(selected)
            assert controller.property("model") == {}
        else:
            current = pending.start()
            pending.returned(app, current)
            pending.deliver(current)
            assert current is not selected and pending.receipts.delivered(current)
            assert controller.property("model")["tmccId"] == 9
    finally:
        controller.shutdown()
        pending.close(app)


def test_missing_accessory_identity_is_requested_once_per_view_outside_qt(records, monkeypatch):
    app, states = records
    state = states[CommandScope.ACC][8]
    state.comp_data.road_name = ""
    state.comp_data.road_number = ""
    calls, actions = [], []
    monkeypatch.setattr(PdiReq, "send", lambda request: calls.append((request.tmcc_id, get_ident())))
    controller = StateInfoController(
        background_refresh=True,
        action_submit=lambda queued_work, owner_complete: actions.append((queued_work, owner_complete)),
    )
    # Separate capture completion from the identity action's owner callback.
    # noinspection PyProtectedMember
    pending = PendingSnapshots(controller._snapshot_loader)
    try:
        controller.openFor("ACC", 8, False, "TMCC")
        selected = pending.start()
        pending.returned(app, selected)
        pending.deliver(selected)
        assert len(actions) == 1 and not calls
        work, completed = actions.pop(0)
        with ThreadPoolExecutor(max_workers=1) as worker:
            result = worker.submit(work).result(timeout=1)
        assert len(calls) == 1 and controller.property("model")["busy"]
        completed(result, None)
        for _ in range(100):
            controller.refresh(False)
        current = pending.start()
        pending.returned(app, current)
        pending.deliver(current)
        assert current is not selected and pending.receipts.delivered(current)
        assert controller.property("model")["editable"]
        assert not actions
        assert len(calls) == 1 and calls[0][0] == 8 and calls[0][1] != get_ident()
    finally:
        controller.shutdown()
        pending.close(app)


@pytest.mark.parametrize("clear_first", [False, True])
def test_clear_and_deletion_validation_never_lookup_live_state_on_qt(records, monkeypatch, clear_first):
    app, states = records
    state = states[CommandScope.ENGINE][8]
    workers = WorkerReturns()
    controller = StateInfoController(background_refresh=True, submit=workers.submit)
    # Observe the actual initial snapshot and selected deletion transaction.
    # noinspection PyProtectedMember
    pending = PendingSnapshots(controller._snapshot_loader)
    action_receipt = None
    cleared = Mock()
    controller.recordCleared.connect(cleared)
    entered, release = Event(), Event()
    owner = get_ident()
    lookup = ComponentStateStore.get_state

    def checked_lookup(scope, address, **kwargs):
        assert get_ident() != owner, "Info must resolve live records only in its worker"
        if scope == CommandScope.ENGINE and address == 8:
            entered.set()
            assert release.wait(2)
        return lookup(scope, address, **kwargs)

    def clear(**kwargs):
        assert kwargs == dict(notify=True, clear_db=True)
        states[CommandScope.ENGINE].pop(8)
        return True

    monkeypatch.setitem(vars(state), "clear", clear)
    try:
        controller.openFor("ENGINE", 8, False)
        initial = pending.start()
        pending.returned(app, initial)
        pending.deliver(initial)
        assert bool(controller.property("model").get("canClear"))
        monkeypatch.setattr(ComponentStateStore, "get_state", checked_lookup)
        if clear_first:
            controller.clear()
            assert controller.property("model")["busy"]
        else:
            states[CommandScope.ENGINE].pop(8)

            def admit_deletion():
                controller.receive_record_deletion(state)
                QCoreApplication.sendPostedEvents(controller, QEvent.Type.MetaCall)

            # noinspection PyProtectedMember
            action_receipt = TaskResultReceipt(controller._tasks, submit=admit_deletion)
        assert entered.wait(2)
        assert entered.is_set()
        controller.close()
        assert not release.is_set()
        cleared.assert_not_called()
        release.set()
        if clear_first:
            workers.returned(timeout=2)
            QCoreApplication.sendPostedEvents(controller, QEvent.Type.MetaCall)
        else:
            assert action_receipt is not None
            action_receipt.deliver(timeout=2)
        assert cleared.call_count == 1
        # Drain only this owner's already-queued duplicate notification.
        # A handled record must not start another validation worker.
        # noinspection PyProtectedMember
        with monkeypatch.context() as duplicate:
            submit = Mock()
            # Replace the real runtime-owned callback at this deliberate test seam.
            # noinspection PyUnresolvedReferences
            duplicate.setattr(controller._tasks, "submit", submit)
            controller.receive_record_deletion(state)
            QCoreApplication.sendPostedEvents(controller, QEvent.Type.MetaCall)
            submit.assert_not_called()
        cleared.assert_called_once_with("ENGINE", 8)
    finally:
        # Conditional cleanup is invoked for its side effect; no return value is consumed.
        # noinspection PyNoneFunctionAssignment
        cleanup_owned(
            release.set,
            controller.shutdown,
            lambda: pending.close(app),
            lambda: action_receipt.restore() if action_receipt is not None else None,
            lambda: workers.returned(timeout=1) if workers.workers else None,
        )


# Hold the real selected engine's state while opening and closing its Info page.
# noinspection SpellCheckingInspection
INFO_CHILD = (
    BUTTON_CHILD[: BUTTON_CHILD.index("def factory(argv):")]
    + r"""
from threading import Event,Thread
from PySide6.QtQml import QQmlEngine
from PySide6.QtCore import QCoreApplication,QEvent,QObject,Signal
from tests.ui.snapshot_read_receipts import SnapshotReadReceipts
from tests.ui.native_snapshot_steps import SnapshotScenario, SnapshotStep
from tests.ui.test_qt_info_snapshot import require_release
from pytrain_ui.qt import state_info_controller as info_module
applications=[]
class InfoCalls(QObject):
    entered = Signal()
def factory(argv):
    app=QGuiApplication(argv)
    applications.append(app)
    held,release,entered,expired=Event(),Event(),Event(),Event()
    receipts=None
    progress=InfoCalls(app)
    def checks():
        return SnapshotScenario(steps())
    def steps():
        nonlocal receipts
        window=native_window(app, 'deck')
        state=store.get_state(CommandScope.ENGINE,1)
        def hold():
            with state.synchronizer:
                held.set()
                require_release(release,expired,8)
        holder=Thread(target=hold,daemon=True)
        original=info_module.detached_state
        def capture(value):
            if value is state:
                entered.set()
                progress.entered.emit()
            return original(value)
        try:
            deck=QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            pane=deck.left
            info=pane.controllers["stateInfoController"]
            loader=info._snapshot_loader
            receipts=SnapshotReadReceipts(loader._read,loader._submit,loader._closed)
            loader._read,loader._submit=receipts.read,receipts.submit
            loader.ready.connect(receipts.published)
            with patch.object(info_module,"detached_state",capture):
                holder.start()
                assert held.wait(1)
                pane.evaluate('window.openStateInfo("ENGINE",1,false,"",false)')
                assert loader._timer.isActive(), "Opening Info must schedule its actual snapshot timer"
                loader._timer.stop()
                loader._timer.timeout.emit()
                yield SnapshotStep(entered.is_set, (progress.entered,))
                assert entered.is_set()
                assert len(receipts.requests)==1
                selected=receipts.requests[0]
                assert not receipts.worker_complete(selected)
                close=visual_named(pane.workspace,"closeStateInfoButton")
                assert close is not None and close.isVisible() and close.isEnabled()
                QTest.mouseClick(window,Qt.LeftButton,pos=close.mapToScene(close.boundingRect().center()).toPoint())
                assert not pane.workspace.property("stateInfoVisible") and info.model=={}
                other=visual_named(deck.right.workspace,"scopeButton-ROUTE")
                QTest.mouseClick(window,Qt.LeftButton,pos=other.mapToScene(other.boundingRect().center()).toPoint())
                assert deck.right.workspace.property("activeScope")=="ROUTE"
                assert not window.grabWindow().isNull() and not receipts.worker_complete(selected)
                window.close()
                assert not expired.is_set(), "Close must not wait for the barrier watchdog"
                assert not receipts.worker_complete(selected)
                release.set()
                receipts.wait_returned((selected,),timeout=3)
                assert receipts.worker_returned(selected)
                QCoreApplication.sendPostedEvents(loader,QEvent.Type.MetaCall)
                if loader._closed.is_set():
                    receipts.assert_discarded(selected)
                else:
                    assert receipts.delivered(selected)
                assert info.model=={} and not pane.workspace.property("stateInfoVisible")
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            release.set()
            holder.join(1)
            assert not holder.is_alive()
            assert not expired.is_set()
            if receipts is not None:
                receipts.wait_returned(receipts.requests,timeout=3)
                assert all(receipts.worker_returned(item) for item in receipts.requests)
            window.close()
            app.quit()
    when_native_ready(app, checks,
                      window_query=lambda: native_window(app, 'deck'),
                      on_failure=failures.append)
    return app
"""
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :]
)


@pytest.mark.qt_gui
def test_real_info_open_close_and_other_pane_work_while_engine_state_is_locked():
    result = run_native_program(INFO_CHILD, timeout=25)
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr


@pytest.mark.parametrize("kind", ["TMCC", "ASC2", "BPC2", "AMC2", "SENSOR"])
@pytest.mark.parametrize("stored_number,expected", [("", "0008"), ("0123", "0123"), ("0", "0000")])
def test_accessory_info_prefills_effective_number_without_saving_it(
    records, monkeypatch, kind, stored_number, expected
):
    app, states = records
    state = states[CommandScope.ACC][8]
    state.comp_data.road_number = stored_number
    if kind == "AMC2":
        occupant = LcsOccupant(8, AMC2, AMC2.modes[0], 1)
        monkeypatch.setitem(vars(module), "occupants_of", lambda *_args, **_kwargs: [occupant])
    elif kind == "SENSOR":
        states[CommandScope.IRDA] = ComponentStateDict(CommandScope.IRDA)
        assert states[CommandScope.IRDA][8] is not None
    written = Mock()
    monkeypatch.setattr(PdiReq, "send", Mock())
    monkeypatch.setattr(BaseReq, "process_sync_reqs", written)
    controller = StateInfoController()
    assert controller.thread() == app.thread()
    # Observe the real action submission seam before any fast worker can finish.
    # noinspection PyProtectedMember
    actions = TransactionCalls(controller._tasks)
    # noinspection PyProtectedMember
    monkeypatch.setattr(controller, "_submit_action", actions.submit)
    try:
        controller.openFor("ACC", 8, False, kind)
        actions.deliver(timeout=2)
        assert not controller.property("model")["busy"]
        identity = {field["key"]: field["value"] for field in controller.property("model")["identity"]}
        assert identity["number"] == expected
        assert controller.saveAccessoryIdentity({"name": "Updated title"})
        actions.deliver(timeout=2)
        assert not controller.property("model")["busy"]
        requests = written.call_args.args[0]
        assert len(requests) == 2, "A name-only save must contain one name write and its state"
        assert state.comp_data.road_number == stored_number, "A display fallback must not become stored metadata"
    finally:
        actions.restore()
        controller.shutdown()
