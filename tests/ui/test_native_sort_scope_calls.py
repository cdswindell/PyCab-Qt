#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""The actual sibling call sites inject graphics and require each bar's exact key."""

import ast
from types import SimpleNamespace

import pytest

from tests.ui.native_sort_activation import click_native_sort_and_wait
from tests.ui.test_native_sort_activation import make_graphics
from tests.ui.test_qt_deck import DECK_CHILD


@pytest.mark.parametrize("scope,key", [("SWITCH", "roadName"), ("ROUTE", "roadName"), ("ACCESSORY", "NAME")])
@pytest.mark.parametrize("selected_first", [False, True])
def test_actual_sibling_name_call_orders_mocked_display_input_and_current_response(scope, key, selected_first):
    calls = sorted(
        (
            node
            for node in ast.walk(ast.parse(DECK_CHILD))
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "click_native_sort_and_wait"
        ),
        key=lambda node: node.lineno,
    )
    assert len(calls) == 2
    graphics = make_graphics()
    pane = SimpleNamespace(scope=scope)

    def wait(predicate, _message):
        graphics.events.append("completion-wait")
        assert not predicate()
        # A caption or another scope's key is not the current activation receipt.
        graphics.bar.selected.emit("name")
        graphics.button.clicked.emit()
        assert not predicate()
        signals = [lambda: graphics.bar.selected.emit(key), graphics.button.clicked.emit]
        if not selected_first:
            signals.reverse()
        signals[0]()
        if selected_first:
            # Earlier clicked cannot replace the missing correct selected key;
            # after the correct selected event, both required facts are present.
            assert predicate()
        signals[1]()
        assert predicate()

    namespace = dict(
        click_native_sort_and_wait=click_native_sort_and_wait,
        window=object(),
        pane=pane,
        name_sort=graphics.button,
        sort_controls=graphics.bar,
        ready_sort_target=graphics.ready,
        click_control=graphics.click,
        wait_until=wait,
        QObject=SimpleNamespace(disconnect=graphics.disconnect),
        scope=scope,
    )
    expression = ast.Expression(body=calls[1])
    exec(compile(expression, "<actual sibling Name input call>", "eval"), namespace)
    assert graphics.events == ["ready", "native-click", "completion-wait", *(["disconnected"] * 3)]
    assert not graphics.button.clicked.callbacks and not graphics.bar.selected.callbacks
