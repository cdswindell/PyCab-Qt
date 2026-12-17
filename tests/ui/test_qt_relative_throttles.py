#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Spring-return sliders must release and repaint independently of transport."""

import os
from pathlib import Path
import subprocess
import sys

import pytest

from tests.ui.native_input_timing import INPUT_SETUP
from tests.ui.test_qt_deck import DECK_CHILD


def current_deliveries(records, checkpoint, accepts):
    """Select actual new admissions before looking at any completion or display."""
    current = tuple(records[checkpoint:])
    assert current, "The current producer did not admit a request"
    assert all(accepts(record.request) for record in current), "A different target or operation was admitted"
    return current


def finish_deliveries(records, waiter=None):
    """Observe the selected accepted requests after their whole send/callback returns."""
    if waiter is None:
        from tests.ui.native_deck_support import wait_until

        waiter = wait_until
    waiter(lambda: all(record.completed.is_set() for record in records), "The accepted deliveries did not finish")
    assert all(record.completion_count == 1 for record in records)
    assert all(record.error_type is None and record.callback_error_type is None for record in records)


# This is a passive assertion over the captured producer, never a stop operation.
# noinspection PyProtectedMember
def assert_cab_released(cab):
    assert cab._relative_throttle_owner is None, "The captured pointer owner must retire"
    assert not cab._relative_throttle_timer.isActive(), "The captured repeat timer must stop"
    assert cab._relative_speed == 0, "The retired relative producer must be neutral"


# Install before controllers capture either their old port or a future navigation port.
# Coalesced cab/ramp intents deliberately keep their original no-callback admission path.
# noinspection SpellCheckingInspection
RECORDED_SENDERS_SETUP = r"""
from functools import partial
from threading import Event
from pytrain_ui.qt.command_sender import QueuedCommandSender
from pytrain_ui.qt.cab_commands import CabThrottleIntent
from pytrain.protocol.sequence.ramp_speed_req import RampSpeedReqBase
from tests.ui.delivery_support import DeliveryRecorder
from tests.ui.test_qt_relative_throttles import current_deliveries, finish_deliveries, assert_cab_released

ordinary_recorders = {}
coalesced_admissions = []
all_admissions = []
normal_returns = {}
normal_errors = {}
original_submit = QueuedCommandSender.submit
original_run = QueuedCommandSender._run


def observed_worker(sender, requests=None, emergency=False):
    returned = normal_returns.setdefault(sender, Event()) if not emergency else None
    try:
        original_run(sender, requests, emergency)
    except BaseException as error:
        normal_errors[id(sender)] = type(error).__name__
        raise
    else:
        # Only primitive observer state remains before recording original-frame return.
        sender = requests = None
        if returned is not None:
            returned.set()

def observed_submit(sender, request, **kwargs):
    scope, command = getattr(request, "scope", None), getattr(request, "command", None)
    all_admissions.append({"sender": id(sender), "request": id(request), "type": type(request).__name__,
        "scope": getattr(scope, "name", None), "command": getattr(command, "name", None),
        "address": getattr(request, "address", getattr(request, "tmcc_id", None)),
        "method": getattr(request, "method", None)})
    coalesced = (sender._coalesce_throttles and kwargs.get("on_complete") is None
                 and (isinstance(request, CabThrottleIntent)
                      or (isinstance(request, RampSpeedReqBase) and request.is_ramp and not request.requests)))
    if coalesced:
        coalesced_admissions.append((sender, request))
        return original_submit(sender, request, **kwargs)
    if sender not in ordinary_recorders:
        ordinary_recorders[sender] = DeliveryRecorder(partial(original_submit, sender))
    return ordinary_recorders[sender].submit(request, **kwargs)

def admitted(sender):
    if sender not in ordinary_recorders:
        ordinary_recorders[sender] = DeliveryRecorder(partial(original_submit, sender))
    return ordinary_recorders[sender].admitted


def assert_no_new_admissions(checkpoint):
    assert len(all_admissions) == checkpoint, ("A retired producer submitted new work", all_admissions[checkpoint:])


def queued_router_tick(router, clock=None):
    returned = Event()
    def tick():
        router.tick(monotonic() if clock is None else clock())
        returned.set()
    QTimer.singleShot(0, tick)
    wait_until(returned.is_set, "The deliberately queued old router tick did not return")


def retire_recorded_deliveries(deck):
    # Destructive test teardown only, never an admission/readiness operation.
    problems = []
    for pane in (deck.left, deck.right):
        try:
            pane.release()
        except BaseException as error:
            problems.append(error)
    records = tuple(record for recorder in ordinary_recorders.values() for record in recorder.admitted)
    try:
        finish_deliveries(records)
    except BaseException as error:
        problems.append(error)
    finally:
        for recorder in ordinary_recorders.values():
            recorder.admitted.clear()
        ordinary_recorders.clear()
        coalesced_admissions.clear()
        normal_returns.clear()
    if problems:
        primary = problems[0]
        primary.add_note("Observed delivery teardown failed; additional errors: " +
                         repr([(type(error).__name__, str(error)) for error in problems[1:]]))
        raise primary


def interaction_for(control, workspace):
    # Read exactly one lexical interaction, without enumerating unrelated wrappers.
    analog = control.objectName().startswith("accessoryAnalog")
    target = control
    if not analog:
        while target is not None and target.property("accessoryKey") is None:
            assert target is not workspace, "The current throttle has no owning accessory"
            target = target.parentItem()
        assert target is not None
    context_item = target if analog else target.childItems()[0]
    expression = QQmlExpression(QQmlEngine.contextForObject(context_item), target,
                               "analogInteraction" if analog else "interaction")
    result = expression.evaluate()
    assert not expression.hasError(), expression.error().toString()
    interaction = result[0] if isinstance(result, tuple) else result
    interaction = interaction.toQObject() if hasattr(interaction, "toQObject") else interaction
    assert interaction is not None and interaction.property("control") is target
    assert interaction.property("active") and interaction.property("repeatInterval") > 0
    return interaction


def qml_timer(owner, *, repeats):
    # QML Timer's QQmlTimer* property lacks a Python converter in6.12.1.
    # QObject children and the public triggered/repeat schema remain observable.
    expected = max(1, owner.property("repeatInterval")) if repeats else owner.property("holdInterval")
    timers = [child for child in owner.children()
              if child.parent() is owner and child.metaObject().indexOfSignal("triggered()") >= 0
              and bool(child.property("repeat")) is repeats and child.property("interval") == expected]
    assert len(timers) == 1, "The selected interaction must own its exact timer"
    return timers[0]


def queued_tick(timer, signal):
    meta = timer.metaObject()
    index = meta.indexOfSignal(signal + "()")
    assert index >= 0
    receipt = QSignalSpy(timer, meta.method(index))
    assert receipt.isValid()
    assert QMetaObject.invokeMethod(timer, signal, Qt.QueuedConnection)
    wait_until(lambda: receipt.count() == 1, "The deliberately queued old tick was not delivered")

"""


# Exercise the shared control with delayed feedback and both pointer types.
# Embedded Qt identifiers retain their framework spelling.
# noinspection SpellCheckingInspection
SPRING_RETURN_CHILD = r'''
from pathlib import Path
import sys
from PySide6.QtCore import QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtTest import QSignalSpy, QTest
from tests.ui.native_deck_support import wait_for_native_layout, wait_until
from PySide6.QtQuick import QQuickWindow

app = QGuiApplication([])
engine = QQmlEngine()
component = QQmlComponent(engine)
component.setData(b"""
import QtQuick
import QtQuick.Window
import "."
Window {
    id: window
    width: 180; height: 500; visible: true
    property int feedback: 0
    VerticalThrottle {
        objectName: "slider"
        anchors.fill: parent
        minimumValue: -5; maximumValue: 5; scaleStep: 1
        springReturn: true
        smoothValueChanges: true
        value: window.feedback
    }
}
""", QUrl.fromLocalFile(str(Path(sys.argv[1]) / "spring_return_test.qml")))
assert component.isReady(), [error.toString() for error in component.errors()]
window = component.create()
assert isinstance(window, QQuickWindow)
slider = window.contentItem().childItems()[0]
thumb = next(item for item in slider.childItems() if item.objectName() == "throttleThumb")
wait_for_native_layout(window, lambda: (slider, thumb))
center_y = thumb.y()
touch = QTest.createTouchDevice()
for use_touch in (False, True):
    window.setProperty("feedback", 0)
    wait_for_native_layout(window, lambda: (slider, thumb))
    point = slider.mapToScene(QPointF(thumb.x() + thumb.width()/2, center_y + thumb.height()/2)).toPoint()
    end = point - QPoint(0, 150)
    started = QSignalSpy(slider.gestureStarted)
    finished = QSignalSpy(slider.gestureFinished)
    moved = QSignalSpy(slider.valueMoved)
    assert started.isValid() and finished.isValid() and moved.isValid()
    if use_touch:
        QTest.touchEvent(window, touch).press(0, point, window).commit()
        QTest.touchEvent(window, touch).move(0, end, window).commit()
    else:
        QTest.mousePress(window, Qt.LeftButton, pos=point)
        QTest.mouseMove(window, end)
    wait_until(lambda: started.count() > 0 and moved.count() > 0,
               "The current spring-return pointer move did not arrive")
    wait_for_native_layout(window, lambda: (slider, thumb))
    assert slider.property("pendingValue") > 0 and thumb.y() < center_y - 40
    release_checkpoint = finished.count()
    if use_touch:
        QTest.touchEvent(window, touch).release(0, end, window).commit()
    else:
        QTest.mouseRelease(window, Qt.LeftButton, pos=end)
    wait_until(lambda: finished.count() > release_checkpoint, "The current spring-return gesture did not finish")
    assert abs(thumb.y() - center_y) < 1, "Release must center without a return animation or acknowledgment"
    feedback = QSignalSpy(slider.valueChanged)
    assert feedback.isValid()
    window.setProperty("feedback", 4)
    wait_until(lambda: feedback.count() == 1, "The current feedback binding did not publish")
    assert slider.property("value") == 4
    assert abs(thumb.y() - center_y) < 1
    wait_for_native_layout(window, lambda: (slider, thumb))
    assert abs(thumb.y() - center_y) < 1, "Late relative-command feedback must not displace a released thumb"
    start_checkpoint, move_checkpoint = started.count(), moved.count()
    if use_touch:
        QTest.touchEvent(window, touch).press(0, point, window).commit()
        QTest.touchEvent(window, touch).move(0, end, window).commit()
    else:
        QTest.mousePress(window, Qt.LeftButton, pos=point)
        QTest.mouseMove(window, end)
    wait_until(lambda: started.count() > start_checkpoint and moved.count() > move_checkpoint,
               "The cancellation gesture did not move")
    cancel_checkpoint = finished.count()
    slider.setProperty("enabled", False)
    wait_until(lambda: finished.count() > cancel_checkpoint, "The current spring-return owner did not cancel")
    assert abs(thumb.y() - center_y) < 1, "Cancellation must center while the pointer is still held"
    if use_touch:
        QTest.touchEvent(window, touch).release(0, end, window).commit()
    else:
        QTest.mouseRelease(window, Qt.LeftButton, pos=end)
    slider.setProperty("enabled", True)
window.close()
'''


# Use production controllers and send queues in the actual two-pane application.
# Embedded Qt identifiers retain their framework spelling.
# noinspection SpellCheckingInspection
RELATIVE_DELIVERY_CHILD = (
    DECK_CHILD[: DECK_CHILD.index("def factory(argv):")]
    + INPUT_SETUP
    + RECORDED_SENDERS_SETUP
    + r"""
from threading import Event
from shiboken6 import isValid
from tests.ui.native_deck_support import wait_for_native_target, wait_for_native_layout, when_native_ready
from PySide6.QtTest import QSignalSpy
from PySide6.QtCore import QMetaObject, QPoint
from PySide6.QtQml import QQmlEngine, QQmlExpression
from pytrain.gui.accessories.accessory_gui_catalog import AccessoryGuiCatalog
from pytrain.accessories.accessory_registry import AccessoryRegistry
from pytrain.accessories.configured_accessory import ConfiguredAccessory, ConfiguredAccessorySet
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1AuxCommandEnum, TMCC1EngineCommandEnum

registry = AccessoryRegistry.get()
registry.bootstrap()
configured = ConfiguredAccessory({"gui": "smoke", "tmcc_id": 29, "instance_id": "slider-test"},
                                 registry, AccessoryGuiCatalog())
store.get_state(CommandScope.ENGINE, 1).comp_data.control_type = 0


def visible_named(parent, name):
    if parent.objectName() == name and parent.isVisible():
        return parent
    for child in parent.childItems():
        found = visible_named(child, name)
        if found is not None:
            return found
    return None

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        unblock = Event()
        try:
            window = native_window(app, 'deck')
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            pane, other = deck.left, deck.right
            pane.workspace.setProperty("deckPane", False)
            other.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = false')
            touch = QTest.createTouchDevice()
            for profile in ("pi", "pycab", "deck"):
                pane.workspace.setProperty("previewProfile", profile)
                for key, tab, slider_name in (
                    ("acc:12", None, "tmccAccessoryThrottleSlider"),
                    ("configured:slider-test", "operatingAccTab", "tmccAccessoryThrottleSlider"),
                    ("configured:slider-test", "operatingControlsTab", "accessoryAnalogSlider-boom"),
                    (None, None, "targetSpeedThrottle"),
                ):
                    if key:
                        pane.evaluate('window.changeScope("ACCESSORY", false)')
                        pane.workspace.setProperty("activeAccessoryKey", key)
                        pane.workspace.setProperty("accessoryOperatingVisible", True)
                    else:
                        assert pane.cab.selectAddress("ENGINE", 1)
                        assert pane.cab.isCab1
                        pane.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = false')
                    if not key:
                        wait_until(lambda: pane.cab.scope == "ENGINE" and pane.cab.tmccId == 1
                                   and pane.cab._pending_target is None)
                    if tab:
                        button, point = wait_for_native_target(window, lambda: visible_named(pane.workspace, tab))
                        clicked = QSignalSpy(button.clicked)
                        assert clicked.isValid()
                        QTest.mouseClick(window, Qt.LeftButton, pos=point)
                        wait_until(lambda: clicked.count() == 1, "The current accessory tab did not accept its click")
                    slider, _ = wait_for_native_target(window, lambda: visible_named(pane.workspace, slider_name))
                    assert slider is not None and slider.isVisible(), (profile, key, tab)
                    if key:
                        owner = slider
                        while owner is not None and owner.property("accessoryKey") is None:
                            owner = owner.parentItem()
                        assert owner is not None and owner.property("accessoryKey") == key
                    is_operation = slider_name.startswith("accessoryAnalog")
                    sender = (pane.controllers["accessoryCatalogController"]._command_sender if key
                              else pane.cab.request_sender.__self__)
                    records = admitted(sender)
                    other_records = admitted(other.cab.request_sender.__self__)
                    def resolve_thumb():
                        current = visible_named(pane.workspace, slider_name)
                        if current is None:
                            return None
                        return current.property("handle") if is_operation else visible_named(current, "throttleThumb")
                    for use_touch in (False, True):
                        print("CURRENT_RELATIVE_CASE", profile, key, tab, use_touch, flush=True)
                        thumb, center = wait_for_native_target(window, resolve_thumb)
                        end = center + QPoint(75, 0) if is_operation else center - QPoint(0, 75)
                        started, expired, bell, neutral = (Event() for _ in range(4))
                        checkpoint = len(records)
                        unblock.clear()
                        deliveries = []
                        relative_commands = (TMCC1AuxCommandEnum.RELATIVE_SPEED, TMCC1EngineCommandEnum.RELATIVE_SPEED)
                        expected_target = ((CommandScope.ACC, 12 if key == "acc:12" else 29)
                                           if key else (CommandScope.ENGINE, 1))
                        def send(request, selected_target=expected_target, entered=started, timeout=expired,
                                 release=unblock, sent=deliveries, zero=neutral, rang=bell,
                                 commands=relative_commands, **_kwargs):
                            sent.append(request)
                            if request.command in commands and (request.scope, request.address) == selected_target:
                                if request.data and not entered.is_set():
                                    entered.set()
                                    if not release.wait(3):
                                        timeout.set()
                                        raise AssertionError("The current transport must be explicitly released")
                                elif not request.data:
                                    zero.set()
                            elif request.command == TMCC1EngineCommandEnum.RING_BELL:
                                rang.set()
                        with patch.object(CommandReq, "send", send):
                            if use_touch:
                                QTest.touchEvent(window, touch).press(0, center, window).commit()
                                QTest.touchEvent(window, touch).move(0, end, window).commit()
                            else:
                                QTest.mousePress(window, Qt.LeftButton, pos=center)
                                QTest.mouseMove(window, end)
                            wait_until(started.is_set)
                            assert not expired.is_set(), ("The slider must not wait for transport", profile, key, tab)
                            assert isValid(slider) and isValid(thumb), (
                                "The admitted target retired before producer observation")
                            producer = interaction_for(slider, pane.workspace) if key else None
                            assert isValid(slider) and isValid(thumb), "The producer lookup retired a visual target"
                            if key:
                                assert producer is not None and producer.property("active")
                                old_timer = qml_timer(producer, repeats=True)
                                assert old_timer.property("running")
                                finished = QSignalSpy(producer.finished)
                            else:
                                assert pane.cab._relative_throttle_owner is slider
                                old_timer = pane.cab._relative_throttle_timer
                                assert old_timer.isActive()
                                finished = QSignalSpy(slider.gestureFinished)
                            assert finished.isValid()
                            assert isValid(slider) and isValid(thumb), "The signal observation retired a visual target"
                            with observed_signal(old_timer.triggered if key else old_timer.timeout) as repeat:
                                repeat.wait()
                            assert isValid(slider) and isValid(thumb), (profile, key, tab, use_touch,
                                "held target retired", isValid(slider), isValid(thumb))
                            if use_touch:
                                QTest.touchEvent(window, touch).release(0, end, window).commit()
                            else:
                                QTest.mouseRelease(window, Qt.LeftButton, pos=end)
                            wait_until(lambda: finished.count() > 0, "The current pointer owner did not release")
                            after = thumb.mapToScene(thumb.boundingRect().center()).toPoint()
                            assert (after - center).manhattanLength() <= 1, (
                                "Thumb must center immediately", profile, key, tab)
                            assert not expired.is_set() and not unblock.is_set()
                            if key:
                                assert not producer.property("active") and not old_timer.property("running")
                            else:
                                assert pane.cab._relative_throttle_owner is None and not old_timer.isActive()
                            accepted = tuple(records[checkpoint:])
                            assert accepted, "The current held slider must have admitted work"
                            assert all((record.request.scope == CommandScope.ACC
                                        and record.request.address == (12 if key == "acc:12" else 29)
                                        and record.request.command in relative_commands and record.request.data != 0)
                                       if key else (record.request.scope == CommandScope.ENGINE
                                        and record.request.address == 1
                                              and record.request.method == "set_relative_speed"
                                        and record.request.args[0] != 0) for record in accepted)
                            bell_checkpoint = len(other_records)
                            other.cab.bell()
                            current_bell = current_deliveries(other_records, bell_checkpoint,
                                lambda request: request.scope == CommandScope.ENGINE and request.method == "bell")
                            if key:
                                finish_deliveries(current_bell)
                                assert bell.is_set(), "The opposite cab must deliver during an accessory transport wait"
                            else:
                                assert not bell.is_set() and not any(
                                    record.completed.is_set() for record in current_bell), (
                                    "Cab commands retain their shared delivery order")
                            # A rendered frame must complete before the held transport acknowledgment.
                            assert not window.grabWindow().isNull()
                            assert not expired.is_set()
                            unblock.set()
                            finish_deliveries(accepted)
                            finish_deliveries(current_bell)
                            assert bell.is_set() and not expired.is_set()
                            stopped, global_checkpoint = len(records), len(all_admissions)
                            queued_tick(old_timer, "triggered" if key else "timeout")
                            if use_touch:
                                QTest.touchEvent(window, touch).release(0, end, window).commit()
                            else:
                                QTest.mouseRelease(window, Qt.LeftButton, pos=end)
                            processed = Event()
                            QTimer.singleShot(0, processed.set)
                            wait_until(processed.is_set)
                            assert_no_new_admissions(global_checkpoint)
                            assert not neutral.is_set(), "Relative gestures must never enqueue a neutral release packet"
                            assert len(records) == stopped, "Release must stop all repeat admissions"
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            unblock.set()
            try:
                if "deck" in locals():
                    retire_recorded_deliveries(deck)
            except BaseException:
                traceback.print_exc()
                failures.append(True)
            finally:
                app.quit()
    when_native_ready(app, checks,
                      window_query=lambda: next((w for w in app.allWindows()
                                                 if w.property("leftPane") is not None), None),
                      on_failure=failures.append)
    return app
"""
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :]
    .replace(
        'with patch("PySide6.QtGui.QGuiApplication"',
        'with patch.object(QueuedCommandSender, "submit", observed_submit), '
        'patch.object(QueuedCommandSender, "_run", observed_worker), patch("PySide6.QtGui.QGuiApplication"',
    )
    .replace(
        "    result = run_deck(",
        '    with patch.object(ConfiguredAccessorySet, "from_file", return_value=type("Configured", (), '
        '{"configured_all": lambda self: [configured]})()):\n        result = run_deck(',
    )
)


# The physical axis messages go through the production Qt router and QML controls.
# Embedded Qt identifiers retain their framework spelling.
# noinspection SpellCheckingInspection
JOYSTICK_CHILD = (
    RELATIVE_DELIVERY_CHILD[: RELATIVE_DELIVERY_CHILD.index("def factory(argv):")]
    + r"""
from PySide6.QtCore import QMetaObject

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            window = native_window(app, 'deck')
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            requests = []
            with patch.object(CommandReq, "send", lambda request, **_kwargs: requests.append(request)):
                for side in ("left", "right"):
                    pane = getattr(deck, side)
                    deck.focusPane("right" if side == "left" else "left")
                    pane.evaluate('window.changeScope("ACCESSORY", false)')
                    pane.workspace.setProperty("activeAccessoryKey", "configured:slider-test")
                    pane.workspace.setProperty("accessoryOperatingVisible", True)
                    records = admitted(pane.controllers["accessoryCatalogController"]._command_sender)
                    for tab, movement, other_axis, slider_name in (
                        ("operatingControlsTab", "direction", "throttle", "accessoryAnalogSlider-boom"),
                        ("operatingAccTab", "throttle", "direction", "tmccAccessoryThrottleSlider"),
                    ):
                        button, _ = wait_for_native_target(window, lambda: visible_named(pane.workspace, tab))
                        assert QMetaObject.invokeMethod(button, "clicked", Qt.DirectConnection)
                        slider, _ = wait_for_native_target(window, lambda: visible_named(pane.workspace, slider_name))
                        bound = pane.evaluate("accessoryOperatingView.controllerAnalogControl")
                        ancestor = slider
                        while ancestor is not None and ancestor is not bound:
                            ancestor = ancestor.parentItem()
                        assert bound is not None and ancestor is bound
                        assert pane.workspace.property("activeAccessoryKey") == "configured:slider-test"
                        assert slider is not None
                        artwork = visible_named(pane.workspace, "accessoryArtwork")
                        back = visible_named(pane.workspace, "accessoryBackButton")
                        image_top = artwork.mapToScene(QPointF(0, 0)).y()
                        header_bottom = back.mapToScene(QPointF(0, back.height())).y()
                        assert image_top >= header_bottom + 6, "Step keys must preserve the header-to-image gap"
                        requests.clear()
                        checkpoint = len(records)
                        deck._router.handle(DeckAction(movement, side, 0.6, "changed"))
                        producer = interaction_for(slider, pane.workspace)
                        timer = qml_timer(producer, repeats=True)
                        meta = timer.metaObject()
                        repeat = QSignalSpy(timer, meta.method(meta.indexOfSignal("triggered()")))
                        assert repeat.isValid() and timer.property("running")
                        current = current_deliveries(records, checkpoint,
                            lambda request: request.scope == CommandScope.ACC
                            and request.address == 29 and request.data == 3)
                        finish_deliveries(current)
                        assert slider.property("value") == 3
                        assert all(r.scope == CommandScope.ACC and r.address == 29 and r.data == 3 for r in requests)
                        wait_until(lambda: repeat.count() > 0, "The captured control's repeat timer did not run")
                        repeated = current_deliveries(records, checkpoint,
                            lambda request: request.scope == CommandScope.ACC
                            and request.address == 29 and request.data == 3)
                        assert len(repeated) >= 2, "The captured repeat must itself admit the second request"
                        finish_deliveries(repeated)
                        assert len(requests) >= 2, "The visible control must own held-stick repetition"
                        deck._router.handle(DeckAction(movement, side, 0.0, "changed"))
                        assert slider.property("value") == 0
                        assert not producer.property("active") and not timer.property("running")
                        finish_deliveries(tuple(records[checkpoint:]))
                        count, accepted = len(requests), len(records)
                        global_checkpoint = len(all_admissions)
                        queued_tick(timer, "triggered")
                        assert len(records) == accepted
                        assert_no_new_admissions(global_checkpoint)
                        assert len(requests) == count, "Stick release must stop repetition"
                        requests.clear()
                        checkpoint = len(records)
                        for value in (0.9, 1.0, -0.9):
                            deck._router.handle(DeckAction(other_axis, side, value, "changed"))
                        if tab == "operatingAccTab":
                            finish_deliveries(current_deliveries(records, checkpoint,
                                lambda request: request.scope == CommandScope.ACC and request.address == 29
                                and request.command == TMCC1AuxCommandEnum.TOGGLE_DIRECTION))
                            assert len(requests) == 1 and requests[0].command == TMCC1AuxCommandEnum.TOGGLE_DIRECTION
                            deck._router.handle(DeckAction(other_axis, side, 0.0, "changed"))
                            checkpoint = len(records)
                            deck._router.handle(DeckAction(other_axis, side, -0.9, "changed"))
                            finish_deliveries(current_deliveries(records, checkpoint,
                                lambda request: request.scope == CommandScope.ACC and request.address == 29
                                and request.command == TMCC1AuxCommandEnum.TOGGLE_DIRECTION))
                            assert len(requests) == 2
                            assert all(r.command == TMCC1AuxCommandEnum.TOGGLE_DIRECTION for r in requests)
                        else:
                            assert len(records) == checkpoint, "The unused axis must not admit a request"
                            assert not requests, "A horizontal boom without Dir must leave the unused axis inert"
                            for delta, label in ((-1, "←"), (1, "→")):
                                arrow = visible_named(pane.workspace, "accessoryAnalogStep" + str(delta) +
                                                      "-configured:slider-test/boom")
                                assert arrow is not None and arrow.property("text") == label
                                assert arrow.width() >= 44 and arrow.height() >= 44
                                point = arrow.mapToScene(arrow.boundingRect().center()).toPoint()
                                before, checkpoint = len(requests), len(records)
                                QTest.mouseClick(window, Qt.LeftButton, pos=point)
                                finish_deliveries(current_deliveries(records, checkpoint,
                                    lambda request: request.scope == CommandScope.ACC and request.address == 29
                                    and request.data == delta))
                                assert len(requests) > before
                                assert requests[-1].data == delta and slider.property("value") == 0
                            point = arrow.mapToScene(arrow.boundingRect().center()).toPoint()
                            before, checkpoint = len(requests), len(records)
                            QTest.mousePress(window, Qt.LeftButton, pos=point)
                            producer = interaction_for(slider, pane.workspace)
                            timer = qml_timer(producer, repeats=True)
                            step_input = slider.property("stepInput")
                            old_hold = qml_timer(step_input, repeats=False)
                            meta = timer.metaObject()
                            repeat = QSignalSpy(timer, meta.method(meta.indexOfSignal("triggered()")))
                            assert repeat.isValid()
                            wait_until(lambda: repeat.count() >= 2, "The held step producer did not repeat twice")
                            repeated = current_deliveries(records, checkpoint,
                                lambda request: request.scope == CommandScope.ACC and request.address == 29
                                and request.data != 0)
                            assert len(repeated) >= 3, "The two observed repeats must themselves admit three requests"
                            assert slider.property("value") > 0
                            finish_deliveries(repeated)
                            assert len(requests) >= before + 3 and slider.property("value") > 0
                            finished = QSignalSpy(producer.finished)
                            assert finished.isValid()
                            QTest.mouseRelease(window, Qt.LeftButton, pos=point)
                            wait_until(lambda: finished.count() > 0, "The held step producer did not release")
                            assert slider.property("value") == 0
                            assert not producer.property("active") and not timer.property("running")
                            assert not step_input.property("active") and not old_hold.property("running")
                            finish_deliveries(tuple(records[checkpoint:]))
                            accepted = len(records)
                            global_checkpoint = len(all_admissions)
                            queued_tick(timer, "triggered")
                            queued_tick(old_hold, "triggered")
                            assert len(records) == accepted
                            assert_no_new_admissions(global_checkpoint)
                        # Leaving the tab while held retires the old control without redirecting it.
                        checkpoint = len(records)
                        deck._router.handle(DeckAction(movement, side, -0.8, "changed"))
                        producer = interaction_for(slider, pane.workspace)
                        old_timer = qml_timer(producer, repeats=True)
                        current_deliveries(records, checkpoint,
                            lambda request: request.scope == CommandScope.ACC and request.address == 29
                            and request.data == -4)
                        info = visible_named(pane.workspace, "operatingInfoTab")
                        assert QMetaObject.invokeMethod(info, "clicked", Qt.DirectConnection)
                        assert not producer.property("active") and not old_timer.property("running")
                        finish_deliveries(tuple(records[checkpoint:]))
                        count, accepted = len(requests), len(records)
                        global_checkpoint = len(all_admissions)
                        queued_tick(old_timer, "triggered")
                        deck._router.handle(DeckAction(movement, side, 1.0, "changed"))
                        assert len(records) == accepted
                        assert_no_new_admissions(global_checkpoint)
                        assert len(requests) == count, "Info must not operate a hidden boom"
                    pane.workspace.setProperty("accessoryOperatingVisible", False)
                    pane.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = false')
                    assert pane.cab.selectAddress("ENGINE", 1)
                    wait_until(lambda: pane.cab.scope == "ENGINE" and pane.cab.tmccId == 1
                               and pane.cab._pending_target is None)
                    assert pane.cab.isCab1
                    slider, _ = wait_for_native_target(window,
                        lambda: visible_named(pane.workspace, "targetSpeedThrottle"))
                    cab_records = admitted(pane.cab.request_sender.__self__)
                    thumb = visible_named(slider, "throttleThumb")
                    center_y = thumb.y()
                    preview = QSignalSpy(pane.cab.relativeThrottleChanged)
                    assert preview.isValid()
                    deck._router.handle(DeckAction("throttle", side, 0.6, "changed"))
                    wait_until(lambda: preview.count() > 0, "The current CAB preview did not publish")
                    assert pane.cab.relativeControllerThrottleActive and slider.property("value") == 3
                    assert thumb.y() < center_y - 20, "CAB-1 must display held joystick intent immediately"
                    released = QSignalSpy(pane.cab.relativeThrottleChanged)
                    assert released.isValid()
                    deck._router.handle(DeckAction("throttle", side, 0.0, "changed"))
                    wait_until(lambda: released.count() > 0, "The current CAB producer did not retire")
                    assert not pane.cab.relativeControllerThrottleActive and abs(thumb.y() - center_y) <= 1
                    finish_deliveries(tuple(cab_records))
                    global_checkpoint = len(all_admissions)
                    queued_router_tick(deck._router)
                    assert_no_new_admissions(global_checkpoint)
                    # Capture the current subscription generation to simulate a late command echo.
                    # noinspection PyProtectedMember
                    generation = pane.cab._target_generation
                    pane.cab.relativeSpeedReceived.emit(generation, 3)
                    wait_for_native_layout(window, lambda: (slider, thumb))
                    assert abs(thumb.y() - center_y) <= 1, "A late CAB-1 echo must not displace the released thumb"
                    finish_deliveries(tuple(cab_records))
                    requests.clear()
                    # Recenter before beginning a new direction stroke.
                    deck._router.handle(DeckAction("direction", side, 0.0, "changed"))
                    checkpoint = len(cab_records)
                    for value in (0.9, 1.0, -0.9):
                        deck._router.handle(DeckAction("direction", side, value, "changed"))
                    finish_deliveries(current_deliveries(cab_records, checkpoint,
                        lambda request: request.scope == CommandScope.ENGINE and request.address == 1
                        and request.method == "toggle_direction"))
                    assert len(requests) == 1 and requests[0].command == TMCC1EngineCommandEnum.TOGGLE_DIRECTION
                    deck._router.handle(DeckAction("direction", side, 0.0, "changed"))
                    checkpoint = len(cab_records)
                    deck._router.handle(DeckAction("direction", side, -0.9, "changed"))
                    finish_deliveries(current_deliveries(cab_records, checkpoint,
                        lambda request: request.scope == CommandScope.ENGINE and request.address == 1
                        and request.method == "toggle_direction"))
                    assert len(requests) == 2
                    assert all(r.command == TMCC1EngineCommandEnum.TOGGLE_DIRECTION for r in requests)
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
    + RELATIVE_DELIVERY_CHILD[RELATIVE_DELIVERY_CHILD.index("with patch.object(QueuedCommandSender") :]
)


# Audit every slider-backed delivery family in the actual application, including tile motors.
# Embedded Qt identifiers retain their framework spelling.
# noinspection SpellCheckingInspection
SLIDER_AUDIT_CHILD = (
    RELATIVE_DELIVERY_CHILD[: RELATIVE_DELIVERY_CHILD.index("def factory(argv):")]
    + r"""
from threading import get_ident
from pytrain.pdi.pdi_req import PdiReq
from pytrain.pdi.pdi_state_store import PdiStateStore
from pytrain.pdi.base_req import BaseReq
from pytrain.protocol.sequence.ramp_speed_req import RampSpeedReq

packet = PdiReq.from_bytes(bytes.fromhex("d1461a031a0000000202020303010100000000000000000075df"))
PdiStateStore().register_pdi_device(packet)
state = store.get_state(CommandScope.ACC, 26)
state.update(packet)
state.initialize(CommandScope.ACC, 26)
state.comp_data.road_name = "Slider audit motors"
store.get_state(CommandScope.ENGINE, 8).comp_data.control_type = 2

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        unblock = Event()
        try:
            window = native_window(app, 'deck')
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            pane = deck.left
            gui_thread = get_ident()
            accessories = pane.controllers["accessoryCatalogController"]
            key = next(row["key"] for row in accessories.rows if row["kind"] == "AMC2")
            assert pane.cab.selectAddress("ENGINE", 8)
            wait_until(lambda: pane.cab.scope == "ENGINE" and pane.cab.tmccId == 8
                       and pane.cab._pending_target is None)
            assert pane.cab.isLegacy
            cab_sender = pane.cab.request_sender.__self__
            motor_address = accessories.descriptor(key)["primaryTmccId"]
            expected_engine = store.get_state(CommandScope.ENGINE, 8, create=False)
            assert expected_engine is not None
            cases = (
                ("engine throttle", lambda: pane.cab.setSpeed(7)),
                ("momentum", lambda: pane.cab.setMomentum(3)),
                ("train brake", lambda: pane.cab.setTrainBrake(4)),
                ("quilling horn", lambda: pane.cab.setQuillingHorn(8)),
                ("labor", lambda: pane.cab.setLabor(16)),
                ("RPM", lambda: pane.cab.setRpm(3)),
                ("speed limit", lambda: pane.cab.setSpeedLimit(24)),
                ("motor level", lambda: accessories.setAmc2Output(key, True, 1, 37)),
                ("light level", lambda: accessories.setAmc2Output(key, False, 2, 46)),
            )
            for name, activate in cases:
                started, expired, whole_throttle_worker = (Event() for _ in range(3))
                sender = accessories._command_sender if name in {"motor level", "light level"} else cab_sender
                records = admitted(sender)
                checkpoint = len(records)
                throttle_checkpoint = len(coalesced_admissions)
                original_worker = QueuedCommandSender._run_throttle
                selected_key = (CommandScope.ENGINE, 8)
                if name == "engine throttle":
                    with sender._lock:
                        assert selected_key not in sender._throttle_workers
                def throttle_worker(current_sender, key, selected_sender=sender, target_key=selected_key,
                                    run=original_worker, returned=whole_throttle_worker):
                    try:
                        return run(current_sender, key)
                    finally:
                        if current_sender is selected_sender and key == target_key:
                            returned.set()
                unblock.clear()
                threads = []
                def send(_request, *_args, entered=started, timeout=expired, release=unblock,
                         thread_ids=threads, **_kwargs):
                    thread_ids.append(get_ident())
                    if not entered.is_set():
                        entered.set()
                        if not release.wait(3):
                            timeout.set()
                            raise AssertionError("The current slider transport must be explicitly released")
                with (
                    patch.object(CommandReq, "send", send),
                    patch.object(PdiReq, "send", send),
                    patch.object(RampSpeedReq, "send", send),
                    patch.object(BaseReq, "do_update_field", send),
                    patch.object(QueuedCommandSender, "_run_throttle", throttle_worker),
                ):
                    activate()
                    wait_until(started.is_set, name + " did not deliver a command")
                    assert not expired.is_set(), name + " must return without waiting for transport"
                    pulse = Event()
                    QTimer.singleShot(0, pulse.set)
                    wait_until(pulse.is_set, "The current GUI pulse did not return during held transport")
                    assert pulse.is_set() and not window.grabWindow().isNull()
                    assert not unblock.is_set() and not expired.is_set()
                    if name == "engine throttle":
                        selected = coalesced_admissions[throttle_checkpoint:]
                        assert len(selected) == 1 and selected[0][0] is sender
                        intent = selected[0][1]
                        assert (intent.scope, intent.address, intent.target_speed) == (CommandScope.ENGINE, 8, 7)
                        assert intent.expected is expected_engine
                        assert not whole_throttle_worker.is_set()
                        unblock.set()
                        wait_until(whole_throttle_worker.is_set, "The selected coalesced worker did not return")
                        with sender._lock:
                            assert selected_key not in sender._throttle_workers
                            assert selected_key not in sender._inflight_throttles
                            assert selected_key not in sender._throttles
                    else:
                        selected = current_deliveries(records, checkpoint,
                            lambda request: request.scope == (CommandScope.ACC if sender is accessories._command_sender
                                                             else CommandScope.ENGINE)
                            and getattr(request, "address", getattr(request, "tmcc_id", None))
                            == (motor_address if sender is accessories._command_sender else 8))
                        assert not any(record.completed.is_set() for record in selected)
                        unblock.set()
                        finish_deliveries(selected)
                    assert not expired.is_set()
                    assert threads and all(thread != gui_thread for thread in threads), name
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            unblock.set()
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
    + RELATIVE_DELIVERY_CHILD[RELATIVE_DELIVERY_CHILD.index("with patch.object(QueuedCommandSender") :]
)


# Repeat real provider polls and worker-thread echoes against a populated two-pane window.
# Embedded Qt identifiers retain their framework spelling.
# noinspection SpellCheckingInspection
FEEDBACK_REENTRY_CHILD = (
    RELATIVE_DELIVERY_CHILD[: RELATIVE_DELIVERY_CHILD.index("def factory(argv):")]
    + r"""
from threading import get_ident
from types import SimpleNamespace
from PySide6.QtCore import QMetaObject
from pytrain_ui.controls.steam_deck_input import SteamDeckInputProvider
from tests.ui.delivery_support import DeliveryRecorder
from tests.ui.native_deck_support import when_native_ready

for address in range(1, 99):
    state = store.get_state(CommandScope.ACC, address)
    state.initialize(CommandScope.ACC, address)
    state.comp_data.road_name = "Feedback accessory " + str(address)

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            window = native_window(app, 'deck')
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            pane, other = deck.right, deck.left
            pane.evaluate('window.changeScope("ACCESSORY", false)')
            pane.workspace.setProperty("activeAccessoryKey", "configured:slider-test")
            pane.workspace.setProperty("accessoryOperatingVisible", True)
            other.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = false')
            catalogs = [p.controllers["accessoryCatalogController"] for p in (pane, other)]
            gui_thread = get_ident()
            deliveries, roster_updates, roster_admissions = [], [], []
            def roster_changed():
                roster_updates.append(True)
            def roster_admitted():
                # This direct worker callback retains only primitive bookkeeping.
                roster_admissions.append(True)
            for catalog in catalogs:
                catalog.changed.connect(roster_changed)
                catalog.commandReceived.connect(roster_admitted, Qt.DirectConnection)
            def send(request, **_kwargs):
                if request.scope == CommandScope.ACC:
                    store.get_state(CommandScope.ACC, request.address).update(request)
                    for _ in range(25):
                        for catalog in catalogs:
                            # Exercise the exact dispatcher callback used by incoming feedback.
                            # noinspection PyProtectedMember
                            catalog._accessory_command(request)
                deliveries.append((request, get_ident()))
            events = []
            pygame = SimpleNamespace(JOYAXISMOTION=1, JOYBUTTONDOWN=2, JOYBUTTONUP=3, JOYHATMOTION=6,
                                     JOYDEVICEADDED=4, JOYDEVICEREMOVED=5)
            pygame.event = SimpleNamespace(get=lambda: list(events))
            provider = SteamDeckInputProvider(deck._profile, pygame_module=pygame, clock=lambda: logical_clock.read())
            touch = QTest.createTouchDevice()
            # Observe accepted requests without replacing the real queue or its worker.
            # noinspection PyProtectedMember
            sender = pane.controllers["accessoryCatalogController"]._command_sender
            records = admitted(sender)
            recorder = ordinary_recorders[sender]
            with (deck_clock() as logical_clock, patch.object(CommandReq, "send", send),
                  patch.object(deck._provider, "poll", side_effect=provider.poll)):
                for tab, axis, name in (
                    ("operatingControlsTab", 3, "accessoryAnalogSlider-boom"),
                    ("operatingAccTab", 4, "tmccAccessoryThrottleSlider"),
                ):
                    button, _ = wait_for_native_target(window, lambda: visible_named(pane.workspace, tab))
                    assert QMetaObject.invokeMethod(button, "clicked", Qt.DirectConnection)
                    slider, _ = wait_for_native_target(window, lambda: visible_named(pane.workspace, name))
                    assert pane.workspace.property("activeAccessoryKey") == "configured:slider-test"
                    assert slider is not None
                    assert slider.property("from" if axis == 3 else "minimumValue") == -5
                    assert slider.property("to" if axis == 3 else "maximumValue") == 5
                    if axis == 4:
                        throttle = visible_named(pane.workspace, "deckAccessoryThrottle")
                        buttons = [visible_named(throttle, name) for name in (
                            "accessoryDirectionButton", "accessoryRelativePlusButton", "accessoryRelativeMinusButton")]
                        previous_height = throttle.property("actionButtonHeight") * 0.85
                        for button, font_size in zip(buttons, (16, 26, 26)):
                            assert abs(button.height() - previous_height * 0.8) <= 1
                            assert button.property("font").pixelSize() == font_size
                        spacing = slider.parentItem().property("spacing")
                        above = slider.y() - buttons[1].y() - buttons[1].height()
                        below = buttons[2].y() - slider.y() - slider.height()
                        assert spacing <= above <= spacing + 1 and spacing <= below <= spacing + 1, (
                            "The trough must fill the space between the step keys, allowing pixel rounding",
                            above, below)
                    for raw in ((-1 if axis == 3 else 1), 0, (-1 if axis == 3 else 1),
                                0, (1 if axis == 3 else -1), (-1 if axis == 3 else 1), 0):
                        expected = round(raw * (5 if axis == 3 else -5))
                        before = len(recorder.admitted)
                        events[:] = [SimpleNamespace(type=1, axis=axis, value=raw)]
                        # Keep the router clock fixed while checking unchanged input reports.
                        # Real hold cadence is covered separately by the joystick scenario;
                        # a loaded runner may otherwise cross its 100 ms repeat boundary.
                        tick = deck._router.tick
                        poll_time = deck._router._last_tick or 0.0
                        with patch.object(deck._router, "tick", side_effect=lambda _now: tick(poll_time)):
                            deck.poll()
                            assert slider.property("value") == expected, (tab, raw, slider.property("value"))
                            # Check poll admission synchronously before pumping unrelated real
                            # hold-repeat timers. The joystick scenario retains actual cadence.
                            for _ in range(20): deck.poll()
                            stroke = recorder.admitted[before:]
                            if raw:
                                assert len(stroke) == 1, "Unchanged polls must not add a second repeat stream"
                                record = stroke[0]
                                assert record.request.scope == CommandScope.ACC and record.request.data == expected
                                wait_until(record.completed.is_set, "This stroke's queued transport must complete")
                                assert record.completion_count == 1
                                assert record.error_type is None and record.callback_error_type is None
                                sent = [r for r, _thread in deliveries if r is record.request]
                                assert len(sent) == 1, "Each accepted request must be delivered exactly once"
                                assert sent[0].data == expected
                            else:
                                assert not stroke, "Centering must not admit a neutral command"
                            app.processEvents()
                        wait_for_native_layout(window, lambda: (slider,))
                        assert slider.property("value") == expected
                        assert not roster_admissions, "Current transport feedback must not queue a roster reload"
                        assert not roster_updates, "Throttle feedback must never rebuild either roster"
                    if axis == 3:
                        handle = slider.property("handle")
                        start = handle.mapToScene(handle.boundingRect().center()).toPoint()
                        end = slider.mapToScene(QPointF(slider.width()-2, handle.y()+handle.height()/2)).toPoint()
                        QTest.touchEvent(window,touch).press(0,start,window).commit()
                        QTest.touchEvent(window,touch).move(0,end,window).commit()
                        producer = interaction_for(slider, pane.workspace)
                        old_timer = qml_timer(producer, repeats=True)
                        finished = QSignalSpy(producer.finished)
                        assert finished.isValid()
                        with observed_signal(old_timer.triggered) as repeat:
                            repeat.wait()
                        QTest.touchEvent(window,touch).release(0,end,window).commit()
                        wait_until(lambda: finished.count() > 0, "The current feedback pointer did not release")
                        assert not producer.property("active") and not old_timer.property("running")
                        accepted = len(records)
                        global_checkpoint = len(all_admissions)
                        queued_tick(old_timer, "triggered")
                        assert len(records) == accepted
                        assert_no_new_admissions(global_checkpoint)
                        assert slider.property("value") == 0 and not slider.property("pressed")
                        trough = visible_named(pane.workspace, "accessoryAnalogTrough-boom")
                        left = visible_named(pane.workspace, "accessoryAnalogStep-1-configured:slider-test/boom")
                        right = visible_named(pane.workspace, "accessoryAnalogStep1-configured:slider-test/boom")
                        left_gap = trough.mapToScene(QPointF(0,0)).x() - left.mapToScene(QPointF(left.width(),0)).x()
                        right_gap = (right.mapToScene(QPointF(0,0)).x()
                                     - trough.mapToScene(QPointF(trough.width(),0)).x())
                        assert 0 <= left_gap <= 16 and 0 <= right_gap <= 16, (left_gap,right_gap)
                    events.clear()
                    bell_records = admitted(other.cab.request_sender.__self__)
                    bell_checkpoint = len(bell_records)
                    other.cab.bell()
                    finish_deliveries(current_deliveries(bell_records, bell_checkpoint,
                        lambda request: request.scope == CommandScope.ENGINE and request.method == "bell"))
                    assert not window.grabWindow().isNull(), "Both panes must repaint during feedback"
                    assert not roster_updates and all(thread != gui_thread for _r, thread in deliveries)
                    # Do not leave held controller state behind for the next tab.
                    pane.release()
                    finish_deliveries(tuple(records))
                    assert not roster_admissions, "Completed feedback must not admit any roster rebuild"
                pane.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = false')
                assert pane.cab.selectAddress("ENGINE", 1)
                wait_until(lambda: pane.cab.scope == "ENGINE" and pane.cab.tmccId == 1
                           and pane.cab._pending_target is None)
                assert pane.cab.isCab1
                slider, _ = wait_for_native_target(window,
                    lambda: visible_named(pane.workspace, "targetSpeedThrottle"))
                cab_records = admitted(pane.cab.request_sender.__self__)
                assert slider.property("minimumValue") == -5 and slider.property("maximumValue") == 5
                for raw in (1, 0, 1, 0, 1, -1, 0):
                    events[:] = [SimpleNamespace(type=1, axis=4, value=raw)]
                    checkpoint = len(cab_records)
                    deck.poll()
                    if not raw:
                        assert len(cab_records) == checkpoint, "Centering must not admit a neutral CAB packet"
                        assert not pane.cab.relativeControllerThrottleActive
                        finish_deliveries(tuple(cab_records))
                        global_checkpoint = len(all_admissions)
                        queued_router_tick(deck._router, logical_clock.read)
                        assert_no_new_admissions(global_checkpoint)
                        assert len(cab_records) == checkpoint
                    wait_for_native_layout(window, lambda: (slider,))
                    assert slider.property("value") == -5 * raw, "CAB-1 must accept each repeated negative stroke"
                    logical_clock.advance(0.110)
                    deck.poll()
                    if raw:
                        finish_deliveries(current_deliveries(cab_records, checkpoint,
                            lambda request: request.scope == CommandScope.ENGINE and request.address == 1
                            and request.method == "set_speed" and request.args[0] == -5 * raw))
                    else:
                        assert len(cab_records) == checkpoint
                    assert slider.property("value") == -5 * raw
                pane.release()
                finish_deliveries(tuple(records))
                finish_deliveries(tuple(cab_records))
                assert not roster_admissions
                assert not roster_updates
                relative = (TMCC1AuxCommandEnum.RELATIVE_SPEED, TMCC1EngineCommandEnum.RELATIVE_SPEED)
                assert not any(request.command in relative and request.data == 0 for request, _thread in deliveries), (
                    "Deck joystick recentering must stop repeats without sending a neutral speed packet")
                assert all(thread != gui_thread for _request, thread in deliveries)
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
                if "catalogs" in locals():
                    for catalog in catalogs:
                        for signal_name, callback in (("changed", roster_changed),
                                                      ("commandReceived", roster_admitted)):
                            try:
                                assert getattr(catalog, signal_name).disconnect(callback) is not False
                            except BaseException:
                                traceback.print_exc()
                                failures.append(True)
                app.quit()
    when_native_ready(app, checks,
                      window_query=lambda: next((w for w in app.allWindows()
                                                 if w.property("leftPane") is not None), None),
                      on_failure=failures.append)
    return app
"""
    + RELATIVE_DELIVERY_CHILD[RELATIVE_DELIVERY_CHILD.index("with patch.object(QueuedCommandSender") :]
)


@pytest.mark.qt_gui
@pytest.mark.parametrize(
    "source",
    [SPRING_RETURN_CHILD, RELATIVE_DELIVERY_CHILD, JOYSTICK_CHILD, SLIDER_AUDIT_CHILD, FEEDBACK_REENTRY_CHILD],
    ids=["spring-return", "transport", "joystick", "slider-audit", "feedback-reentry"],
)
def test_slider_release_joystick_routing_and_background_delivery(source: str) -> None:
    qml = Path(__file__).resolve().parents[2] / "src" / "pytrain_ui" / "qt" / "qml"
    result = subprocess.run(
        [sys.executable, "-c", source, str(qml)],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=40,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Binding loop detected" not in result.stderr, result.stderr
    assert "TypeError:" not in result.stderr, result.stderr
    assert "ReferenceError:" not in result.stderr, result.stderr


@pytest.mark.parametrize("stage", ["no-op", "wrong-target", "held", "complete"])
def test_current_delivery_receipt_precedes_display_and_rejects_prior_completion(stage):
    from types import SimpleNamespace
    from unittest.mock import Mock
    from tests.ui.delivery_support import DeliveryRecorder

    pending = []
    recorder = DeliveryRecorder(lambda request, **kwargs: pending.append((request, kwargs["on_complete"])))
    prior = SimpleNamespace(address=8)
    recorder.submit(prior)
    pending.pop(0)[1](None)
    checkpoint = len(recorder.admitted)
    current = SimpleNamespace(address=9 if stage == "wrong-target" else 8)
    if stage != "no-op":
        recorder.submit(current)
    if stage == "complete":
        pending.pop(0)[1](None)
    display = Mock()

    def wait_completed(predicate, message):
        assert predicate(), message

    def display_current():
        selected = current_deliveries(recorder.admitted, checkpoint, lambda request: request.address == 8)
        finish_deliveries(selected, wait_completed)
        display(selected[0].request)

    if stage == "complete":
        display_current()
        display.assert_called_once_with(current)
    else:
        with pytest.raises(AssertionError):
            display_current()
        display.assert_not_called()


def test_preconstruction_sender_observer_covers_old_and_future_ports_without_changing_coalescing(monkeypatch):
    from types import SimpleNamespace
    from pytrain.protocol.constants import CommandScope
    from pytrain_ui.qt.cab_commands import CabThrottleIntent
    from pytrain_ui.qt.command_sender import QueuedCommandSender

    pending = []

    def original(target_sender, request, **kwargs):
        pending.append((target_sender, request, kwargs))

    namespace = {}
    previous_submit = QueuedCommandSender.submit
    with monkeypatch.context() as scoped:
        scoped.setattr(QueuedCommandSender, "submit", original)
        exec(compile(RECORDED_SENDERS_SETUP, "<actual recorded sender setup>", "exec"), namespace)
        scoped.setattr(QueuedCommandSender, "submit", namespace["observed_submit"])
        sender = object.__new__(QueuedCommandSender)
        sender._coalesce_throttles = True
        old_port = SimpleNamespace(send=sender.submit)
        old_request, new_request = object(), object()
        old_port.send(old_request)
        new_port = SimpleNamespace(send=sender.submit)
        new_port.send(new_request)
        records = namespace["admitted"](sender)
        assert [record.request for record in records] == [old_request, new_request]
        pending[0][2]["on_complete"](None)
        assert records[0].completed.is_set() and not records[1].completed.is_set()
        pending[1][2]["on_complete"](None)
        finish_deliveries(
            records, lambda predicate, _message: predicate() or pytest.fail("Current work did not finish")
        )
        intent = CabThrottleIntent(CommandScope.ENGINE, 8, 5, object())
        old_port.send(intent)
        assert pending[-1] == (sender, intent, {}), "Coalescing must retain its no-callback path"
        assert len(records) == 2, "A coalesced throttle must not be converted to an ordinary receipt"
    assert QueuedCommandSender.submit is previous_submit


# Invoke the actual controller methods with only timer/graphics/port seams replaced.
# noinspection PyProtectedMember
@pytest.mark.parametrize("stop_works", [False, True])
def test_captured_repeat_retirement_rejects_no_op_stop_and_stale_old_port(stop_works):
    from types import MethodType, SimpleNamespace
    from unittest.mock import Mock
    from pytrain_ui.qt.cab_controller import CabController

    operations = Mock()
    timer = SimpleNamespace(active=True)
    timer.isActive = lambda: timer.active

    def stop():
        operations.stop()
        if stop_works:
            timer.active = False

    timer.stop = stop
    old_port, new_port = Mock(), Mock()
    owner = object()
    cab = SimpleNamespace(
        _relative_throttle_owner=owner, _relative_throttle_timer=timer, _relative_speed=3, _command_port=old_port
    )
    cab.relativeThrottleChanged = SimpleNamespace(emit=lambda: operations.display(cab._relative_speed))
    cab._set_relative_speed = MethodType(CabController._set_relative_speed, cab)
    CabController._send_relative_speed(cab)
    old_port.set_relative_speed.assert_called_once_with(3)
    CabController._end_relative_throttle(cab)
    assert [call[0] for call in operations.mock_calls] == ["stop", "display", "display"]
    assert operations.display.call_args_list[0].args == (0,)
    if stop_works:
        assert_cab_released(cab)
    else:
        with pytest.raises(AssertionError, match="repeat timer must stop"):
            assert_cab_released(cab)
    cab._command_port = new_port
    CabController._send_relative_speed(cab)
    CabController.endRelativeThrottle(cab, owner)
    old_port.set_relative_speed.assert_called_once_with(3)
    new_port.set_relative_speed.assert_not_called()
    cab._relative_throttle_owner, cab._relative_speed = object(), 4
    CabController._send_relative_speed(cab)
    new_port.set_relative_speed.assert_called_once_with(4)


def test_all_sender_stale_phase_rejects_redirected_future_port_and_keeps_metadata(monkeypatch):
    from types import SimpleNamespace
    from pytrain_ui.qt.command_sender import QueuedCommandSender

    pending = []

    def submitted(sender, request, **kwargs):
        pending.append((sender, request, kwargs["on_complete"]))

    namespace = {}
    with monkeypatch.context() as scoped:
        scoped.setattr(QueuedCommandSender, "submit", submitted)
        exec(compile(RECORDED_SENDERS_SETUP, "<actual recorded sender setup>", "exec"), namespace)
        scoped.setattr(QueuedCommandSender, "submit", namespace["observed_submit"])
        old_sender, future_sender = object.__new__(QueuedCommandSender), object.__new__(QueuedCommandSender)
        old_sender._coalesce_throttles = future_sender._coalesce_throttles = True
        old_port, future_port = old_sender.submit, future_sender.submit
        old_request = SimpleNamespace(scope=None, address=8, method="set_relative_speed")
        future_request = SimpleNamespace(scope=None, address=9, method="set_relative_speed")
        old_port(old_request)
        pending[0][2](None)
        old_records = namespace["admitted"](old_sender)
        assert old_records[0].completed.is_set()
        checkpoint = len(namespace["all_admissions"])
        old_count = len(old_records)
        future_port(future_request)
        assert len(old_records) == old_count, "The old-port-only observation deliberately cannot see redirection"
        with pytest.raises(AssertionError, match="retired producer submitted") as failure:
            namespace["assert_no_new_admissions"](checkpoint)
        metadata = failure.value.args[0][1]
        assert metadata[0]["sender"] == id(future_sender) and metadata[0]["request"] == id(future_request)
        assert metadata[0]["address"] == 9 and metadata[0]["method"] == "set_relative_speed"


@pytest.mark.parametrize("fails", [False, True])
def test_observed_normal_queue_return_is_specific_and_follows_real_owner_close(monkeypatch, fails):
    from threading import Event
    from types import SimpleNamespace
    from pytrain_ui.qt.command_sender import QueuedCommandSender

    previous_submit, previous_worker = QueuedCommandSender.submit, QueuedCommandSender._run
    namespace = {}
    exec(compile(RECORDED_SENDERS_SETUP, "<actual recorded sender setup>", "exec"), namespace)
    entered = Event()

    def send():
        entered.set()
        if fails:
            raise OSError("Controlled queue transport error")

    with monkeypatch.context() as scoped:
        scoped.setattr(QueuedCommandSender, "submit", namespace["observed_submit"])
        scoped.setattr(QueuedCommandSender, "_run", namespace["observed_worker"])
        prior = QueuedCommandSender(coalesce_throttles=False)
        prior_entered = Event()
        prior.submit(SimpleNamespace(command="PRIOR", send=prior_entered.set))
        assert prior_entered.wait(2)
        prior.close()
        prior_return = namespace["normal_returns"][prior]
        assert prior_return.wait(2)
        sender = QueuedCommandSender(coalesce_throttles=False)
        try:
            sender.submit(SimpleNamespace(command="CURRENT", send=send))
            assert entered.wait(2)
            record = namespace["admitted"](sender)[0]
            assert record.completed.wait(2)
            assert record.error_type == ("OSError" if fails else None)
            assert record.completion_count == 1
            returned = namespace["normal_returns"][sender]
            assert returned is not prior_return and not returned.is_set()
            sender.close()
            assert returned.wait(2), "The selected original queue frame did not return after close"
            assert id(sender) not in namespace["normal_errors"]
        finally:
            sender.close()
            assert namespace["normal_returns"][sender].wait(2)
            namespace["normal_returns"].clear()
            namespace["ordinary_recorders"].clear()
    assert QueuedCommandSender.submit is previous_submit and QueuedCommandSender._run is previous_worker


@pytest.mark.parametrize("case", ["current", "wrong-owner", "wrong-interval", "ambiguous"])
def test_real_timer_selector_requires_exact_owner_repeat_and_interval(case):
    from types import SimpleNamespace

    namespace = {}
    exec(compile(RECORDED_SENDERS_SETUP, "<actual recorded sender setup>", "exec"), namespace)
    owner = SimpleNamespace(property=lambda name: {"repeatInterval": 200, "holdInterval": 150}.get(name))
    other_owner = object()

    def timer(parent, interval):
        values = {"repeat": True, "interval": interval}
        return SimpleNamespace(
            parent=lambda: parent,
            property=values.get,
            metaObject=lambda: SimpleNamespace(indexOfSignal=lambda _name: 1),
        )

    wrong_owner, wrong_interval = timer(other_owner, 200), timer(owner, 100)
    current = timer(owner, 200)
    children = [wrong_owner, wrong_interval]
    if case == "current":
        children.append(current)
    elif case == "ambiguous":
        children.extend([current, timer(owner, 200)])
    owner.children = lambda: children
    if case == "current":
        assert namespace["qml_timer"](owner, repeats=True) is current
    else:
        with pytest.raises(AssertionError, match="exact timer"):
            namespace["qml_timer"](owner, repeats=True)


@pytest.mark.parametrize("count", [7, 8])
@pytest.mark.parametrize("step_phase", [0, 1], ids=["trough", "step-key"])
def test_actual_hold_quota_cannot_borrow_admissions_from_late_completion(count, step_phase):
    import ast
    from types import SimpleNamespace
    from unittest.mock import Mock
    from tests.ui.test_qt_relative_step_holds import RELATIVE_HOLD_CHILD

    phases = []
    for owner in ast.walk(ast.parse(RELATIVE_HOLD_CHILD)):
        body = getattr(owner, "body", None)
        if not isinstance(body, list):
            continue
        for index, statement in enumerate(body):
            if (
                isinstance(statement, ast.Assign)
                and len(statement.targets) == 1
                and isinstance(statement.targets[0], ast.Name)
                and statement.targets[0].id == "held"
            ):
                phases.append(body[index : index + 3])
    assert len(phases) == 2
    records = [
        SimpleNamespace(request=SimpleNamespace(scope="ENGINE", address=1, method="set_relative_speed", args=(2,)))
        for _ in range(count)
    ]
    admitted_at_boundary = tuple(records)

    def delayed_completion(_selected):
        records.append(
            SimpleNamespace(request=SimpleNamespace(scope="ENGINE", address=1, method="set_relative_speed", args=(2,)))
        )

    completed = Mock(side_effect=delayed_completion)
    namespace = {
        "records": records,
        "checkpoint": 0,
        "expected": 2,
        "CommandScope": SimpleNamespace(ENGINE="ENGINE"),
        "current_deliveries": current_deliveries,
        "finish_deliveries": completed,
    }
    phase = compile(ast.Module(body=phases[step_phase], type_ignores=[]), "<actual hold admission phase>", "exec")
    if count == 7:
        with pytest.raises(AssertionError, match="original.*hold window"):
            exec(phase, namespace)
        completed.assert_not_called()
        assert tuple(records) == admitted_at_boundary
    else:
        exec(phase, namespace)
        completed.assert_called_once_with(admitted_at_boundary)
        assert namespace["held"] == admitted_at_boundary and len(records) == count + 1


@pytest.mark.parametrize("cancelled", [False, True])
def test_sender_teardown_clears_reference_ledgers_even_after_failed_delivery(cancelled):
    from types import SimpleNamespace
    from unittest.mock import Mock

    namespace = {}
    exec(compile(RECORDED_SENDERS_SETUP, "<actual sender teardown setup>", "exec"), namespace)
    recorder = SimpleNamespace(admitted=[object()])
    namespace["ordinary_recorders"][object()] = recorder
    namespace["coalesced_admissions"].append((object(), object()))
    namespace["normal_returns"][object()] = object()
    namespace["all_admissions"].append({"sender": 1, "request": 2})
    namespace["finish_deliveries"] = Mock(side_effect=AssertionError("failed delivery remains an error"))
    left, right = Mock(), Mock()
    cancellation = KeyboardInterrupt("cancelled first pane release")
    if cancelled:
        left.release.side_effect = cancellation
    expected_error = KeyboardInterrupt if cancelled else AssertionError
    with pytest.raises(expected_error) as failure:
        namespace["retire_recorded_deliveries"](SimpleNamespace(left=left, right=right))
    if cancelled:
        assert failure.value is cancellation
        assert "AssertionError" in failure.value.__notes__[0]
    else:
        assert str(failure.value) == "failed delivery remains an error"
    left.release.assert_called_once_with()
    right.release.assert_called_once_with()
    assert not recorder.admitted
    assert not namespace["ordinary_recorders"] and not namespace["coalesced_admissions"]
    assert not namespace["normal_returns"]
    assert namespace["all_admissions"] == [{"sender": 1, "request": 2}]


def test_actual_feedback_teardown_attempts_every_hook_after_retirement_and_disconnect_errors():
    import ast
    from types import SimpleNamespace
    from unittest.mock import Mock, call

    factory = next(
        node
        for node in ast.parse(FEEDBACK_REENTRY_CHILD).body
        if isinstance(node, ast.FunctionDef) and node.name == "factory"
    )
    checks = next(node for node in factory.body if isinstance(node, ast.FunctionDef) and node.name == "checks")
    cleanup = next(node for node in checks.body if isinstance(node, ast.Try)).finalbody
    operations, failures = Mock(), []
    operations.retire.side_effect = AssertionError("failed delivery")
    operations.changed0.side_effect = RuntimeError("failed first disconnect")
    catalogs = [
        SimpleNamespace(
            changed=SimpleNamespace(disconnect=getattr(operations, "changed" + str(index))),
            commandReceived=SimpleNamespace(disconnect=getattr(operations, "command" + str(index))),
        )
        for index in range(2)
    ]
    deck, changed, admitted_callback = object(), object(), object()
    namespace = {
        "deck": deck,
        "catalogs": catalogs,
        "roster_changed": changed,
        "roster_admitted": admitted_callback,
        "retire_recorded_deliveries": operations.retire,
        "traceback": SimpleNamespace(print_exc=Mock()),
        "failures": failures,
        "app": SimpleNamespace(quit=operations.quit),
    }
    exec(compile(ast.Module(body=cleanup, type_ignores=[]), "<actual feedback cleanup>", "exec"), namespace)
    assert operations.mock_calls == [
        call.retire(deck),
        call.changed0(changed),
        call.command0(admitted_callback),
        call.changed1(changed),
        call.command1(admitted_callback),
        call.quit(),
    ]
    assert failures == [True, True]


# Compare the actual observer against the actual production submit branch, without workers or graphics.
# noinspection PyProtectedMember
@pytest.mark.parametrize("request_kind", ["cab", "empty-ramp", "nonempty-ramp", "non-ramp"])
@pytest.mark.parametrize("coalesce", [False, True])
@pytest.mark.parametrize("completion", ["omitted", "none", "explicit"])
def test_sender_observer_preserves_actual_production_coalescing(request_kind: str, coalesce: bool, completion: str):
    from threading import Condition
    from types import SimpleNamespace
    from unittest.mock import Mock
    from pytrain.protocol.constants import CommandScope
    from pytrain.protocol.sequence.ramp_speed_req import RampSpeedReqBase
    from pytrain_ui.qt.cab_commands import CabThrottleIntent
    from pytrain_ui.qt.command_sender import QueuedCommandSender

    def sender():
        result = object.__new__(QueuedCommandSender)
        result._lock, result._closed, result._coalesce_throttles = Condition(), False, coalesce
        result._normal, result._submit_throttle = Mock(), Mock()
        result.delivery_group = SimpleNamespace(generation=7)
        return result

    if request_kind == "cab":
        request = CabThrottleIntent(CommandScope.ENGINE, 8, 5, object())
    else:
        request = Mock(spec=RampSpeedReqBase)
        request.scope, request.address, request.command = CommandScope.ENGINE, 8, None
        request.is_ramp = request_kind != "non-ramp"
        request.requests = [object()] if request_kind == "nonempty-ramp" else []
    callback = Mock() if completion == "explicit" else None
    kwargs: dict[str, object] = {"delay": 0.2}
    if completion != "omitted":
        kwargs["on_complete"] = callback
    direct, observed = sender(), sender()
    QueuedCommandSender.submit(direct, request, **kwargs)
    namespace = {}
    exec(compile(RECORDED_SENDERS_SETUP, "<actual coalescing observer>", "exec"), namespace)
    delegated = Mock(wraps=QueuedCommandSender.submit)
    namespace["original_submit"] = delegated
    namespace["observed_submit"](observed, request, **kwargs)
    assert observed._submit_throttle.called == direct._submit_throttle.called
    assert observed._normal.put.called == direct._normal.put.called
    if direct._submit_throttle.called:
        delegated.assert_called_once_with(observed, request, **kwargs)
        observed._submit_throttle.assert_called_once_with(request, {"delay": 0.2})
        assert namespace["coalesced_admissions"] == [(observed, request)]
        assert not namespace["ordinary_recorders"]
    else:
        assert not namespace["coalesced_admissions"]
        records = namespace["admitted"](observed)
        assert len(records) == 1 and records[0].request is request
        generation, accepted, send_kwargs, completed = observed._normal.put.call_args.args[0]
        assert generation == 7 and accepted is request and send_kwargs == {"delay": 0.2}
        assert not records[0].completed.is_set()
        completed(None)
        assert records[0].completed.is_set() and records[0].completion_count == 1
        if callback is not None:
            callback.assert_called_once_with(None)
        assert direct._normal.put.call_args.args[0][3] is callback
