#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Actual scope pointer callers keep queued holds outside press/release delivery."""

import ast
from types import SimpleNamespace
from typing import Any, cast

# pytest is declared in tests/requirements.txt rather than runtime dependencies.
# noinspection PyPackageRequirements
import pytest

from tests.ui.native_deck_support import run_native_program
from tests.ui.test_qt_deck import SCOPE_NAVIGATION_CHILD


def scope_pointer_calls(touch, *, pump=False):
    tree = ast.parse(SCOPE_NAVIGATION_CHILD)
    functions = [
        node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name in ("press", "release")
    ]
    assert len(functions) == 2
    ledger = []
    state = SimpleNamespace(delivered=False)
    window, touch_device, point, mapped = object(), object(), object(), object()

    def arm():
        ledger.append("queue-turn-receipt")

        def untouched():
            ledger.append("check-turn-receipt")
            return not state.delivered

        return untouched

    def position(selected):
        assert selected is point
        ledger.append("map-point")
        return mapped

    def pointer(selected_window, selected_point, kind, *, device):
        assert selected_window is window and selected_point is mapped
        ledger.append(("actual-pointer-delivery", kind, device))
        if pump:
            # Model the queued hold admitted by QtTest's original event-loop pump.
            state.delivered = True

    namespace: dict[str, Any] = dict(
        unprocessed_turn=arm,
        pointer_event=pointer,
        QPointF=position,
        window=window,
        touch=touch_device,
        use_touch=touch,
    )
    exec(
        compile(
            ast.Module(body=cast(list[ast.stmt], functions), type_ignores=[]), "<actual scope pointer callers>", "exec"
        ),
        namespace,
    )
    return namespace, point, touch_device, ledger


@pytest.mark.parametrize("touch", [False, True])
@pytest.mark.parametrize("kind", ["press", "release"])
def test_actual_scope_pointer_delivery_keeps_the_selected_queued_hold_pending(touch, kind):
    namespace, point, device, ledger = scope_pointer_calls(touch)
    namespace[kind](point)
    assert ledger == [
        "queue-turn-receipt",
        "map-point",
        ("actual-pointer-delivery", kind, device if touch else None),
        "check-turn-receipt",
    ]


@pytest.mark.parametrize("touch", [False, True])
@pytest.mark.parametrize("kind", ["press", "release"])
def test_actual_scope_pointer_caller_rejects_a_transport_that_dispatches_the_queued_hold(touch, kind):
    namespace, point, device, ledger = scope_pointer_calls(touch, pump=True)
    with pytest.raises(AssertionError, match="must not process a queued event turn"):
        namespace[kind](point)
    assert ledger == [
        "queue-turn-receipt",
        "map-point",
        ("actual-pointer-delivery", kind, device if touch else None),
        "check-turn-receipt",
    ]


# The embedded callback preserves the real Qt timer and scope/hold API names.
# noinspection SpellCheckingInspection
@pytest.mark.qt_gui
def test_queued_scope_hold_cannot_run_between_touch_press_and_its_release():
    anchor = """                        previous = pane.evaluate('window.activeScope')
                        press(point)"""
    queued_hold = """                        previous = pane.evaluate('window.activeScope')
                        if use_touch and profile == "pi" and scope == "SWITCH":
                            def queued_hold(control=key):
                                down = control.property("pressed")
                                print("QUEUED_SCOPE_HOLD", down, flush=True)
                                if down:
                                    fire_scope_hold(control)
                            QTimer.singleShot(0, queued_hold)
                        press(point)"""
    assert SCOPE_NAVIGATION_CHILD.count(anchor) == 1
    program = SCOPE_NAVIGATION_CHILD.replace(anchor, queued_hold, 1)
    result = run_native_program(program, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.count("QUEUED_SCOPE_HOLD False") == 1
    assert "QUEUED_SCOPE_HOLD True" not in result.stdout
