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
