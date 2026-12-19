#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""State retirement never makes Qt wait for a state lock or another cleanup."""

from threading import Event, Thread, get_ident
from types import SimpleNamespace
from unittest.mock import Mock

# Test dependencies are declared separately in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest

from tests.ui.native_deck_support import run_native_program

pytest.importorskip("PySide6")

from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt import retirement as retirement_module
from pytrain_ui.qt import selection_controller as selection_module
from pytrain_ui.qt.retirement import RetirementWorkers
from pytrain_ui.qt.selection_controller import SelectedEngineController
from tests.ui.test_qt_deck import BUTTON_CHILD, DECK_CHILD
from tests.ui.test_qt_record_transactions import records as records
from tests.ui.test_qt_train_links import TrainCab
from tests.ui.worker_return_receipts import cleanup_owned
from tests.ui.test_qt_command_sender import held_gate as held_gate


@pytest.fixture(autouse=True)
def retirement_threads(monkeypatch, held_gate):
    # The dependency keeps authoritative expiry checks after actual worker retirement.
    assert callable(held_gate)
    workers = []

    def create(*args, **kwargs):
        worker = Thread(*args, **kwargs)
        workers.append(worker)
        return worker

    # Replace the real runtime-owned callback at this deliberate test seam.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(retirement_module, "Thread", create)
    yield workers

    def returned(worker):
        worker.join(1)
        assert not worker.is_alive(), "The actual retirement worker must return"

    cleanup_owned(*(lambda worker=worker: returned(worker) for worker in workers))


def test_retirement_is_independent_nonjoining_and_keeps_failed_ownership_for_retry(
    held_gate,
    caplog,
    retirement_threads,
):
    entered, release, unblocked, retried = Event(), Event(), Event(), Event()
    release = held_gate()
    attempts, threads = [], []
    workers = RetirementWorkers()

    def blocked():
        threads.append(get_ident())
        entered.set()
        assert release.wait(2)

    def flaky():
        attempts.append(get_ident())
        if len(attempts) == 1:
            raise OSError("retirement failed")
        retried.set()

    first = SimpleNamespace(shutdown=blocked)
    second = SimpleNamespace(shutdown=unblocked.set)
    failed = SimpleNamespace(shutdown=flaky)
    try:
        workers.retire(first)
        assert entered.wait(1)
        workers.retire(second)
        assert unblocked.wait(1), "A blocked state must not prevent another resource from retiring"
        workers.retire(failed)
        # The exact failed attempt must return before retry can be admitted.
        assert len(retirement_threads) == 3
        for worker in retirement_threads[1:]:
            worker.join(2)
            assert not worker.is_alive()
        assert "retirement failed" in caplog.text
        assert workers.pending_count >= 2

        workers.retry()
        assert len(retirement_threads) == 4
        retirement_threads[-1].join(2)
        assert not retirement_threads[-1].is_alive()
        assert retried.is_set()
        assert len(attempts) == 2 and all(thread != get_ident() for thread in [*attempts, *threads])
        assert not release.is_set()
        release.set()
        retirement_threads[0].join(2)
        assert not retirement_threads[0].is_alive()
        assert workers.pending_count == 0
    finally:
        release.set()


def test_working_set_callbacks_apply_on_owner_and_old_subscription_tokens_are_ignored(records, monkeypatch):
    app, states = records
    cab = TrainCab()
    cab.scope = "ENGINE"
    cab.tmccId = 8
    callbacks = []

    def watch(state, callback):
        callbacks.append(callback)
        return SimpleNamespace(shutdown=Mock(), watched=state)

    monkeypatch.setitem(vars(selection_module), "StateWatcher", watch)
    selection = SelectedEngineController(cab)
    updates = []
    selection.selectionChanged.connect(lambda: updates.append(get_ident()))
    try:
        selection.selectEngine(8)
        updates.clear()
        command = SimpleNamespace(scope=CommandScope.ENGINE, address=8)
        # The dispatcher callback is the thread boundary being verified.
        # noinspection PyProtectedMember
        worker = Thread(target=selection._engine_command, args=(command,))
        worker.start()
        worker.join(1)
        assert not worker.is_alive() and not updates
        app.processEvents()
        assert updates and all(thread == get_ident() for thread in updates)
        old = callbacks[-1]
        states[CommandScope.ENGINE][8].comp_data.speed = 12
        worker = Thread(target=old)
        worker.start()
        worker.join(1)
        assert not worker.is_alive()
        cab.select("ENGINE", 9)
        selection.dismissEngine(8)
        cab.select("ENGINE", 8)
        selection.selectEngine(8)
        assert len(callbacks) == 2
        updates.clear()
        app.processEvents()
        assert not updates, "A retired watcher's queued feedback must not update a new subscription"
        worker = Thread(target=callbacks[-1])
        worker.start()
        worker.join(1)
        assert not worker.is_alive() and not updates
        app.processEvents()
        assert updates == [get_ident()]
        updates.clear()
        selection.close()
        old()
        app.processEvents()
        assert not updates
    finally:
        selection.close()


# Hold the real old engine's Condition while switching and closing the real Deck.
# noinspection SpellCheckingInspection
RETIREMENT_CHILD = (
    BUTTON_CHILD[: BUTTON_CHILD.index("def factory(argv):")]
    + r"""
from threading import Event, Thread
from tests.ui.sender_queue_receipts import ExplicitReleaseGate
from tests.ui.worker_return_receipts import cleanup_owned
from tests.ui.test_qt_command_sender import held_gate as held_gate
from pytrain_ui.qt import retirement as retirement_module
from PySide6.QtQml import QQmlEngine
applications=[]
retirement_workers=[]
original_retirement_thread=retirement_module.Thread
def observed_retirement_thread(*args,**kwargs):
    selected=original_retirement_thread(*args,**kwargs)
    retirement_workers.append(selected)
    return selected
retirement_module.Thread=observed_retirement_thread
def factory(argv):
    app=QGuiApplication(argv)
    applications.append(app)
    entered,release=Event(),ExplicitReleaseGate()
    def checks():
        window=native_window(app, 'deck')
        def hold():
            with store.get_state(CommandScope.ENGINE,1).synchronizer:
                entered.set()
                assert release.wait(8)
        worker=Thread(target=hold,daemon=True)
        try:
            deck=QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            cab=deck.left.controllers["cabController"]
            worker.start()
            assert entered.wait(1)
            assert cab.selectAddress("ENGINE",2)
            assert cab.tmccId==2
            other=visual_named(deck.right.workspace,"scopeButton-ROUTE")
            QTest.mouseClick(window,Qt.LeftButton,pos=other.mapToScene(other.boundingRect().center()).toPoint())
            assert deck.right.workspace.property("activeScope")=="ROUTE"
            assert not release.is_set() and not window.grabWindow().isNull()
            window.close()
            assert not release.is_set(), "Closing must not acquire the old engine's held state lock"
            assert not release.expired
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            def retire_holder():
                worker.join(1)
                assert not worker.is_alive()
                assert not release.expired
            def retire_selected():
                for selected in retirement_workers:
                    selected.join(1)
                    assert not selected.is_alive(), "The actual selected retirement must return"
            cleanup_owned(release.set,retire_holder,window.close,retire_selected,app.quit)
    when_native_ready(app, checks,
                      window_query=lambda: native_window(app, 'deck'),
                      on_failure=failures.append)
    return app
"""
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :]
)


@pytest.mark.qt_gui
def test_switching_and_closing_real_deck_do_not_wait_for_retired_state_lock():
    result = run_native_program(RETIREMENT_CHILD, timeout=25)
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
