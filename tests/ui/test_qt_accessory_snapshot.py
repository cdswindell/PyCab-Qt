#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Accessory operating feedback uses detached state without blocking Qt."""

import subprocess
from threading import Event, Thread, get_ident
from types import SimpleNamespace
from typing import NoReturn
from unittest.mock import Mock

# This test-only dependency is declared in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication
from pytrain.comm.command_listener import CommandDispatcher
from pytrain.controls.lcs_device_registry import AMC2, ASC2
from pytrain.controls.lcs_id_map import LcsOccupant
from pytrain.db.component_state import ComponentStateDict
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.pdi.amc2_req import Amc2Req
from pytrain.pdi.asc2_req import Asc2Req
from pytrain.pdi.constants import Amc2Action, Asc2Action, PdiCommand
from pytrain.pdi.pdi_listener import PdiDispatcher
from pytrain.pdi.pdi_req import PdiReq
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1AuxCommandEnum
from pytrain_ui.qt import accessory_controller as module
from pytrain_ui.qt import accessory_snapshot as reads_module
from pytrain_ui.qt.accessory_controller import AccessoryCatalogController
from pytrain_ui.qt.state_snapshot import detached_state
from tests.ui.native_deck_support import run_native_program
from tests.ui.test_qt_deck import BUTTON_CHILD, DECK_CHILD, SEQUENTIAL_DOUBLE_TAP
from tests.ui.test_qt_info_snapshot import PendingSnapshots, require_release


@pytest.fixture
def operating(monkeypatch):
    app = QCoreApplication.instance() or QCoreApplication([])
    states = ComponentStateDict(CommandScope.ACC)
    states[25].update(PdiReq.from_bytes(bytes.fromhex("d1461903190000000202020303010100000000000000000077df")))
    for initial_address, mode in ((40, 0), (60, 1)):
        states[initial_address].update(Asc2Req(initial_address, PdiCommand.ASC2_RX, Asc2Action.CONFIG, mode=mode))
    devices = (
        LcsOccupant(25, AMC2, None, 1, scope=CommandScope.ACC),
        LcsOccupant(40, ASC2, ASC2.mode_for_pdi_mode(0), 8, scope=CommandScope.ACC),
        LcsOccupant(60, ASC2, ASC2.mode_for_pdi_mode(1), 1, scope=CommandScope.ACC),
    )
    monkeypatch.setattr(
        ComponentStateStore,
        "get",
        lambda: SimpleNamespace(get_all=lambda scope: list(states.values()) if scope == CommandScope.ACC else []),
    )
    monkeypatch.setattr(
        ComponentStateStore,
        "get_state",
        lambda scope, address, **_kwargs: states.get(address) if scope == CommandScope.ACC else None,
    )
    monkeypatch.setattr(
        module.ConfiguredAccessorySet,
        "from_file",
        lambda: SimpleNamespace(configured_all=list),
    )
    monkeypatch.setitem(vars(module), "find_file", lambda _name: None)
    monkeypatch.setitem(vars(module), "occupants", lambda **_kwargs: list(devices))
    monkeypatch.setitem(vars(reads_module), "occupants", lambda **_kwargs: list(devices))
    monkeypatch.setitem(
        vars(module),
        "occupants_of",
        lambda address, **_kwargs: [item.at(address) for item in devices if item.claims(address)],
    )
    monkeypatch.setattr(CommandDispatcher, "is_built", lambda: False)
    monkeypatch.setattr(PdiDispatcher, "is_built", lambda: False)
    sender = Mock()
    controller = AccessoryCatalogController(background_refresh=True, command_sender=sender)
    yield app, controller, states, sender
    controller.close()
    app.processEvents()


def test_motor_snapshot_owns_mutable_feedback(operating):
    _app, _controller, states, _sender = operating
    live = states[25]
    snapshot = detached_state(live)
    original = live.get_motor(1).speed
    snapshot.get_motor(1).speed = 65
    assert live.get_motor(1).speed == original
    assert snapshot.get_motor(1) is not live.get_motor(1)


@pytest.mark.parametrize("close_pending", [False, True])
@pytest.mark.parametrize("close_phase", ["read", "delivery"])
def test_operating_controls_and_close_use_cached_feedback_during_state_lock(
    operating, monkeypatch, close_pending: bool, close_phase: str
):
    app, controller, states, sender = operating
    motor_key = next(row["key"] for row in controller.property("rows") if row["kind"] == "AMC2")
    uncoupler_key = next(row["key"] for row in controller.property("rows") if row["primaryTmccId"] == 60)
    expected = controller.operatingView(motor_key)["motors"]
    # Control only operating feedback, leaving catalog ownership unchanged.
    # noinspection PyProtectedMember
    pending = PendingSnapshots(controller._operating_loader)
    held, release, entered, expired = Event(), Event(), Event(), Event()
    owner, threads = get_ident(), []
    capture = reads_module.detached_state

    def read(state):
        if state is states[25]:
            threads.append(get_ident())
            entered.set()
        return capture(state)

    def hold():
        with states[25].synchronizer:
            held.set()
            require_release(release, expired, 3)
            states[25].get_motor(1).speed = 42

    monkeypatch.setitem(vars(reads_module), "detached_state", read)
    holder = Thread(target=hold)
    holder.start()
    try:
        assert held.wait(1)
        # Exercise the same queued operating-only refresh used by feedback.
        # noinspection PyProtectedMember
        controller._refresh_operating()
        selected = pending.start()
        assert entered.wait(1)
        assert controller.operatingView(motor_key)["motors"] == expected
        # Any live lookup on the owner thread would fail this assertion.
        lookup = ComponentStateStore.get_state

        def checked_lookup(*args, **kwargs):
            assert get_ident() != owner
            return lookup(*args, **kwargs)

        monkeypatch.setattr(ComponentStateStore, "get_state", checked_lookup)
        controller.descriptor(motor_key)
        controller.setAmc2Power(motor_key, True, 1, False)
        controller.setAmc2Output(motor_key, True, 2, 50)
        controller.synchronizeAmc2Motors(motor_key)
        controller.toggleQuickAction(40, "ASC2")
        assert controller.requestUncouplerRelays(uncoupler_key)
        assert controller.pulseUncoupler(uncoupler_key, 3)
        assert not pending.receipts.worker_complete(selected)
        changes = Mock()
        controller.operatingChanged.connect(changes)
        if close_phase == "delivery":
            release.set()
            pending.returned(app, selected)
            assert pending.results == [(selected.result, None)]
            changes.assert_not_called()
        if close_pending:
            controller.close()
            if close_phase == "read":
                assert not pending.receipts.worker_complete(selected)
        assert not expired.is_set(), "The owner must return before the controlled barrier expires"
        release.set()
        pending.returned(app, selected)
        if pending.results:
            pending.deliver(selected)
        if close_pending:
            pending.receipts.assert_discarded(selected)
            changes.assert_not_called()
        else:
            assert pending.receipts.delivered(selected)
            changes.assert_called_once_with()
        assert threads and all(thread != owner for thread in threads)
        assert sender.submit.call_count >= 6
    finally:
        release.set()
        holder.join(1)
        assert not holder.is_alive()
        assert not expired.is_set()
        pending.close(app)


def test_motor_feedback_never_invalidates_the_roster(operating, monkeypatch):
    app, controller, _states, _sender = operating
    # Complete the selected capture before asserting no roster publication.
    # noinspection PyProtectedMember
    pending = PendingSnapshots(controller._operating_loader)
    roster = Mock()
    updates = Mock()
    controller.changed.connect(roster)
    controller.operatingChanged.connect(updates)
    row_objects = list(controller.property("rows"))
    captures = []
    capture = reads_module.detached_state

    def read(state):
        if state.tmcc_id == 25:
            captures.append(get_ident())
        return capture(state)

    monkeypatch.setitem(vars(reads_module), "detached_state", read)
    try:
        for _ in range(1000):
            # Dispatcher callbacks are the integration boundary for real feedback.
            # noinspection PyProtectedMember
            controller._accessory_command(CommandReq.build(TMCC1AuxCommandEnum.RELATIVE_SPEED, 25, -5))
            # noinspection PyProtectedMember
            controller._pdi_command(Amc2Req(25, PdiCommand.AMC2_RX, Amc2Action.MOTOR, motor=0, speed=35))
        selected = pending.start()
        pending.returned(app, selected)
        assert not pending.receipts.delivered(selected)
        pending.deliver(selected)
        assert pending.receipts.delivered(selected) and updates.call_count > 0
        assert 1 <= len(captures) <= 2 and all(thread != get_ident() for thread in captures)
        roster.assert_not_called()
        assert controller.property("rows") == row_objects
    finally:
        pending.close(app)


# Hold real AMC2 state while using its motor controls and the opposite Deck pane.
# noinspection SpellCheckingInspection
OPERATING_CHILD = (
    BUTTON_CHILD[: BUTTON_CHILD.index("def factory(argv):")]
    + SEQUENTIAL_DOUBLE_TAP
    + r"""
import faulthandler
faulthandler.enable()
from tests.ui.native_deck_support import when_native_ready
from tests.ui.native_snapshot_steps import SnapshotScenario, NativeTargetStep, snapshot_idle
from threading import Event,Thread,get_ident
from PySide6.QtCore import QCoreApplication,QEvent
from tests.ui.snapshot_read_receipts import SnapshotReadReceipts
from tests.ui.test_qt_info_snapshot import require_release
from PySide6.QtQml import QQmlEngine
from pytrain_ui.qt import accessory_snapshot as reads_module
from pytrain.pdi.pdi_req import PdiReq
applications=[]
completed=[]
def factory(argv):
    app=QGuiApplication(argv)
    applications.append(app)
    held,release,expired=Event(),Event(),Event()
    def checks():
        return SnapshotScenario(steps())
    def steps():
        print("ACCESSORY_CHECKS_STARTED", flush=True)
        window=None
        holder=None
        original=reads_module.detached_state
        try:
            window=next(w for w in app.allWindows() if w.property("leftPane") is not None)
            deck=QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            pane=deck.left
            catalog=pane.controllers["accessoryCatalogController"]
            state=store.get_state(CommandScope.ACC,25)
            state.update(PdiReq.from_bytes(bytes.fromhex("d1461903190000000202020303010100000000000000000077df")))
            yield snapshot_idle((catalog._loader,), request=catalog.reload)
            assert any(row["kind"]=="AMC2" for row in catalog.rows)
            key=next(row["key"] for row in catalog.rows if row["kind"]=="AMC2")
            pane.evaluate('window.changeScope("ACCESSORY", false)')
            pane.evaluate('accessoryCatalog.accessoryRequested("'+key+'")')
            target=NativeTargetStep(window,lambda: visual_named(pane.workspace,"amc2On1"))
            yield target
            on,_=target.result
            assert on.isVisible()
            operating_loader=catalog._operating_loader
            relevant_loaders=(catalog._loader,operating_loader)
            yield snapshot_idle(relevant_loaders)
            receipts=SnapshotReadReceipts(operating_loader._read,operating_loader._submit,
                                          operating_loader._closed)
            operating_loader._read,operating_loader._submit=receipts.read,receipts.submit
            gui_thread=get_ident()
            publication_threads=[]
            def published(snapshot):
                publication_threads.append(get_ident())
                receipts.published(snapshot)
            operating_loader.ready.connect(published)
            def hold():
                with state.synchronizer:
                    held.set()
                    require_release(release,expired,8)
            def capture(value):
                request=receipts.current
                if value is state and request is not None: request.component_entered.set()
                result=original(value)
                if value is state and request is not None: request.component_finished.set()
                return result
            with patch.object(reads_module,"detached_state",capture):
                holder=Thread(target=hold,daemon=True)
                holder.start()
                assert held.wait(1)
                checkpoint=len(receipts.requests)
                catalog._refresh_operating()
                assert operating_loader._timer.isActive(), "The operating refresh must schedule its actual loader"
                # Deliver this loader's real scheduled timeout exactly once.
                operating_loader._timer.stop()
                operating_loader._timer.timeout.emit()
                assert len(receipts.requests)==checkpoint+1
                selected=receipts.requests[checkpoint]
                assert selected.component_entered.wait(3), "The selected worker must enter its capture"
                assert not selected.component_finished.is_set()
                assert not receipts.worker_complete(selected)
                print("ACCESSORY_CAPTURE_ENTERED", flush=True)
                view=catalog.operatingView(key)
                assert len(view["motors"])==2
                point=on.mapToScene(on.boundingRect().center()).toPoint()
                timer=next(child for child in on.children()
                           if child.metaObject().indexOfProperty("firstTapTime")>=0)
                sequential_double_tap(window,on,on,timer,on.doubleClicked,
                                      (QPointF(point),QPointF(point)),
                                      current=lambda: visual_named(pane.workspace,"amc2On1"))
                assert catalog.operatingView(key)["motors"][0]["level"]==100
                sync=visual_named(pane.workspace,"amc2SynchronizeMotors")
                QTest.mouseClick(window,Qt.LeftButton,pos=sync.mapToScene(sync.boundingRect().center()).toPoint())
                assert catalog.operatingView(key)["motors"][1]["level"]==100
                other=visual_named(deck.right.workspace,"scopeButton-ROUTE")
                QTest.mouseClick(window,Qt.LeftButton,pos=other.mapToScene(other.boundingRect().center()).toPoint())
                assert deck.right.workspace.property("activeScope")=="ROUTE"
                assert not receipts.worker_complete(selected)
                assert not window.grabWindow().isNull()
                window.close()
                assert not expired.is_set(), "Close must not wait for the barrier watchdog"
                assert not window.isVisible() and not receipts.worker_complete(selected)
                closed_before_release=operating_loader._closed.is_set()
                print("ACCESSORY_CLOSED_WHILE_CAPTURE_BLOCKED", flush=True)
                release.set()
                selected.worker_thread.join(3)
                assert receipts.worker_returned(selected)
                # The selected worker returned after posting any completion;
                # drain only this loader's already-queued calls before checking
                # publication versus its legitimate closed-owner discard path.
                QCoreApplication.sendPostedEvents(operating_loader,QEvent.MetaCall)
                assert receipts.delivered(selected) or operating_loader._closed.is_set()
                QCoreApplication.sendPostedEvents(operating_loader,QEvent.MetaCall)
                if operating_loader._closed.is_set():
                    receipts.assert_discarded(selected)
                    if closed_before_release:
                        assert not receipts.delivered(selected)
                else:
                    assert receipts.delivered(selected)
                assert all(thread==gui_thread for thread in publication_threads)
            completed.append(True)
            print("ACCESSORY_CHECKS_COMPLETED", flush=True)
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            release.set()
            if holder is not None:
                holder.join(1)
                assert not holder.is_alive()
                assert not expired.is_set()
            if window is not None: window.close()
            app.quit()
    when_native_ready(app, checks,
                      window_query=lambda: next((w for w in app.allWindows()
                                                 if w.property("leftPane") is not None), None),
                      on_failure=failures.append)
    return app
"""
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :].replace(
        "assert result == 0",
        'assert result == 0\nassert completed == [True], "Accessory native checks did not complete"',
    )
)


@pytest.mark.qt_gui
def test_native_deck_operating_snapshot_does_not_block_both_panes():
    try:
        result = run_native_program(OPERATING_CHILD, timeout=20, periodic_tracebacks=True)
    except subprocess.TimeoutExpired as error:
        return _fail_child_timeout(error)
    assert result.returncode == 0, result.stdout + result.stderr


def _fail_child_timeout(error) -> NoReturn:
    def text(value):
        return value.decode(errors="replace") if isinstance(value, bytes) else value or ""

    pytest.fail(
        f"Accessory native watchdog expired after {error.timeout}s\n{text(error.stdout)}\n{text(error.stderr)}",
        pytrace=False,
    )


def test_operating_snapshot_watchdog_preserves_partial_child_output(monkeypatch):
    def expire(*_args, **_kwargs):
        raise subprocess.TimeoutExpired("native child", 20, output=b"capture phase", stderr=b"native stack")

    monkeypatch.setattr(subprocess, "run", expire)
    with pytest.raises(pytest.fail.Exception, match="capture phase\n.*native stack"):
        test_native_deck_operating_snapshot_does_not_block_both_panes()


@pytest.mark.qt_gui
def test_operating_snapshot_checks_cannot_be_skipped_by_a_successful_quit():
    source = OPERATING_CHILD.replace("when_native_ready(app, checks,", "when_native_ready(app, lambda: app.quit(),")
    result = run_native_program(source, timeout=20, periodic_tracebacks=True)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "Accessory native checks did not complete" in result.stderr
    assert "ACCESSORY_CHECKS_COMPLETED" not in result.stdout


@pytest.mark.qt_gui
def test_operating_snapshot_sequence_never_nests_an_event_pump():
    line = "    result = run_deck(CommandScope.ENGINE, 1, [], full_screen=False)"
    assert OPERATING_CHILD.count(line) == 1
    source = OPERATING_CHILD.replace(
        line,
        '    with patch("PySide6.QtCore.QCoreApplication.processEvents", '
        'side_effect=AssertionError("FORBIDDEN_NESTED_EVENT_PUMP")), '
        'patch("tests.ui.native_deck_support.sleep", side_effect=AssertionError("FORBIDDEN_SLEEP")):\n    ' + line,
    )
    result = run_native_program(source, timeout=20, periodic_tracebacks=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ACCESSORY_CHECKS_COMPLETED" in result.stdout


@pytest.mark.qt_gui
def test_operating_snapshot_sequence_rejects_a_refresh_that_never_schedules_its_worker():
    source = OPERATING_CHILD.replace("                catalog._refresh_operating()", "                pass")
    assert source != OPERATING_CHILD
    result = run_native_program(source, timeout=20, periodic_tracebacks=True)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "The operating refresh must schedule its actual loader" in result.stderr
    assert "ACCESSORY_CHECKS_COMPLETED" not in result.stdout
