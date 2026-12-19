#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Switch and route record cleanup runs outside the GUI thread."""

import gc
import os
from pathlib import Path
import subprocess
import sys
from threading import Event, Thread, get_ident
from time import monotonic
from unittest.mock import Mock
import weakref

from typing import Any, cast

# Test dependencies are declared separately in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication, QEvent, Qt

# PySide6 installs its matching shiboken6 binding dependency.
# noinspection PyPackageRequirements
from shiboken6 import isValid

from pytrain.comm.command_listener import CommandDispatcher
from pytrain.db.component_state import ComponentStateDict
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.pdi.pdi_listener import PdiDispatcher
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt.ops_controller import OpsController
from tests.ui.worker_return_receipts import WorkerReturns, owner_waits_forbidden, release_and_return


@pytest.fixture
def application():
    return QCoreApplication.instance() or QCoreApplication([])


@pytest.fixture
def create_ops(application):
    references, destroyed_threads = [], []
    gui_thread = get_ident()

    def create(scope, **options):
        controller = cast(Any, OpsController(scope, parent=application, **options))
        controller.destroyed.connect(lambda: destroyed_threads.append(get_ident()), Qt.ConnectionType.DirectConnection)
        references.append(weakref.ref(controller))
        return controller

    try:
        yield create
    finally:
        for reference in references:
            retiring_controller = reference()
            if retiring_controller is not None and isValid(retiring_controller):
                try:
                    retiring_controller.close()
                finally:
                    retiring_controller.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert destroyed_threads == [gui_thread] * len(references)


@pytest.fixture(params=[CommandScope.SWITCH, CommandScope.ROUTE])
def setup_clear(request, monkeypatch, application, create_ops):
    scope = request.param
    states = ComponentStateDict(scope)
    for tmcc_id in (8, 9):
        state = states[tmcc_id]
        state.initialize(scope, tmcc_id)
        state.comp_data.road_name = f"Test {tmcc_id}"
    monkeypatch.setattr(CommandDispatcher, "get", Mock(return_value=Mock()))
    monkeypatch.setattr(PdiDispatcher, "is_built", lambda: False)
    monkeypatch.setattr(ComponentStateStore, "get_state", lambda _scope, address, create=False: states.get(address))
    monkeypatch.setattr(ComponentStateStore, "get", Mock(return_value=Mock(get_all=lambda _: list(states.values()))))
    jobs = []
    controller = create_ops(scope, submit=jobs.append)
    yield controller, states, jobs, application
    controller.close()


def test_clear_is_deferred_and_duplicate_requests_are_rejected(setup_clear, monkeypatch):
    controller, states, jobs, app = setup_clear
    clear = Mock(return_value=True)
    # Replace the real runtime-owned callback at this deliberate test seam.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(states[8], "clear", clear)
    completed = Mock()
    controller.clearFinished.connect(completed)
    assert controller.canClearRecord(8)
    assert controller.clearRecord(8) == ""
    assert controller.clearBusy
    assert not controller.canClearRecord(8)
    assert controller.clearRecord(8) == "A record is already being cleared."
    assert len(jobs) == 1
    clear.assert_not_called()
    jobs.pop()()
    completed.assert_not_called()
    app.processEvents()
    clear.assert_called_once_with(notify=True, clear_db=True)
    completed.assert_called_once_with(8, "")
    assert not controller.clearBusy


@pytest.mark.parametrize("outcome", [False, RuntimeError("offline"), OSError("read failed")])
def test_failed_cleanup_reports_error_and_allows_retry(setup_clear, monkeypatch, outcome):
    controller, states, jobs, app = setup_clear
    clear = Mock(side_effect=outcome) if isinstance(outcome, Exception) else Mock(return_value=outcome)
    # Replace the real runtime-owned callback at this deliberate test seam.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(states[8], "clear", clear)
    completed = Mock()
    controller.clearFinished.connect(completed)
    assert controller.clearRecord(8) == ""
    jobs.pop()()
    app.processEvents()
    error = str(outcome) if isinstance(outcome, Exception) else "The record could not be cleared."
    completed.assert_called_once_with(8, error)
    assert not controller.clearBusy
    assert controller.canClearRecord(8)
    clear.side_effect = None
    clear.return_value = True
    assert controller.clearRecord(8) == ""
    jobs.pop()()
    app.processEvents()
    assert completed.call_args.args == (8, "")


def test_selection_and_new_route_draft_survive_old_cleanup(setup_clear, monkeypatch):
    controller, states, jobs, app = setup_clear
    clear = Mock(return_value=True)
    # Replace the real runtime-owned callback at this deliberate test seam.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(states[8], "clear", clear)
    if controller.scope == "ROUTE":
        controller.openRouteBuilder(8)
    assert controller.clearRecord(8) == ""
    controller.select(9)
    if controller.scope == "ROUTE":
        controller.openRouteBuilder(9)
    jobs.pop()()
    app.processEvents()
    clear.assert_called_once_with(notify=True, clear_db=True)
    if controller.scope == "ROUTE":
        assert controller.routeBuilderId == 9
        assert controller.routeBuilderOpen


def test_replacement_record_is_preserved(setup_clear, monkeypatch):
    controller, states, jobs, app = setup_clear
    # Replace the real runtime-owned callback at this deliberate test seam.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(states[8], "clear", Mock(return_value=True))
    completed = Mock()
    controller.clearFinished.connect(completed)
    assert controller.clearRecord(8) == ""
    scope = CommandScope[controller.scope]
    replacement = ComponentStateDict(scope)[8]
    replacement.initialize(scope, 8)
    replacement.comp_data.road_name = "Replacement"
    states[8] = replacement
    jobs.pop()()
    app.processEvents()
    completed.assert_called_once_with(8, "The record was replaced while cleanup was running.")
    assert states[8] is replacement


def test_worker_submission_failure_clears_busy_on_gui_thread(setup_clear, monkeypatch):
    controller, _, _, app = setup_clear
    # Inject failure through the worker-launch boundary under test.
    # noinspection PyProtectedMember
    # Replace the real runtime-owned callback at this deliberate test seam.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(controller, "_submit_clear", Mock(side_effect=RuntimeError("cannot start")))
    completed = Mock()
    controller.clearFinished.connect(completed)
    assert controller.clearRecord(8) == ""
    app.processEvents()
    assert not controller.clearBusy
    completed.assert_called_once_with(8, "cannot start")


@pytest.mark.parametrize(
    "measure_latency", [False, pytest.param(True, marks=[pytest.mark.qt_gui, pytest.mark.qt_performance])]
)
def test_shutdown_does_not_wait_or_deliver_late_completion(setup_clear, monkeypatch, create_ops, measure_latency):
    original, states, _, app = setup_clear
    workers = WorkerReturns()
    controller = create_ops(CommandScope[original.scope], submit=workers.submit)
    started, release, finished = Event(), Event(), Event()
    owner = get_ident()
    completed = Mock()
    controller.clearFinished.connect(completed)

    def clear(**kwargs):
        assert get_ident() != owner
        assert kwargs == dict(notify=True, clear_db=True)
        started.set()
        try:
            assert release.wait(3), "The test did not release cleanup"
            return True
        finally:
            finished.set()

    # Replace the real runtime-owned callback at this deliberate test seam.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(states[8], "clear", clear)
    assert controller.clearRecord(8) == ""
    try:
        assert started.wait(1)
        begin = monotonic()
        with owner_waits_forbidden(events=(release,), workers=tuple(workers.workers)):
            controller.close()
        elapsed = monotonic() - begin
        if measure_latency:
            assert elapsed < 0.2
        assert not finished.is_set()
    finally:
        release_and_return(release, workers)
    assert finished.is_set()
    app.processEvents()
    completed.assert_not_called()


def test_closed_operations_stay_gui_owned_during_background_collection(setup_clear, create_ops, monkeypatch):
    original, _, _, _ = setup_clear
    with monkeypatch.context() as isolated:
        isolated.setattr(CommandDispatcher, "get", Mock(return_value=Mock()))
        controller = create_ops(CommandScope[original.scope])
        controller.close()
        reference = weakref.ref(controller)
        del controller
    # Dispatcher subscription/cancellation records form the actual fixture cycle.
    # Restore its global mock before collection so it cannot retain the controller.
    worker = Thread(target=gc.collect, daemon=True)
    worker.start()
    worker.join(2)
    assert not worker.is_alive(), "Controlled collection must finish"
    assert reference() is not None and isValid(reference())
    # The owning fixture proves final C++ destruction occurs on the GUI thread.


# Embedded Qt class identifiers retain their API spelling.
# noinspection SpellCheckingInspection
OPS_CLEAR_CHILD = r"""
import sys
from pathlib import Path
from threading import Event, get_ident
from time import monotonic
from unittest.mock import Mock, patch
from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPointF, Qt, QTimer, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt.ops_controller import OpsController
from tests.ui.native_deck_support import wait_for_native_layout, wait_for_native_target
from tests.ui.worker_return_receipts import WorkerReturns, cleanup_owned

def wait_until(predicate, timeout):
    deadline = monotonic() + timeout
    while not predicate() and monotonic() < deadline:
        QTest.qWait(1)
    assert predicate(), "The selected native completion did not arrive"

workers = WorkerReturns()


QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
owner = get_ident()
scope = CommandScope[sys.argv[1]]
store = ComponentStateStore.build()
state = store.get_state(scope, 8)
state.initialize(scope, 8)
state.comp_data.road_name = "Clear test"
state.comp_data.road_number = "0008"
started, release = Event(), Event()
calls, results, ticks = [], [], []


def clear(_state, **kwargs):
    assert get_ident() != owner, "Cleanup ran on the GUI thread"
    calls.append(kwargs)
    with state.synchronizer:
        started.set()
        assert release.wait(8), "The test did not release cleanup"
    return sys.argv[3] == "success"


with (
    patch("pytrain.comm.command_listener.CommandDispatcher.get", return_value=Mock()),
    patch("pytrain.pdi.pdi_listener.PdiDispatcher.is_built", return_value=False),
    patch.object(type(state), "clear", clear),
):
    controller = OpsController(scope, submit=workers.submit)
    controller.clearFinished.connect(lambda address, error: results.append((address, error, get_ident())))
    engine = QQmlEngine()
    path = Path(sys.argv[2]) / "src/pytrain_ui/qt/qml/OpsView.qml"
    component = QQmlComponent(engine, QUrl.fromLocalFile(str(path)))
    panel = component.createWithInitialProperties({"controller": controller})
    assert panel is not None, component.errorString()
    window = QQuickWindow()
    window.resize(720, 1280)
    panel.setParentItem(window.contentItem())
    panel.setWidth(720)
    panel.setHeight(1280)
    window.show()
    expression = QQmlExpression(QQmlEngine.contextForObject(panel), panel,
                               "editSwitch(8)" if scope.name == "SWITCH" else "editRoute(8)")
    expression.evaluate()
    assert not expression.hasError(), expression.error().toString()
    wait_for_native_layout(window, lambda: (panel,))
    buttons = [item for item in panel.findChildren(QObject)
               if item.property("text") == "Clear" and item.property("delay") == 3000
               and item.property("visible") and item.property("enabled")]
    assert len(buttons) == 1, len(buttons)
    button = buttons[0]
    button, _native_point = wait_for_native_target(window, lambda: button)
    point = button.mapToScene(QPointF(button.width()/2, button.height()/2)).toPoint()
    popup_name = "routeBuilder" if scope.name == "ROUTE" else "switchEditor"
    popup = next(item for item in panel.findChildren(QObject) if item.objectName() == popup_name)
    QTest.mouseClick(window, Qt.LeftButton, pos=point)
    assert not calls, "A tap must not clear a record"
    popup_closed = []
    popup.closed.connect(lambda: popup_closed.append(True))
    timer = QTimer()
    timer.setInterval(10)
    timer.timeout.connect(lambda: ticks.append(get_ident()))
    timer.start()
    activations = []
    button.activated.connect(lambda: activations.append(True))
    assert button.property("delay") == 3000
    try:
        QTest.mousePress(window, Qt.LeftButton, pos=point)
        wait_until(lambda: bool(activations) and started.is_set(), 3.2)
        assert started.is_set(), "The hold did not start cleanup"
        assert controller.clearBusy
        assert popup.property("visible"), "The editor closed before cleanup finished"
        assert not button.property("enabled")
        before = len(ticks)
        controller.reload()
        controller.commandReceived.emit(8, scope.name)
        wait_until(lambda: len(ticks) >= before + 2, 0.1)
        assert len(ticks) >= before + 2, "Roster refresh blocked on cleanup's state lock"
        QTest.mouseRelease(window, Qt.LeftButton, pos=point)
        release.set()
        workers.returned(timeout=2)
        QCoreApplication.sendPostedEvents(controller, QEvent.Type.MetaCall)
        expected_error = "" if sys.argv[3] == "success" else "The record could not be cleared."
        assert results == [(8, expected_error, owner)], results
        assert calls == [dict(notify=True, clear_db=True)]
        assert not controller.clearBusy
        if not expected_error:
            wait_until(lambda: bool(popup_closed), 2)
        wait_for_native_layout(window, lambda: (panel,))
        assert bool(popup.property("visible")) == bool(expected_error)
        if expected_error:
            assert button.property("enabled"), "Failed cleanup must permit another hold"
    finally:
        cleanup_owned(release.set, workers.returned, timer.stop, controller.close, window.close)
print("OPS_CLEAR_OK")
"""


@pytest.mark.qt_gui
@pytest.mark.parametrize("scope", ["SWITCH", "ROUTE"])
@pytest.mark.parametrize("outcome", ["success", "failure"])
def test_ops_clear_hold_keeps_gui_responsive_and_handles_completion(scope, outcome):
    result = subprocess.run(
        [sys.executable, "-c", OPS_CLEAR_CHILD, scope, str(Path(__file__).resolve().parents[2]), outcome],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "OPS_CLEAR_OK" in result.stdout
