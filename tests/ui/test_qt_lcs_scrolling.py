#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Exercise pointer scrolling and persistent overflow cues in Deck LCS editors."""

import sys

import pytest
from typing import Any

from tests.ui.native_deck_support import run_native_program

from tests.ui.native_deck_support import DECK_RUN, DECK_SETUP
from tests.ui.test_qt_relative_throttles import RECORDED_SENDERS_SETUP
from tests.ui.test_qt_command_sender import held_gate as held_gate
from tests.ui.test_qt_lcs_readback import lcs_readback as lcs_readback
from tests.ui.test_qt_lcs_readback import queued_lcs_readback as queued_lcs_readback


def apply_configuration_delivery(record, generation, queued, apply):
    """Apply only this admitted program after whole send return and exact queued reply."""
    assert record.request.completed.args[0] == generation, "A different configuration generation was admitted"
    assert record.completed.is_set() and record.completion_count == 1, "The accepted configuration has not returned"
    assert record.error_type is None and record.callback_error_type is None
    matching = [index for index, (current, _error) in enumerate(queued) if current == generation]
    assert len(matching) == 1, "The current configuration reply has not reached its queue"
    result = queued.pop(matching[0])
    apply(*result)
    return result[1]


# Run real QML and both Deck panes in the existing hardware-isolated window.
# Embedded Qt identifiers retain their framework spelling.
# noinspection SpellCheckingInspection
LCS_CHOOSER_SETUP = (
    DECK_SETUP
    + RECORDED_SENDERS_SETUP
    + r"""
import os
from time import monotonic, sleep
from PySide6.QtCore import QCoreApplication, QEvent, QMetaObject, QPoint
from PySide6.QtTest import QSignalSpy
from tests.ui.native_deck_support import wait_for_native_layout, wait_for_native_target
from tests.ui.snapshot_read_receipts import SnapshotReadReceipts
from tests.ui.native_accessory_timing import observed_signal, press_guard, timer_at
from tests.ui.test_qt_lcs_scrolling import apply_configuration_delivery
from PySide6.QtQml import QQmlEngine, QQmlExpression
from pytrain.pdi.pdi_req import PdiReq
from pytrain.pdi.bpc2_req import Bpc2Req
from pytrain.pdi.constants import Bpc2Action, PdiCommand
from pytrain.pdi.pdi_state_store import PdiStateStore
from pytrain.protocol.command_req import CommandReq

packet = PdiReq.from_bytes(bytes.fromhex("d1461a031a0000000202020303010100000000000000000075df"))
PdiStateStore().register_pdi_device(packet)
state = store.get_state(CommandScope.ACC, 26)
state.update(packet)
state.initialize(CommandScope.ACC, 26)
state.comp_data.road_name = "Wind Turbine #3"

def descendants(item):
    for child in item.childItems():
        yield child
        yield from descendants(child)

def evaluate(item, source):
    expression = QQmlExpression(QQmlEngine.contextForObject(item), item, source)
    result = expression.evaluate()
    assert not expression.hasError(), expression.error().toString()
    return result[0] if isinstance(result, tuple) else result

def top(flick):
    assert QMetaObject.invokeMethod(flick, "cancelFlick", Qt.DirectConnection)
    flick.setProperty("contentY", 0)
    wait_for_native_layout(flick.window(), lambda: (flick,))
    assert flick.property("contentY") == 0


def tap(window, device, item):
    item, point = wait_for_native_target(window, lambda: item)
    clicked = QSignalSpy(item.clicked)
    assert clicked.isValid() and clicked.count() == 0
    # Normal QtTest commits provide real window-system ordering; no guessed frame spacing.
    # FunctionButton's pressed binding can lag a synchronously accepted activation.
    QTest.touchEvent(window, device).press(0, point, window).commit()
    QTest.touchEvent(window, device).release(0, point, window).commit()
    wait_until(lambda: clicked.count() > 0, "The current touched control did not accept its tap")
    assert clicked.count()==1, "The accepted physical tap must activate only once"
    wait_for_native_layout(window, lambda: (window.contentItem(),))


def idle_scrollbar(window, scroll, bar, *, diagnostic=False):
    if diagnostic:
        QTest.qWait(800)
    else:
        # Exercise the actual idle source; AlwaysOn must keep the Basic style active.
        assert bar.setProperty("active", False)
        assert not bar.property("active")
        wait_for_native_layout(window, lambda: (scroll, bar, bar.property("contentItem")))
        assert bar.property("contentItem").property("state") == "active"
    assert bar.isVisible() and bar.property("contentItem").opacity() >= .7, (
        "The scrollbar must remain visible while idle")
    assert evaluate(scroll, "ScrollBar.vertical.policy === ScrollBar.AlwaysOn")

def observe_addresses(controller):
    loader = controller._address_loader
    reads = SnapshotReadReceipts(loader._read, loader._submit, loader._closed)
    loader._read, loader._submit = reads.read, reads.submit
    loader.ready.connect(reads.published)
    return loader, reads


def finish_addresses(observation, checkpoint):
    _loader, reads = observation
    wait_until(lambda: any(reads.worker_complete(request) and reads.worker_returned(request)
                           and reads.delivered(request) for request in reads.requests[checkpoint:]),
               "The current LCS address read did not return and publish")


def retire_addresses(observation):
    from tests.ui.worker_return_receipts import cleanup_owned
    loader, reads = observation
    def returned():
        loader.close()
        wait_until(lambda: all(reads.worker_returned(request) for request in reads.requests),
                   "The observed LCS address workers did not retire")
        QCoreApplication.sendPostedEvents(loader, QEvent.Type.MetaCall)
    def disconnect():
        assert loader.ready.disconnect(reads.published) is not False
    def restore():
        loader._read, loader._submit = reads._read, reads._submit
    cleanup_owned(returned,disconnect,restore)
    assert all(request.error is None and request.read_finished.is_set() for request in reads.requests)
    for request in reads.requests:
        reads.assert_discarded(request)



"""
)

# noinspection SpellCheckingInspection
LCS_SCROLL_CHILD = (
    LCS_CHOOSER_SETUP
    + r"""
import faulthandler

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        address_observations = []
        try:
            window = native_window(app, 'deck')
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            device = QTest.createTouchDevice()
            CommandReq.send.reset_mock()
            PdiReq.send.reset_mock()
            for target, pane, other in (("left", deck.left, deck.right), ("right", deck.right, deck.left)):
                deck.focusPane(target)
                pane.evaluate('window.changeScope("ACCESSORY", false)')
                catalog = pane.controllers["accessoryCatalogController"]
                key = next(row["key"] for row in catalog.rows
                           if row["primaryTmccId"] == 26 and row["kind"] == "AMC2")
                pane.workspace.setProperty("activeAccessoryKey", key)
                pane.workspace.setProperty("accessoryOperatingVisible", True)
                configure, _ = wait_for_native_target(window,
                    lambda: visual_named(pane.workspace, "configureAccessoryDeviceInTabs"))
                assert configure and configure.isVisible()
                panel = pane.evaluate("accessoryLcsConfig")
                opened = QSignalSpy(panel.opened)
                assert opened.isValid()
                controller = pane.controllers["lcsConfigController"]
                observation = observe_addresses(controller)
                address_observations.append(observation)
                tap(window, device, configure)
                wait_until(lambda: opened.count() > 0, "The current LCS popup did not open")
                assert panel.property("visible") and panel.property("page") == 2
                assert controller.deviceKey == "amc2" and controller.baseId == 26
                wait_for_native_layout(window, lambda: (panel.property("contentItem"),))
                scroll = panel.findChild(QObject, "lcsDeviceOptionsScroll")
                flick = scroll.property("contentItem")
                assert flick.property("contentHeight") > flick.height()
                hint = panel.findChild(QObject, "lcsConfigurationScrollHint")
                bar = evaluate(scroll, "ScrollBar.vertical")
                top(flick)
                assert hint.isVisible() and hint.property("text") == "More below ▼"
                idle_scrollbar(window, scroll, bar, diagnostic=os.environ.get("LCS_IDLE_DIAGNOSTIC") == "1")
                evaluate(panel, "controllerMove(1)")
                highlight = panel.findChild(QObject, "lcsControllerHighlight")
                selected = panel.property("controllerHighlight")
                assert highlight.isVisible() and selected is not None

                def check_highlight():
                    actual = highlight.mapToScene(QPointF(0, 0))
                    expected = selected.mapToScene(QPointF(0, 0))
                    assert abs(actual.x() - expected.x()) < .5 and abs(actual.y() - expected.y()) < .5, (
                        "The controller highlight must follow its selected field during pointer scrolling")
                    assert abs(highlight.width() - selected.width()) < .5
                    assert abs(highlight.height() - selected.height()) < .5

                for use_touch, start_on_button in ((False, False), (False, True), (True, False), (True, True)):
                    top(flick)
                    check_highlight()
                    if start_on_button:
                        buttons = [item for item in descendants(flick)
                                   if item.property("controllerChoice") and item.isVisible()
                                   and (80 < item.mapToItem(flick, item.boundingRect().center()).y()
                                        < flick.height() - 30)]
                        assert buttons
                        point = buttons[-1].mapToScene(buttons[-1].boundingRect().center()).toPoint()
                    else:
                        point = flick.mapToScene(QPointF(flick.width() - 30, flick.height() * .8)).toPoint()
                    before = controller.options
                    def press_current():
                        if use_touch:
                            QTest.touchEvent(window, device).press(0, point, window).commit()
                        else:
                            QTest.mousePress(window, Qt.LeftButton, pos=point)
                    if start_on_button:
                        button=buttons[-1]
                        guard=press_guard(button)
                        settle=timer_at(guard,180)
                        if button.property("activateOnRelease"):
                            assert not settle.property("running")
                            admissions=QSignalSpy(settle.runningChanged)
                            assert admissions.isValid() and admissions.count()==0
                            press_current()
                            wait_for_native_layout(window, lambda: (flick,button))
                            assert not settle.property("running") and admissions.count()==0
                            assert not guard.property("committed"), (
                                "A release-only choice cannot commit during its press")
                        else:
                            with observed_signal(settle.triggered) as delayed:
                                press_current()
                                delayed.wait()
                    else:
                        press_current()
                        wait_for_native_layout(window, lambda: (flick,))
                    if os.environ.get("LCS_IDLE_DIAGNOSTIC")=="1":
                        QTest.qWait(250 if start_on_button else 20)
                    for distance in (25, 55, 90, 130):
                        position = point - QPoint(0, distance)
                        if use_touch:
                            QTest.touchEvent(window, device).move(0, position, window).commit()
                        else:
                            QTest.mouseMove(window, position)
                        wait_for_native_layout(window, lambda: (flick,highlight,selected))
                    position = point - QPoint(0, 130)
                    if use_touch:
                        QTest.touchEvent(window, device).release(0, position, window).commit()
                    else:
                        QTest.mouseRelease(window, Qt.LeftButton, pos=position)
                    wait_until(lambda: not flick.property("moving"), "The current flick did not finish")
                    wait_for_native_layout(window, lambda: (flick, highlight, selected))
                    assert flick.property("contentY") > 20, (target, use_touch, start_on_button)
                    assert controller.options == before, (
                        "Dragging across an option must not change it", target, use_touch, start_on_button,
                        before, controller.options)
                    check_highlight()
                assert QMetaObject.invokeMethod(flick, "cancelFlick", Qt.DirectConnection)
                maximum_scroll = flick.property("contentHeight") - flick.height()
                flick.setProperty("contentY", maximum_scroll / 2)
                wait_for_native_layout(window, lambda: (flick, hint))
                assert hint.property("text") == "More below ▼", "Keep one forward cue while mid-scroll"
                flick.setProperty("contentY", maximum_scroll)
                wait_for_native_layout(window, lambda: (flick, hint))
                assert hint.property("text") == "▲ More above"
                top(flick)
                with patch.object(pane.cab, "setControllerTargetSpeed") as speed:
                    deck._router.clear()
                    deck._router.handle(DeckAction("throttle", target, -1.0, "changed"))
                    deck._router.tick(100.0)
                    deck._router.tick(100.25)
                    deck._router.handle(DeckAction("throttle", target, 0.0, "changed"))
                    assert flick.property("contentY") > 0, "The joystick must still scroll LCS options"
                    speed.assert_not_called()
                top(flick)
                option = next(item for item in descendants(flick)
                              if item.property("controllerChoice") and item.isVisible()
                              and not item.property("selected")
                              and 0 < item.mapToItem(flick, item.boundingRect().center()).y() < flick.height())
                before = controller.options
                tap(window, device, option)
                assert controller.options != before, "An ordinary option tap must still select it"
                # Other-pane touch input stays available while the editor is open.
                switch = visual_named(other.workspace, "scopeButton-SWITCH")
                tap(window, device, switch)
                assert other.workspace.property("activeScope") == "SWITCH" and panel.property("visible")
                for page, name in ((1, "lcsDeviceDetailsScroll"), (3, "lcsDeviceReviewScroll")):
                    panel.setProperty("page", page)
                    wait_for_native_layout(window, lambda: (panel.property("contentItem"),))
                    other_scroll = panel.findChild(QObject, name)
                    assert other_scroll.isVisible()
                    overflow = other_scroll.property("contentHeight") > other_scroll.property("availableHeight") + .5
                    assert hint.isVisible() == overflow
                    if overflow:
                        assert evaluate(other_scroll, "ScrollBar.vertical.policy === ScrollBar.AlwaysOn")
                panel.setProperty("page", 0)
                wait_for_native_layout(window, lambda: (panel.property("contentItem"),))
                selection = panel.findChild(QObject, "lcsDeviceSelection")
                footer = panel.findChild(QObject, "lcsConfigurationFooter")
                content = panel.property("contentItem")
                footer_top = footer.mapToItem(content, QPointF(0, 0)).y()
                footer_bottom = footer.mapToItem(content, QPointF(0, footer.height())).y()
                assert footer_bottom <= content.height() + 1, "The first-page actions must stay inside the editor"
                assert selection.mapToItem(content, QPointF(0, selection.height())).y() <= footer_top
                assert not hint.isVisible(), "All module types must fit without a scrolling hint"
                choices = [item for item in descendants(selection)
                           if item.objectName().startswith("lcsDeviceChoice-") and item.isVisible()]
                assert len(choices) == 5
                positions = [item.mapToItem(selection, QPointF(0, 0)).y() for item in choices]
                for button, position in zip(choices, positions):
                    assert button.height() >= 44, "Keep every module choice large enough for touch"
                    assert position >= 0 and position + button.height() <= selection.height() + 1, (
                        "All five module choices must stay visible above the footer")
                pane.scroll_lcs_config(100)
                pane.move_lcs_config(True)
                assert positions == [item.mapToItem(selection, QPointF(0, 0)).y() for item in choices], (
                    "Controller navigation must not pan the fixed module choices")
                for button in choices:
                    tap(window, device, button)
                    expected_key = button.property("modelData")["key"]
                    wait_until(lambda: controller.deviceKey == expected_key,
                               "Every visible module type must be selectable without scrolling")
                    for choice in choices:
                        bottom = choice.mapToItem(selection, QPointF(0, choice.height())).y()
                        assert choice.height() >= 44 and bottom <= selection.height() + 1, (
                            "Module warnings must leave all five touch targets visible")
                # Mode changes must update the shown ID; incomplete typed edits stay intact.
                controller.selectDevice("asc2")
                controller.selectMode("acc_1")
                controller.setBaseId(98)
                evaluate(panel, "showDeviceDetails()")
                field = panel.findChild(QObject, "lcsBaseTmccId")
                assert field.property("text") == "98"
                controller.selectMode("acc_8")
                wait_for_native_layout(window, lambda: (field,))
                assert controller.baseId == 91 and field.property("text") == "91"
                field.forceActiveFocus()
                QTest.keyClick(window, Qt.Key_A, Qt.ControlModifier)
                QTest.keyClick(window, Qt.Key_Backspace)
                assert field.property("text") == ""
                checkpoint = len(observation[1].requests)
                revision = controller._edit_revision
                controller.refreshModules()
                finish_addresses(observation, checkpoint)
                assert controller._edit_revision == revision and controller.deviceKey == "asc2"
                wait_for_native_layout(window, lambda: (field,))
                assert field.property("text") == "", "Late metadata must preserve an unfinished typed ID"
                pane.evaluate("accessoryLcsConfig.close()")
                # Untouched controls discovered after opening become the initial draft.
                address = 60 if target == "left" else 70
                opened = QSignalSpy(panel.opened)
                pane.evaluate('accessoryLcsConfig.openForModule("bpc2", ' + str(address) + ', "ACC")')
                wait_until(lambda: opened.count() > 0, "The current BPC2 editor did not open")
                assert controller.deviceKey == "bpc2" and controller.baseId == address
                wait_for_native_layout(window, lambda: (panel.property("contentItem"), field))
                assert not panel.property("hasUnsavedChanges")
                packet = Bpc2Req(address, PdiCommand.BPC2_RX, Bpc2Action.CONFIG, mode=2, restore=True)
                PdiStateStore().register_pdi_device(Bpc2Req(packet.as_bytes))
                checkpoint = len(observation[1].requests)
                revision = controller._edit_revision
                controller.refreshModules()
                finish_addresses(observation, checkpoint)
                assert controller._edit_revision == revision and controller.baseId == address
                wait_for_native_layout(window, lambda: (panel.property("contentItem"), field))
                assert next(option for option in controller.options if option["key"] == "restore")["checked"]
                assert not panel.property("hasUnsavedChanges"), "Initial discovery must not count as a user edit"
                assert field.property("text") == str(address)
                pane.evaluate("accessoryLcsConfig.close()")
            CommandReq.send.assert_not_called()
            PdiReq.send.assert_not_called()
            assert not any(recorder.admitted for recorder in ordinary_recorders.values())
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            for observation in address_observations:
                try:
                    retire_addresses(observation)
                except BaseException:
                    traceback.print_exc()
                    failures.append(True)
            normal_returns.clear()
            app.quit()
    when_native_ready(app, checks,
                      window_query=lambda: native_window(app, 'deck'),
                      on_failure=failures.append)
    return app
"""
    + DECK_RUN.replace(
        'with patch("PySide6.QtGui.QGuiApplication"',
        'with patch.object(QueuedCommandSender, "submit", observed_submit), '
        'patch.object(QueuedCommandSender, "_run", observed_worker), patch("PySide6.QtGui.QGuiApplication"',
    )
)


@pytest.mark.qt_gui
def test_deck_lcs_editor_scrolls_by_touch_mouse_and_joystick_with_visible_overflow_cues() -> None:
    result = run_native_program(
        LCS_SCROLL_CHILD,
        timeout=60,
        environment={"LCS_IDLE_DIAGNOSTIC": "0"},
        periodic_tracebacks=True,
        traceback_interval=45,
        repeat_tracebacks=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Binding loop detected" not in result.stderr, result.stderr
    assert "TypeError:" not in result.stderr, result.stderr
    assert "ReferenceError:" not in result.stderr, result.stderr


# These private sender identities are observed before any delivery or display action.
# noinspection PyProtectedMember
def focused_lcs_targets(window, controller, cab):
    """Resolve the actual configuration and opposite command owner, never a substitute pane."""
    panel, view = window.property("configurationPanel"), window.property("operatingCab")
    owner, other_owner = window.property("configurationOwner"), window.property("operatingOwner")
    assert panel is not None and view is not None and owner is not None and other_owner is not None
    assert owner is not other_owner, "The configuration and operating controls need distinct owners"
    assert panel.property("popupOwner") is owner and panel.property("controller") is controller
    assert view.parentItem() is other_owner and view.property("cab") is cab and view.window() is window
    assert controller._command_sender is not cab.request_sender.__self__, (
        "The opposite owner needs an independent sender"
    )
    return panel, view


def close_focused_lcs_resources(actions):
    """Destructive fixture teardown only; attempt each owner and preserve primary cancellation."""
    primary, errors = sys.exception(), []
    for close in actions:
        try:
            close()
        except BaseException as error:
            errors.append(error)
    if primary is not None:
        for error in errors:
            primary.add_note("Focused LCS cleanup also failed: " + type(error).__name__)
    elif errors:
        cancellation = next((error for error in errors if not isinstance(error, Exception)), None)
        raise cancellation if cancellation is not None else errors[0]


# Construct only the production controls exercised by the transport/close scenario.
# The complete two-workspace integration remains LCS_SCROLL_CHILD above.
# noinspection SpellCheckingInspection
LCS_FOCUSED_RUN = r'''
from importlib.resources import files
from PySide6.QtCore import QUrl
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtQuickControls2 import QQuickStyle
from shiboken6 import delete
from pytrain_ui.qt.cab_controller import CabController
from pytrain_ui.qt.selection_controller import SelectedEngineController
from pytrain_ui.qt.state_info_controller import StateInfoController
from pytrain_ui.qt.lcs_controller import LcsConfigController
from pytrain_ui.qt.qml_runtime import configure_qml_memory
from tests.ui.test_qt_lcs_scrolling import close_focused_lcs_resources

with patch.object(QueuedCommandSender, "submit", observed_submit), \
     patch.object(QueuedCommandSender, "_run", observed_worker), \
     patch("pytrain.comm.command_listener.CommandDispatcher.get", return_value=Mock()), \
     patch("pytrain.protocol.command_req.CommandReq.send"), \
     patch("pytrain.protocol.sequence.ramp_speed_req.RampSpeedReq.send"), \
     patch("pytrain.pdi.pdi_req.PdiReq.send"), \
     patch("pytrain_ui.qt.session.save_engine"):
    configure_qml_memory()
    QQuickStyle.setStyle("Basic")
    app = factory([])
    program_sender = QueuedCommandSender(coalesce_throttles=False)
    cab_sender = QueuedCommandSender()
    focused_lcs = LcsConfigController(command_sender=program_sender, background_refresh=True)
    focused_cab = CabController(CommandScope.ENGINE, 1, remember_initial=False,
                               request_sender=cab_sender.submit, background_refresh=True)
    focused_selection = SelectedEngineController(focused_cab, background_refresh=True)
    focused_info = StateInfoController(background_refresh=True)
    engine = QQmlApplicationEngine()
    context = engine.rootContext()
    context.setContextProperty("startFullscreen", False)
    context.setContextProperty("focusedLcs", focused_lcs)
    context.setContextProperty("focusedCab", focused_cab)
    context.setContextProperty("focusedSelection", focused_selection)
    context.setContextProperty("focusedInfo", focused_info)
    qml_directory = QUrl.fromLocalFile(str(files("pytrain_ui.qt.qml"))).toString()
    source = """import QtQuick
import """ + '"' + qml_directory + '"' + """ as Production
Production.CabWindow {
    id: host
    objectName: "standalonePanelWindow"
    width: 1280; height: 800
    property var configurationPanel: configuration
    property Item configurationOwner: leftOwner
    property Item operatingCab: cabView
    property Item operatingOwner: rightOwner
    Item {
        id: leftOwner
        x: 3; y: 3; width: (host.width - 2) / 2 - 6; height: host.height - 6
        Production.LcsConfig {
            id: configuration
            parent: leftOwner
            popupOwner: leftOwner
            controller: focusedLcs
            steamDeckLayout: true
        }
    }
    Item {
        id: rightOwner
        x: (host.width + 2) / 2 + 3; y: 3
        width: (host.width - 2) / 2 - 6; height: host.height - 6
        Production.CabView {
            id: cabView
            anchors.fill: parent
            cab: focusedCab
            selection: focusedSelection
            infoController: focusedInfo
            deckLayout: true
        }
    }
}
"""
    try:
        engine.loadData(source.encode(), QUrl("file:///focused-lcs-transport.qml"))
        assert len(engine.rootObjects()) == 1
        result = app.exec()
        assert result == 0
    finally:
        # Product close/nonblocking behavior is asserted in checks before this destructive cleanup.
        close_focused_lcs_resources((focused_lcs.close, focused_selection.close, focused_info.shutdown,
                                    focused_cab.close, program_sender.close, cab_sender.close,
                                    lambda: delete(engine)))
assert not failures
sys.exit(0)
'''


# Block an actual request.send boundary while the real Qt application stays live.
# Embedded Qt identifiers retain their framework spelling.
# noinspection SpellCheckingInspection
LCS_DELIVERY_CHILD = (
    LCS_CHOOSER_SETUP
    + r"""
from threading import Event, current_thread
from tests.ui.test_qt_command_sender import sender_thread_returned
from tests.ui.worker_return_receipts import cleanup_owned
from shiboken6 import isValid
from tests.ui.test_qt_lcs_scrolling import focused_lcs_targets

started, unblock, expired, other_command = (Event() for _ in range(4))
configuration_workers=[]

def send(request, **_kwargs):
    if request.scope == CommandScope.ACC and request.address == 26 and not started.is_set():
        configuration_workers.append(current_thread())
        started.set()
        if not unblock.wait(3):
            expired.set()
            raise AssertionError("The current LCS transport must be explicitly released")
    elif request.scope == CommandScope.ENGINE:
        other_command.set()

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        controller, original_apply, capture = None, None, None
        records, bell_records = [], []
        queued = []
        def capture_result(generation, error):
            # Queued reply bookkeeping never reads a QObject or model.
            queued.append((generation, error))
        try:
            window = native_window(app, 'standalone')
            assert isinstance(window, QQuickWindow)
            controller = focused_lcs
            panel, cab_view = focused_lcs_targets(window, controller, focused_cab)
            opened = QSignalSpy(panel.opened)
            assert opened.isValid()
            evaluate(panel, 'openForModule("amc2",26,"ACC")')
            wait_until(lambda: opened.count() > 0, "The current configuration popup did not open")
            assert panel.property("controller") is controller
            assert controller.deviceKey == "amc2" and controller.baseId == 26
            original_apply = controller._on_configuration_delivered
            assert controller.configurationDelivered.disconnect(original_apply) is not False
            capture = capture_result
            controller.configurationDelivered.connect(capture, Qt.QueuedConnection)
            # A queued prior reply cannot acknowledge the newly admitted program.
            prior_generation = controller._configure_generation - 1
            controller.configurationDelivered.emit(prior_generation, "")
            wait_until(lambda: queued == [(prior_generation, "")])
            records = admitted(controller._command_sender)
            bell_records = admitted(focused_cab.request_sender.__self__)
            checkpoint = len(records)
            panel.setProperty("page", 3)
            window.resize(1280, 600)
            wait_for_native_layout(window, lambda: (panel.property("contentItem"),))
            footer = panel.findChild(QObject, "lcsConfigurationFooter")
            configure = next(item for item in footer.childItems()
                             if item.isVisible() and item.property("text") == "Configure")
            device = QTest.createTouchDevice()
            with patch.object(CommandReq, "send", send):
                tap(window, device, configure)
                assert not expired.is_set(), "Configure must return before its transport acknowledgment arrives"
                generation = controller._configure_generation
                selected = current_deliveries(records, checkpoint,
                    lambda request: request.completed.args[0] == generation)
                assert len(selected) == 1
                record = selected[0]
                assert all(request.scope == CommandScope.ACC and request.address == 26
                           for request, _delay in record.request.requests)
                wait_until(started.is_set)
                assert not record.completed.is_set() and not unblock.is_set()
                assert controller.configureState == "polling"
                scroll = panel.findChild(QObject, "lcsDeviceReviewScroll")
                flick = scroll.property("contentItem")
                assert flick.property("contentHeight") > flick.height(), "Exercise an overflowing review page"
                top(flick)
                meta = flick.metaObject()
                moved = QSignalSpy(flick, meta.method(meta.indexOfSignal("contentYChanged()")))
                assert moved.isValid()
                point = flick.mapToScene(QPointF(flick.width() / 2, flick.height() * .8)).toPoint()
                QTest.touchEvent(window, device).press(0, point, window).commit()
                for distance in (25, 55, 90):
                    QTest.touchEvent(window, device).move(0, point - QPoint(0, distance), window).commit()
                    wait_for_native_layout(window, lambda: (flick,))
                QTest.touchEvent(window, device).release(0, point - QPoint(0, 90), window).commit()
                wait_until(lambda: moved.count() > 0, "The current review drag did not scroll")
                wait_for_native_layout(window, lambda: (flick,))
                assert flick.property("contentY") > 20, "Review scrolling must work while the transport waits"
                wait_until(lambda: focused_cab.scope == "ENGINE" and focused_cab.tmccId > 0
                           and focused_cab._pending_target is None)
                bell, _ = wait_for_native_target(window, lambda: visual_named(cab_view, "actionControl_bell"))
                bell_checkpoint = len(bell_records)
                bell_target = focused_cab.tmccId
                tap(window, device, bell)
                current_bell = current_deliveries(bell_records, bell_checkpoint,
                    lambda request: request.scope == CommandScope.ENGINE and request.address == bell_target
                    and request.method == "perform" and request.args == ("bell",))
                finish_deliveries(current_bell)
                assert other_command.is_set()
                assert not unblock.is_set() and not expired.is_set(), "Other-pane commands must have their own sender"
                worker_returned = normal_returns[controller._command_sender]
                assert not worker_returned.is_set()
                controller.close()
                assert isValid(controller)
                assert controller._closed and controller._configure_generation != generation
                assert controller.configureState == ""
                assert not unblock.is_set() and not expired.is_set(), "Closing must never wait for the transport"
                unblock.set()
                finish_deliveries(selected)
                wait_until(worker_returned.is_set, "The selected closed sender's original queue frame did not return")
                assert len(configuration_workers)==1
                sender_thread_returned(configuration_workers[0])
                assert isValid(controller) and id(controller._command_sender) not in normal_errors
                wait_until(lambda: any(current == generation for current, _error in queued),
                           "The current whole program reply did not reach its queue")
                assert not expired.is_set()
                assert apply_configuration_delivery(record, generation, queued, original_apply) == ""
                original_apply(*queued.pop(0))
                assert controller.configureState == "", "A late send completion must not reopen closed feedback"
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            unblock.set()
            try:
                # Failure cleanup is destructive; product close was asserted above before release.
                if controller is not None:
                    controller.close()
                finish_deliveries(tuple(records) + tuple(bell_records))
                if controller is not None:
                    returned = normal_returns[controller._command_sender]
                    wait_until(returned.is_set, "The selected sender did not retire during test cleanup")
                cleanup_owned(*(lambda worker=worker: sender_thread_returned(worker)
                                for worker in configuration_workers))
            except BaseException:
                traceback.print_exc()
                failures.append(True)
            finally:
                try:
                    if controller is not None and capture is not None:
                        try:
                            assert controller.configurationDelivered.disconnect(capture) is not False
                        finally:
                            controller.configurationDelivered.connect(original_apply, Qt.QueuedConnection)
                except BaseException:
                    traceback.print_exc()
                    failures.append(True)
                finally:
                    for recorder in ordinary_recorders.values():
                        recorder.admitted.clear()
                    ordinary_recorders.clear()
                    normal_returns.clear()
                    app.quit()
    when_native_ready(app, checks,
                      window_query=lambda: native_window(app, 'standalone'),
                      on_failure=failures.append)
    return app
"""
    + LCS_FOCUSED_RUN
)


@pytest.mark.qt_gui
def test_lcs_configuration_transport_wait_keeps_scroll_other_pane_and_shutdown_responsive() -> None:
    result = run_native_program(LCS_DELIVERY_CHILD, timeout=20, environment={"LCS_IDLE_DIAGNOSTIC": "0"})
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Binding loop detected" not in result.stderr, result.stderr
    assert "TypeError:" not in result.stderr, result.stderr
    assert "ReferenceError:" not in result.stderr, result.stderr


# This test controls only the selected configurator's queued reply and sender callback.
# noinspection PyProtectedMember
@pytest.mark.parametrize(
    "stage", ["held", "prior-only", "queued-before-return", "wrong-generation", "current", "closed", "error"]
)
def test_configuration_apply_requires_current_whole_program_and_exact_reply(
    queued_lcs_readback, monkeypatch, stage: str
):
    from unittest.mock import Mock
    from PySide6.QtCore import Qt
    from pytrain.protocol.command_req import CommandReq
    from tests.ui.delivery_support import DeliveryRecorder
    from tests.ui.native_deck_support import wait_until

    controller, _app, send, single_shot, sender = queued_lcs_readback
    pending, queued = [], []
    original_submit = sender.submit
    original_submit.side_effect = lambda payload, **kwargs: pending.append((payload, kwargs["on_complete"]))
    recorder = DeliveryRecorder(original_submit)
    original_apply = controller._on_configuration_delivered
    assert controller.configurationDelivered.disconnect(original_apply) is not False

    def captured(reply_generation, reply_error):
        queued.append((reply_generation, reply_error))

    controller.configurationDelivered.connect(captured, Qt.ConnectionType.QueuedConnection)
    apply = Mock(wraps=original_apply)
    try:
        with monkeypatch.context() as scoped:
            scoped.setattr(sender, "submit", recorder.submit)
            if stage == "prior-only":
                assert controller.configure() == ""
                pending[0][0].send()
                pending[0][1](None)
                prior = recorder.admitted[0]
                wait_until(lambda: bool(queued))
                assert prior.completed.is_set()
            assert controller.configure() == ""
            generation = controller._configure_generation
            record = recorder.admitted[-1]
            request, completed = pending[-1]
            assert request is record.request
            if stage not in {"held", "prior-only"}:
                if stage == "error":
                    scoped.setattr(CommandReq, "send", Mock(side_effect=OSError("Controlled configuration error")))
                request.send()
                wait_until(lambda: any(current == generation for current, _error in queued))
            if stage not in {"held", "prior-only", "queued-before-return"}:
                completed(None)
            if stage == "closed":
                controller.close()
                assert controller.configureState == "" and controller._configure_generation != generation
            if stage in {"held", "prior-only", "queued-before-return", "wrong-generation"}:
                with pytest.raises(AssertionError):
                    apply_configuration_delivery(record, generation + (stage == "wrong-generation"), queued, apply)
                apply.assert_not_called()
                single_shot.assert_not_called()
            else:
                error = apply_configuration_delivery(record, generation, queued, apply)
                apply.assert_called_once_with(generation, error)
                if stage == "current":
                    assert send.called and controller.configureState == "polling"
                    single_shot.assert_called_once()
                    assert error == ""
                elif stage == "closed":
                    assert controller.configureState == ""
                    single_shot.assert_not_called()
                else:
                    assert "Controlled configuration error" in error and controller.configureState == "error"
                    single_shot.assert_not_called()
    finally:
        try:
            assert controller.configurationDelivered.disconnect(captured) is not False
        finally:
            try:
                controller.configurationDelivered.connect(original_apply, Qt.ConnectionType.QueuedConnection)
            finally:
                recorder.admitted.clear()
                pending.clear()
                queued.clear()
                original_submit.reset_mock(side_effect=True)
                sender.reset_mock()
                single_shot.reset_mock()


@pytest.mark.parametrize("outcome", ["current", "no-op", "wrong-target"])
def test_actual_lcs_tap_orders_current_input_before_paint_and_rejects_no_op(outcome):
    import ast
    from types import SimpleNamespace
    from unittest.mock import Mock

    operations = Mock()
    item, point, root, device = (
        SimpleNamespace(clicked=object(), property=lambda _name: False),
        object(),
        object(),
        object(),
    )
    window = SimpleNamespace(contentItem=lambda: root)
    observed = {"current": 0, "other": 0}
    receipt = SimpleNamespace(isValid=lambda: True, count=lambda: observed["current"])

    def target(current_window, resolve):
        operations.target(current_window)
        assert resolve() is item
        return item, point

    def spy(signal):
        operations.observe(signal)
        assert signal is item.clicked
        return receipt

    class Touch:
        phase = ""

        def press(self, *args):
            operations.press(*args)
            self.phase = "press"
            return self

        def release(self, *args):
            operations.release(*args)
            self.phase = "release"
            return self

        def commit(self):
            operations.commit(self.phase)
            if self.phase == "release" and outcome == "current":
                observed["current"] += 1
            elif self.phase == "release" and outcome == "wrong-target":
                observed["other"] += 1

    def wait_current(predicate, message):
        operations.wait()
        assert predicate(), message

    input_api = SimpleNamespace(touchEvent=lambda _window, _device: Touch())
    # The extracted function resolves the real Qt API identifier through this namespace.
    # noinspection SpellCheckingInspection
    namespace: dict[str, Any] = {
        "wait_for_native_target": target,
        "QSignalSpy": spy,
        "QTest": input_api,  # noinspection SpellCheckingInspection
        "wait_until": wait_current,
        "wait_for_native_layout": operations.paint,
    }
    function = next(
        node for node in ast.parse(LCS_CHOOSER_SETUP).body if isinstance(node, ast.FunctionDef) and node.name == "tap"
    )
    exec(compile(ast.Module(body=[function], type_ignores=[]), "<actual LCS tap helper>", "exec"), namespace)
    tap_current = namespace["tap"]
    if outcome == "current":
        tap_current(window, device, item)
        assert [call[0] for call in operations.mock_calls] == [
            "target",
            "observe",
            "press",
            "commit",
            "release",
            "commit",
            "wait",
            "paint",
        ]
        operations.press.assert_called_once_with(0, point, window)
        operations.release.assert_called_once_with(0, point, window)
        assert operations.paint.call_args.args[0] is window
        assert operations.paint.call_args.args[1]() == (root,)
    else:
        with pytest.raises(AssertionError, match="current touched control"):
            tap_current(window, device, item)
        operations.paint.assert_not_called()


@pytest.mark.parametrize("stage", ["close", "terminal-wait", "disconnect"])
def test_actual_address_retirement_restores_hooks_and_preserves_primary_failure(stage):
    import ast
    from types import SimpleNamespace
    from unittest.mock import Mock

    retire = next(
        node
        for node in ast.parse(LCS_CHOOSER_SETUP).body
        if isinstance(node, ast.FunctionDef) and node.name == "retire_addresses"
    )
    primary = KeyboardInterrupt("original close cancellation") if stage == "close" else AssertionError("terminal wait")
    loader = SimpleNamespace(
        close=Mock(), ready=SimpleNamespace(disconnect=Mock()), _read="instrumented read", _submit="instrumented submit"
    )
    reads = SimpleNamespace(requests=[], published=object(), _read=object(), _submit=object())
    waiter = Mock()
    if stage == "close":
        loader.close.side_effect = primary
    elif stage == "terminal-wait":
        waiter.side_effect = primary
    if stage != "disconnect":
        loader.ready.disconnect.side_effect = RuntimeError("secondary disconnect")
    else:
        loader.ready.disconnect.return_value = False
    namespace: dict[str, Any] = {
        "wait_until": waiter,
        "QCoreApplication": SimpleNamespace(sendPostedEvents=Mock()),
        "QEvent": SimpleNamespace(Type=SimpleNamespace(MetaCall=object())),
    }
    exec(compile(ast.Module(body=[retire], type_ignores=[]), "<actual address observer retirement>", "exec"), namespace)
    with pytest.raises(BaseException) as failure:
        namespace["retire_addresses"]((loader, reads))
    if stage != "disconnect":
        assert failure.value is primary and "secondary disconnect" in failure.value.__notes__[0]
    else:
        assert isinstance(failure.value, AssertionError)
    loader.ready.disconnect.assert_called_once_with(reads.published)
    assert loader._read is reads._read and loader._submit is reads._submit


@pytest.mark.qt_gui
@pytest.mark.qt_performance
def test_lcs_scrollbar_idle_real_time_visibility_diagnostic():
    from tests.ui.native_deck_support import run_native_program

    result = run_native_program(
        LCS_SCROLL_CHILD,
        timeout=60,
        environment={"LCS_IDLE_DIAGNOSTIC": "1"},
        periodic_tracebacks=True,
        traceback_interval=45,
        repeat_tracebacks=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("outcome", ["current", "idle-no-op", "hidden", "bad-opacity", "wrong-policy"])
def test_actual_idle_scrollbar_receipt_never_waits_for_the_expected_visibility(outcome):
    import ast
    from types import SimpleNamespace
    from unittest.mock import Mock

    active = [True]
    content = SimpleNamespace(
        property=lambda _name: "active", opacity=lambda: 0.0 if outcome == "bad-opacity" else 0.75
    )
    operations = Mock()

    def idle(_name, value):
        operations.idle(value)
        if outcome != "idle-no-op":
            active[0] = value
        return True

    bar = SimpleNamespace(
        setProperty=idle,
        property=lambda name: content if name == "contentItem" else active[0],
        isVisible=lambda: outcome != "hidden",
    )
    window, scroll = object(), object()
    namespace: dict[str, Any] = {
        "wait_for_native_layout": operations.layout,
        "evaluate": lambda *_args: outcome != "wrong-policy",
    }
    function = next(
        node
        for node in ast.parse(LCS_CHOOSER_SETUP).body
        if isinstance(node, ast.FunctionDef) and node.name == "idle_scrollbar"
    )
    exec(compile(ast.Module(body=[function], type_ignores=[]), "<actual idle scrollbar receipt>", "exec"), namespace)
    if outcome == "current":
        namespace["idle_scrollbar"](window, scroll, bar)
    else:
        with pytest.raises(AssertionError):
            namespace["idle_scrollbar"](window, scroll, bar)
    operations.idle.assert_called_once_with(False)
    if outcome != "idle-no-op":
        operations.layout.assert_called_once()
        assert operations.layout.call_args.args[1]() == (scroll, bar, content)


@pytest.mark.parametrize("returned", [False, True])
def test_actual_address_retirement_requires_the_whole_selected_thread_before_queued_delivery(returned, held_gate):
    import ast
    from threading import Event, Thread
    from types import SimpleNamespace
    from unittest.mock import Mock
    from tests.ui.snapshot_read_receipts import SnapshotReadReceipts

    closed, body_returned, release = Event(), Event(), held_gate()
    jobs = []
    reads = SnapshotReadReceipts(lambda: object(), jobs.append, closed)
    reads.submit(reads.read)
    job = jobs.pop()

    def work():
        job()
        body_returned.set()
        assert release.wait(2)

    worker = Thread(target=work, daemon=True)
    worker.start()
    assert body_returned.wait(1)
    selected = reads.requests[0]
    assert reads.worker_complete(selected)
    loader = SimpleNamespace(
        close=closed.set,
        ready=SimpleNamespace(disconnect=Mock(return_value=True)),
        _read=reads.read,
        _submit=reads.submit,
    )
    posted = Mock()

    def wait(predicate, message):
        assert predicate(), message

    namespace: dict[str, Any] = {
        "wait_until": wait,
        "QCoreApplication": SimpleNamespace(sendPostedEvents=posted),
        "QEvent": SimpleNamespace(Type=SimpleNamespace(MetaCall=object())),
    }
    function = next(
        node
        for node in ast.parse(LCS_CHOOSER_SETUP).body
        if isinstance(node, ast.FunctionDef) and node.name == "retire_addresses"
    )
    exec(
        compile(ast.Module(body=[function], type_ignores=[]), "<actual address whole-thread retirement>", "exec"),
        namespace,
    )
    try:
        if returned:
            release.set()
            worker.join(1)
            assert not worker.is_alive()
            namespace["retire_addresses"]((loader, reads))
            posted.assert_called_once()
        else:
            with pytest.raises(AssertionError, match="workers did not retire"):
                namespace["retire_addresses"]((loader, reads))
            posted.assert_not_called()
        assert loader._read == reads._read and loader._submit == reads._submit
    finally:
        release.set()
        worker.join(1)
        assert not worker.is_alive()


@pytest.mark.parametrize(
    "primary_kind,cleanup_kind",
    [
        (AssertionError, KeyboardInterrupt),
        (AssertionError, SystemExit),
        (KeyboardInterrupt, SystemExit),
        (SystemExit, KeyboardInterrupt),
    ],
)
def test_actual_address_cleanup_preserves_selected_cancellation(primary_kind, cleanup_kind):
    import ast
    from types import SimpleNamespace
    from unittest.mock import Mock

    primary, cleanup = primary_kind("body failure"), cleanup_kind("disconnect cancellation")
    loader = SimpleNamespace(
        close=Mock(), ready=SimpleNamespace(disconnect=Mock(side_effect=cleanup)), _read=object(), _submit=object()
    )
    reads = SimpleNamespace(requests=[], published=object(), _read=object(), _submit=object())
    namespace: dict[str, Any] = {
        "wait_until": Mock(),
        "QCoreApplication": SimpleNamespace(sendPostedEvents=Mock()),
        "QEvent": SimpleNamespace(Type=SimpleNamespace(MetaCall=object())),
    }
    function = next(
        node
        for node in ast.parse(LCS_CHOOSER_SETUP).body
        if isinstance(node, ast.FunctionDef) and node.name == "retire_addresses"
    )
    exec(
        compile(ast.Module(body=[function], type_ignores=[]), "<actual address cancellation cleanup>", "exec"),
        namespace,
    )
    selected = primary if primary_kind in (KeyboardInterrupt, SystemExit) else cleanup
    with pytest.raises(type(selected)) as caught:
        try:
            Mock(side_effect=primary)()
        finally:
            namespace["retire_addresses"]((loader, reads))
    assert caught.value is selected
    assert loader._read is reads._read and loader._submit is reads._submit
