#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Deck commands share ordered delivery while throttle intent stays coalesced."""

from threading import Event, Thread, get_ident
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pytrain.protocol.sequence.ramp_speed_req import RampSpeedReqBase
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1HaltCommandEnum
from pytrain_ui.qt import command_sender as sender_module
from pytrain_ui.qt.command_sender import CommandDeliveryGroup, QueuedCommandSender
from tests.ui.sender_queue_receipts import finish_normal_queue, ExplicitReleaseGate
from tests.ui.worker_return_receipts import cleanup_owned


def assert_held_gate_did_not_expire(gate):
    assert not gate.expired, "The controlled worker gate expired before its intended release"


@pytest.fixture
def held_gate():
    gates = []

    def create():
        gate = ExplicitReleaseGate()
        gates.append(gate)
        return gate

    yield create
    cleanup_owned(*(lambda gate=gate: assert_held_gate_did_not_expire(gate) for gate in gates))


@pytest.fixture(autouse=True)
def sender_threads(monkeypatch, held_gate):
    """Retain actual production worker identities; inner send flags are not retirement."""
    # The dependency keeps authoritative expiry checks after actual worker retirement.
    assert callable(held_gate)
    workers = []

    def create(*args, **kwargs):
        worker = Thread(*args, **kwargs)
        workers.append(worker)
        return worker

    monkeypatch.setattr(sender_module, "Thread", create)
    yield workers

    cleanup_owned(*(lambda worker=worker: sender_thread_returned(worker) for worker in workers))


def sender_thread_returned(worker, timeout=1):
    worker.join(timeout)
    assert not worker.is_alive(), "The actual sender worker did not return after its close"


def test_return_receipt_rejects_body_finished_but_cleanup_frame_still_owned(held_gate, monkeypatch, sender_threads):
    original = QueuedCommandSender._run_cleanup
    body_returned, release = Event(), Event()
    release = held_gate()

    def observed(selected_sender):
        original(selected_sender)
        body_returned.set()
        assert release.wait(2)

    monkeypatch.setattr(QueuedCommandSender, "_run_cleanup", observed)
    sender = QueuedCommandSender()
    try:
        sender.close(cleanup=[SimpleNamespace(send=lambda: None)])
        assert body_returned.wait(1)
        worker = next(worker for worker in sender_threads if worker.name == "PyCab output cleanup")
        with pytest.raises(AssertionError, match="actual sender worker"):
            sender_thread_returned(worker, timeout=0)
        release.set()
        sender_thread_returned(worker)
    finally:
        release.set()
        sender.close()


def test_halt_discards_pending_commands_while_bypassing_blocked_delivery(
    held_gate,
):
    sender = QueuedCommandSender()
    started, unblock, halted, ordinary_done = (Event() for _ in range(4))
    unblock = held_gate()
    delivered = []

    def slow_send():
        delivered.append("RESET")
        started.set()
        assert unblock.wait(2)

    def send_halt():
        delivered.append("HALT")
        halted.set()

    def send_smoke():
        delivered.append("SMOKE")
        ordinary_done.set()

    try:
        sender.submit(SimpleNamespace(command="RESET", send=slow_send))
        assert started.wait(1)
        sender.submit(SimpleNamespace(command="BELL", send=lambda: delivered.append("BELL")))
        sender.submit(SimpleNamespace(command="SMOKE", send=send_smoke))
        sender.submit(SimpleNamespace(command=TMCC1HaltCommandEnum.HALT, send=send_halt))
        assert halted.wait(1), "HALT must not wait for an ordinary command's acknowledgment"
        assert delivered == ["RESET", "HALT"] and not unblock.is_set()
        sender.submit(SimpleNamespace(command="FRESH", send=ordinary_done.set))
        unblock.set()
        assert ordinary_done.wait(1)
        finish_normal_queue(sender)
        assert delivered == ["RESET", "HALT"], "Halt cancels even queued horn/light commands"
    finally:
        unblock.set()
        sender.close()


def test_close_returns_while_transport_is_blocked_and_rejects_new_work(
    held_gate,
):
    sender = QueuedCommandSender()
    started, unblock, late = Event(), Event(), Event()
    unblock = held_gate()

    def slow_send():
        started.set()
        assert unblock.wait(2)

    try:
        sender.submit(SimpleNamespace(command="RESET", send=slow_send))
        assert started.wait(1)
        sender.close()
        assert not unblock.is_set(), "Shutdown must not join a blocked transport worker"
        sender.submit(SimpleNamespace(command="LATE", send=late.set))
        sender.close()
        assert not late.is_set()
    finally:
        unblock.set()
        sender.close()


def _ramp_request(address, value, send, state=None):
    request = Mock(spec=RampSpeedReqBase)
    request.scope = "ENGINE"
    request.address = address
    request.target_speed = value
    request.is_ramp = True
    request.requests = []
    request.state = state or SimpleNamespace(ramp=None, ramp_claim=None)
    request.send.side_effect = send
    return request


def test_blocked_ramp_coalesces_latest_intent_and_keeps_other_pane_responsive(
    held_gate,
):
    sender = QueuedCommandSender()
    started, unblock, other, final = (Event() for _ in range(4))
    unblock = held_gate()
    delivered = []

    def blocked_start():
        started.set()
        assert unblock.wait(3)
        delivered.append(1)

    def deliver_final():
        delivered.append(24)
        final.set()

    try:
        sender.submit(_ramp_request(1, 1, blocked_start))
        assert started.wait(1)
        assert sender.throttle_pending("ENGINE", 1)
        for value in range(2, 81):
            sender.submit(_ramp_request(1, value, lambda speed=value: delivered.append(speed)))
        sender.submit(_ramp_request(1, 24, deliver_final))
        sender.submit(_ramp_request(2, 8, other.set))
        assert other.wait(1), "Another pane must deliver while this target's startup is blocked"
        assert not unblock.is_set()
        unblock.set()
        assert final.wait(1)
        assert delivered == [1, 24], "Reversals and final settle must replace obsolete intermediate targets"
    finally:
        unblock.set()
        sender.close()


@pytest.mark.parametrize("cancel", ["target", "close"])
def test_cancellation_retires_late_startup_and_discards_pending_intent(held_gate, cancel):
    sender = QueuedCommandSender()
    started, unblock, retired = (Event() for _ in range(3))
    unblock = held_gate()
    stale = Event()
    aborts = []

    def abort(**kwargs):
        aborts.append(kwargs)
        retired.set()

    ramp = SimpleNamespace(claim="local", is_active=True, abort=abort)
    state = SimpleNamespace(ramp=None, ramp_claim=None)

    def blocked_start():
        started.set()
        assert unblock.wait(3)
        state.ramp, state.ramp_claim = ramp, "local"

    try:
        sender.submit(_ramp_request(1, 10, blocked_start, state))
        assert started.wait(1)
        sender.submit(_ramp_request(1, 20, stale.set, state))
        if cancel == "target":
            sender.cancel_throttle("ENGINE", 1)
        else:
            sender.close()
        assert not sender.throttle_pending("ENGINE", 1)
        assert not unblock.is_set(), "Cancellation must return without joining ramp startup"
        unblock.set()
        assert retired.wait(1), "A canceled startup must retire its late ramp"
        assert not stale.is_set()
        assert aborts == [{"reason": "Throttle intent canceled"}]
    finally:
        unblock.set()
        sender.close()


def test_finishing_local_claim_retains_latest_target_without_blocking_commands():
    sender = QueuedCommandSender()
    sent, bell = Event(), Event()
    state = SimpleNamespace(
        ramp_claim="local",
        ramp=SimpleNamespace(claim="local", is_active=False, abort_reason=None),
    )
    obsolete = Event()
    try:
        sender.submit(_ramp_request(1, 19, obsolete.set, state))
        sender.submit(_ramp_request(1, 50, sent.set, state))
        sender.submit(SimpleNamespace(command="BELL", send=bell.set))
        assert bell.wait(1), "Claim release must not block ordinary engine keys"
        assert not sent.is_set() and not obsolete.is_set()
        state.ramp_claim = None
        assert sent.wait(1)
        assert not obsolete.is_set()
    finally:
        sender.close()


def test_single_pane_ramp_delivery_keeps_every_request_in_order(
    held_gate,
):
    sender = QueuedCommandSender(coalesce_throttles=False)
    started, unblock, complete = Event(), Event(), Event()
    unblock = held_gate()
    delivered = []

    def first():
        started.set()
        assert unblock.wait(2)
        delivered.append(1)

    def third():
        delivered.append(3)
        complete.set()

    try:
        sender.submit(_ramp_request(1, 1, first))
        assert started.wait(1)
        sender.submit(_ramp_request(1, 2, lambda: delivered.append(2)))
        sender.submit(_ramp_request(1, 3, third))
        unblock.set()
        assert complete.wait(1)
        assert delivered == [1, 2, 3], "Single-pane delivery must preserve existing FIFO ramp requests"
    finally:
        unblock.set()
        sender.close()


@pytest.mark.parametrize("failure", [False, True])
def test_completion_reports_delivery_result_from_the_worker(held_gate, failure):
    sender = QueuedCommandSender()
    entered, release, completed = Event(), Event(), Event()
    release = held_gate()
    error = OSError("offline") if failure else None
    results = []

    def send():
        entered.set()
        assert release.wait(2)
        if error is not None:
            raise error

    def delivered(result):
        results.append((get_ident(), result))
        completed.set()

    try:
        sender.submit(SimpleNamespace(command="WRITE", send=send), on_complete=delivered)
        assert entered.wait(1)
        assert not completed.is_set()
        release.set()
        assert completed.wait(1)
        assert results[0][0] != get_ident() and results[0][1] is error
    finally:
        release.set()
        sender.close()


def test_cleanup_runs_without_waiting_for_normal_transport_and_retains_failed_ownership(
    held_gate,
    sender_threads,
):
    sender = QueuedCommandSender()
    entered, release, failed, cleaned = (Event() for _ in range(4))
    release = held_gate()
    attempts = []

    def ordinary():
        entered.set()
        assert release.wait(2)

    def cleanup():
        attempts.append(get_ident())
        if len(attempts) == 1:
            failed.set()
            raise OSError("temporary cleanup failure")
        cleaned.set()

    try:
        sender.submit(SimpleNamespace(command="ON", send=ordinary))
        assert entered.wait(1)
        sender.close(cleanup=[SimpleNamespace(send=cleanup)])
        assert failed.wait(1) and not release.is_set()
        # Retire the actual first cleanup call, including its failure bookkeeping.
        first_cleanup = next(worker for worker in sender_threads if worker.name == "PyCab output cleanup")
        first_cleanup.join(1)
        assert not first_cleanup.is_alive()
        sender.close()
        assert cleaned.wait(1), "The failed release request must remain owned for retry"
        assert len(attempts) == 2 and all(thread != get_ident() for thread in attempts)
        assert not release.is_set(), "Shutdown must not wait for an ordinary acknowledgment"
    finally:
        release.set()
        sender.close()


@pytest.mark.parametrize("coalesce", [False, True])
def test_halt_cancels_all_senders_and_throttle_generations(held_gate, coalesce):
    group = CommandDeliveryGroup()
    cab = QueuedCommandSender(coalesce_throttles=coalesce, delivery_group=group)
    accessory = QueuedCommandSender(coalesce_throttles=False, delivery_group=group)
    entered, other_entered, release, halted, completed = (Event() for _ in range(5))
    release = held_gate()
    stale, completions = [], []

    def block(event):
        event.set()
        assert release.wait(3)

    try:
        cab.submit(SimpleNamespace(send=lambda: block(entered)))
        accessory.submit(SimpleNamespace(send=lambda: block(other_entered)))
        assert entered.wait(1) and other_entered.wait(1)
        for sender in (cab, accessory):
            sender.submit(
                SimpleNamespace(send=lambda: stale.append("relative")),
                on_complete=lambda error: completions.append(error),
            )
            sender.submit(SimpleNamespace(send=lambda: stale.append("horn/lights")))
        # A ramp in readiness must also be invalidated, not just the ordinary FIFO.
        state = SimpleNamespace(
            ramp_claim="local",
            ramp=SimpleNamespace(claim="local", is_active=False, abort_reason=None),
        )
        cab.submit(_ramp_request(2, 50, lambda: stale.append("absolute"), state))
        accessory.submit(SimpleNamespace(command=TMCC1HaltCommandEnum.HALT, send=halted.set))
        assert halted.wait(1) and not release.is_set()
        assert not cab.throttle_pending("ENGINE", 2)
        release.set()
        cab.submit(SimpleNamespace(send=completed.set))
        assert completed.wait(1)
        accessory_done = Event()
        accessory.submit(SimpleNamespace(send=accessory_done.set))
        assert accessory_done.wait(1)
        assert stale == []
        assert len(completions) == 2 and all(isinstance(error, RuntimeError) for error in completions)
    finally:
        release.set()
        cab.close()
        accessory.close()


def test_owner_rejects_caught_gate_expiry_even_after_cleanup_release():
    gate = ExplicitReleaseGate()
    assert not gate.wait(0.001)
    gate.set()
    with pytest.raises(AssertionError, match="gate expired"):
        assert_held_gate_did_not_expire(gate)
