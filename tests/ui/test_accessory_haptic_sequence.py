#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Publication/display sequencing is tested without making any display calls."""

from unittest.mock import Mock

import pytest

from tests.ui.accessory_haptic_sequence import accessory_haptic_sequence


def seams():
    ledger = Mock()
    version = ("right", "acc:12", "current-content")
    target = object()
    ledger.publication.return_value = version
    ledger.acknowledge_pane.return_value = version
    ledger.display_target.return_value = target
    ledger.subscribe_response.return_value = ledger.disconnect
    ledger.response.return_value = True
    return ledger, version, target


def run(ledger):
    return accessory_haptic_sequence(
        **{
            name: getattr(ledger, name)
            for name in ("publication", "acknowledge_pane", "display_target", "subscribe_response", "click", "response")
        }
    )


def test_exact_graphics_and_input_call_order_with_current_publication():
    ledger, version, target = seams()
    assert run(ledger) is target
    assert [(call[0], call[1]) for call in ledger.mock_calls] == [
        ("publication", ()),
        ("acknowledge_pane", (version,)),
        ("display_target", (version,)),
        ("subscribe_response", (version,)),
        ("click", (target,)),
        ("response", (version,)),
        ("disconnect", ()),
    ]


@pytest.mark.parametrize("held", ["publication", "acknowledge_pane", "display_target", "click", "response"])
def test_held_phase_never_calls_a_later_display_or_input_phase(held):
    ledger, _version, _target = seams()
    blocked = RuntimeError("held " + held)
    getattr(ledger, held).side_effect = blocked
    with pytest.raises(RuntimeError) as caught:
        run(ledger)
    assert caught.value is blocked
    names = [call[0] for call in ledger.mock_calls]
    order = ["publication", "acknowledge_pane", "display_target", "subscribe_response", "click", "response"]
    assert names == order[: order.index(held) + 1] + (["disconnect"] if held in ("click", "response") else [])


@pytest.mark.parametrize("version", [("left", "acc:12", "current-content"), ("right", "acc:12", "old-content"), None])
def test_wrong_pane_or_stale_publication_cannot_admit_display(version):
    ledger, _version, _target = seams()
    ledger.acknowledge_pane.return_value = version
    with pytest.raises(AssertionError, match="exact accessory publication"):
        run(ledger)
    ledger.display_target.assert_not_called()
    ledger.click.assert_not_called()


def test_absent_delegate_cannot_admit_input():
    ledger, _version, _target = seams()
    ledger.display_target.return_value = None
    with pytest.raises(AssertionError, match="display target"):
        run(ledger)
    ledger.subscribe_response.assert_not_called()
    ledger.click.assert_not_called()


def test_noop_input_cannot_acknowledge_previous_response():
    ledger, _version, _target = seams()
    ledger.response.return_value = False
    with pytest.raises(AssertionError, match="current response"):
        run(ledger)
    ledger.click.assert_called_once()
    ledger.disconnect.assert_called_once()


@pytest.mark.parametrize("held", ["publication", "acknowledge_pane", "display_target", "click", "response"])
def test_controlled_release_advances_only_after_the_held_phase_returns(held):
    ledger, _version, _target = seams()
    method = getattr(ledger, held)
    result = method.return_value
    released = []

    def hold_then_release(*_args):
        names = [call[0] for call in ledger.mock_calls]
        order = ["publication", "acknowledge_pane", "display_target", "subscribe_response", "click", "response"]
        assert names == order[: order.index(held) + 1]
        released.append(held)
        return result

    method.side_effect = hold_then_release
    run(ledger)
    assert released == [held]
    ledger.disconnect.assert_called_once()


def test_response_requires_current_input_pane_version_and_key():
    from tests.ui.accessory_haptic_sequence import AccessoryResponseReceipt

    receipt = AccessoryResponseReceipt("right", "v2", "acc:12")
    receipt.observe("right", "v2", "acc:12")
    assert not receipt.complete  # The prior invocation cannot satisfy current input.
    receipt.begin_input()
    for pane, version, key in [("left", "v2", "acc:12"), ("right", "v1", "acc:12"), ("right", "v2", "acc:13")]:
        receipt.observe(pane, version, key)
        assert not receipt.complete
    receipt.observe("right", "v2", "acc:12")
    assert receipt.complete
    receipt.observe("right", "v2", "acc:12")
    assert not receipt.complete  # Duplicate response must not hide double activation.


def test_disconnect_false_cannot_report_sequence_success():
    ledger, _version, _target = seams()
    ledger.disconnect.return_value = False
    with pytest.raises(AssertionError, match="must disconnect"):
        run(ledger)


@pytest.mark.parametrize("error", [RuntimeError("input failed"), KeyboardInterrupt()])
def test_cleanup_failure_preserves_the_original_input_failure_or_cancellation(error):
    ledger, _version, _target = seams()
    ledger.click.side_effect = error
    ledger.disconnect.side_effect = RuntimeError("disconnect failed")
    with pytest.raises(type(error)) as caught:
        run(ledger)
    assert caught.value is error
    ledger.disconnect.assert_called_once()


@pytest.mark.parametrize("old_content", [True, False])
def test_actual_native_display_wrapper_rejects_same_key_with_old_bound_content(old_content):
    import ast
    import json
    from types import SimpleNamespace
    from tests.ui.test_qt_haptic_buttons import ROSTER_HAPTIC_CHILD

    pane = SimpleNamespace(workspace=object())
    current = {"key": "acc:12", "label": "current"}
    bound = dict(current, label="prior") if old_content else current
    version = id(pane.workspace), json.dumps(current, sort_keys=True)
    row = SimpleNamespace(objectName=lambda: "accessoryRosterRow-acc:12", property=lambda _name: bound)
    function = next(
        node
        for node in ast.walk(ast.parse(ROSTER_HAPTIC_CHILD))
        if isinstance(node, ast.FunctionDef) and node.name == "display_target"
    )
    namespace = dict(
        current_accessory_row=lambda: row,
        expected_key="acc:12",
        pane=pane,
        json=json,
        published_version=lambda: version,
        displayed_version=lambda: version,
    )
    exec(compile(ast.Module(body=[function], type_ignores=[]), "<actual native display wrapper>", "exec"), namespace)
    if old_content:
        with pytest.raises(AssertionError, match="bind the current published row"):
            namespace["display_target"](version)
    else:
        assert namespace["display_target"](version) is row
