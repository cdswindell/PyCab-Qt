#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Relative trough and step-key holds retain intent until real release."""

import pytest

from tests.ui.native_input_timing import INPUT_SETUP
from tests.ui.native_deck_support import DECK_RUN, DECK_SETUP, run_native_program
from tests.ui.test_qt_relative_throttles import RECORDED_SENDERS_SETUP


# Exact Qt, QML, and protocol API names are required by this native fixture.
# noinspection SpellCheckingInspection
RELATIVE_HOLD_CHILD = (
    DECK_SETUP
    + INPUT_SETUP
    + RECORDED_SENDERS_SETUP
    + r"""
from threading import Event
from PySide6.QtCore import QMetaObject, QPoint
from PySide6.QtTest import QSignalSpy
from tests.ui.native_deck_support import wait_for_native_target, wait_for_native_layout
from PySide6.QtQml import QQmlEngine
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum

store.get_state(CommandScope.ENGINE, 1).comp_data.control_type = 0

def visible_named(item, name):
    if item.objectName() == name and item.isVisible():
        return item
    for child in item.childItems():
        result = visible_named(child, name)
        if result is not None:
            return result
    return None

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            window = native_window(app, 'deck')
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            device = QTest.createTouchDevice()
            requests = []
            def send(request, **_kwargs):
                if request.command == TMCC1EngineCommandEnum.RELATIVE_SPEED:
                    requests.append(request.data)
            with patch.object(CommandReq, "send", send), deck_clock() as clock:
                for target, pane in (("left", deck.left), ("right", deck.right)):
                    pane.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = false')
                    assert pane.cab.selectAddress("ENGINE", 1) and pane.cab.isCab1
                    wait_until(lambda: pane.cab.scope == "ENGINE" and pane.cab.tmccId == 1
                               and pane.cab._pending_target is None)
                    slider, _ = wait_for_native_target(
                        window, lambda: visible_named(pane.workspace, "targetSpeedThrottle"))
                    sender = pane.cab.request_sender.__self__
                    records = admitted(sender)
                    thumb = visible_named(slider, "throttleThumb")
                    center = thumb.mapToScene(thumb.boundingRect().center()).toPoint()
                    def pointer(action, position, touch, control=None):
                        receipt = None
                        if control is not None and action in ("press", "release"):
                            if control is slider:
                                signal = control.gestureStarted if action == "press" else control.gestureFinished
                            else:
                                signal = control.clicked if action == "press" else control.released
                            receipt = QSignalSpy(signal)
                            assert receipt.isValid()
                        if touch:
                            sequence = QTest.touchEvent(window, device)
                            getattr(sequence, action)(0, position, window).commit()
                        else:
                            getattr(QTest, "mouse" + action.title())(window, Qt.LeftButton, pos=position)
                        if receipt is not None:
                            wait_until(lambda: receipt.count() >= 1,
                                       "The current pointer phase did not reach its control")
                        else:
                            delivered = Event()
                            QTimer.singleShot(0, delivered.set)
                            wait_until(delivered.is_set)
                    for touch, direction in ((False, 1), (True, -1)):
                        # Start on the trough, without first moving the thumb.
                        point = center + QPoint(0, -70 * direction)
                        checkpoint = len(records)
                        requests.clear()
                        deck._router.handle(DeckAction("throttle", target, 1., "changed"))
                        deck._router.tick(clock.read())
                        clock.advance(0.120)
                        deck._router.tick(clock.read())
                        current = current_deliveries(records, checkpoint,
                            lambda request: request.scope == CommandScope.ENGINE and request.address == 1
                            and request.method == "set_speed" and request.args[0] == 5)
                        finish_deliveries(current)
                        assert 5 in requests
                        requests.clear()
                        checkpoint = len(records)
                        pointer("press", point, touch, slider)
                        expected = pane.cab.relativeThrottleSpeed
                        assert expected * direction > 0, "The trough press must select its own position"
                        for _ in range(8):
                            with observed_signal(pane.cab._relative_throttle_timer.timeout) as repeat:
                                deck._router.handle(DeckAction("throttle", target, 0., "changed"))
                                deck._router.tick(clock.read())
                                repeat.wait()
                            assert pane.cab.relativeThrottleSpeed == expected, (
                                "Neutral joystick polls must not replace a finger")
                        held = current_deliveries(records, checkpoint,
                            lambda request: request.scope == CommandScope.ENGINE and request.address == 1
                            and request.method == "set_relative_speed" and request.args[0] == expected)
                        assert len(held) >= 8, "The original hold window must itself admit eight matching sends"
                        finish_deliveries(held)
                        assert len(requests) >= 8 and all(speed == expected for speed in requests), (
                            target, touch, expected, requests)
                        pointer("release", point, touch, slider)
                        assert pane.cab.relativeThrottleSpeed == 0
                        assert not pane.cab.relativeControllerThrottleActive
                        deck._router.tick(clock.read())
                        released_center = thumb.mapToScene(thumb.boundingRect().center()).toPoint()
                        assert (released_center - center).manhattanLength() <= 1
                        assert_cab_released(pane.cab)
                        finish_deliveries(tuple(records[checkpoint:]))
                        count, accepted = len(requests), len(records)
                        global_checkpoint = len(all_admissions)
                        queued_tick(pane.cab._relative_throttle_timer, "timeout")
                        pointer("release", point, touch)
                        assert len(records) == accepted
                        assert_no_new_admissions(global_checkpoint)
                        assert len(requests) == count and 0 not in requests

                        key = visible_named(pane.workspace, "speedStepUp" if direction > 0 else "speedStepDown")
                        point = key.mapToScene(key.boundingRect().center()).toPoint()
                        for taps in (0, 1, 2):
                            key.cancelInteraction()
                            steps = key.property("relativeInput")
                            with controlled_clock(steps):
                                for _ in range(taps):
                                    tap_pair(window, key, point, device=device if touch else None)
                                finish_deliveries(tuple(records[checkpoint:]))
                                requests.clear()
                                checkpoint = len(records)
                                with observed_signal(step_timer(key).triggered) as held_phase:
                                    with observed_signal(pane.cab._relative_throttle_timer.timeout) as repeats:
                                        pointer("press", point, touch, key)
                                        held_phase.wait()
                                        shifted = point + QPoint(15, 0)
                                        if touch:
                                            pointer("move", shifted, True)
                                        else:
                                            QTest.mouseMove(window, shifted)
                                        wait_count(repeats, 8)
                                expected = direction * (taps + 1)
                                assert key.property("pressed") and pane.cab.relativeThrottleSpeed == expected
                                assert slider.property("value") == expected
                                held = current_deliveries(records, checkpoint,
                                    lambda request: request.scope == CommandScope.ENGINE and request.address == 1
                                    and request.method == "set_relative_speed" and request.args[0] != 0)
                                assert len(held) >= 8 and held[-1].request.args[0] == expected, (
                                    "The original step hold window must itself admit the requested repetition")
                                finish_deliveries(held)
                                assert len(requests) >= 8 and requests[-1] == expected and 0 not in requests
                                pointer("release", shifted, touch, key)
                                assert pane.cab.relativeThrottleSpeed == 0
                            steps = key.property("relativeInput")
                            assert steps.property("owner") is None and not steps.property("active")
                            assert not qml_timer(steps, repeats=False).property("running")
                            assert_cab_released(pane.cab)
                            current = current_deliveries(records, checkpoint,
                                lambda request: request.scope == CommandScope.ENGINE and request.address == 1
                                and request.method == "set_relative_speed" and request.args[0] != 0)
                            finish_deliveries(current)
                            count, accepted = len(requests), len(records)
                            global_checkpoint = len(all_admissions)
                            queued_tick(qml_timer(steps, repeats=False), "triggered")
                            queued_tick(pane.cab._relative_throttle_timer, "timeout")
                            pointer("release", shifted, touch)
                            assert len(records) == accepted
                            assert_no_new_admissions(global_checkpoint)
                            assert len(requests) == count and 0 not in requests
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            try:
                if "deck" in locals():
                    retire_recorded_deliveries(deck)
            except BaseException:
                traceback.print_exc()
                failures.append(True)
            finally:
                app.quit()
    when_native_ready(app, checks,
                      window_query=lambda: native_window(app, 'deck'),
                      on_failure=failures.append)
    return app
"""
    + DECK_RUN.replace(
        'with patch("PySide6.QtGui.QGuiApplication"',
        'with patch.object(QueuedCommandSender, "submit", observed_submit), patch("PySide6.QtGui.QGuiApplication"',
    )
)


@pytest.mark.qt_gui
def test_cab1_trough_and_keys_keep_the_selected_rate_without_neutral_release_commands():
    result = run_native_program(RELATIVE_HOLD_CHILD, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    for diagnostic in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert diagnostic not in result.stderr, result.stderr
