#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Actual sender FIFO and fault controls, without quiet-time observations."""

from threading import Event, Thread
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest

from tests.ui import sender_queue_receipts as receipts
from tests.ui.worker_return_receipts import cleanup_owned


@pytest.mark.parametrize("behavior", ["noop", "duplicate", "error", "missing"])
def test_queue_fence_rejects_incomplete_or_forged_completion(monkeypatch, behavior):
    done = Mock()
    done.wait.return_value = behavior != "missing"
    monkeypatch.setattr(receipts, "Event", lambda: done)

    def submit(request: Any, *, on_complete):
        for _ in range({"noop": 0, "missing": 0, "duplicate": 2, "error": 1}[behavior]):
            request.send()
        if behavior != "missing":
            on_complete(ValueError("delivery failed") if behavior == "error" else None)

    with pytest.raises(AssertionError):
        receipts.finish_normal_queue(SimpleNamespace(submit=submit))


def test_exact_queue_fence_accepts_its_own_returned_submission():
    def submit(request, *, on_complete):
        request.send()
        on_complete(None)

    receipts.finish_normal_queue(SimpleNamespace(submit=submit))


@pytest.mark.parametrize("value", [0.0, -1.0, float("inf"), float("nan")])
def test_queue_fence_never_accepts_an_unbounded_watchdog(value):
    sender = Mock()
    with pytest.raises(ValueError):
        receipts.finish_normal_queue(sender, timeout=value)
    sender.submit.assert_not_called()


def test_actual_sender_fifo_retires_old_generation_before_current_fence(monkeypatch):
    from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1HaltCommandEnum
    from pytrain_ui.qt import command_sender

    threads = []

    def owned_thread(*args, **kwargs):
        worker = Thread(*args, **kwargs)
        threads.append(worker)
        return worker

    monkeypatch.setattr(command_sender, "Thread", owned_thread)
    started, release, halted, waiting, returned = (Event() for _ in range(5))
    delivered, failures = [], []

    def blocked_send():
        delivered.append("blocked")
        started.set()
        assert release.wait(2), "The test must explicitly release the selected old delivery"

    def old_send():
        delivered.append("forbidden-old")

    def halt_send():
        delivered.append("halt")
        halted.set()

    request = SimpleNamespace(command=None, send=blocked_send)
    old_request = SimpleNamespace(command=None, send=old_send)
    halt = SimpleNamespace(command=TMCC1HaltCommandEnum.HALT, send=halt_send)

    class Completion:
        def __init__(self):
            self.done = Event()

        def set(self):
            self.done.set()

        def wait(self, timeout):
            waiting.set()
            return self.done.wait(timeout)

    monkeypatch.setattr(receipts, "Event", Completion)
    sender = command_sender.QueuedCommandSender()

    def fence():
        try:
            receipts.finish_normal_queue(sender)
        except BaseException as error:
            failures.append(error)
        finally:
            returned.set()

    observer = Thread(target=fence)
    try:
        sender.submit(request)
        assert started.wait(1)
        sender.submit(old_request)
        sender.submit(halt)
        assert halted.wait(1)
        observer.start()
        assert waiting.wait(1), "The observer must reach its selected completion wait"
        assert not returned.is_set(), "A held earlier delivery cannot acknowledge the fence"
        release.set()
        assert returned.wait(1)
        assert failures == []
        assert delivered == ["blocked", "halt"]
    finally:

        def returned_thread(worker):
            if worker.ident is not None:
                worker.join(2)
                assert not worker.is_alive(), "Every actual worker must return before fixture retirement"

        cleanup_owned(
            release.set,
            sender.close,
            lambda: returned_thread(observer),
            *(lambda worker=worker: returned_thread(worker) for worker in threads),
        )


def test_failure_watchdog_expiry_is_permanent_and_not_an_intended_release(monkeypatch):
    event = Mock()
    event.wait.return_value = False
    monkeypatch.setattr(receipts, "Event", lambda: event)
    gate = receipts.ExplicitReleaseGate()
    assert gate.wait(2) is False
    assert gate.expired
    gate.set()
    gate.clear()
    assert gate.expired, "A later cleanup release must not erase a fixture deadline failure"
    event.wait.assert_called_once_with(2)


def test_explicit_release_is_distinct_from_gate_expiry():
    gate = receipts.ExplicitReleaseGate()
    assert not gate.is_set() and not gate.expired
    gate.set()
    assert gate.is_set() and gate.wait(1)
    assert not gate.expired
