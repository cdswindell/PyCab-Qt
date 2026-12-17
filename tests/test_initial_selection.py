#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Explicit startup choices select only existing records in the requested scope."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt.initial_selection import resolve_initial_selection


@pytest.mark.parametrize("scope_name", ["route", "accessory", "switch"])
def test_non_engine_scopes_open_their_roster_without_looking_up_an_engine(scope_name):
    with patch("pytrain_ui.qt.initial_selection.ComponentStateStore.get_state") as lookup:
        result = resolve_initial_selection(scope_name, 37)
    lookup.assert_not_called()
    assert result.workspace_scope == scope_name.upper()
    assert result.tmcc_id == 0


@pytest.mark.parametrize("scope_name,scope", [("engine", CommandScope.ENGINE), ("train", CommandScope.TRAIN)])
@pytest.mark.parametrize("record", [None, SimpleNamespace(is_deleted=True), SimpleNamespace(is_deleted=False)])
def test_only_a_live_record_in_the_selected_scope_opens_directly(scope_name, scope, record):
    with patch("pytrain_ui.qt.initial_selection.ComponentStateStore.get_state", return_value=record) as lookup:
        result = resolve_initial_selection(scope_name, 37)
    lookup.assert_called_once_with(scope, 37, create=False)
    valid = record is not None and not record.is_deleted
    assert result.tmcc_id == (37 if valid else 0)
    assert result.show_catalog is not valid
    assert result.workspace_scope == scope.name


@pytest.mark.parametrize("address", [None, 0, -1, 10000])
def test_blank_or_out_of_range_addresses_open_the_roster_without_creating_records(address):
    with patch("pytrain_ui.qt.initial_selection.ComponentStateStore.get_state") as lookup:
        result = resolve_initial_selection("engine", address)
    lookup.assert_not_called()
    assert result.tmcc_id == 0
    assert result.show_catalog


@pytest.mark.parametrize("scope_name,scope", [("engine", CommandScope.ENGINE), ("train", CommandScope.TRAIN)])
def test_remembered_startup_uses_the_selected_scope_instead_of_a_configured_id(scope_name, scope):
    with (
        patch("pytrain_ui.qt.session.restore_cab_target", return_value=41) as restore,
        patch(
            "pytrain_ui.qt.initial_selection.ComponentStateStore.get_state",
            return_value=SimpleNamespace(is_deleted=False),
        ),
    ):
        result = resolve_initial_selection(scope_name, 37, "remember")
    restore.assert_called_once_with(scope)
    assert result.tmcc_id == 41
    assert not result.show_catalog


def test_roster_startup_ignores_an_existing_explicit_id():
    with patch("pytrain_ui.qt.initial_selection.ComponentStateStore.get_state") as lookup:
        result = resolve_initial_selection("engine", 37, "roster")
    lookup.assert_not_called()
    assert result.show_catalog
    assert result.tmcc_id == 0


def test_missing_remembered_target_opens_the_roster_even_if_a_draft_id_was_supplied():
    with patch("pytrain_ui.qt.session.restore_cab_target", return_value=None):
        result = resolve_initial_selection("train", 37, "remember")
    assert result.show_catalog
    assert result.tmcc_id == 0
