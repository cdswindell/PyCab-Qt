#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Background snapshots coalesce bursts, survive failed reads, and never block Close."""

import os
import subprocess
import sys
from collections import deque
from threading import Event, Thread, current_thread
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication, QEvent, QObject

from pytrain.gui.accessories import bootstrap_accessories
from pytrain.accessories.accessory_registry import AccessoryRegistry
from pytrain_ui.qt import snapshot_loader as snapshot_module
from pytrain_ui.qt.snapshot_loader import SnapshotLoader
from tests.ui.manual_timer import ManualTimer
from tests.ui.native_deck_support import DECK_RUN, DECK_SETUP


@pytest.fixture
def snapshot_sequence(monkeypatch):
    application = QCoreApplication.instance() or QCoreApplication([])
    owner = QObject(application)
    events, timers, values, loaders = [], [], [], []
    jobs = deque()

    def timer_factory(parent):
        timer = ManualTimer(parent, events)
        timers.append(timer)
        return timer

    def submit(job):
        events.append(("submit",))
        jobs.append(job)

    def publish(value):
        events.append(("publish", value))
        values.append(value)

    def create(read, **options):
        def capture():
            result = read()
            events.append(("capture", result))
            return result

        loader = SnapshotLoader(capture, owner, submit=submit, **options)
        loader.ready.connect(publish)
        loaders.append(loader)
        return loader

    # Patch the existing Qt constructor seam, retaining its public API spelling.
    # noinspection SpellCheckingInspection
    monkeypatch.setattr(snapshot_module, "QTimer", timer_factory)
    yield SimpleNamespace(app=application, create=create, events=events, timers=timers, jobs=jobs, values=values)
    for owned_loader in loaders:
        owned_loader.close()
    jobs.clear()
    owner.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_snapshot_bursts_keep_one_reader_and_one_follow_up(snapshot_sequence):
    sequence = snapshot_sequence
    read = Mock(side_effect=["first", "latest"])
    loader = sequence.create(read)
    timer = sequence.timers[0]
    for _ in range(1000):
        loader.refresh()
    assert sequence.events == [("schedule",)]
    assert not sequence.jobs
    read.assert_not_called()
    timer.fire()
    assert len(sequence.jobs) == 1 and not timer.isActive()
    for _ in range(1000):
        loader.refresh()
    assert len(sequence.jobs) == 1 and not timer.isActive() and not sequence.values
    sequence.jobs.popleft()()
    assert not sequence.values, "Capture must not publish before queued Qt completion"
    sequence.app.processEvents()
    assert not sequence.values, "An invalidated capture must not replace the current model"
    assert timer.isActive() and not sequence.jobs
    timer.fire()
    sequence.jobs.popleft()()
    assert not sequence.values
    sequence.app.processEvents()
    assert sequence.values == ["latest"]
    assert not sequence.jobs and not timer.isActive() and read.call_count == 2
    assert sequence.events == [
        ("schedule",),
        ("deadline",),
        ("submit",),
        ("capture", "first"),
        ("schedule",),
        ("deadline",),
        ("submit",),
        ("capture", "latest"),
        ("publish", "latest"),
    ]


def test_snapshot_read_failure_retains_previous_value_and_allows_refresh(snapshot_sequence, caplog):
    sequence = snapshot_sequence
    loader = sequence.create(Mock(side_effect=["good", OSError("unavailable"), "recovered"]))
    timer = sequence.timers[0]
    for expected in (["good"], ["good"], ["good", "recovered"]):
        previous = list(sequence.values)
        loader.refresh()
        timer.fire()
        assert len(sequence.jobs) == 1
        sequence.jobs.popleft()()
        assert sequence.values == previous
        sequence.app.processEvents()
        assert sequence.values == expected
        assert not sequence.jobs and not timer.isActive()
    assert "unavailable" in caplog.text
    assert [event for event in sequence.events if event[0] == "publish"] == [
        ("publish", "good"),
        ("publish", "recovered"),
    ]


@pytest.mark.parametrize("completion", ["before_close", "after_close"])
def test_snapshot_close_discards_in_flight_and_queued_results(snapshot_sequence, completion):
    sequence = snapshot_sequence
    read = Mock(return_value="late")
    loader = sequence.create(read)
    timer = sequence.timers[0]
    loader.refresh()
    timer.fire()
    assert len(sequence.jobs) == 1
    if completion == "before_close":
        sequence.jobs.popleft()()
    loader.close()
    assert sequence.events[-1] == ("cancel",) and not timer.isActive()
    if completion == "after_close":
        sequence.jobs.popleft()()
    sequence.app.processEvents()
    assert not sequence.values and not sequence.jobs
    events = list(sequence.events)
    loader.refresh()
    sequence.app.processEvents()
    assert sequence.events == events and not timer.isActive()
    read.assert_called_once_with()


def test_snapshot_close_cancels_an_unstarted_deadline(snapshot_sequence):
    sequence = snapshot_sequence
    read = Mock(return_value="unreachable")
    loader = sequence.create(read)
    loader.refresh()
    loader.close()
    assert sequence.events == [("schedule",), ("cancel",)]
    assert not sequence.timers[0].isActive() and not sequence.jobs
    loader.refresh()
    sequence.app.processEvents()
    read.assert_not_called()
    assert not sequence.jobs and not sequence.values


def test_two_catalog_workers_bootstrap_the_accessory_registry_once(monkeypatch):
    # A detached registry avoids changing the application singleton used by other tests.
    registry = object.__new__(AccessoryRegistry)
    AccessoryRegistry.__init__(registry)
    entered, release, second_started, second_done = Event(), Event(), Event(), Event()
    errors, order = [], []
    requested, acquired = Event(), Event()
    # Observe the real lock boundary instead of inferring blocking from 50 ms.
    # noinspection PyProtectedMember
    bootstrap_lock = registry._bootstrap_lock

    class ObservedLock:
        def __enter__(self):
            if current_thread() is second:
                order.append("second requested")
                requested.set()
            bootstrap_lock.acquire()
            if current_thread() is second:
                order.append("second acquired")
                acquired.set()
            return self

        def __exit__(self, *_):
            bootstrap_lock.release()

    monkeypatch.setattr(registry, "_bootstrap_lock", ObservedLock())

    def register(_registry):
        entered.set()
        assert release.wait(2)
        order.append("registration completed")

    registration = Mock(side_effect=register)
    monkeypatch.setattr(bootstrap_accessories, "register_all_accessory_types", registration)

    def bootstrap(is_second=False):
        try:
            if is_second:
                second_started.set()
            registry.bootstrap()
        except Exception as exc:
            errors.append(exc)
        finally:
            if is_second:
                second_done.set()

    first = Thread(target=bootstrap)
    second = Thread(target=bootstrap, args=(True,))
    first.start()
    try:
        assert entered.wait(1)
        second.start()
        assert second_started.wait(1)
        assert requested.wait(1)
        assert not acquired.is_set() and not second_done.is_set()
        assert registration.call_count == 1
    finally:
        release.set()
        first.join(1)
        if second.ident is not None:
            second.join(1)
    assert not errors and not first.is_alive() and not second.is_alive()
    assert registry.is_bootstrapped and registration.call_count == 1
    assert order == ["second requested", "registration completed", "second acquired"]


# Exercise real pane navigation while production snapshot workers are blocked.
# Qt property names and embedded APIs retain their required spelling.
# noinspection SpellCheckingInspection
ADMIN_SYNC_CHILD = (
    DECK_SETUP
    + r"""
from threading import Event, Lock, get_ident, current_thread
from types import SimpleNamespace
from PySide6.QtQml import QQmlEngine
from tests.ui.native_deck_support import when_native_ready, wait_for_native_target
from tests.ui.worker_return_receipts import cleanup_owned
from pytrain_ui.qt.admin_controller import AdminController
from pytrain_ui.qt.catalog_controller import EngineCatalogController
from pytrain_ui.qt.accessory_controller import AccessoryCatalogController
from pytrain_ui.qt.ops_controller import OpsController
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1SyncCommandEnum as Sync

blocked, release, sent = Event(), Event(), Event()
entered = set()
threads = set()
loading = {"value": False}
applications = []
completion_lock = Lock()
active_reads = set()
completed_reads = set()
selected_workers = {}
delivery_completed = Event()
real_engine_read = EngineCatalogController._read_catalog
real_accessory_read = AccessoryCatalogController._read_catalog
real_ops_read = OpsController._read_rows
real_status_read = AdminController._read_status

def barrier(name):
    if blocked.is_set():
        with completion_lock:
            threads.add(get_ident())
            entered.add(name)
            active_reads.add((name,get_ident()))
            selected_workers[get_ident()] = current_thread()
        assert release.wait(10), "Snapshot test barrier timed out"
        return True
    return False

def capture(name, read):
    admitted=barrier(name)
    try:
        return read()
    finally:
        if admitted:
            with completion_lock:
                active_reads.discard((name,get_ident()))
                completed_reads.add(name)

def readers_blocked():
    with completion_lock:
        return entered == {"engine", "accessory", "operations", "status"} and bool(active_reads)

def readers_completed():
    with completion_lock:
        return not active_reads and completed_reads == {"engine", "accessory", "operations", "status"}

def engine_read(cls):
    return capture("engine", real_engine_read)

def accessory_read(controller):
    return capture("accessory", lambda:real_accessory_read(controller))

def ops_read(controller):
    return capture("operations", lambda:real_ops_read(controller))

def status_read(controller):
    server, name, _synchronized, _loading = capture("status", lambda:real_status_read(controller))
    return server, name, not loading["value"], loading["value"]

def send(request, **_kwargs):
    if request.command == Sync.RESYNC:
        threads.add(get_ident())
        with completion_lock:
            selected_workers[get_ident()] = current_thread()
        sent.set()
        assert release.wait(10), "Sync delivery barrier timed out"

def factory(argv):
    app = QGuiApplication(argv)
    applications.append(app)
    def checks():
        window = next(w for w in app.allWindows() if w.isVisible())
        try:
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            pane = deck.left
            admin = pane.controllers["managePyTrainController"]
            wait_until(lambda: admin.synchronized)
            pane.workspace.setProperty("manageVisible", True)
            wait_for_native_target(window,lambda:pane.workspace.findChild(QObject,"managePyTrainCloseButton"))
            admin.finished.connect(lambda _message:delivery_completed.set())
            blocked.set()
            loading["value"] = True
            admin.run("RESYNC", False)
            admin.refresh()
            for side in (deck.left, deck.right):
                for key in (
                    "engineCatalogController", "accessoryCatalogController",
                    "switchOpsController", "routeOpsController"
                ):
                    side.controllers[key].reload()
            wait_until(lambda: sent.is_set() and readers_blocked(),
                       "All four snapshot readers and RESYNC delivery must enter the barrier")
            for profile in ("deck", "pi", "pycab"):
                pane.workspace.setProperty("deckPane", False)
                pane.workspace.setProperty("previewProfile", profile)
                pane.workspace.setProperty("manageVisible", True)
                close,point = wait_for_native_target(
                    window,lambda:pane.workspace.findChild(QObject,"managePyTrainCloseButton"))
                QTest.mouseClick(window, Qt.LeftButton, pos=point)
                assert not pane.workspace.property("manageVisible"), "Close must work before status/catalog/sync return"
                pane.workspace.setProperty("manageVisible", True)
                wait_for_native_target(window,lambda:pane.workspace.findChild(QObject,"managePyTrainCloseButton"))
                deck._router.handle(DeckAction("reset", "left", 1.0, "pressed", 2))
                deck._router.handle(DeckAction("reset", "left", 0.0, "released", 2))
                assert not pane.workspace.property("manageVisible"), "X must use the same immediate Close"
                assert not release.is_set()
            pane.workspace.setProperty("previewProfile", "deck")
            pane.workspace.setProperty("deckPane", True)
            other = deck.right
            key,point = wait_for_native_target(window,lambda:visual_named(other.workspace,"scopeButton-ACCESSORY"))
            QTest.mouseClick(window, Qt.LeftButton, pos=point)
            assert other.workspace.property("activeScope") == "ACCESSORY", (
                "The opposite pane must remain operational", other.workspace.property("activeScope"),
                key.mapToScene(key.boundingRect().center()), window.size(), key.isEnabled(), key.isVisible())
            assert not window.grabWindow().isNull()
            assert get_ident() not in threads, "All live status and catalog capture must happen outside Qt"
            blocked.clear()
            release.set()
            wait_until(lambda:readers_completed() and delivery_completed.is_set(),
                       "Blocked captures and real RESYNC dispatch must complete before status assertions")
            wait_until(lambda: admin.databaseLoading)
            assert admin.databaseStatus == "Reloading…"
            assert not admin.canRun("RESYNC", False)
            pane.workspace.setProperty("manageVisible", True)
            wait_for_native_target(window,lambda:pane.workspace.findChild(QObject,"managePyTrainCloseButton"))
            loading["value"] = False
            admin.refresh()
            wait_until(lambda: admin.databaseStatus == "Loaded")
            assert admin.canRun("RESYNC", False)
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            def release_owned():
                blocked.clear()
                release.set()
            def completed_owned():
                wait_until(lambda:readers_completed() and delivery_completed.is_set(),
                           "All admitted reads and delivery must leave their barrier before Qt teardown")
            def returned_owned():
                with completion_lock:
                    workers = tuple(selected_workers.values())
                assert workers, "No selected background work was observed"
                deadline = monotonic() + 1
                for worker in workers:
                    worker.join(max(0, deadline - monotonic()))
                    assert not worker.is_alive(), "The whole selected snapshot/dispatch thread must return"
            cleanup_owned(release_owned, completed_owned, returned_owned, window.close, app.quit)

    when_native_ready(app,checks,window_query=lambda:next((w for w in app.allWindows() if w.isVisible()),None),
                      on_failure=failures.append)
    return app
"""
    + DECK_RUN
)
# Preserve embedded Python/Qt API names in the native subprocess patch.
# noinspection SpellCheckingInspection
ADMIN_SYNC_CHILD = ADMIN_SYNC_CHILD.replace(
    '     patch("pytrain.protocol.command_req.CommandReq.send"),',
    "\n".join(
        [
            '     patch("pytrain.protocol.command_req.CommandReq.send", send), \\',
            '     patch.object(EngineCatalogController, "_read_catalog", classmethod(engine_read)), \\',
            '     patch.object(AccessoryCatalogController, "_read_catalog", accessory_read), \\',
            '     patch.object(OpsController, "_read_rows", ops_read), \\',
            '     patch.object(AdminController, "_read_status", status_read), \\',
            '     patch("pytrain.cli.pytrain.PyTrain.current", return_value=SimpleNamespace( \\',
            "         admin_exit_requested=False, is_server=False, server_version=(2,16,7),",
            "         is_synchronized=lambda:True, echo=False, debug=False)),",
        ]
    ),
)


@pytest.mark.qt_gui
def test_admin_close_and_opposite_pane_remain_usable_during_blocked_sync_reads():
    result = subprocess.run(
        [sys.executable, "-c", ADMIN_SYNC_CHILD],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=40,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected", "Unable to refresh GUI snapshot"):
        assert error not in result.stderr, result.stderr


@pytest.mark.parametrize("alive", [False, True])
def test_actual_native_snapshot_return_receipt_rejects_a_still_live_selected_thread(alive):
    import ast
    from threading import Lock

    tree = ast.parse(ADMIN_SYNC_CHILD)
    returned = next(
        node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "returned_owned"
    )
    worker = Mock(is_alive=Mock(return_value=alive))
    namespace = {"completion_lock": Lock(), "selected_workers": {1: worker}, "monotonic": lambda: 0}
    exec(compile(ast.Module(body=[returned], type_ignores=[]), "<actual selected-worker return>", "exec"), namespace)
    if alive:
        with pytest.raises(AssertionError, match="whole selected"):
            namespace["returned_owned"]()
    else:
        namespace["returned_owned"]()
    worker.join.assert_called_once_with(1)
