#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Sort completion follows current input receipts, not a sampled model value."""

from types import SimpleNamespace

import pytest

from tests.ui.native_sort_activation import SortActivationReceipt, click_native_sort_and_wait


class Signal:
    def __init__(self):
        self.callbacks = []

    def connect(self, callback):
        self.callbacks.append(callback)
        return self, callback

    def emit(self, *args):
        for callback in list(self.callbacks):
            callback(*args)


def make_graphics():
    state = {"pressed": False}
    button = SimpleNamespace(pressedChanged=Signal(), clicked=Signal(), property=lambda key: state[key])
    bar = SimpleNamespace(selected=Signal())
    events = []

    def ready(_window, resolve):
        events.append("ready")
        # Old deliveries while readiness is processing must not acknowledge the
        # subsequently armed native invocation.
        state["pressed"] = True
        button.pressedChanged.emit()
        state["pressed"] = False
        button.pressedChanged.emit()
        bar.selected.emit("name")
        button.clicked.emit()
        return resolve(), object()

    def click(target):
        assert target is button
        events.append("native-click")
        state["pressed"] = True
        button.pressedChanged.emit()
        state["pressed"] = False
        button.pressedChanged.emit()

    def disconnect(connection):
        signal, callback = connection
        signal.callbacks.remove(callback)
        events.append("disconnected")

    return SimpleNamespace(
        button=button, bar=bar, ready=ready, click=click, disconnect=disconnect, events=events, state=state
    )


@pytest.mark.parametrize("selected_first", [False, True])
def test_native_sort_waits_for_actual_deferred_activation_in_either_slot_order(selected_first):
    graphics = make_graphics()

    def wait(predicate, _message):
        graphics.events.append("completion-wait")
        # Advancing an arbitrary graphics/test clock would not publish the
        # delayed action. The actual receipt remains absent until admitted work
        # is explicitly delivered, independently of the former 430 ms sample.
        assert not predicate()
        signals = [lambda: graphics.bar.selected.emit("name"), graphics.button.clicked.emit]
        if not selected_first:
            signals.reverse()
        signals[0]()
        assert not predicate()
        signals[1]()
        assert predicate()

    click_native_sort_and_wait(
        object(),
        "left",
        graphics.button,
        graphics.bar,
        ready=graphics.ready,
        click=graphics.click,
        wait=wait,
        disconnect=graphics.disconnect,
    )
    assert graphics.events == ["ready", "native-click", "completion-wait", *(["disconnected"] * 3)]
    assert not graphics.button.clicked.callbacks and not graphics.bar.selected.callbacks


@pytest.mark.parametrize("fault", ["no-input", "no-activation", "wrong-key", "stale-only"])
def test_model_or_unmatched_signals_cannot_complete_current_native_sort(fault):
    graphics = make_graphics()

    def click(button):
        if fault != "no-input":
            graphics.click(button)

    def wait(predicate, message):
        if fault != "stale-only":
            graphics.bar.selected.emit("road" if fault == "wrong-key" else "name")
            if fault != "no-activation":
                graphics.button.clicked.emit()
        assert not predicate()
        raise AssertionError(message)

    with pytest.raises(AssertionError, match="current native Name sort activation did not complete"):
        click_native_sort_and_wait(
            object(),
            "left",
            graphics.button,
            graphics.bar,
            ready=graphics.ready,
            click=click,
            wait=wait,
            disconnect=graphics.disconnect,
        )
    assert not graphics.button.pressedChanged.callbacks and not graphics.bar.selected.callbacks


@pytest.mark.parametrize("fault", ["wrong-pane", "wrong-button", "wrong-bar", "wrong-signal"])
def test_receipt_identity_rejects_other_panes_controls_and_signals(fault):
    receipt = SortActivationReceipt("left", "name-button", "left-bar")
    receipt.arm()
    receipt.observe("pressed", "left", "name-button", pressed=True)
    receipt.observe("pressed", "left", "name-button", pressed=False)
    receipt.observe(
        "activated",
        "right" if fault == "wrong-pane" else "left",
        "other-button" if fault == "wrong-button" else "name-button",
    )
    receipt.observe(
        "doubleClicked" if fault == "wrong-signal" else "selected",
        "left",
        "other-bar" if fault == "wrong-bar" else "left-bar",
        key="name",
    )
    assert not receipt.complete


def test_prearm_or_closed_receipts_cannot_acknowledge_another_invocation():
    old = SortActivationReceipt("left", "button", "bar")
    old.observe("pressed", "left", "button", pressed=True)
    old.observe("pressed", "left", "button", pressed=False)
    old.observe("activated", "left", "button")
    old.observe("selected", "left", "bar", key="name")
    old.arm()
    assert not old.complete
    old.close()
    current = SortActivationReceipt("left", "button", "bar")
    current.arm()
    old.observe("pressed", "left", "button", pressed=True)
    old.observe("activated", "left", "button")
    assert not old.complete and not current.complete


def test_readiness_cannot_substitute_a_different_current_sort_control():
    graphics = make_graphics()
    with pytest.raises(AssertionError, match="another pane's sort control"):
        click_native_sort_and_wait(
            object(),
            "left",
            graphics.button,
            graphics.bar,
            ready=lambda *_args: (object(), object()),
            click=graphics.click,
            wait=lambda *_args: pytest.fail("Must not wait after invalid readiness"),
            disconnect=graphics.disconnect,
        )
    assert graphics.events == ["disconnected"] * 3


@pytest.mark.parametrize("cancellation", [False, True])
@pytest.mark.parametrize("false_result", [False, True])
def test_cleanup_attempts_every_disconnect_and_preserves_original_failure(cancellation, false_result):
    graphics = make_graphics()
    attempted = []
    original = KeyboardInterrupt("cancel native sort") if cancellation else ValueError("original sort failure")

    def wait(*_args):
        raise original

    def disconnect(connection):
        attempted.append(connection)
        if len(attempted) == 1:
            if false_result:
                return False
            raise RuntimeError("deliberate observation cleanup failure")
        graphics.disconnect(connection)
        return None

    with pytest.raises(
        type(original), match="cancel native sort" if cancellation else "original sort failure"
    ) as caught:
        click_native_sort_and_wait(
            object(),
            "left",
            graphics.button,
            graphics.bar,
            ready=graphics.ready,
            click=graphics.click,
            wait=wait,
            disconnect=disconnect,
        )
    assert caught.value is original and len(attempted) == 3
    # The first observer was intentionally not disconnected. A late signal must
    # be inert after receipt closure, without dereferencing a retired control.
    graphics.bar.selected.emit("name")


def test_failed_disconnect_cannot_silently_clear_an_otherwise_complete_activation():
    graphics = make_graphics()
    attempted = []

    def wait(predicate, _message):
        graphics.bar.selected.emit("name")
        graphics.button.clicked.emit()
        assert predicate()

    def disconnect(connection):
        attempted.append(connection)
        if len(attempted) == 1:
            return False
        graphics.disconnect(connection)
        return None

    with pytest.raises(RuntimeError, match="Unable to retire native sort observations"):
        click_native_sort_and_wait(
            object(),
            "left",
            graphics.button,
            graphics.bar,
            ready=graphics.ready,
            click=graphics.click,
            wait=wait,
            disconnect=disconnect,
        )
    assert len(attempted) == 3
