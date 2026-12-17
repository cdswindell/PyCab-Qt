#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Ordered row-size admission and confirmation without a graphics clock."""

from dataclasses import dataclass
from weakref import ref
from threading import get_ident

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QObject, QSettings
from shiboken6 import isValid

from pytrain_ui.qt import row_size_guard as module
from pytrain_ui.qt.row_height_preferences import RowHeightPreferences

# Intentionally drive the private primitive receipts without a graphics backend.
# noinspection PyProtectedMember
from pytrain_ui.qt.row_size_guard import _Frames, _Host


@dataclass
class Window:
    updates: int = 0

    def update(self):
        self.updates += 1


@pytest.fixture
def staged_rows(tmp_path, monkeypatch):
    application = QCoreApplication.instance() or QCoreApplication([])
    preferences = RowHeightPreferences(QSettings(str(tmp_path / "rows.ini"), QSettings.Format.IniFormat), application)
    preferences.setPreferredSize("large")
    preferences.prepare_runtime(application)
    preferences.start_runtime([])
    # These tests drive the private admission sequence with plain host/paint
    # receipts; native tests separately exercise real windows and event delivery.
    # noinspection PyProtectedMember
    guard = preferences._guard
    windows = [Window(), Window()]
    hosts = {index: _Host(ref(window)) for index, window in enumerate(windows)}
    monkeypatch.setattr(guard, "_visible_hosts", lambda: hosts.copy())
    monkeypatch.setattr(guard, "_window", lambda key, host: host.window())
    try:
        yield preferences, guard, hosts, windows
    finally:
        preferences.close()
        preferences.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert not isValid(preferences), "The fixture must retire its actual Qt graph on the GUI thread"


def painted(host):
    host.frames.synchronized()
    host.frames.swapped()


# The tests below inspect the private state machine to distinguish admission from
# actual application and subsequent confirmation, rather than waiting on values.
# noinspection PyProtectedMember
class TestRowSizeStages:
    def test_receiver_return_precedes_a_new_frame_quorum(self, staged_rows):
        preferences, guard, hosts, windows = staged_rows
        guard._tokens.add(71)
        preferences.setPreferredSize("small")
        guard._advance()
        for host in hosts.values():
            painted(host)
        guard._advance()
        assert preferences.pending and preferences.preferredSize == "large"
        assert all(window.updates == 0 for window in windows)
        guard._retire(71)
        guard._advance()
        assert all(window.updates == 1 for window in windows)
        assert preferences.preferredSize == "large", "Frames before return cannot acknowledge the new quorum"
        painted(hosts[0])
        guard._advance()
        assert preferences.preferredSize == "large", "A second window must acknowledge its own frame"
        painted(hosts[1])
        guard._advance()
        assert preferences.preferredSize == "small" and preferences.pending
        assert all(window.updates == 2 for window in windows)
        guard._advance()
        assert preferences.pending, "The pre-apply frames cannot confirm post-apply layout"
        painted(hosts[0])
        guard._advance()
        assert preferences.pending
        painted(hosts[1])
        guard._advance()
        assert not preferences.pending and preferences.changeStatus == ""

    def test_latest_intent_excludes_the_previous_frame_generation(self, staged_rows):
        preferences, guard, hosts, _windows = staged_rows
        preferences.setPreferredSize("small")
        guard._advance()
        for host in hosts.values():
            painted(host)
        preferences.setPreferredSize("large")
        preferences.setPreferredSize("small")
        guard._advance()
        guard._advance()
        assert preferences.preferredSize == "large" and preferences.pending
        for host in hosts.values():
            painted(host)
        guard._advance()
        assert preferences.preferredSize == "small"

    def test_reentrant_request_waits_for_the_committed_change_confirmation(self, staged_rows):
        preferences, guard, hosts, _windows = staged_rows
        changes = []

        def changed():
            changes.append(preferences.preferredSize)
            if preferences.preferredSize == "small":
                assert guard._phase == "after" and not guard._quorum
                preferences.setPreferredSize("large")
                guard._advance()
                assert not guard._quorum, "Nested callbacks cannot prematurely confirm application"

        preferences.changed.connect(changed)
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        preferences.setPreferredSize("small")
        guard._advance()
        for host in hosts.values():
            painted(host)
        guard._advance()
        assert changes == ["small"] and preferences.pending
        for host in hosts.values():
            painted(host)
        guard._advance()
        assert preferences.preferredSize == "small" and guard._phase == "before"
        guard._advance()
        for host in hosts.values():
            painted(host)
        guard._advance()
        assert changes == ["small", "large"] and preferences.pending
        for host in hosts.values():
            painted(host)
        guard._advance()
        assert not preferences.pending

    @pytest.mark.parametrize("after_commit", [False, True])
    def test_timeout_distinguishes_unapplied_and_applied_preferences(self, staged_rows, after_commit):
        preferences, guard, hosts, _windows = staged_rows
        preferences.setPreferredSize("small")
        guard._advance()
        if after_commit:
            for host in hosts.values():
                painted(host)
            guard._advance()
        guard._timeout()
        assert not preferences.pending
        assert preferences.preferredSize == ("small" if after_commit else "large")
        assert ("applied, but layout was not confirmed" if after_commit else "unchanged") in preferences.changeStatus
        restored = RowHeightPreferences(preferences._settings)
        assert restored.preferredSize == preferences.preferredSize
        restored.deleteLater()

    def test_empty_runtime_is_not_a_synchronous_bootstrap_bypass(self, staged_rows):
        preferences, _guard, hosts, _windows = staged_rows
        hosts.clear()
        preferences.setPreferredSize("small")
        assert preferences.preferredSize == "large" and not preferences.pending
        assert "not visible" in preferences.changeStatus

    def test_no_input_is_applied_after_close(self, staged_rows):
        preferences, guard, hosts, _windows = staged_rows
        preferences.setPreferredSize("small")
        preferences.close()
        for host in hosts.values():
            painted(host)
        guard._advance()
        preferences.setPreferredSize("small")
        assert not preferences.pending and preferences.preferredSize == "large"


def test_frame_receipt_excludes_a_previously_synchronized_frame():
    frames = _Frames()
    frames.synchronized()
    generation = frames.commit()
    frames.swapped()
    assert not frames.complete(generation)
    painted(_Host(lambda: None, frames))
    assert frames.complete(generation)


# Inspecting the bounded private bookkeeping is essential here: a final value
# alone would miss the originally introduced 157,000-object startup backlog.
# noinspection PyProtectedMember
def test_runtime_observer_is_bounded_and_close_retires_plain_tokens_on_gui_thread(staged_rows):
    preferences, guard, _hosts, _windows = staged_rows
    receiver = QObject(preferences)
    for _index in range(guard.MAX_RETURN_TOKENS * 2):
        QCoreApplication.sendEvent(receiver, QEvent(QEvent.Type.User))
    assert guard._saturated
    assert len(guard._tokens) == len(guard._owned_tokens) == guard.MAX_RETURN_TOKENS
    preferences.setPreferredSize("small")
    assert not preferences.pending and preferences.preferredSize == "large"
    assert "busy" in preferences.changeStatus
    retired, tokens = [], list(guard._owned_tokens.values())
    gui_thread = get_ident()
    for token in tokens:
        token.destroyed.connect(lambda: retired.append(get_ident()))
    preferences.close()
    assert not guard._tokens and not guard._owned_tokens
    assert all(not isValid(token) for token in tokens)
    assert retired == [gui_thread] * guard.MAX_RETURN_TOKENS
    assert not guard._filter_installed


# noinspection PyProtectedMember
def test_explicit_construction_phase_does_not_observe_or_apply_runtime_requests(tmp_path):
    application = QCoreApplication.instance() or QCoreApplication([])
    preferences = RowHeightPreferences(
        QSettings(str(tmp_path / "construction.ini"), QSettings.Format.IniFormat), application
    )
    preferences.setPreferredSize("large")
    preferences.prepare_runtime(application)
    guard = preferences._guard
    try:
        for _index in range(guard.MAX_RETURN_TOKENS * 2):
            QCoreApplication.sendEvent(preferences, QEvent(QEvent.Type.User))
        assert guard._sequence == 0 and not guard._tokens and not guard._filter_installed
        preferences.setPreferredSize("small")
        assert preferences.preferredSize == "large" and "still starting" in preferences.changeStatus
    finally:
        preferences.close()
        preferences.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.mark.parametrize("listener_action", ["latest", "close", "retire-owner", "none"])
# Simulate only the registration notification; actual windows/destruction and
# GUI input are independently covered by the native matrix.
# noinspection PyProtectedMember
def test_registration_notifications_cannot_restore_an_older_intent(staged_rows, monkeypatch, listener_action):
    preferences, guard, hosts, windows = staged_rows
    retired_owner = []
    actual_validity = module.isValid
    actual_pointer = module.getCppPointer
    monkeypatch.setattr(module, "QQuickWindow", Window)
    monkeypatch.setattr(
        module,
        "isValid",
        lambda item: not (retired_owner and item is windows[1]) if isinstance(item, Window) else actual_validity(item),
    )
    keys = {id(window): key for key, window in enumerate(windows)}
    monkeypatch.setattr(
        module, "getCppPointer", lambda item: (keys[id(item)],) if isinstance(item, Window) else actual_pointer(item)
    )
    called = []

    def registered(_window):
        guard._fail("a new window opened")

    def notified():
        if "a new window opened" in preferences.changeStatus and not called:
            called.append(True)
            if listener_action == "latest":
                preferences.setPreferredSize("large")
            elif listener_action == "close":
                preferences.close()
            elif listener_action == "retire-owner":
                retired_owner.append(True)

    monkeypatch.setattr(guard, "register", registered)
    guard.stateChanged.connect(notified)
    preferences.setPreferredSize("small")
    guard.request("small", windows[1], require_owner=True)
    if listener_action == "none":
        assert preferences.pending and preferences.changeStatus == ""
        assert guard._owner == 1 and guard._participants == set(hosts)
    else:
        assert not preferences.pending and preferences.preferredSize == "large"
        assert guard._closed is (listener_action == "close")


@pytest.mark.parametrize(
    ("phase", "advancing", "ignored"),
    [("after", True, True), ("after", False, False), ("before", True, False), ("", False, False)],
)
# Private phase receipts distinguish the guarded synchronous commit from an
# arbitrary application notification; only the former can omit this metadata.
# noinspection PyProtectedMember
def test_only_guard_owned_commit_metadata_avoids_return_token_allocation(staged_rows, phase, advancing, ignored):
    preferences, guard, _hosts, _windows = staged_rows
    guard._phase, guard._advancing = phase, advancing
    before = guard._sequence
    try:
        assert guard.eventFilter(preferences, QEvent(QEvent.Type.DynamicPropertyChange)) is False
        assert guard._sequence == before + (0 if ignored else 1)
    finally:
        guard._advancing = False


@pytest.mark.parametrize("kind", [QEvent.Type.MetaCall, QEvent.Type.Timer, QEvent.Type.User])
# noinspection PyProtectedMember
def test_input_dispatch_receipts_are_retained_even_during_own_commit(staged_rows, kind):
    preferences, guard, _hosts, _windows = staged_rows
    guard._phase, guard._advancing = "after", True
    before = guard._sequence
    try:
        assert guard.eventFilter(preferences, QEvent(kind)) is False
        assert guard._sequence == before + 1
    finally:
        guard._advancing = False


# A QML-owned native window can outlive a borrowed Python wrapper. Resolve it
# through the real application instance, without retaining that host in Python.
# noinspection PyProtectedMember
def test_borrowed_host_wrapper_uses_actual_application_registry(staged_rows, monkeypatch):
    preferences, guard, _hosts, _windows = staged_rows
    original = Window()
    host = _Host(ref(original))
    del original
    assert host.window() is None
    current = Window()
    current_ref = ref(current)
    actual_validity = module.isValid
    actual_pointer = module.getCppPointer
    monkeypatch.setattr(module, "isValid", lambda item: True if isinstance(item, Window) else actual_validity(item))
    monkeypatch.setattr(
        module, "getCppPointer", lambda item: (51,) if isinstance(item, Window) else actual_pointer(item)
    )
    application = preferences.parent()
    monkeypatch.setattr(application, "allWindows", lambda: [current_ref()], raising=False)
    assert module.RowSizeGuard._window(guard, 51, host) is current
    del current
    assert current_ref() is None, "The guard must not extend the native host's wrapper lifetime"
    monkeypatch.setattr(application, "allWindows", None)
    assert module.RowSizeGuard._window(guard, 51, host) is None


# A new outer dispatch can begin after the original intent's callbacks returned.
# Its witness must still prevent applying inside its nested event processing.
# noinspection PyProtectedMember
def test_later_active_dispatch_is_not_hidden_by_the_original_request_snapshot(staged_rows):
    preferences, guard, hosts, _windows = staged_rows
    preferences.setPreferredSize("small")
    guard._advance()
    for host in hosts.values():
        painted(host)
    guard._tokens.add(991)
    guard._advance()
    assert preferences.preferredSize == "large", "A newer active GUI dispatch still owns its return boundary"
    guard._retire(991)
    guard._advance()
    assert preferences.preferredSize == "small" and preferences.pending
