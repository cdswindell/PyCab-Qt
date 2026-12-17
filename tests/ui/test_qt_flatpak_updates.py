#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Flatpak availability gates local updates without guessing other nodes' state."""

from collections import deque
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QCoreApplication, QObject, Signal

from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1SyncCommandEnum as Sync
from pytrain.utils.flatpak_updates import FlatpakUpdate
from pytrain_ui.qt import admin_controller as module


class StatusReader(QObject):
    ready = Signal(object)

    def __init__(self, _read, parent, **_options):
        super().__init__(parent)

    def refresh(self):
        pass

    def close(self):
        pass


class ManualTasks:
    def __init__(self, _parent):
        self.jobs = deque()
        self.closed = False

    def submit(self, work, completed):
        self.jobs.append((work, completed))

    def finish(self):
        work, completed = self.jobs.popleft()
        try:
            value, error = work(), None
        except Exception as exception:
            value, error = None, exception
        completed(value, error)

    def close(self):
        self.closed = True


@pytest.fixture
def setup_admin(monkeypatch):
    app = QCoreApplication.instance() or QCoreApplication([])
    runtime = Mock(is_server=False, is_client=True, server_version=None)
    monkeypatch.setattr(module.PyTrain, "current", Mock(return_value=runtime))
    monkeypatch.setattr(module, "installed_flatpak_tag", lambda: "v2.17.6")
    monkeypatch.setattr(module, "is_steam_deck", lambda: True)
    monkeypatch.setattr(module, "is_linux", lambda: False)
    monkeypatch.setattr(module, "self_update_disabled", lambda: True)
    monkeypatch.setattr(module, "SnapshotLoader", StatusReader)
    monkeypatch.setattr(module, "QtStateChangeBridge", Mock())
    monkeypatch.setattr(module, "BackgroundTasks", ManualTasks)
    check = Mock(return_value=FlatpakUpdate("v2.17.6", "v2.17.7", "https://example.test/release"))
    monkeypatch.setattr(module, "check_flatpak_update", check)
    clock = [100.0]
    monkeypatch.setattr(module, "monotonic", lambda: clock[0])
    controller = module.AdminController(Mock())
    yield SimpleNamespace(app=app, admin=controller, runtime=runtime, check=check, clock=clock)
    controller.close()


# These tests drive the injected executor explicitly instead of waiting on a timer.
# noinspection PyProtectedMember
def test_local_update_waits_for_completed_flatpak_check(setup_admin):
    admin, check = setup_admin.admin, setup_admin.check
    assert admin.updateLabel == "Update Available"
    assert not admin.canRun("UPDATE", False)
    assert admin.canRun("UPDATE", True)
    admin.setNetworkVisible(True)
    assert "checking" in admin.updateStatus
    check.assert_not_called()
    assert not admin.canRun("UPDATE", False)
    admin._update_tasks.finish()
    check.assert_called_once_with("v2.17.6")
    assert admin.canRun("UPDATE", False)
    assert "v2.17.7" in admin.updateStatus


@pytest.mark.parametrize("latest", ["v2.17.6", "v2.16.7"])
# The injected executor makes completion order deterministic.
# noinspection PyProtectedMember
def test_equal_or_older_flatpak_disables_local_but_preserves_fleet_updates(setup_admin, latest):
    state = setup_admin
    state.check.return_value = FlatpakUpdate("v2.17.6", latest, "https://example.test/release")
    state.admin.setNetworkVisible(True)
    state.admin._update_tasks.finish()
    assert not state.admin.canRun("UPDATE", False)
    assert state.admin.canRun("UPDATE", True)
    assert "is current" in state.admin.updateStatus


# Check failures must remain distinguishable from a current installation.
# noinspection PyProtectedMember
def test_failed_check_disables_local_and_retries_after_its_backoff(setup_admin):
    state = setup_admin
    state.check.side_effect = OSError("offline")
    state.admin.setNetworkVisible(True)
    state.admin._update_tasks.finish()
    assert "unable to check" in state.admin.updateStatus
    assert not state.admin.canRun("UPDATE", False)
    assert state.admin.canRun("UPDATE", True)
    state.clock[0] += 29
    state.admin.refresh()
    assert not state.admin._update_tasks.jobs
    state.clock[0] += 1
    state.check.side_effect = None
    state.admin.refresh()
    state.admin._update_tasks.finish()
    assert state.admin.canRun("UPDATE", False)


# Repeated panel refreshes must not enqueue duplicate network requests.
# noinspection PyProtectedMember
def test_check_is_coalesced_cached_and_refreshed_while_panel_is_visible(setup_admin):
    state = setup_admin
    state.admin.setNetworkVisible(True)
    for _ in range(10):
        state.admin.refresh()
    assert len(state.admin._update_tasks.jobs) == 1
    state.admin._update_tasks.finish()
    state.admin.setNetworkVisible(False)
    state.clock[0] += 300
    state.admin.refresh()
    assert not state.admin._update_tasks.jobs
    state.admin.setNetworkVisible(True)
    assert not state.admin.canRun("UPDATE", False)
    state.admin._update_tasks.finish()
    assert state.check.call_count == 2


# A closed controller must discard a result from an earlier request.
# noinspection PyProtectedMember
def test_late_result_cannot_enable_a_closed_panel(setup_admin):
    state = setup_admin
    state.admin.setNetworkVisible(True)
    state.admin.close()
    state.admin._update_tasks.finish()
    assert not state.admin.canRun("UPDATE", False)
    assert state.admin._update_tasks.closed


@pytest.mark.parametrize("all_nodes", [False, True])
# Manual completion and direct dispatch isolate the marker/restart contract.
# noinspection PyProtectedMember
def test_flatpak_update_uses_host_marker_and_local_restart(setup_admin, monkeypatch, tmp_path, all_nodes):
    state = setup_admin
    state.admin.setNetworkVisible(True)
    state.admin._update_tasks.finish()
    marker = tmp_path / "pycab-update-request"
    marker.write_text("update\n")
    request = Mock(return_value=marker)
    monkeypatch.setattr(module, "request_flatpak_update", request)
    state.admin._dispatch(Sync.UPDATE, all_nodes)
    request.assert_called_once_with()
    state.runtime.request_local_restart.assert_called_once_with()
    if all_nodes:
        state.runtime.broadcast_update_to_other_nodes.assert_called_once_with()
    else:
        state.runtime.broadcast_update_to_other_nodes.assert_not_called()
    state.runtime.do_admin_cmd.assert_not_called()


# A failed restart must not leave an update request for a later unrelated launch.
# noinspection PyProtectedMember
def test_restart_failure_removes_update_marker(setup_admin, monkeypatch, tmp_path):
    state = setup_admin
    marker = tmp_path / "pycab-update-request"
    marker.write_text("update\n")
    monkeypatch.setattr(module, "request_flatpak_update", lambda: marker)
    state.runtime.request_local_restart.side_effect = OSError("restart failed")
    state.admin._dispatch(Sync.UPDATE, False)
    assert not marker.exists()
    assert state.admin.status == "restart failed"


def test_local_update_does_not_dispatch_before_availability_is_known(setup_admin, monkeypatch):
    thread = Mock()
    marker = Mock()
    monkeypatch.setattr(module, "Thread", thread)
    monkeypatch.setattr(module, "request_flatpak_update", marker)
    setup_admin.admin.run("UPDATE", False)
    thread.assert_not_called()
    marker.assert_not_called()
    setup_admin.runtime.request_local_restart.assert_not_called()


# Fleet updates are allowed even if this node does not need a replacement.
# noinspection PyProtectedMember
def test_fleet_update_reconnects_a_current_flatpak_without_an_update_marker(setup_admin, monkeypatch):
    state = setup_admin
    state.check.return_value = FlatpakUpdate("v2.17.6", "v2.17.6", "https://example.test/release")
    marker = Mock()
    monkeypatch.setattr(module, "request_flatpak_update", marker)
    state.admin._dispatch(Sync.UPDATE, True)
    state.runtime.broadcast_update_to_other_nodes.assert_called_once_with()
    state.runtime.request_local_restart.assert_called_once_with()
    marker.assert_not_called()
