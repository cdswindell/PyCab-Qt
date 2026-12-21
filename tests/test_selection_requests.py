#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Applications request selections through the existing observation interface."""

from concurrent.futures import CancelledError
from queue import Queue
from threading import Thread
from unittest.mock import Mock

import pytest

from pytrain.protocol.constants import CommandScope
from pytrain_ui.selection import CabSelection, CabSelectionMonitor


@pytest.mark.parametrize("scope", [CommandScope.ENGINE, "engine", " TRAIN ", "SWITCH", "ROUTE", "ACC"])
def test_worker_requests_are_committed_before_completion_and_notification(scope):
    monitor = CabSelectionMonitor()
    actions = Queue()
    monitor.bind_controller(
        lambda requested_scope, address: monitor.report_selection(requested_scope.name, address), actions.put
    )
    observed = []
    monitor.subscribe(observed.append)
    results = []
    worker = Thread(target=lambda: results.append(monitor.request_selection(scope, 39)))
    worker.start()
    worker.join(timeout=2)
    assert not worker.is_alive()
    future = results[0]
    assert not future.done()
    assert monitor.current == CabSelection()
    actions.get_nowait()()
    assert future.result(timeout=0) == monitor.current
    assert observed == [monitor.current]
    assert monitor.current.tmcc_id == 39


@pytest.mark.parametrize(
    "scope,address",
    [
        ("ACC", 100),
        ("bad", 39),
        ("SWITCH", 100),
        ("ROUTE", 100),
        (None, 1),
        ("ENGINE", True),
        ("ENGINE", 0),
        ("ENGINE", -1),
        ("TRAIN", 10000),
    ],
)
def test_invalid_requests_are_rejected_without_dispatch(scope, address):
    monitor = CabSelectionMonitor()
    dispatch = Mock()
    monitor.bind_controller(Mock(), dispatch)
    with pytest.raises(ValueError):
        monitor.request_selection(scope, address)
    dispatch.assert_not_called()


def test_unavailable_cab_rejects_requests():
    monitor = CabSelectionMonitor()
    with pytest.raises(RuntimeError, match="not ready"):
        monitor.request_selection("ENGINE", 39)
    # Exercise the GUI-owned shutdown hook without constructing Qt.
    # noinspection PyProtectedMember
    monitor._finish_session()
    with pytest.raises(RuntimeError, match="closed"):
        monitor.request_selection("ENGINE", 39)


def test_close_cancels_queued_requests_and_old_actions_cannot_affect_a_new_session():
    monitor = CabSelectionMonitor()
    actions = Queue()
    old_selector = Mock()
    monitor.bind_controller(old_selector, actions.put)
    future = monitor.request_selection("ENGINE", 39)
    # Exercise the GUI-owned shutdown hook without constructing Qt.
    # noinspection PyProtectedMember
    monitor._finish_session()
    with pytest.raises(CancelledError):
        future.result(timeout=0)
    # Reopen the same public observer as the next GUI session does.
    # noinspection PyProtectedMember
    monitor._begin_session()
    monitor.bind_controller(
        lambda requested_scope, address: monitor.report_selection(requested_scope.name, address), actions.put
    )
    actions.get_nowait()()
    old_selector.assert_not_called()
    assert monitor.current == CabSelection()
    fresh = monitor.request_selection("TRAIN", 8)
    actions.get_nowait()()
    assert fresh.result(timeout=0) == CabSelection(CommandScope.TRAIN, 8, 1)


def test_caller_can_cancel_before_dispatch():
    monitor = CabSelectionMonitor()
    actions = Queue()
    select = Mock()
    monitor.bind_controller(select, actions.put)
    future = monitor.request_selection("ENGINE", 39)
    assert future.cancel()
    actions.get_nowait()()
    select.assert_not_called()


def test_gui_failure_is_reported_in_the_future():
    monitor = CabSelectionMonitor()
    actions = Queue()
    monitor.bind_controller(Mock(side_effect=RuntimeError("panel busy")), actions.put)
    future = monitor.request_selection("ENGINE", 39)
    actions.get_nowait()()
    with pytest.raises(RuntimeError, match="panel busy"):
        future.result(timeout=0)
    assert monitor.current == CabSelection()
