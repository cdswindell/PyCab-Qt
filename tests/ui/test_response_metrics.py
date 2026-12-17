#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Metric definitions depend on causal stages and an injected clock, not waiting."""

from types import SimpleNamespace

import pytest

from tests.ui.response_metrics import FrameReceipt, HeartbeatMetrics, ResponseMetrics


@pytest.fixture
def clock():
    return SimpleNamespace(now=0.0)


def test_response_stages_exclude_lookup_and_other_input_work(clock):
    metrics = ResponseMetrics(lambda: clock.now)
    clock.now = 0.2  # Test-driver lookup happens before the actual input.
    metrics.begin("route")
    clock.now = 0.205
    metrics.acknowledge("route")
    clock.now = 0.21
    metrics.target_ready("route", ("ROUTE", 12))
    metrics.before_synchronizing()
    clock.now = 0.224
    receipt = metrics.frame_swapped()
    assert metrics.accept_frame(receipt, ("ROUTE", 12)) == "route"
    assert not metrics.complete("route"), "A nested paint cannot start the next input before dispatch returns"
    clock.now = 0.23
    metrics.dispatch_returned("route")
    assert metrics.complete("route")
    clock.now = 0.4
    metrics.begin("bell")
    clock.now = 0.402
    metrics.acknowledge("bell")
    report = metrics.report()
    assert report["route"]["state_ack_ms"] == pytest.approx(5)
    assert report["route"]["target_ready_ms"] == pytest.approx(10)
    assert report["route"]["qualified_frame_ms"] == pytest.approx(24)
    assert report["route"]["dispatch_return_ms"] == pytest.approx(30)
    assert report["bell"]["state_ack_ms"] == pytest.approx(2)
    assert report["bell"]["qualified_frame_ms"] is None


def test_an_already_in_flight_feedback_frame_cannot_acknowledge_a_new_target(clock):
    metrics = ResponseMetrics(lambda: clock.now)
    metrics.before_synchronizing()  # An unrelated frame started before the input.
    clock.now = 1.0
    metrics.begin("route")
    metrics.acknowledge("route")
    metrics.target_ready("route", ("ROUTE", 12))
    clock.now = 1.01
    old_frame = metrics.frame_swapped()
    assert old_frame.generation == 0
    assert metrics.accept_frame(old_frame, ("ROUTE", 12)) is None
    assert metrics.report()["route"]["qualified_frame_ms"] is None
    metrics.before_synchronizing()
    clock.now = 1.02
    actual_frame = metrics.frame_swapped()
    assert metrics.accept_frame(actual_frame, ("ENGINE", 1)) is None
    assert metrics.accept_frame(actual_frame, ("ROUTE", 12)) == "route"
    assert metrics.report()["route"]["qualified_frame_ms"] == pytest.approx(20)


def test_duplicate_acknowledgments_and_frames_keep_the_first_observation(clock):
    metrics = ResponseMetrics(lambda: clock.now)
    metrics.begin("press")
    clock.now = 0.01
    metrics.acknowledge("press")
    generation = metrics.target_ready("press", ("bell", True))
    clock.now = 0.02
    metrics.acknowledge("press")
    assert metrics.target_ready("press", ("bell", True)) == generation
    metrics.before_synchronizing()
    receipt = metrics.frame_swapped()
    assert metrics.accept_frame(receipt, ("bell", True)) == "press"
    clock.now = 0.03
    assert metrics.accept_frame(metrics.frame_swapped(), ("bell", True)) is None
    assert metrics.report()["press"]["state_ack_ms"] == pytest.approx(10)
    assert metrics.report()["press"]["qualified_frame_ms"] == pytest.approx(20)


def test_qualified_render_requires_acknowledged_ready_state_and_monotonic_time(clock):
    metrics = ResponseMetrics(lambda: clock.now)
    clock.now = 1.0
    metrics.begin("route")
    with pytest.raises(ValueError, match="acknowledgment"):
        metrics.target_ready("route", ("ROUTE", 12))
    with pytest.raises(ValueError, match="one actual dispatch"):
        metrics.begin("route")
    metrics.acknowledge("route")
    with pytest.raises(ValueError, match="concrete target"):
        metrics.target_ready("route", None)
    generation = metrics.target_ready("route", ("ROUTE", 12))
    with pytest.raises(ValueError, match="requested visual target"):
        metrics.target_ready("route", ("ROUTE", 13))
    assert metrics.accept_frame(FrameReceipt(generation, 0.9), ("ROUTE", 12)) is None
    clock.now = 0.9
    metrics.dispatch_returned("route")
    with pytest.raises(ValueError, match="one monotonic clock"):
        metrics.report()


def test_heartbeat_reports_delivery_lateness_separately_and_recovers_without_accumulating_drift(clock):
    heartbeat = HeartbeatMetrics(0.016, lambda: clock.now)
    clock.now = 0.016
    heartbeat.tick()
    clock.now = 0.116
    heartbeat.tick()
    clock.now = 0.132
    heartbeat.tick()
    report = heartbeat.report()
    assert report["samples"] == 3
    assert report["delivery_gap_ms"] == pytest.approx({"p50": 16, "p95": 100, "max": 100})
    assert report["lateness_ms"] == pytest.approx({"p50": 0, "p95": 84, "max": 84})
    assert heartbeat.lateness[-1] == pytest.approx(0)


def test_empty_heartbeat_and_invalid_clock_have_explicit_results(clock):
    with pytest.raises(ValueError, match="positive"):
        HeartbeatMetrics(0, lambda: clock.now)
    heartbeat = HeartbeatMetrics(0.016, lambda: clock.now)
    assert heartbeat.report()["delivery_gap_ms"] == {"p50": None, "p95": None, "max": None}
    clock.now = -1.0
    with pytest.raises(ValueError, match="monotonic"):
        heartbeat.tick()
