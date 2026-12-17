#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Controlled executor and timer sequences do not depend on display scheduling."""

from collections.abc import Callable
import gc
from types import SimpleNamespace
from unittest.mock import Mock
from weakref import ref

from PySide6 import QtCore
import pytest

from tests.ui import native_liveness_support as support
from tests.ui.manual_timer import ManualTimer


class Application:
    """An application double that supports weak references without graphics."""

    exec: Callable[[], int]


@pytest.fixture
def timers(monkeypatch):
    events, created = [], []

    def create(owner):
        timer = ManualTimer(owner, events)
        timer.deleteLater = lambda: events.append(("retire",))
        created.append(timer)
        return timer

    # The double implements Qt's existing timer construction boundary.
    # noinspection SpellCheckingInspection
    monkeypatch.setattr(QtCore, "QTimer", create)
    return SimpleNamespace(events=events, created=created)


def test_construction_has_no_guard_timer_and_actual_executor_owns_each_deadline(timers):
    application = Application()
    received = Mock()

    def execute():
        timers.events.append(("exec",))
        timer = timers.created[-1]
        assert timer.single_shot and timer.interval == 15000
        timer.fire()
        return 7

    application.exec = execute
    support.guard_selected_mainloop(application, received)
    assert timers.created == []
    assert application.exec() == 7
    assert received.call_count == 1
    assert timers.events == [("schedule",), ("exec",), ("deadline",), ("cancel",), ("retire",)]
    assert not timers.created[0].active
    assert application.exec() == 7
    assert len(timers.created) == 2 and received.call_count == 2
    assert all(not timer.active for timer in timers.created)


@pytest.mark.parametrize("error", [ValueError("original executor error"), KeyboardInterrupt(), SystemExit(3)])
def test_executor_error_or_cancellation_identity_survives_guard_retirement(timers, error):
    application = Application()

    def execute():
        raise error

    application.exec = execute
    support.guard_selected_mainloop(application, Mock())
    with pytest.raises(type(error)) as caught:
        application.exec()
    assert caught.value is error
    assert timers.events == [("schedule",), ("cancel",), ("retire",)]


@pytest.mark.parametrize("result", [0, 1])
def test_cleanup_attempts_both_actions_and_preserves_nonzero_executor_outcome(timers, monkeypatch, result):
    application = Application()

    def execute():
        monkeypatch.setattr(timers.created[-1], "stop", Mock(side_effect=OSError("timer stop")))
        return result

    application.exec = execute
    support.guard_selected_mainloop(application, Mock())
    if result == 0:
        with pytest.raises(AssertionError, match="guard cleanup failed"):
            application.exec()
    else:
        assert application.exec() == 1
    assert ("retire",) in timers.events


@pytest.mark.parametrize("error", [ValueError("original executor error"), KeyboardInterrupt()])
def test_cleanup_failure_does_not_replace_original_error_or_cancellation(timers, monkeypatch, error):
    application = Application()

    def execute():
        monkeypatch.setattr(timers.created[-1], "stop", Mock(side_effect=OSError("timer stop")))
        raise error

    application.exec = execute
    support.guard_selected_mainloop(application, Mock())
    with pytest.raises(type(error)) as caught:
        application.exec()
    assert caught.value is error
    assert ("retire",) in timers.events


def test_application_owned_executor_and_receiver_do_not_create_a_python_ownership_cycle(timers):
    class OwnedApplication(Application):
        result = 0

        def execute(self):
            return self.result

        def expire(self):
            self.result = 1

    application = OwnedApplication()
    application.exec = application.execute
    weak_application = ref(application)
    support.guard_selected_mainloop(application, application.expire)
    guarded = application.exec
    del application
    gc.collect()
    assert weak_application() is None
    assert timers.created == []
    with pytest.raises(AssertionError, match="executor was retired"):
        guarded()


def test_unrelated_executor_adapter_is_retained_as_the_selected_callable(timers):
    class Adapter:
        def __init__(self):
            self.result = 9

        def execute(self):
            return self.result

    application, adapter = Application(), Adapter()
    application.exec = adapter.execute
    weak_adapter = ref(adapter)
    support.guard_selected_mainloop(application, Mock())
    del adapter
    gc.collect()
    assert weak_adapter() is not None
    assert application.exec() == 9
    assert len(timers.created) == 1 and not timers.created[0].active


@pytest.mark.parametrize("elapsed, exceeded", [(19.0, False), (20.0, False), (25.0, True)])
def test_old_elapsed_reference_is_preserved_as_diagnostic_data_without_failing_outcomes(monkeypatch, elapsed, exceeded):
    monkeypatch.setattr(support, "monotonic", lambda: 100.0 + elapsed)
    properties = []
    receipt = support.record_native_elapsed(properties, 100.0, reference_seconds=20.0)
    assert receipt == {
        "native_elapsed_seconds": elapsed,
        "native_reference_seconds": 20.0,
        "native_reference_exceeded": exceeded,
        "native_liveness_watchdog_seconds": 120,
    }
    assert dict(properties) == receipt
