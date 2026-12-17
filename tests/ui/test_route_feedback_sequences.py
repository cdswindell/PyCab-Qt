#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Selected Route delivery, current snapshot publication and measured owner receipts."""

import ast
from concurrent.futures import Future
from queue import Queue
from threading import Condition, Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QCoreApplication, QEvent

from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2RouteCommandEnum
from pytrain_ui.qt.ops_controller import OpsController
from tests.ui.delivery_support import DeliveryRecorder
from tests.ui.snapshot_read_receipts import SnapshotReadReceipts
from tests.ui.worker_return_receipts import cleanup_owned
from tests.ui.test_qt_route_feedback import (
    ROUTE_FEEDBACK_CHILD,
    admit_route_row,
    observe_route_reads,
    retire_route_reads,
    route_publication_current,
    routes as routes,
)
from tests.ui.test_qt_relative_throttles import current_deliveries, finish_deliveries


@pytest.mark.parametrize("stage", ["held", "queued", "current", "closed", "wrong-result"])
def test_route_publication_requires_selected_whole_read_and_current_gui_apply(routes, monkeypatch, stage: str):
    _injected, requests, _store, _app = routes
    controller = OpsController(CommandScope.ROUTE, request_sender=requests.append, background_refresh=True)
    loader, work = controller._loader, []
    monkeypatch.setattr(loader, "_submit", work.append)
    original_read, original_submit = loader._read, loader._submit
    reads = observe_route_reads(controller)
    display = Mock()
    try:
        assert route_publication_current(controller, reads), "Equivalent constructor data does not require a reload"
        checkpoint = len(reads.requests)
        controller.reload()
        loader._timer.stop()
        loader._start()
        assert len(work) == 1 and len(reads.requests) == checkpoint + 1
        selected = reads.requests[-1]
        assert not route_publication_current(controller, reads, checkpoint)
        if stage != "held":
            reads.run_inline(work.pop())
            assert reads.worker_complete(selected) and not reads.delivered(selected)
        if stage == "closed":
            controller.close()
        if stage in ("current", "closed", "wrong-result"):
            QCoreApplication.sendPostedEvents(loader, QEvent.Type.MetaCall)
        if stage == "wrong-result":
            controller._read_snapshot = SimpleNamespace(rows=controller.rows)
        if stage == "current":
            assert controller._read_snapshot is selected.result and reads.delivered(selected)
            assert route_publication_current(controller, reads, checkpoint)
            display(selected.result)
            display.assert_called_once_with(selected.result)
        else:
            assert not route_publication_current(controller, reads, checkpoint)
            display.assert_not_called()
        if stage == "closed":
            reads.assert_discarded(selected)
    finally:
        # Retire only this accepted controlled work, even in the deliberately held case.
        for accepted in work:
            reads.run_inline(accepted)
        work.clear()
        retire_route_reads(controller, reads, lambda predicate, message: predicate() or pytest.fail(message))
        assert loader._read is original_read and loader._submit is original_submit
        controller.close()


@pytest.mark.parametrize(
    "stage",
    [
        "prior",
        "wrong-pane",
        "wrong-scope",
        "wrong-profile",
        "wrong-row",
        "replaced",
        "reacquired",
        "current",
        "linux-deck",
        "linux-wrong-view",
        "stable-wrong",
    ],
)
def test_current_route_graph_precedes_layout_and_preserves_wrong_color_oracle(stage: str):
    model = {"tmccId": 2, "stateText": "Aligned"}
    controller = SimpleNamespace(_closed=False, rows=[model], _read_snapshot=SimpleNamespace(rows=[model]))
    reads = SimpleNamespace(requests=[])
    order = []
    workspace = SimpleNamespace(
        property=lambda name: {
            "activeScope": "ENGINE" if stage == "wrong-scope" else "ROUTE",
            "previewProfile": "deck",
            "steamDeckLayout": stage not in ("linux-deck", "linux-wrong-view"),
        }.get(name)
    )

    def graph():
        view = SimpleNamespace(
            parentItem=lambda: workspace,
            property=lambda name: {"controller": controller, "deckLayout": stage != "linux-deck"}.get(name),
        )
        row = SimpleNamespace(
            parentItem=lambda: view,
            property=lambda name: {
                "rowData": dict(model),
                "color": SimpleNamespace(name=lambda: "#51442f" if stage == "stable-wrong" else "#264c40"),
            }.get(name),
        )
        align = SimpleNamespace(parentItem=lambda: row, property=lambda _name: "Align")
        return view, row, align

    initial = graph()
    active: list[tuple[SimpleNamespace, ...] | None] = [initial]
    if stage == "prior":
        initial[1].property = lambda _name: dict(model, stateText="Unset")
    elif stage == "wrong-pane":
        # This double replaces Qt's existing visual-parent getter.
        # noinspection PyPep8Naming
        initial[0].parentItem = lambda: None
    elif stage == "wrong-profile":
        initial[0].property = lambda name: {"controller": controller, "deckLayout": False}.get(name)
    elif stage == "wrong-row":
        initial[1].property = lambda _name: dict(model, tmccId=3)

    def waited(predicate, message):
        order.append("current")
        assert predicate(), message

    def measured(_window, resolve):
        order.append("layout")
        if stage == "reacquired":
            active[0] = None
            assert resolve() is None
            active[0] = graph()
        observed = resolve()
        if stage == "replaced":
            active[0] = graph()
        return observed

    layout, paint = Mock(side_effect=measured), Mock()

    def outcome():
        current = admit_route_row(
            controller, reads, object(), workspace, "deck", lambda: active[0], waiter=waited, layout=layout
        )
        order.append("color")
        assert current[1].property("color").name() == "#264c40", "Original aligned color must remain the oracle"
        paint(current)

    if stage in ("current", "reacquired", "linux-deck"):
        outcome()
        assert order == ["current", "layout", "color"]
        paint.assert_called_once_with(active[0])
    elif stage == "stable-wrong":
        with pytest.raises(AssertionError, match="Original aligned color"):
            outcome()
        assert order == ["current", "layout", "color"]
        paint.assert_not_called()
    elif stage == "replaced":
        with pytest.raises(AssertionError, match="measured Route row was replaced"):
            outcome()
        paint.assert_not_called()
    else:
        with pytest.raises(AssertionError, match="current Route2 publication"):
            outcome()
        layout.assert_not_called()
        paint.assert_not_called()


@pytest.mark.parametrize("stage", ["no-op", "wrong-route", "prior", "held", "error", "current"])
def test_actual_route_source_requires_whole_selected_send_without_settling_alignment(routes, monkeypatch, stage: str):
    from functools import partial
    from pytrain_ui.qt.command_sender import QueuedCommandSender

    controller, _requests, _store, _app = routes
    worker = SimpleNamespace(
        _lock=Condition(),
        _closed=False,
        _coalesce_throttles=False,
        _normal=Queue(),
        delivery_group=SimpleNamespace(generation=0),
    )
    recorder = DeliveryRecorder(partial(QueuedCommandSender.submit, worker))
    monkeypatch.setattr(controller, "_request_sender", recorder.submit)
    selected, order = [], []

    def sent(packet):
        order.append(("send-enter", packet))
        if selected:
            assert selected[0].request is packet and not selected[0].completed.is_set()
        if stage == "error":
            raise ValueError("selected send failed")
        order.append(("send-return", packet))

    monkeypatch.setattr(CommandReq, "send", sent)

    def returned():
        worker._normal.put(None)
        QueuedCommandSender._run(worker)
        order.append("returned")

    if stage == "prior":
        controller.fireRoute(12)
        returned()
        assert recorder.admitted[0].completed.is_set()
        order.clear()
    checkpoint = len(recorder.admitted)
    if stage == "no-op":
        monkeypatch.setattr(controller, "fireRoute", Mock())
    controller.fireRoute(12 if stage == "wrong-route" else 11)
    display = Mock(side_effect=lambda _packet: order.append("display"))

    def outcome():
        selected[:] = current_deliveries(
            recorder.admitted,
            checkpoint,
            lambda packet: packet.command == TMCC2RouteCommandEnum.FIRE and packet.address == 11,
        )
        if stage in ("current", "error"):
            returned()
        finish_deliveries(selected, lambda predicate, message: predicate() or pytest.fail(message))
        display(selected[0].request)

    if stage == "current":
        outcome()
        delivered = selected[0].request
        assert order == [("send-enter", delivered), ("send-return", delivered), "returned", "display"]
        assert controller.pendingRouteIds == [11], "Send completion alone must not acknowledge alignment feedback"
        display.assert_called_once_with(delivered)
    else:
        with pytest.raises((AssertionError, pytest.fail.Exception)):
            outcome()
        display.assert_not_called()
        if stage == "error":
            assert selected[0].completed.is_set() and selected[0].error_type == "ValueError"
        else:
            assert not order
    recorder.admitted.clear()


@pytest.mark.parametrize("released", [False, True])
@pytest.mark.parametrize("selected_source", [False, True])
def test_actual_native_route_barrier_requires_selected_source_and_explicit_release(released, selected_source):
    from tests.ui.test_qt_info_snapshot import require_release

    send = next(
        node
        for node in ast.walk(ast.parse(ROUTE_FEEDBACK_CHILD))
        if isinstance(node, ast.FunctionDef) and node.name == "send" and "require_release" in ast.unparse(node)
    )
    release, expired, entered = Mock(), Event(), Event()
    release.wait.return_value = released
    packet = CommandReq.build(TMCC2RouteCommandEnum.FIRE, 2)
    namespace = {
        "TMCC2RouteCommandEnum": TMCC2RouteCommandEnum,
        "selected_ids": {id(packet)} if selected_source else set(),
        "delivery_threads": [],
        "get_ident": lambda: "selected-worker",
        "started": entered,
        "release": release,
        "expired": expired,
        "require_release": require_release,
    }
    exec(compile(ast.Module(body=[send], type_ignores=[]), "<actual route transport barrier>", "exec"), namespace)
    if not selected_source:
        with pytest.raises(AssertionError):
            namespace["send"](packet)
        assert not entered.is_set() and not expired.is_set()
        release.wait.assert_not_called()
    elif not released:
        with pytest.raises(AssertionError):
            namespace["send"](packet)
        assert entered.is_set() and expired.is_set()
        release.wait.assert_called_once_with(10)
    else:
        namespace["send"](packet)
        assert entered.is_set() and not expired.is_set()
        release.wait.assert_called_once_with(10)


@pytest.mark.parametrize("fault", ["close-cancel", "read-error"])
def test_route_read_retirement_restores_hooks_and_keeps_primary_failure(monkeypatch, fault: str):
    import tests.ui.test_qt_route_feedback as source

    primary = KeyboardInterrupt("selected close cancellation")
    original_read, original_submit = object(), object()
    worker_finished, read_finished = Event(), Event()
    worker_finished.set()
    if fault != "read-error":
        read_finished.set()
    returned = Future()
    returned.set_result(None)
    request = SimpleNamespace(
        worker_finished=worker_finished,
        read_finished=read_finished,
        submission=returned,
        result=object(),
        error="ValueError" if fault == "read-error" else None,
    )
    closed_owner = Event()
    reads = SnapshotReadReceipts(original_read, original_submit, closed_owner)
    reads.requests.append(request)
    reads.publications.append((object(), False))
    order = []

    def closed():
        order.append("close")
        closed_owner.set()
        if fault == "close-cancel":
            raise primary

    def disconnected(callback):
        assert callback.__self__ is reads and callback.__func__ is SnapshotReadReceipts.published
        order.append("disconnect")
        if fault == "close-cancel":
            raise RuntimeError("secondary disconnect failure")
        return True

    loader = SimpleNamespace(
        close=closed, ready=SimpleNamespace(disconnect=disconnected), _read="observed", _submit="observed"
    )
    monkeypatch.setattr(
        source.QCoreApplication,
        "sendPostedEvents",
        lambda owner, _event: order.append("own-queued-dispatch") if owner is loader else pytest.fail("wrong owner"),
    )

    def waited(predicate, message):
        order.append("terminal")
        assert predicate(), message

    with pytest.raises(BaseException) as failed:
        retire_route_reads(SimpleNamespace(_loader=loader), reads, waited)
    assert order == ["close", "terminal", "own-queued-dispatch", "disconnect"]
    assert loader._read is original_read and loader._submit is original_submit
    assert not reads.requests and not reads.publications and reads._read is None and reads._submit is None
    if fault == "close-cancel":
        assert failed.value is primary
        assert primary.__notes__ == ["Secondary worker cleanup error: RuntimeError('secondary disconnect failure')"]
    else:
        assert isinstance(failed.value, AssertionError) and "ValueError" in str(failed.value)


@pytest.mark.parametrize("fault", ["false", "raise"])
@pytest.mark.parametrize("error_type", [AssertionError, KeyboardInterrupt])
def test_actual_pulse_cleanup_preserves_primary_and_retires_observer(fault: str, error_type: type[BaseException]):
    import sys

    selected = next(
        node
        for node in ast.walk(ast.parse(ROUTE_FEEDBACK_CHILD))
        if isinstance(node, ast.Try)
        and node.finalbody
        and "glow.opacityChanged.disconnect" in ast.unparse(ast.Module(body=node.finalbody, type_ignores=[]))
    )
    primary = error_type("original pulse failure")
    callback, observing = object(), [True]
    disconnect = Mock(return_value=False)
    if fault == "raise":
        disconnect.side_effect = RuntimeError("secondary disconnect error")
    namespace = {
        "sys": sys,
        "cleanup_owned": cleanup_owned,
        "observing": observing,
        "record_opacity": callback,
        "glow": SimpleNamespace(opacityChanged=SimpleNamespace(disconnect=disconnect)),
    }
    code = compile(ast.Module(body=selected.finalbody, type_ignores=[]), "<actual pulse observer cleanup>", "exec")
    raise_primary = Mock(side_effect=primary)
    with pytest.raises(error_type) as caught:
        try:
            raise_primary()
        finally:
            exec(code, namespace)
    raise_primary.assert_called_once_with()
    assert caught.value is primary and observing == [False]
    disconnect.assert_called_once_with(callback)
    assert primary.__notes__ == [
        "Secondary worker cleanup error: "
        + ("RuntimeError('secondary disconnect error')" if fault == "raise" else "AssertionError()")
    ]


@pytest.mark.parametrize(
    "platform,deck_pane,expected", [("linux", False, False), ("osx", False, True), ("linux", True, True)]
)
def test_actual_workspace_platform_properties_define_route_layout(platform: str, deck_pane: bool, expected: bool):
    from importlib.resources import files
    from PySide6.QtCore import QUrl
    from PySide6.QtQml import QQmlComponent, QQmlEngine

    app = QCoreApplication.instance() or QCoreApplication([])
    source = files("pytrain_ui.qt.qml").joinpath("CabWorkspace.qml").read_text()
    names = ("previewControlsAvailable", "devicePreviewActive", "steamDeckLayout")
    declarations = [
        next(line.strip() for line in source.splitlines() if "property bool " + name + ":" in line) for name in names
    ]
    # Exercise the actual declared expressions; only the host platform is injected.
    declarations = [line.replace("Qt.platform.os", "testPlatform") for line in declarations]
    qml = 'import QtQml\nQtObject {\nproperty string testPlatform: "' + platform + '"\n'
    qml += "property bool deckPane: " + str(deck_pane).lower() + '\nproperty string previewProfile: "deck"\n'
    qml += "\n".join(declarations) + "\n}"
    engine = QQmlEngine()
    component = QQmlComponent(engine)
    component.setData(qml.encode(), QUrl())
    assert not component.isError(), [error.toString() for error in component.errors()]
    workspace = component.create()
    assert workspace is not None
    workspace.setParent(engine)
    assert workspace.property("steamDeckLayout") is expected
    if platform == "linux" and not deck_pane:
        assert workspace.property("devicePreviewActive") is False
        assert workspace.property("steamDeckLayout") is not (workspace.property("previewProfile") == "deck"), (
            "The old profile-label admission contradicts the actual Linux workspace binding"
        )
    assert app is QCoreApplication.instance()
