#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Counter-controls for current complete row data and actual QObject retirement."""

import json
from unittest.mock import Mock
from typing import Any

import pytest
from PySide6.QtCore import QCoreApplication, QObject
from shiboken6 import delete

from tests.ui import native_view_timing as module
from tests.ui.test_native_accessory_timing import Signal


@pytest.fixture
def application():
    return QCoreApplication.instance() or QCoreApplication([])


def payload() -> dict[str, Any]:
    rows = [{"key": "first", "value": 3}, {"key": "second", "value": 4}]
    return {"sourceCurrent": True, "active": 0, "controllerRows": rows, "rows": rows, "model": rows}


@pytest.mark.parametrize("changed", ["source", "active", "old-row", "old-model", "missing", "duplicate", "bool-active"])
def test_current_roster_admission_rejects_stale_or_incomplete_projection(changed: str):
    state = payload()
    if changed == "source":
        state["sourceCurrent"] = False
    elif changed == "active":
        state["active"] = 1
    elif changed == "bool-active":
        state["active"] = False
    elif changed == "old-row":
        state["rows"] = state["model"] = [{"key": "first", "value": 99}, state["rows"][1]]
    elif changed == "old-model":
        state["model"] = list(reversed(state["model"]))
    elif changed == "missing":
        state["rows"] = state["model"] = state["rows"][:1]
    else:
        state["controllerRows"] = [state["rows"][0], state["rows"][0]]
    assert not module.roster_binding(json.dumps(state))


def test_complete_projection_allows_view_sort_but_not_changed_model_order():
    state = payload()
    state["rows"] = state["model"] = list(reversed(state["rows"]))
    assert module.roster_binding(json.dumps(state))


def test_actual_owner_destroyed_receipt_admits_only_real_retirement(application):
    assert application is QCoreApplication.instance()
    owner = QObject()
    module.retire_owner(owner, lambda: delete(owner))


def test_noop_removal_cannot_be_accepted(monkeypatch):
    owner = QObject()

    def observe(predicate, _message):
        assert predicate(), "held actual retirement"

    monkeypatch.setattr(module, "wait_until", observe)
    try:
        with pytest.raises(AssertionError, match="held actual retirement"):
            module.retire_owner(owner, lambda: None)
    finally:
        delete(owner)


@pytest.mark.parametrize("primary", [ValueError("body"), KeyboardInterrupt(), SystemExit(2)])
@pytest.mark.parametrize("cleanup", [ValueError("disconnect"), KeyboardInterrupt(), SystemExit(3)])
def test_retirement_cleanup_preserves_exact_cancellation_precedence(monkeypatch, primary, cleanup):
    import shiboken6
    from types import SimpleNamespace

    signal = Signal()
    signal.disconnect_failure = cleanup
    owner = SimpleNamespace(destroyed=signal)
    monkeypatch.setattr(shiboken6, "isValid", lambda _owner: True)
    expected = (
        primary if isinstance(primary, (KeyboardInterrupt, SystemExit)) or isinstance(cleanup, Exception) else cleanup
    )
    with pytest.raises(type(expected)) as caught:
        module.retire_owner(owner, Mock(side_effect=primary))
    assert caught.value is expected and signal.callbacks == []
