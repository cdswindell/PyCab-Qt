#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Assigned-result ownership for the real Layout publication pipeline."""

import time
from contextlib import contextmanager
from unittest.mock import patch

from tests.ui.native_catalog_timing import NativeCatalogReads
from tests.ui.worker_return_receipts import cleanup_owned


# These are the original controller's own assigned fields, never wanted UI values.
# noinspection PyProtectedMember
def applied_layout(owner, result):
    if owner._closed:
        return False
    if hasattr(owner, "_live_loader"):
        return (
            isinstance(result, tuple)
            and len(result) == 4
            and owner._live_power_rows is result[0]
            and owner._live_power_states is result[1]
            and owner._layout_name == result[2]
            and owner._live_power_records is result[3]
        )
    if hasattr(owner, "_descriptors"):
        return (
            isinstance(result, tuple)
            and len(result) == 4
            and owner._descriptors is result[0]
            and owner.rows == result[1]
            and (
                result[3] is None
                or owner._operating_snapshot is not None
                and owner._operating_snapshot.captured_at >= result[3].captured_at
            )
        )
    if hasattr(owner, "_read_snapshot"):
        return owner._read_snapshot is result
    if hasattr(owner, "_reading"):
        return owner._reading == result
    return False


# Each real owner keeps its existing loader and original callback semantics.
# noinspection PyProtectedMember
def layout_loader(owner):
    return owner._live_loader if hasattr(owner, "_live_loader") else owner._loader


# Only the primary pane is operated here; the original opposite-pane assertions remain.
# noinspection PyProtectedMember
def layout_reads(controller):
    switches = controller._bundle["switchOpsController"]
    routes = controller._bundle["routeOpsController"]
    return NativeCatalogReads(
        owners={
            "ACC": (controller, controller.accessories),
            "TRAIN": (controller,),
            "IRDA": (controller, controller.accessories),
            "SWITCH": (controller, switches, routes),
            "ROUTE": (controller, routes),
            "BASE": (controller,),
            "SYNC": (controller, controller.admin),
        },
        loader_for=layout_loader,
        applied=applied_layout,
    )


@contextmanager
def frozen_ops_clock(initial=None):
    """Freeze only the existing imported Ops clock during non-expiry UI coverage."""
    from pytrain_ui.qt import ops_controller as module

    original, process_clock = module.monotonic, time.monotonic
    value = [original() if initial is None else initial]

    class Clock:
        @staticmethod
        def now():
            return value[0]

        @staticmethod
        def advance(delta):
            assert delta >= 0
            value[0] += delta

    def restored():
        assert module.monotonic is original and time.monotonic is process_clock

    lease = patch.object(module, "monotonic", Clock.now)
    entered = False
    try:
        lease.__enter__()
        entered = True
        assert time.monotonic is process_clock
        yield Clock
    finally:
        operations = [lambda: lease.__exit__(None, None, None)] if entered else []
        cleanup_owned(*operations, restored)


def active_beacon_step(item):
    """Restart/tick the actual active visual producer without pumping a clock."""
    from PySide6.QtCore import QMetaObject, Qt
    from tests.ui.native_accessory_timing import objects

    assert item.property("flashing")
    assert not item.property("pressed"), "The visual beacon is sampled only while its input is released"
    candidates = [
        child
        for child in objects(item)
        if child.metaObject().indexOfSignal("triggered()") >= 0
        and child.property("interval") == 250
        and child.property("repeat") is True
        and child.property("running") is True
    ]
    assert len(candidates) == 1, "The released key must own one running visual beacon"
    timer = candidates[0]
    assert QMetaObject.invokeMethod(timer, "restart", Qt.ConnectionType.DirectConnection)
    assert timer.property("running")
    assert QMetaObject.invokeMethod(timer, "triggered", Qt.ConnectionType.DirectConnection)


def _disconnect(owner, signal, callback, retired):
    from shiboken6 import isValid

    if isValid(owner):
        assert getattr(owner, signal).disconnect(callback) is not False
    else:
        assert retired, "An observed animation owner retired without a destroyed receipt"


@contextmanager
def color_progress(item, waiter):
    """Pause at the first actual color notification; assert the color independently."""
    from PySide6.QtCore import QMetaObject, Qt, QThread
    from shiboken6 import isValid

    assert isValid(item) and item.property("flashing")
    candidates = [
        child
        for child in item.children()
        if child.metaObject().indexOfProperty("paused") >= 0 and child.metaObject().indexOfMethod("pause()") >= 0
    ]
    assert len(candidates) == 1
    animation = candidates[0]
    assert animation.property("running") and not animation.property("paused")
    retired_item, retired_animation, delivered, errors = [], [], [], []

    def item_closed(*_arguments):
        retired_item.append(True)

    def animation_closed(*_arguments):
        retired_animation.append(True)

    def progress():
        if delivered:
            return
        try:
            assert QThread.currentThread() == item.thread()
            assert QMetaObject.invokeMethod(animation, "pause", Qt.ConnectionType.DirectConnection)
            assert animation.property("paused"), "The actual animation did not acknowledge its pause"
        except BaseException as error:
            errors.append(error)
        delivered.append(True)

    def resume():
        if isValid(animation):
            assert QMetaObject.invokeMethod(animation, "resume", Qt.ConnectionType.DirectConnection)
            assert not animation.property("paused"), "The actual animation did not resume"
        else:
            assert retired_animation

    cleanups = []
    try:
        item.destroyed.connect(item_closed)
        cleanups.append(lambda: _disconnect(item, "destroyed", item_closed, retired_item))
        animation.destroyed.connect(animation_closed)
        cleanups.append(lambda: _disconnect(animation, "destroyed", animation_closed, retired_animation))
        cleanups.append(resume)
        item.colorChanged.connect(progress)
        cleanups.append(lambda: _disconnect(item, "colorChanged", progress, retired_item))
        waiter(lambda: bool(delivered) or bool(retired_item) or bool(retired_animation))
        if errors:
            raise errors[0]
        assert delivered and not retired_item and not retired_animation, "The active color producer retired"
        yield
    finally:
        cleanup_owned(*reversed(cleanups))
