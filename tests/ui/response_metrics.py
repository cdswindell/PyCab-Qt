#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Separate input acknowledgment, qualified render completion, and heartbeat delay."""

from collections.abc import Callable, Hashable
from dataclasses import dataclass
from math import ceil
from threading import RLock
from time import perf_counter


@dataclass
class _Response:
    started: float
    dispatched: float | None = None
    acknowledged: float | None = None
    ready: float | None = None
    rendered: float | None = None
    generation: int | None = None
    target: Hashable | None = None


@dataclass(frozen=True)
class FrameReceipt:
    """A frame carries the generation captured before that frame synchronized."""

    generation: int
    emitted_at: float


class ResponseMetrics:
    """Record causal response stages without treating a composite loop as a freeze.

    A target must be visually ready before its generation can enter a render.
    The GUI checks that target again when accepting the render-thread receipt.
    Unrelated or already-in-flight frames cannot complete a response. Lock spans
    contain only Python bookkeeping, never graphics calls or event processing.
    """

    def __init__(self, clock: Callable[[], float] = perf_counter):
        self.clock = clock
        self._lock = RLock()
        self._responses: dict[str, _Response] = {}
        self._generation = 0
        self._pending_generation = 0
        self._synchronized_generation = 0

    def begin(self, name: str) -> None:
        with self._lock:
            if name in self._responses:
                raise ValueError("An input name must identify one actual dispatch")
            self._responses[name] = _Response(self.clock())

    def dispatch_returned(self, name: str) -> None:
        with self._lock:
            self._responses[name].dispatched = self.clock()

    def acknowledge(self, name: str) -> None:
        with self._lock:
            response = self._responses[name]
            if response.acknowledged is None:
                response.acknowledged = self.clock()

    def target_ready(self, name: str, target: Hashable) -> int:
        with self._lock:
            response = self._responses[name]
            if target is None:
                raise ValueError("Visual readiness needs a concrete target")
            if response.acknowledged is None:
                raise ValueError("Visual readiness cannot precede state acknowledgment")
            if response.generation is None:
                self._generation += 1
                response.generation = self._generation
                response.target = target
                response.ready = self.clock()
            elif response.target != target:
                raise ValueError("A response must retain its requested visual target")
            generation = response.generation
            assert generation is not None
            self._pending_generation = generation
            return generation

    def before_synchronizing(self) -> None:
        with self._lock:
            self._synchronized_generation = self._pending_generation

    def frame_swapped(self) -> FrameReceipt:
        with self._lock:
            return FrameReceipt(self._synchronized_generation, self.clock())

    def accept_frame(self, receipt: FrameReceipt, current_target: Hashable | None) -> str | None:
        with self._lock:
            for name, response in self._responses.items():
                if response.generation != receipt.generation or response.rendered is not None:
                    continue
                if response.target != current_target or response.ready is None or receipt.emitted_at < response.ready:
                    return None
                response.rendered = receipt.emitted_at
                return name
            return None

    def complete(self, name: str) -> bool:
        with self._lock:
            response = self._responses[name]
            return all(
                value is not None
                for value in (response.dispatched, response.acknowledged, response.ready, response.rendered)
            )

    def report(self) -> dict:
        with self._lock:
            result = {}
            for name, response in self._responses.items():
                result[name] = {
                    "dispatch_return_ms": _milliseconds(response.dispatched, response.started),
                    "state_ack_ms": _milliseconds(response.acknowledged, response.started),
                    "target_ready_ms": _milliseconds(response.ready, response.started),
                    "qualified_frame_ms": _milliseconds(response.rendered, response.started),
                    "target": response.target,
                }
            return result


def _milliseconds(completed: float | None, started: float) -> float | None:
    if completed is None:
        return None
    if completed < started:
        raise ValueError("Response timestamps must use one monotonic clock")
    return (completed - started) * 1000


class HeartbeatMetrics:
    """Observe one Qt timer's delivery gap and lateness independently of inputs."""

    def __init__(self, interval_seconds: float, clock: Callable[[], float] = perf_counter):
        if interval_seconds <= 0:
            raise ValueError("The heartbeat interval must be positive")
        self.interval = interval_seconds
        self.clock = clock
        self._last = clock()
        self.gaps: list[float] = []
        self.lateness: list[float] = []

    def tick(self) -> None:
        now = self.clock()
        gap = now - self._last
        if gap < 0:
            raise ValueError("Heartbeat timestamps must use one monotonic clock")
        self.gaps.append(gap)
        self.lateness.append(max(0.0, gap - self.interval))
        self._last = now

    def report(self) -> dict:
        return {
            "interval_ms": self.interval * 1000,
            "samples": len(self.gaps),
            "delivery_gap_ms": _summary(self.gaps),
            "lateness_ms": _summary(self.lateness),
        }


def _summary(values: list[float]) -> dict:
    ordered = sorted(value * 1000 for value in values)
    if not ordered:
        return {"p50": None, "p95": None, "max": None}
    return {
        "p50": ordered[ceil(len(ordered) * 0.5) - 1],
        "p95": ordered[ceil(len(ordered) * 0.95) - 1],
        "max": ordered[-1],
    }
