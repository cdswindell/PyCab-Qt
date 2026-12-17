#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""A prior completion must never acknowledge a later observed operation."""

from threading import Event, get_ident
from types import SimpleNamespace

import pytest

from pytrain_ui.qt.command_sender import QueuedCommandSender

from tests.ui.delivery_support import DeliveryRecorder


def test_completion_records_belong_to_their_admitted_request():
    pending = []
    recorder = DeliveryRecorder(lambda incoming, **kwargs: pending.append((incoming, kwargs)))
    first, second = object(), object()
    recorder.submit(first)
    recorder.submit(second)
    previous, current = recorder.admitted
    pending[0][1]["on_complete"](None)
    assert previous.request is first and previous.completed.is_set()
    assert current.request is second and not current.completed.is_set()
    pending[1][1]["on_complete"](None)
    assert current.completed.is_set()
    assert previous.completion_count == current.completion_count == 1


def test_completion_preserves_transport_options_and_the_producer_callback():
    pending, callbacks = [], []
    recorder = DeliveryRecorder(lambda incoming, **kwargs: pending.append((incoming, kwargs)))
    request = object()
    recorder.submit(request, on_complete=callbacks.append, repeat=3)
    assert pending[0][0] is request and pending[0][1]["repeat"] == 3
    assert not recorder.admitted[0].completed.is_set() and not callbacks
    failure = OSError("intentional transport failure")
    pending[0][1]["on_complete"](failure)
    assert callbacks == [failure]
    record = recorder.admitted[0]
    assert record.completed.is_set() and record.error_type == "OSError"
    assert record.callback_error_type is None


@pytest.mark.parametrize("failure", [ValueError, KeyboardInterrupt, SystemExit])
def test_callback_failures_are_recorded_and_propagate(failure):
    pending = []
    recorder = DeliveryRecorder(lambda _request, **kwargs: pending.append(kwargs["on_complete"]))

    def callback(_error):
        raise failure("intentional producer callback failure")

    recorder.submit(object(), on_complete=callback)
    with pytest.raises(failure):
        pending[0](None)
    record = recorder.admitted[0]
    assert record.completed.is_set() and record.completion_count == 1
    assert record.error_type is None and record.callback_error_type == failure.__name__


def test_real_queue_acknowledges_each_request_after_its_transport_returns():
    first_entered, second_entered, first_release, second_release = (Event() for _ in range(4))
    delivered = []
    owner_thread = get_ident()

    def send(name, entered, release):
        entered.set()
        assert release.wait(3), "The test must explicitly release its transport gate"
        delivered.append((name, get_ident()))

    sender = QueuedCommandSender(coalesce_throttles=False)
    recorder = DeliveryRecorder(sender.submit)
    first = SimpleNamespace(command="FIRST", send=lambda: send("first", first_entered, first_release))
    second = SimpleNamespace(command="SECOND", send=lambda: send("second", second_entered, second_release))
    try:
        recorder.submit(first)
        assert first_entered.wait(2)
        recorder.submit(second)
        previous, current = recorder.admitted
        assert not previous.completed.is_set() and not current.completed.is_set()
        first_release.set()
        assert second_entered.wait(2)
        assert previous.completed.is_set() and not current.completed.is_set()
        assert previous.error_type is None and previous.completion_count == 1
        second_release.set()
        assert current.completed.wait(2)
        assert current.error_type is None and current.completion_count == 1
        assert [name for name, _thread in delivered] == ["first", "second"]
        assert all(thread != owner_thread for _name, thread in delivered)
    finally:
        first_release.set()
        second_release.set()
        sender.close()
