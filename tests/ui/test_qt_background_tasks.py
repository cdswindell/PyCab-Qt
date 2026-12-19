#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Background transactions transfer ownership back to Qt before retiring jobs."""

import gc
import os
from pathlib import Path
import subprocess
import sys
import threading
from threading import Event, get_ident
from time import monotonic
import weakref

# Test dependencies are declared separately in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt

# PySide6 installs its matching shiboken6 binding dependency.
# noinspection PyPackageRequirements
from shiboken6 import isValid

from pytrain_ui.qt.background_tasks import BackgroundTasks


@pytest.fixture
def application():
    return QCoreApplication.instance() or QCoreApplication([])


# The observer retains only plain queue data; it must not keep the QObject alive.
# noinspection PyProtectedMember
def result_return(tasks):
    state = tasks._state
    original = state.results
    tokens = tuple(tasks._jobs)
    arrived, releases = Event(), []
    assert len(tokens) == 1

    class Results:
        @staticmethod
        def put(item):
            assert item[0] == tokens[0]
            releases.append(item[3])
            original.put(item)
            arrived.set()

        @staticmethod
        def get_nowait():
            return original.get_nowait()

    state.results = Results()

    def returned():
        deadline = monotonic() + 2
        assert arrived.wait(max(0, deadline - monotonic()))
        assert len(releases) == 1
        assert releases[0].wait(max(0, deadline - monotonic()))
        state.results = original

    return returned


def deliver_completions(application):
    pump = getattr(application, "_pycab_completion_pump")
    assert pump.timer.isActive(), "The original completion pump must be scheduled"
    pump.timer.timeout.emit()


def worker_for(tasks):
    """Capture the actual daemon to verify retirement without changing production."""
    # The worker is observed only to prove no work survives controlled teardown.
    # noinspection PyProtectedMember
    return tasks._worker


class Owner(QObject):
    def __init__(self, entered, release, completions, destroyed, *, fail=False, cycle=False):
        super().__init__()
        self.entered = entered
        self.release = release
        self.completions = completions
        self.fail = fail
        self.cycle = self if cycle else None
        self.destroyed.connect(lambda: destroyed.append(get_ident()), Qt.ConnectionType.DirectConnection)

    def work(self):
        self.entered.set()
        assert self.release.wait(2)
        if self.fail:
            raise OSError("record unavailable")
        return "record"

    def complete(self, value, error):
        self.completions.append((value, type(error), str(error), get_ident()))


@pytest.mark.parametrize("fail", [False, True])
def test_work_and_exception_callbacks_retire_object_ownership_on_gui_thread(application, fail):
    entered, release = Event(), Event()
    completions, destroyed = [], []
    owner = Owner(entered, release, completions, destroyed, fail=fail)
    reference = weakref.ref(owner)
    tasks = BackgroundTasks(owner)
    tasks_reference = weakref.ref(tasks)
    tasks.submit(owner.work, owner.complete)
    worker = worker_for(tasks)
    assert entered.wait(1)
    returned = result_return(tasks)
    del owner, tasks
    gc.collect()
    try:
        release.set()
        returned()
        deliver_completions(application)
        assert completions
        # A result must not leave its bound work/completion (or traceback) as the
        # worker's last reference to a QObject while it waits for another job.
        remaining = tasks_reference()
        if remaining is not None:
            remaining.close()
        worker.join(1)
        application.processEvents()
        assert not worker.is_alive()
        assert reference() is None
        assert destroyed == [get_ident()]
        assert completions == [
            (None, OSError, "record unavailable", get_ident()) if fail else ("record", type(None), "None", get_ident())
        ]
    finally:
        release.set()
        remaining = tasks_reference()
        if remaining is not None:
            remaining.close()
        worker.join(1)
        application.processEvents()


def test_parent_cpp_deletion_cancels_blocked_work_without_worker_qt_access(application):
    entered, release, returned = Event(), Event(), Event()
    completions = []
    parent = QObject()
    tasks = BackgroundTasks(parent)

    def work():
        entered.set()
        try:
            assert release.wait(2)
            return "late result"
        finally:
            returned.set()

    tasks.submit(work, lambda *result: completions.append(result))
    worker = worker_for(tasks)
    assert entered.wait(1)
    try:
        parent.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert not isValid(parent) and not isValid(tasks)
        assert not returned.is_set()
        release.set()
        worker.join(1)
        application.processEvents()
        assert not worker.is_alive()
        assert returned.is_set() and not completions
    finally:
        release.set()
        worker.join(1)
        application.processEvents()


def test_close_returns_during_blocked_work_and_cancels_queued_transactions(application):
    entered, release, returned = Event(), Event(), Event()
    calls, completions = [], []
    tasks = BackgroundTasks()

    def first():
        entered.set()
        try:
            assert release.wait(2)
            calls.append("first")
        finally:
            returned.set()

    tasks.submit(first, lambda *result: completions.append(result))
    tasks.submit(lambda: calls.append("second"), lambda *result: completions.append(result))
    worker = worker_for(tasks)
    assert entered.wait(1)
    try:
        tasks.close()
        assert not returned.is_set()
        tasks.submit(lambda: calls.append("after close"), lambda *result: completions.append(result))
        release.set()
        worker.join(1)
        application.processEvents()
        assert not worker.is_alive()
        assert calls == ["first"] and not completions
    finally:
        release.set()
        tasks.close()
        worker.join(1)
        application.processEvents()


def test_application_exit_does_not_wait_for_a_blocked_transaction():
    # The embedded source keeps the framework API names.
    # noinspection SpellCheckingInspection
    program = """
from threading import Event
from PySide6.QtCore import QCoreApplication, QObject, QTimer
from shiboken6 import delete
from pytrain_ui.qt.background_tasks import BackgroundTasks
app = QCoreApplication([])
entered = Event()
class Owner(QObject):
    def work(self):
        entered.set()
        Event().wait(60)
owner = Owner(app)
tasks = BackgroundTasks(owner)
tasks.submit(owner.work, lambda *_result: None)
assert entered.wait(5)
QTimer.singleShot(0, app.quit)
assert app.exec() == 0
delete(app)
print("Exited with blocked work", flush=True)
"""
    result = subprocess.run(
        [sys.executable, "-c", program],
        env=dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[2] / "src")),
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == "Exited with blocked work"
    assert not result.stderr


def test_close_discards_a_result_waiting_for_gui_delivery(application):
    returned = Event()
    completions = []
    tasks = BackgroundTasks()

    def work():
        returned.set()
        return "finished before close"

    tasks.submit(work, lambda *result: completions.append(result))
    worker = worker_for(tasks)
    assert returned.wait(1)
    tasks.close()
    worker.join(1)
    application.processEvents()
    assert not worker.is_alive() and not completions


def test_thread_cancellation_propagates_and_retires_queued_ownership_on_gui(application, monkeypatch):
    entered, release = Event(), Event()
    completions, destroyed, exceptions = [], [], []

    class CancelOwner(Owner):
        def work(self):
            self.entered.set()
            assert self.release.wait(2)
            raise SystemExit("cancelled")

    monkeypatch.setattr(threading, "excepthook", lambda args: exceptions.append(args.exc_type))
    owner = CancelOwner(entered, release, completions, destroyed)
    reference = weakref.ref(owner)
    tasks = BackgroundTasks(owner)
    tasks.submit(owner.work, owner.complete)
    worker = worker_for(tasks)
    assert entered.wait(1)
    tasks.submit(lambda: "must not run", owner.complete)
    del owner, tasks
    try:
        release.set()
        worker.join(1)
        assert not worker.is_alive()
        deliver_completions(application)
        assert reference() is None
        assert exceptions == [SystemExit]
        assert destroyed == [get_ident()] and not completions
    finally:
        release.set()
        worker.join(1)
        application.processEvents()


# The standard file-descriptor capture fixture name is part of pytest's API.
# noinspection SpellCheckingInspection
def test_idle_owner_cycle_cannot_invoke_a_partly_collected_cancellation_receiver(application, capfd):
    destroyed = []
    owner = Owner(Event(), Event(), [], destroyed, cycle=True)
    tasks = BackgroundTasks(owner)
    reference = weakref.ref(owner)
    del owner, tasks
    gc.collect()
    application.processEvents()
    assert reference() is None and destroyed == [get_ident()]
    assert not capfd.readouterr().err
