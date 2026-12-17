#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Verify diagnostic ordering and retirement without elapsed-time assertions."""

from threading import Event

import pytest

from tests.ui.periodic_tracebacks import PeriodicTracebacks


def test_periodic_dump_uses_synchronized_api_and_retires_worker():
    intervals, calls = [], []
    returned = Event()

    def wait(interval):
        intervals.append(interval)
        if len(intervals) == 3:
            returned.set()
            return True
        return False

    with PeriodicTracebacks(wait=wait, dump=lambda **kwargs: calls.append(kwargs)) as observer:
        assert returned.wait(3), "Controlled diagnostic worker did not reach its return receipt"
    assert intervals == [5, 5, 5]
    assert calls == [{"all_threads": True}, {"all_threads": True}]
    # noinspection PyProtectedMember
    assert not observer._thread.is_alive(), "The actual diagnostic worker must retire"


def test_context_exit_cancels_the_actual_waiting_worker():
    waiting = Event()
    observer = PeriodicTracebacks(dump=lambda **_: pytest.fail("A canceled worker must not dump"))
    # noinspection PyProtectedMember
    original_wait = observer._wait

    def wait(interval):
        waiting.set()
        return original_wait(interval)

    # noinspection PyProtectedMember
    observer._wait = wait
    with observer:
        assert waiting.wait(3), "The actual worker did not enter its cancellable wait"
    # noinspection PyProtectedMember
    assert not observer._thread.is_alive()


@pytest.mark.parametrize("primary", [None, AssertionError("test failure"), KeyboardInterrupt(), SystemExit(7)])
def test_diagnostic_failure_preserves_primary_outcome(primary):
    failed = Event()
    diagnostic = ValueError("diagnostic failed")

    def dump(**_kwargs):
        failed.set()
        raise diagnostic

    def execute():
        with PeriodicTracebacks(wait=lambda _: False, dump=dump):
            assert failed.wait(3), "Controlled diagnostic failure was not reached"
            if primary is not None:
                raise primary

    selected = primary if primary is not None else diagnostic
    with pytest.raises(type(selected)) as caught:
        execute()
    assert caught.value is selected
    if primary is not None:
        assert any("diagnostic failed" in note for note in primary.__notes__)


def test_diagnostic_cancellation_propagates_over_ordinary_test_failure():
    canceled = Event()
    cancellation = KeyboardInterrupt()

    def dump(**_kwargs):
        canceled.set()
        raise cancellation

    def execute():
        with PeriodicTracebacks(wait=lambda _: False, dump=dump):
            assert canceled.wait(3)
            raise AssertionError("original test failure")

    with pytest.raises(KeyboardInterrupt) as caught:
        execute()
    assert caught.value is cancellation
    assert isinstance(caught.value.__cause__, AssertionError)


def test_one_shot_diagnostic_uses_its_interval_and_returns_after_one_dump():
    intervals, calls = [], []
    dumped = Event()

    def wait(interval):
        intervals.append(interval)
        return len(intervals) > 1

    def dump(**options):
        calls.append(options)
        dumped.set()

    with PeriodicTracebacks(interval=45, repeat=False, wait=wait, dump=dump) as observer:
        assert dumped.wait(3), "The one-shot diagnostic must reach its actual dump receipt"
    assert intervals == [45], "A one-shot collector must return without scheduling another wait"
    assert calls == [{"all_threads": True}]
    # The actual worker handle is required to verify retirement.
    # noinspection PyProtectedMember
    assert not observer._thread.is_alive()


@pytest.mark.parametrize("primary", [None, AssertionError("scenario failed"), KeyboardInterrupt(), SystemExit(9)])
def test_diagnostic_program_preserves_scenario_globals_and_exception_identity(primary):
    from tests.ui.periodic_tracebacks import traceback_program

    marker = object()
    namespace = {"marker": marker, "primary": primary}
    source = "observed = marker\nassert observed is marker\nif primary is not None:\n    raise primary\n"
    program = traceback_program(source, interval=3600)
    if primary is None:
        exec(program, namespace)
    else:
        with pytest.raises(type(primary)) as caught:
            exec(program, namespace)
        assert caught.value is primary
    assert namespace["observed"] is marker


# The pytest file-descriptor capture fixture requires its exact API spelling.
# noinspection SpellCheckingInspection
def test_default_collector_emits_an_actual_synchronized_all_thread_traceback(capfd):
    with PeriodicTracebacks(interval=5, repeat=False, wait=lambda _interval: False):
        pass
    diagnostic = capfd.readouterr().err
    assert "Current thread" in diagnostic, "The actual diagnostic worker must dump its own frame"
    assert "Thread " in diagnostic, "The synchronized dump must include the waiting test thread"
    assert "periodic_tracebacks.py" in diagnostic, "Diagnostics must execute the actual collector"
