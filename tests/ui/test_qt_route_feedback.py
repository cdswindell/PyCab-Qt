#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Route requests stay visible until alignment feedback or a bounded timeout."""

import os
import subprocess
import sys
from threading import Event, current_thread, get_ident
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication, QMetaObject, Qt

from pytrain.comm.command_listener import CommandDispatcher
from pytrain.db.comp_data import RouteData
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.components import RouteComponent
from pytrain.db.state_changes import StateChange
from pytrain.pdi.base_req import BaseReq
from pytrain.pdi.constants import PdiCommand
from pytrain.pdi.pdi_listener import PdiDispatcher
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1SwitchCommandEnum
from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2RouteCommandEnum
from pytrain_ui.qt import ops_controller as module
from tests.ui.test_qt_switch_filters import FILTER_CHILD
from tests.ui.delivery_support import DeliveryRecorder
from tests.ui.worker_return_receipts import cleanup_owned
from tests.ui.test_qt_info_snapshot import require_release
from tests.ui.test_qt_relative_throttles import current_deliveries, finish_deliveries


# This observer is scoped to the Route owner's existing detached snapshot stream.
# noinspection PyProtectedMember
def observe_route_reads(controller):
    from tests.ui.snapshot_read_receipts import SnapshotReadReceipts

    loader = controller._loader
    assert loader is not None
    reads = SnapshotReadReceipts(loader._read, loader._submit, loader._closed)
    loader._read, loader._submit = reads.read, reads.submit
    loader.ready.connect(reads.published)
    return reads


# noinspection PyProtectedMember
def route_publication_current(controller, reads, after=None):
    snapshot = controller._read_snapshot
    if controller._closed or snapshot is None or controller.rows != snapshot.rows:
        return False
    if after is None:
        return True  # The fixture's equivalent synchronous initial publication is valid.
    return any(
        request.result is snapshot and reads.worker_complete(request) and reads.delivered(request)
        for request in reads.requests[after:]
    )


# Teardown only: close this instrumented loader, then restore its original hooks.
# noinspection PyProtectedMember
def retire_route_reads(controller, reads, waiter):
    from PySide6.QtCore import QEvent

    loader = controller._loader
    original_read, original_submit = reads._read, reads._submit

    def disconnected():
        assert loader.ready.disconnect(reads.published) is not False

    def restore_read():
        loader._read = original_read

    def restore_submit():
        loader._submit = original_submit

    def verified_discard():
        for request in reads.requests:
            assert reads.worker_returned(request), "The selected whole Route worker must return before discard"
            reads.assert_discarded(request)

    def clear_observer():
        if all(reads.worker_returned(request) for request in reads.requests):
            reads.requests.clear()
            reads.publications.clear()
            reads._read = reads._submit = None

    cleanup_owned(
        loader.close,
        lambda: waiter(
            lambda: all(reads.worker_returned(receipt) for receipt in reads.requests),
            "The observed Route workers did not return",
        ),
        lambda: QCoreApplication.sendPostedEvents(loader, QEvent.Type.MetaCall),
        verified_discard,
        disconnected,
        restore_read,
        restore_submit,
        clear_observer,
    )


def admit_route_row(controller, reads, window, workspace, profile, resolve, *, after=None, waiter=None, layout=None):
    from tests.ui.native_deck_support import wait_for_native_layout, wait_until

    waiter, layout = waiter or wait_until, layout or wait_for_native_layout

    def bound(items):
        if not items or any(item is None for item in items) or not route_publication_current(controller, reads, after):
            return False
        view, row, align = items

        def belongs(item, owner):
            while item is not None and item is not owner:
                item = item.parentItem()
            return item is owner

        data = row.property("rowData")
        data = data.toVariant() if hasattr(data, "toVariant") else data
        current = next((value for value in controller.rows if value["tmccId"] == 2), None)
        return (
            belongs(view, workspace)
            and belongs(row, view)
            and belongs(align, row)
            and workspace.property("activeScope") == "ROUTE"
            and workspace.property("previewProfile") == profile
            and view.property("controller") is controller
            and view.property("deckLayout") is workspace.property("steamDeckLayout")
            and current is not None
            and data == current
            and align.property("text") == "Align"
        )

    waiter(
        lambda: bound(resolve()), f"The current Route2 publication and owning row did not bind for profile {profile!r}"
    )

    def measured():
        items = resolve()
        return items if bound(items) else None

    observed = layout(window, measured)
    current_items = resolve()
    assert bound(current_items), "The current Route row changed during measured layout"
    assert (
        observed is not None
        and len(observed) == len(current_items)
        and all(first is second for first, second in zip(observed, current_items))
    ), "The measured Route row was replaced before its outcome assertions"
    return current_items


@pytest.fixture
def routes(monkeypatch):
    app = QCoreApplication.instance() or QCoreApplication([])
    monkeypatch.setattr(CommandDispatcher, "get", Mock(return_value=Mock()))
    monkeypatch.setattr(PdiDispatcher, "is_built", lambda: False)
    monkeypatch.setattr(CommandReq, "send", Mock())
    # Keep this fixture's real store out of later tests that substitute store methods.
    # noinspection PyProtectedMember
    monkeypatch.setattr(ComponentStateStore, "_instance", None)
    store = ComponentStateStore.build()
    for address in (1, 2):
        switch = store.get_state(CommandScope.SWITCH, address)
        assert switch is not None
        switch.initialize(CommandScope.SWITCH, address)
        switch.update(CommandReq.build(TMCC1SwitchCommandEnum.OUT, address))
        data = RouteData(None, address + 10)
        data.road_name = f"Test route {address + 10}"
        data.components = [RouteComponent(address, 0)]
        # The dynamic PDI enum member is a PdiCommand at runtime.
        # noinspection PyTypeChecker
        request = BaseReq(address + 10, PdiCommand.BASE_MEMORY, scope=CommandScope.ROUTE, data_bytes=data.as_bytes())
        route = store.get_state(CommandScope.ROUTE, address + 10)
        assert route is not None
        route.update(BaseReq(request.as_bytes))
    requests = []
    controller = module.OpsController(CommandScope.ROUTE, request_sender=requests.append)
    yield controller, requests, store, app
    controller.close()


def test_pending_routes_capture_both_entry_paths_and_settle_independently(routes):
    controller, requests, store, _app = routes
    controller.fireRoute(11)
    controller.select(12)
    controller.operate("SET")
    assert controller.pendingRouteIds == [11, 12]
    assert [(request.command, request.address) for request in requests] == [
        (TMCC2RouteCommandEnum.FIRE, 11),
        (TMCC2RouteCommandEnum.FIRE, 12),
    ]
    store.get_state(CommandScope.SWITCH, 1).update(CommandReq.build(TMCC1SwitchCommandEnum.THRU, 1))
    controller.applyStateChanges(frozenset({StateChange(CommandScope.ROUTE, 11)}))
    assert controller.pendingRouteIds == [12]
    assert next(row for row in controller.rows if row["tmccId"] == 11)["stateText"] == "Aligned"
    ComponentStateStore.delete_state(store.get_state(CommandScope.ROUTE, 12))
    controller.reload()
    assert controller.pendingRouteIds == []


def test_repeat_requests_restart_only_their_own_timeout_without_gui_state_reads(routes, monkeypatch):
    controller, _requests, _store, _app = routes
    clock = Mock(return_value=100.0)
    monkeypatch.setitem(vars(module), "monotonic", clock)
    controller.fireRoute(11)
    controller.fireRoute(12)
    clock.return_value = 105.0
    controller.fireRoute(12)
    # Expiration must use its local deadline, not acquire a component-state lock.
    monkeypatch.setattr(ComponentStateStore, "get_state", Mock(side_effect=AssertionError("GUI state read")))
    clock.return_value = 111.0
    assert controller._route_timer.interval() == 100
    assert QMetaObject.invokeMethod(controller._route_timer, "timeout", Qt.ConnectionType.DirectConnection)
    assert controller.pendingRouteIds == [12]
    clock.return_value = 116.0
    assert QMetaObject.invokeMethod(controller._route_timer, "timeout", Qt.ConnectionType.DirectConnection)
    assert controller.pendingRouteIds == []


def test_invalid_closed_and_failed_requests_do_not_leave_pending_feedback(routes, monkeypatch):
    controller, requests, _store, _app = routes
    controller.fireRoute(99)
    assert not requests and not controller.pendingRouteIds
    monkeypatch.setattr(CommandReq, "build", Mock(side_effect=RuntimeError("Cannot build request")))
    with pytest.raises(RuntimeError, match="Cannot build request"):
        controller.fireRoute(11)
    assert controller.pendingRouteIds == []
    controller.close()
    controller.fireRoute(12)
    assert controller.pendingRouteIds == []


# This test inspects only its owned sender/timer; worker bookkeeping stays primitive.
# noinspection PyProtectedMember
def test_standalone_route_controller_never_waits_for_its_owned_sender_on_close(routes, monkeypatch):
    from pytrain_ui.qt.command_sender import QueuedCommandSender

    _injected, _requests, _store, _app = routes
    started, release, expired = Event(), Event(), Event()
    threads, returned, errors, workers = [], {}, {}, {}
    original_run = QueuedCommandSender._run

    def worker(sender, requests=None, emergency=False):
        identity = id(sender)
        terminal = returned.setdefault(identity, Event())
        workers[identity] = current_thread()
        try:
            original_run(sender, requests, emergency)
        except BaseException as worker_failure:
            errors[identity] = type(worker_failure).__name__
            raise
        finally:
            # The original queue frame is gone; no GUI callback/object reads here.
            del sender, requests
            terminal.set()

    selected_ids = set()

    def send(request):
        assert id(request) in selected_ids
        assert request.command == TMCC2RouteCommandEnum.FIRE and request.address == 11
        threads.append(get_ident())
        started.set()
        require_release(release, expired, 2)

    monkeypatch.setattr(QueuedCommandSender, "_run", worker)
    monkeypatch.setattr(CommandReq, "send", send)
    controller = module.OpsController(CommandScope.ROUTE)
    original_send = controller._request_sender

    def submit(request, **kwargs):
        selected_ids.add(id(request))
        return original_send(request, **kwargs)

    recorder = DeliveryRecorder(submit)
    controller._request_sender = recorder.submit
    try:
        controller.fireRoute(11)
        selected = current_deliveries(
            recorder.admitted,
            0,
            lambda request: request.command == TMCC2RouteCommandEnum.FIRE and request.address == 11,
        )
        assert len(selected) == 1
        assert started.wait(1)
        assert not expired.is_set() and not selected[0].completed.is_set()
        assert len(threads) == 1 and threads[0] != get_ident()
        controller.close()
        assert controller._closed and not controller._route_timer.isActive() and not controller.pendingRouteIds
        assert not expired.is_set() and not selected[0].completed.is_set(), (
            "Closing must return while the selected route send is still explicitly held"
        )
    finally:
        release.set()

        def completed_now(predicate, message):
            assert predicate(), message

        def worker_returned():
            identity = id(controller._owned_sender)
            assert returned[identity].wait(1), "The selected queue frame did not return"
            workers[identity].join(1)
            assert not workers[identity].is_alive(), "The selected owned sender Thread must return"

        def restored():
            controller._request_sender = original_send
            recorder.admitted.clear()

        cleanup_owned(
            controller.close,
            worker_returned,
            lambda: finish_deliveries(tuple(recorder.admitted), completed_now),
            restored,
        )
    assert not expired.is_set() and not errors


# Reuse the actual application and hardware-isolated stores; Qt API spelling is fixed.
# noinspection SpellCheckingInspection
ROUTE_FEEDBACK_CHILD = (
    FILTER_CHILD[: FILTER_CHILD.index("def app_factory(argv):")]
    + r"""
from threading import Event, current_thread, get_ident
from time import monotonic
from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2RouteCommandEnum
from tests.ui.native_row_size_steps import row_size_step
from tests.ui.delivery_support import DeliveryRecorder
from tests.ui.test_qt_info_snapshot import require_release
from tests.ui.test_qt_relative_throttles import current_deliveries, finish_deliveries
from tests.ui.test_qt_route_feedback import observe_route_reads, retire_route_reads, admit_route_row
from tests.ui.native_deck_support import wait_for_native_layout, wait_for_native_target
from tests.ui.animation_steps import animation_steps
from tests.ui.worker_return_receipts import cleanup_owned
from PySide6.QtCore import QMetaObject

applications = []
def app_factory(argv):
    app = QGuiApplication(argv)
    applications.append(app)
    release, started, expired = Event(), Event(), Event()
    def checks():
        window = native_window(app, "cab")
        reads, recorder, controller, original_sender = None, None, None, None
        try:
            workspace = window.property("workspace")
            context = QQmlEngine.contextForObject(workspace.childItems()[0])
            controller = context.contextProperty("routeOpsController")
            gui_thread = get_ident()
            delivery_threads, selected_ids = [], set()
            reads = observe_route_reads(controller)
            original_sender = controller._request_sender
            def submit(request, **kwargs):
                selected_ids.add(id(request))
                return original_sender(request, **kwargs)
            recorder = DeliveryRecorder(submit)
            controller._request_sender = recorder.submit
            def evaluate(source):
                expression = QQmlExpression(context,workspace,source)
                result = expression.evaluate()
                assert not expression.hasError(), expression.error().toString()
                return result[0] if isinstance(result,tuple) else result
            def descendants(item):
                yield item
                for child in item.childItems():
                    yield from descendants(child)
            def named(name):
                return next(item for item in descendants(workspace) if item.objectName()==name and item.isVisible())
            def wait_for(predicate, message="Route outcome did not complete"):
                for _ in range(100):
                    if predicate(): return
                    QTest.qWait(10)
                assert predicate(), message
            def row_data(item):
                value = item.property("rowData")
                return value.toVariant() if hasattr(value,"toVariant") else value
            def resolve_route():
                view = evaluate("routeOpsView")
                view = view.toQObject() if hasattr(view, "toQObject") else view
                if view is None:
                    return None
                candidates = [item for item in descendants(view) if item.objectName()=="operationsRosterRow"
                              and item.isVisible() and row_data(item)["tmccId"]==2]
                if not candidates:
                    return None
                assert len(candidates) == 1
                row = candidates[0]
                buttons = [item for item in descendants(row) if item.property("text")=="Align"
                           and item.metaObject().indexOfSignal("clicked()") >= 0]
                assert len(buttons) == 1
                return view, row, buttons[0]
            def current_row(profile, after=None):
                return admit_route_row(controller, reads, window, workspace, profile, resolve_route,
                                       after=after, waiter=wait_for)
            def send(request, **_kwargs):
                if request.command == TMCC2RouteCommandEnum.FIRE:
                    assert id(request) in selected_ids and request.address == 2
                    delivery_threads.append(get_ident())
                    started.set()
                    require_release(release, expired, 10)
            yield row_size_step(context.contextProperty("rowHeightPreferences"), "large")
            with patch.object(CommandReq,"send",send):
                for index,(profile,width,height) in enumerate((("pi",720,1280),("pycab",720,1280),("deck",639,800))):
                    window.resize(width,height+44)
                    workspace.setProperty("previewProfile",profile)
                    workspace.setProperty("previewWidth",width)
                    workspace.setProperty("previewHeight",height)
                    evaluate('window.changeScope("ROUTE",false)')
                    data_checkpoint = len(reads.requests) if index else None
                    store.get_state(CommandScope.SWITCH,2).update(CommandReq.build(TMCC1SwitchCommandEnum.OUT,2))
                    _view, row, align = current_row(profile, data_checkpoint)
                    release.clear(); started.clear(); expired.clear(); selected_ids.clear()
                    checkpoint = len(recorder.admitted)
                    QTest.mouseClick(window,Qt.LeftButton,pos=align.mapToScene(align.boundingRect().center()).toPoint())
                    selected = current_deliveries(recorder.admitted, checkpoint,
                        lambda request: request.command == TMCC2RouteCommandEnum.FIRE and request.address == 2)
                    assert len(selected) == 1
                    wait_for(started.is_set)
                    assert not expired.is_set() and not selected[0].completed.is_set(), (
                        "The GUI must return while the selected route delivery remains explicitly held")
                    assert controller.pendingRouteIds == [2]
                    _view, row, _align = current_row(profile)
                    glow = next(item for item in descendants(row) if item.objectName()=="routePendingGlow-2")
                    # Observe every animation update, not two arbitrary phases that may coincide.
                    opacity_samples = [glow.opacity()]
                    observing = [True]
                    def record_opacity():
                        if observing[0]:
                            assert get_ident() == gui_thread
                            opacity_samples.append(glow.opacity())
                    glow.opacityChanged.connect(record_opacity)
                    try:
                        wait_for(lambda: max(opacity_samples)-min(opacity_samples) > 0.02,
                                 "The pending row must visibly pulse")
                    finally:
                        observing[0] = False
                        def disconnected_pulse():
                            assert glow.opacityChanged.disconnect(record_opacity) is not False
                        cleanup_owned(disconnected_pulse)
                    assert not window.grabWindow().isNull()
                    engine_key = named("scopeButton-ENGINE")
                    QTest.mouseClick(window,Qt.LeftButton,
                        pos=engine_key.mapToScene(engine_key.boundingRect().center()).toPoint())
                    assert workspace.property("activeScope")=="ENGINE"
                    assert not expired.is_set() and not selected[0].completed.is_set(), (
                        "Another control must work before the selected transport is released")
                    evaluate('window.changeScope("ROUTE",false)')
                    release.set()
                    finish_deliveries(selected, wait_for)
                    assert not expired.is_set() and delivery_threads[-1] != gui_thread
                    data_checkpoint = len(reads.requests)
                    store.get_state(CommandScope.SWITCH,2).update(CommandReq.build(TMCC1SwitchCommandEnum.THRU,2))
                    _view, row, _align = current_row(profile, data_checkpoint)
                    assert next(value for value in controller.rows if value["tmccId"] == 2)["stateText"] == "Aligned"
                    assert not controller.pendingRouteIds
                    glow = next(item for item in descendants(row) if item.objectName()=="routePendingGlow-2")
                    assert not glow.isVisible()
                    row = glow.parentItem()
                    assert row.property("color").name()=="#264c40"
                    with patch("pytrain_ui.qt.ops_controller.monotonic",return_value=100.0) as clock:
                        checkpoint = len(recorder.admitted)
                        controller.select(2)
                        controller.operate("SET")
                        assert controller.pendingRouteIds == [2]
                        timer = controller._route_timer
                        assert timer.isActive() and timer.interval() == 100
                        clock.return_value = 111.0
                        assert QMetaObject.invokeMethod(timer,"timeout",Qt.ConnectionType.DirectConnection)
                        assert not controller.pendingRouteIds
                        assert not timer.isActive()
                    timeout_send = current_deliveries(recorder.admitted, checkpoint,
                        lambda request: request.command == TMCC2RouteCommandEnum.FIRE and request.address == 2)
                    finish_deliveries(timeout_send, wait_for)
                    _view, row, _align = current_row(profile)
                    assert row.property("color").name()=="#264c40", "Timeout must preserve the observed state color"
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            release.set()
            for cleanup in (
                lambda: finish_deliveries(tuple(recorder.admitted), wait_for) if recorder is not None else None,
                lambda: retire_route_reads(controller, reads, wait_for) if reads is not None else None,
            ):
                try:
                    cleanup()
                except BaseException:
                    traceback.print_exc()
                    failures.append(True)
            if recorder is not None:
                recorder.admitted.clear()
            if original_sender is not None:
                controller._request_sender = original_sender
            window.close()
            print("ROUTE_FEEDBACK_FAILURE_COUNT", len(failures), flush=True)
            app.exit(1 if failures else 0)
    when_native_ready(app, checks,
                      window_query=lambda: native_window(app, 'cab'),
                      on_failure=failures.append)
    return app
"""
    + FILTER_CHILD[FILTER_CHILD.index('with (\n    patch("PySide6.QtGui.QGuiApplication"') :]
)


REAL_TIME_ROUTE_FEEDBACK_CHILD = ROUTE_FEEDBACK_CHILD
_ROUTE_PULSE_OBSERVATION = r"""
                        wait_for(lambda: max(opacity_samples)-min(opacity_samples) > 0.02,
                                 "The pending row must visibly pulse")
"""
_ROUTE_ORDERED_PULSE = r"""
                        animations = [child for child in glow.children()
                                      if child.metaObject().className() == "QQuickSequentialAnimation"]
                        assert len(animations) == 1
                        with animation_steps(animations[0], message="The pending row must visibly pulse") as advance:
                            advance(0)
                            opacity_samples[:] = [glow.opacity()]
                            advance(150)
                            assert max(opacity_samples)-min(opacity_samples) > 0.02, (
                                "The pending row must visibly pulse")
"""
assert ROUTE_FEEDBACK_CHILD.count(_ROUTE_PULSE_OBSERVATION) == 1
ROUTE_FEEDBACK_CHILD = ROUTE_FEEDBACK_CHILD.replace(_ROUTE_PULSE_OBSERVATION, _ROUTE_ORDERED_PULSE)


def run_route_feedback_child(source):
    return subprocess.run(
        [sys.executable, "-c", source],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=40,
        check=False,
    )


@pytest.mark.qt_gui
def test_route_pending_rows_repaint_during_blocked_transport_and_settle_on_feedback_or_timeout():
    result = run_route_feedback_child(ROUTE_FEEDBACK_CHILD)
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr


@pytest.mark.qt_gui
def test_route_pending_feedback_rejects_a_visible_but_stopped_animation():
    # Stop the real QML animation before registering observations; visibility alone is insufficient.
    source = ROUTE_FEEDBACK_CHILD.replace(
        "opacity_samples = [glow.opacity()]",
        """animations = [child for child in glow.children()
                                  if child.metaObject().className() == "QQuickSequentialAnimation"]
                    assert len(animations) == 1
                    assert animations[0].setProperty("running", False)
                    assert glow.isVisible()
                    opacity_samples = [glow.opacity()]""",
    )
    assert source != ROUTE_FEEDBACK_CHILD
    result = run_route_feedback_child(source)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "AssertionError: The pending row must visibly pulse" in result.stderr, result.stderr
    assert "ROUTE_FEEDBACK_FAILURE_COUNT 1" in result.stdout, result.stdout + result.stderr


@pytest.mark.qt_gui
@pytest.mark.qt_performance
def test_route_pending_pulse_retain_real_time_animation():
    result = run_route_feedback_child(REAL_TIME_ROUTE_FEEDBACK_CHILD)
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
