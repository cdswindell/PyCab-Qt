#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Record transactions preserve targets and drafts without waiting on Qt."""

from threading import Event, get_ident
from types import SimpleNamespace
from unittest.mock import Mock

# Test dependencies are declared separately in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication

from pytrain.comm.command_listener import CommandDispatcher
from pytrain.db.component_state import ComponentStateDict
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.pdi.base_req import BaseReq
from pytrain.pdi.pdi_listener import PdiDispatcher
from pytrain.pdi.pdi_req import PdiReq
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt import state_info_controller as info_module
from pytrain_ui.qt import ops_controller as ops_module
from pytrain_ui.qt.background_tasks import BackgroundTasks
from pytrain_ui.qt.ops_controller import OpsController
from pytrain_ui.qt.state_info_controller import StateInfoController
from tests.ui.test_qt_deck import BUTTON_CHILD, DECK_CHILD
from tests.ui.worker_return_receipts import TaskResultReceipt, cleanup_owned
from tests.ui.native_deck_support import run_native_program


@pytest.fixture
def records(monkeypatch):
    app = QCoreApplication.instance() or QCoreApplication([])
    states = {
        scope: ComponentStateDict(scope)
        for scope in (CommandScope.ENGINE, CommandScope.ACC, CommandScope.SWITCH, CommandScope.ROUTE)
    }
    for scope in (CommandScope.ENGINE, CommandScope.ACC, CommandScope.SWITCH):
        for initial_address in (8, 9):
            state = states[scope][initial_address]
            state.initialize(scope, initial_address)
            state.comp_data.road_name = f"Test {initial_address}"
            state.comp_data.road_number = str(initial_address).zfill(4)

    def lookup(scope, address, create=False):
        group = states.get(scope, {})
        return group[address] if create else group.get(address)

    monkeypatch.setattr(ComponentStateStore, "get_state", lookup)
    monkeypatch.setattr(
        ComponentStateStore, "get", lambda: SimpleNamespace(get_all=lambda scope: list(states.get(scope, {}).values()))
    )
    monkeypatch.setattr(CommandDispatcher, "get", lambda: Mock())
    monkeypatch.setattr(CommandDispatcher, "is_built", lambda: False)
    monkeypatch.setattr(PdiDispatcher, "is_built", lambda: False)
    monkeypatch.setitem(vars(info_module), "occupants_of", lambda *_args, **_kwargs: [])
    monkeypatch.setitem(vars(ops_module), "occupants_of", lambda *_args, **_kwargs: [])
    return app, states


def test_background_transactions_keep_fifo_and_deliver_results_on_owner_thread(records):
    app, _ = records
    entered, release, sent = Event(), Event(), Event()
    calls, results = [], []
    tasks = BackgroundTasks()
    receipt = None

    def first():
        calls.append((1, get_ident()))
        entered.set()
        assert release.wait(2)
        return "first"

    def second():
        calls.append((2, get_ident()))
        sent.set()
        raise OSError("offline")

    def complete(value, error):
        results.append((value, error, get_ident()))

    try:
        tasks.submit(first, complete)
        tasks.submit(second, complete)
        assert entered.wait(1) and not sent.is_set()
        receipt = TaskResultReceipt(tasks)
        app.processEvents()
        release.set()
        receipt.deliver(timeout=2)
        assert len(results) == 2
        assert [number for number, _ in calls] == [1, 2]
        assert all(thread != get_ident() for _, thread in calls)
        assert results[0] == ("first", None, get_ident())
        assert results[1][0] is None and str(results[1][1]) == "offline" and results[1][2] == get_ident()
    finally:

        def returned():
            tasks._worker.join(1)
            assert not tasks._worker.is_alive()

        # Conditional cleanup is invoked for its side effect; no return value is consumed.
        # noinspection PyNoneFunctionAssignment
        cleanup_owned(release.set, tasks.close, returned, lambda: receipt.restore() if receipt is not None else None)


@pytest.mark.parametrize("action", ["field", "identity", "create", "add", "address", "read"])
def test_info_transactions_return_before_delivery_and_ignore_completion_after_navigation(records, monkeypatch, action):
    app, states = records
    entered, release, sent = Event(), Event(), Event()
    threads, requests, completed = [], [], []

    def transport(request, **_kwargs):
        threads.append(get_ident())
        requests.append(request)
        entered.set()
        assert release.wait(2)
        sent.set()

    monkeypatch.setattr(BaseReq, "process_sync_reqs", transport)
    monkeypatch.setattr(CommandReq, "send", transport)
    monkeypatch.setattr(PdiReq, "send", transport)
    controller = StateInfoController()
    receipt = None
    controller.actionFinished.connect(lambda *args: completed.append(args))
    try:
        if action == "field":
            controller.openFor("ENGINE", 8, False)
            assert controller.edit("name", "New locomotive")
        elif action == "identity":
            controller.openFor("ACC", 8, False, "TMCC")
            assert controller.saveAccessoryIdentity({"name": "New accessory"})
        elif action == "create":
            controller.openFor("ENGINE", 7, True)
            assert controller.edit("name", "Draft engine")
            controller.create()
        elif action == "add":
            controller.openFor("ACC", 0, True)
            assert controller.addAccessory(7, "New accessory", "7", False)
        elif action == "address":
            assert controller.programEngineAddress(8) == ""
        else:
            states[CommandScope.ACC][8].comp_data.road_name = ""
            states[CommandScope.ACC][8].comp_data.road_number = ""
            controller.openFor("ACC", 8, False, "TMCC")
        assert entered.wait(1)
        receipt = TaskResultReceipt(controller._tasks)
        controller.refresh(False)
        assert controller.property("model")["busy"] and not sent.is_set()
        controller.close()
        controller.openFor("ENGINE", 9, False)
        assert controller.property("model")["tmccId"] == 9
        assert not controller.property("model")["busy"]
        release.set()
        receipt.deliver(timeout=2)
        assert sent.is_set()
        assert controller.property("model")["tmccId"] == 9 and not completed
        assert threads and all(thread != get_ident() for thread in threads)
        captured = requests[0]
        if isinstance(captured, list):
            assert all(request.tmcc_id == (7 if action == "create" else 8) for request in captured)
        else:
            assert captured.tmcc_id == (7 if action == "add" else 8)
    finally:
        release.set()
        controller.shutdown()
        if receipt is not None:
            receipt.close(timeout=2)


def test_info_save_failure_preserves_fields_and_allows_retry(records, monkeypatch):
    app, _ = records
    controller = StateInfoController()
    assert controller.thread() == app.thread()
    controller.openFor("ACC", 8, False, "TMCC")
    monkeypatch.setattr(BaseReq, "process_sync_reqs", Mock(side_effect=OSError("offline")))
    try:
        with_observer = TaskResultReceipt(
            controller._tasks, submit=lambda: controller.saveAccessoryIdentity({"name": "Keep this draft"})
        )
        try:
            assert with_observer.submission_result
            with_observer.deliver(timeout=2)
            assert not controller.property("model")["busy"]
        finally:
            with_observer.restore()
        assert controller.property("model")["editable"]
        assert "offline" in controller.property("model")["status"]
        assert controller.property("model")["tmccId"] == 8
        delivered = Mock()
        monkeypatch.setattr(BaseReq, "process_sync_reqs", delivered)
        with_observer = TaskResultReceipt(
            controller._tasks, submit=lambda: controller.saveAccessoryIdentity({"name": "Keep this draft"})
        )
        try:
            assert with_observer.submission_result
            with_observer.deliver(timeout=2)
            assert not controller.property("model")["busy"]
        finally:
            with_observer.restore()
        delivered.assert_called_once()
        assert {row["key"]: row["value"] for row in controller.property("model")["identity"]} == {
            "name": "Keep this draft",
            "number": "0008",
        }
    finally:
        controller.shutdown()


@pytest.mark.parametrize("action", ["identity", "address", "route"])
def test_ops_transactions_return_while_delivery_is_blocked_and_close_does_not_join(records, monkeypatch, action):
    app, _ = records
    entered, release, sent = Event(), Event(), Event()
    threads, completions = [], []

    def transport(_request, **_kwargs):
        threads.append(get_ident())
        entered.set()
        assert release.wait(2)
        sent.set()

    monkeypatch.setattr(BaseReq, "process_sync_reqs", transport)
    monkeypatch.setattr(CommandReq, "send", transport)
    scope = CommandScope.ROUTE if action == "route" else CommandScope.SWITCH
    controller = OpsController(scope)
    receipt = None
    controller.editFinished.connect(lambda *args: completions.append(args))
    try:
        if action == "route":
            controller.openNewRouteBuilder()
            assert controller.assignRouteBuilderId(7) == ""
            assert controller.addRouteComponent("SWITCH", 8) == ""
            assert controller.saveRouteBuilder("New route", "7") == ""
            assert controller.routeBuilderOpen
        elif action == "identity":
            assert controller.saveSwitchIdentity(8, "New switch", "8") == ""
        else:
            assert controller.programSwitchAddress(8) == ""
        assert entered.wait(1) and controller.editBusy
        receipt = TaskResultReceipt(controller._tasks)
        app.processEvents()
        assert not sent.is_set()
        controller.close()
        assert not sent.is_set()
        release.set()
        receipt.deliver(timeout=2)
        assert sent.is_set()
        assert not completions
        assert all(thread != get_ident() for thread in threads)
    finally:
        release.set()
        controller.close()
        if receipt is not None:
            receipt.close(timeout=2)


# Verify a real editor's close and the other pane while identity writes are blocked.
# noinspection SpellCheckingInspection
TRANSACTION_CHILD = (
    BUTTON_CHILD[: BUTTON_CHILD.index("def factory(argv):")]
    + r"""
from threading import Event
from PySide6.QtQml import QQmlEngine
from pytrain.pdi.base_req import BaseReq
from tests.ui.native_snapshot_steps import SnapshotScenario, snapshot_idle, NativeTargetStep
from tests.ui.worker_return_receipts import TaskResultReceipt, cleanup_owned
applications=[]
def factory(argv):
    app=QGuiApplication(argv)
    applications.append(app)
    entered,release,done=Event(),Event(),Event()
    def checks():
        return SnapshotScenario(steps())
    def steps():
        receipt = None
        window=native_window(app, 'deck')
        try:
            deck=QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            pane=deck.left
            info=pane.controllers["stateInfoController"]
            pane.evaluate('window.openStateInfo("ENGINE",1,false,"",false)')
            workspace = pane.workspace
            def current_info_close():
                if pane.workspace is not workspace or pane.controllers["stateInfoController"] is not info:
                    return None
                if (not workspace.property("stateInfoVisible")
                        or workspace.property("stateInfoScope") != "ENGINE"
                        or workspace.property("stateInfoId") != 1
                        or info.model.get("tmccId") != 1 or info.model.get("scopeTitle") != "Engine"):
                    return None
                close = visual_named(workspace, "closeStateInfoButton")
                owner = close.parentItem() if close is not None else None
                while owner is not None:
                    if owner.metaObject().indexOfProperty("controller") >= 0 and owner.property("controller") is info:
                        return close
                    owner = owner.parentItem()
                return None
            yield snapshot_idle((info._snapshot_loader, info._availability_loader))
            assert bool(info.model.get("editable"))
            target = NativeTargetStep(window, current_info_close)
            yield target
            def transport(*_args,**_kwargs):
                entered.set()
                assert release.wait(8)
                done.set()
            with patch.object(BaseReq,"process_sync_reqs",transport):
                assert info.edit("name","Queued locomotive")
                assert entered.wait(3)
                assert entered.is_set()
                assert info.model["busy"]
                receipt = TaskResultReceipt(info._tasks)
                target = NativeTargetStep(window, current_info_close)
                yield target
                close, _point = target.result
                assert close is not None and close.isVisible() and close.isEnabled()
                QTest.mouseClick(window,Qt.LeftButton,pos=close.mapToScene(close.boundingRect().center()).toPoint())
                assert not pane.workspace.property("stateInfoVisible")
                other=visual_named(deck.right.workspace,"scopeButton-ROUTE")
                QTest.mouseClick(window,Qt.LeftButton,pos=other.mapToScene(other.boundingRect().center()).toPoint())
                assert deck.right.workspace.property("activeScope")=="ROUTE"
                assert not done.is_set() and not window.grabWindow().isNull()
                release.set()
                receipt.deliver(timeout=3)
                assert receipt.retired()
                assert done.is_set()
                assert not pane.workspace.property("stateInfoVisible") and info.model=={}
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            cleanup_owned(release.set, lambda: receipt.close(timeout=3) if receipt is not None else None,
                          window.close, app.quit)
    when_native_ready(app, checks,
                      window_query=lambda: native_window(app, 'deck'),
                      on_failure=failures.append)
    return app
"""
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :]
)


@pytest.mark.qt_gui
def test_real_info_editor_and_opposite_pane_work_during_blocked_save():
    result = run_native_program(TRANSACTION_CHILD, timeout=25)
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr


def test_route_completion_does_not_discard_later_draft_changes(records, monkeypatch):
    app, _ = records
    entered, release, sent = Event(), Event(), Event()

    def transport(_requests, **_kwargs):
        entered.set()
        assert release.wait(2)
        sent.set()

    monkeypatch.setattr(BaseReq, "process_sync_reqs", transport)
    controller = OpsController(CommandScope.ROUTE)
    assert controller.thread() == app.thread()
    receipt = None
    finished = Mock()
    controller.editFinished.connect(finished)
    try:
        controller.openNewRouteBuilder()
        assert controller.assignRouteBuilderId(7) == ""
        assert controller.addRouteComponent("SWITCH", 8) == ""
        assert controller.saveRouteBuilder("New route", "7") == ""
        assert entered.wait(1)
        assert controller.addRouteComponent("SWITCH", 9) == ""
        receipt = TaskResultReceipt(controller._tasks)
        release.set()
        receipt.deliver(timeout=2)
        assert not controller.editBusy
        assert sent.is_set() and controller.routeBuilderOpen
        assert [row["tmccId"] for row in controller.property("routeComponents")] == [8, 9]
        finished.assert_not_called()
    finally:
        # Conditional cleanup is invoked for its side effect; no return value is consumed.
        # noinspection PyNoneFunctionAssignment
        cleanup_owned(release.set, controller.close, lambda: receipt.restore() if receipt is not None else None)


@pytest.mark.parametrize("mismatch", [None, "workspace", "controller", "record", "view_owner", "closed"])
def test_actual_editor_admission_rejects_stale_graph_or_unbound_body(mismatch):
    import ast

    tree = ast.parse(TRANSACTION_CHILD)
    selected = next(
        node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "current_info_close"
    )
    info = SimpleNamespace(model={"tmccId": 1, "scopeTitle": "Engine"})
    properties = {"stateInfoVisible": True, "stateInfoScope": "ENGINE", "stateInfoId": 1}
    workspace = SimpleNamespace(property=properties.get)
    pane = SimpleNamespace(workspace=workspace, controllers={"stateInfoController": info})
    owner = SimpleNamespace(
        metaObject=lambda: SimpleNamespace(indexOfProperty=lambda _name: 0),
        property=lambda _name: object() if mismatch == "view_owner" else info,
        parentItem=lambda: None,
    )
    close = SimpleNamespace(parentItem=lambda: owner)
    if mismatch == "workspace":
        pane.workspace = object()
    elif mismatch == "controller":
        pane.controllers["stateInfoController"] = object()
    elif mismatch == "record":
        info.model["tmccId"] = 9
    elif mismatch == "closed":
        properties["stateInfoVisible"] = False
    namespace = {"pane": pane, "workspace": workspace, "info": info, "visual_named": lambda *_args: close}
    assert isinstance(selected, ast.FunctionDef)
    exec(compile(ast.Module(body=[selected], type_ignores=[]), "<actual editor admission>", "exec"), namespace)
    assert namespace["current_info_close"]() is (close if mismatch is None else None)
