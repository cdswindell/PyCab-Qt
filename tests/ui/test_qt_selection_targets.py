#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Operating requests select their real target without treating feedback as input."""

from unittest.mock import Mock

import pytest

from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt import ops_controller as ops_module
from pytrain_ui.qt.ops_controller import OpsController
from tests.ui.test_qt_accessory_commands import add_descriptor, controller as controller
from tests.ui.test_qt_configured_launch import catalog as launch_catalog
from tests.ui.test_qt_record_transactions import records as records


@pytest.mark.parametrize("action", ["THRU", "OUT", "toggle", "route"])
def test_operations_publish_selection_before_dispatch_and_preserve_it_on_refresh(records, monkeypatch, action):
    _app, states = records
    scope = CommandScope.ROUTE if action == "route" else CommandScope.SWITCH
    for address in (8, 9):
        states[scope][address].initialize(scope, address)
    monkeypatch.setitem(vars(ops_module), "occupants", lambda **_kwargs: [])
    sender = Mock()
    operations = OpsController(scope, request_sender=sender)
    seen = []
    operations.changed.connect(lambda: seen.append(operations.selectedId))
    sender.side_effect = lambda request: seen.append((operations.selectedId, request.address))
    try:
        operations.select(8)
        seen.clear()
        if action == "route":
            operations.fireRoute(9)
        elif action == "toggle":
            operations.toggleSwitch(9)
        else:
            operations.operateSwitch(9, action)
        assert seen == [9, (9, 9)]
        operations.reload()
        operations.select(9)
        assert seen == [9, (9, 9)]
        assert operations.selectedId == 9
        operations.operateSwitch(98, "THRU")
        operations.fireRoute(98)
        assert operations.selectedId == 9
        assert sender.call_count == 1
    finally:
        operations.close()


@pytest.mark.parametrize(
    ("kind", "scope"),
    [("TMCC", "ACC"), ("ASC2", "ACC"), ("BPC2", "ACC"), ("AMC2", "ACC"), ("SENSOR", "IRDA")],
)
def test_accessory_selection_resolves_catalog_identity_without_loading_controls(controller, monkeypatch, kind, scope):
    key = add_descriptor(controller, monkeypatch, kind)
    load = Mock(side_effect=AssertionError("Selecting a row must not load its operating controls"))
    monkeypatch.setattr(controller, "operatingView", load)
    assert controller.selectionTarget(key) == {"scope": scope, "tmccId": 24}
    assert controller.selectionTarget("retired") == {}
    load.assert_not_called()


def test_configured_selection_preserves_the_registry_command_scope(launch_catalog):
    controller, _sender, _dispatcher, _entries = launch_catalog
    assert controller.selectionTarget("configured:East") == {"scope": "ENGINE", "tmccId": 39}
    assert controller.selectionTarget("configured:West") == {"scope": "ENGINE", "tmccId": 40}
