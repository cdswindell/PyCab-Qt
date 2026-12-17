#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Counter-controls for selected Deck timer and hold producer delivery."""

from unittest.mock import Mock

import pytest

from tests.ui.native_deck_timing import fire_single_shot, fire_scope_hold


@pytest.mark.parametrize("repeat,running", [(True, True), (False, False)])
def test_unarmed_or_repeating_timer_cannot_supply_one_shot_receipt(monkeypatch, repeat, running):
    from PySide6.QtCore import QMetaObject

    invoke = Mock()
    monkeypatch.setattr(QMetaObject, "invokeMethod", invoke)
    timer = Mock()
    timer.property.side_effect = lambda key: {"repeat": repeat, "running": running}[key]
    with pytest.raises(AssertionError):
        fire_single_shot(timer)
    invoke.assert_not_called()


@pytest.mark.parametrize("stops", [False, True])
def test_one_shot_stops_before_actual_callback_and_rejects_noop_stop(monkeypatch, stops):
    from PySide6.QtCore import QMetaObject

    state = {"repeat": False, "running": True}
    timer = Mock()
    timer.property.side_effect = state.__getitem__

    def stop(name, value):
        if stops:
            state[name] = value
        return True

    timer.setProperty.side_effect = stop
    observed = []
    invoke = Mock(side_effect=lambda *_args: observed.append(state["running"]) or True)
    monkeypatch.setattr(QMetaObject, "invokeMethod", invoke)
    if stops:
        fire_single_shot(timer)
        assert observed == [False]
    else:
        with pytest.raises(AssertionError):
            fire_single_shot(timer)
        invoke.assert_not_called()


@pytest.mark.parametrize(
    "pressed,canceled,owners", [(False, False, 1), (True, True, 1), (True, False, 0), (True, False, 2)]
)
def test_hold_cannot_be_forged_without_exact_current_active_pointer(monkeypatch, pressed, canceled, owners):
    from PySide6.QtCore import QMetaObject
    from tests.ui import native_accessory_timing

    control = Mock()
    control.property.side_effect = lambda name: {"pressed": pressed, "interactionCanceled": canceled}[name]
    handler = Mock()
    handler.metaObject.return_value.indexOfSignal.return_value = 0
    handler.property.return_value = True
    monkeypatch.setattr(native_accessory_timing, "objects", lambda _control: [handler] * owners)
    invoke = Mock()
    monkeypatch.setattr(QMetaObject, "invokeMethod", invoke)
    with pytest.raises(AssertionError):
        fire_scope_hold(control)
    invoke.assert_not_called()


def test_selected_hold_requires_original_policy_and_actual_post_callback_state(monkeypatch):
    from PySide6.QtCore import QMetaObject
    from tests.ui import native_accessory_timing

    state = {"pressed": True, "interactionCanceled": False, "holdTriggered": False}
    control = Mock()
    control.property.side_effect = state.__getitem__
    handler = Mock()
    handler.metaObject.return_value.indexOfSignal.return_value = 0
    handler.property.side_effect = lambda name: {"pressed": True, "longPressThreshold": 0.45}[name]
    monkeypatch.setattr(native_accessory_timing, "objects", lambda _control: [handler])
    monkeypatch.setattr(QMetaObject, "invokeMethod", Mock(return_value=True))
    with pytest.raises(AssertionError):
        fire_scope_hold(control)

    def delivered(*_args):
        state["holdTriggered"] = True
        return True

    monkeypatch.setattr(QMetaObject, "invokeMethod", delivered)
    fire_scope_hold(control)
