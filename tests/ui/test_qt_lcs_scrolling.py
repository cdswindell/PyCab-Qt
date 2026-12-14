"""Exercise pointer scrolling and persistent overflow cues in Deck LCS editors."""

import os
import subprocess
import sys

import pytest

from tests.ui.native_deck_support import DECK_RUN, DECK_SETUP
from tests.ui.test_qt_relative_throttles import RECORDED_SENDERS_SETUP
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
from time import monotonic, sleep
from PySide6.QtCore import QCoreApplication, QEvent, QMetaObject, QPoint
from PySide6.QtTest import QSignalSpy
from tests.ui.native_deck_support import wait_for_native_layout, wait_for_native_target
from tests.ui.snapshot_read_receipts import SnapshotReadReceipts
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
    QTest.touchEvent(window, device).press(0, point, window).commit()
    # Retain the real native touch-frame spacing; it does not acknowledge workers.
    QTest.qWait(16)
    QTest.touchEvent(window, device).release(0, point, window).commit()
    wait_until(lambda: clicked.count() > 0, "The current touched control did not accept its tap")
    wait_for_native_layout(window, lambda: (window.contentItem(),))


def observe_addresses(controller):
    loader = controller._address_loader
    reads = SnapshotReadReceipts(loader._read, loader._submit, loader._closed)
    loader._read, loader._submit = reads.read, reads.submit
    loader.ready.connect(reads.published)
    return loader, reads


def finish_addresses(observation, checkpoint):
    _loader, reads = observation
    wait_until(lambda: any(reads.worker_complete(request) and reads.delivered(request)
                           for request in reads.requests[checkpoint:]),
               "The current LCS address read did not return and publish")


def retire_addresses(observation):
    loader, reads = observation
    failure = None
    try:
        loader.close()
        wait_until(lambda: all(request.worker_finished.is_set() for request in reads.requests),
                   "The observed LCS address workers did not retire")
        QCoreApplication.sendPostedEvents(loader, QEvent.Type.MetaCall)
    except BaseException as error:
        failure = error
    try:
        assert loader.ready.disconnect(reads.published) is not False
    except BaseException as error:
        if failure is None:
            failure = error
        else:
            failure.add_note("Address observer disconnect also failed: " + type(error).__name__ + ": " + str(error))
    finally:
        loader._read, loader._submit = reads._read, reads._submit
    if failure is not None:
        raise failure
    assert all(request.error is None and request.read_finished.is_set() for request in reads.requests)


"""
)

# noinspection SpellCheckingInspection
LCS_SCROLL_CHILD = (
    LCS_CHOOSER_SETUP
    + r"""
import faulthandler
faulthandler.dump_traceback_later(45)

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
                QTest.qWait(800)
                assert bar.isVisible() and bar.property("contentItem").opacity() >= .7, (
                    "The scrollbar must remain visible while idle")
                assert evaluate(scroll, "ScrollBar.vertical.policy === ScrollBar.AlwaysOn")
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
                    if use_touch:
                        QTest.touchEvent(window, device).press(0, point, window).commit()
                    else:
                        QTest.mousePress(window, Qt.LeftButton, pos=point)
                    # A deliberate pause must not commit a choice before a later drag.
                    # This also models a busy event loop between native pointer frames.
                    QTest.qWait(250 if start_on_button else 20)
                    for distance in (25, 55, 90, 130):
                        position = point - QPoint(0, distance)
                        if use_touch:
                            QTest.touchEvent(window, device).move(0, position, window).commit()
                        else:
                            QTest.mouseMove(window, position)
                        QTest.qWait(20)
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
    result = subprocess.run(
        [sys.executable, "-c", LCS_SCROLL_CHILD],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        # This multi-pane scenario includes many bounded interactions; allow
        # slower virtual CPUs while retaining a diagnostic before the hard limit.
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Binding loop detected" not in result.stderr, result.stderr
    assert "TypeError:" not in result.stderr, result.stderr
    assert "ReferenceError:" not in result.stderr, result.stderr


# Block an actual request.send boundary while the real Qt application stays live.
# Embedded Qt identifiers retain their framework spelling.
# noinspection SpellCheckingInspection
LCS_DELIVERY_CHILD = (
    LCS_CHOOSER_SETUP
    + r"""
from threading import Event
from shiboken6 import isValid

started, unblock, expired, other_command = (Event() for _ in range(4))

def send(request, **_kwargs):
    if request.scope == CommandScope.ACC and request.address == 26 and not started.is_set():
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
            window = native_window(app, 'deck')
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            pane, other = deck.left, deck.right
            panel = pane.evaluate("accessoryLcsConfig")
            opened = QSignalSpy(panel.opened)
            assert opened.isValid()
            pane.evaluate('window.changeScope("ACCESSORY", false); accessoryLcsConfig.openForModule("amc2",26,"ACC")')
            wait_until(lambda: opened.count() > 0, "The current configuration popup did not open")
            controller = pane.controllers["lcsConfigController"]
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
            bell_records = admitted(other.cab.request_sender.__self__)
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
                    QTest.qWait(20)
                QTest.touchEvent(window, device).release(0, point - QPoint(0, 90), window).commit()
                wait_until(lambda: moved.count() > 0, "The current review drag did not scroll")
                wait_for_native_layout(window, lambda: (flick,))
                assert flick.property("contentY") > 20, "Review scrolling must work while the transport waits"
                other.evaluate('window.changeScope("ENGINE", false); window.engineCatalogVisible = false')
                wait_until(lambda: other.cab.scope == "ENGINE" and other.cab.tmccId > 0
                           and other.cab._pending_target is None)
                bell, _ = wait_for_native_target(window, lambda: visual_named(other.workspace, "actionControl_bell"))
                bell_checkpoint = len(bell_records)
                bell_target = other.cab.tmccId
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


# Framework identifiers inside the diagnostic source retain their exact spelling.
# noinspection SpellCheckingInspection
def lcs_delivery_diagnostic_source(source):
    """Add opt-in phase reporting without changing the original scenario or its gates."""
    prefix = r"""import faulthandler
from threading import get_ident
from time import monotonic as diagnostic_monotonic
_diagnostic_started = diagnostic_monotonic()
def lcs_phase(name):
    try:
        print("LCS_PHASE", name, diagnostic_monotonic() - _diagnostic_started, get_ident(), flush=True)
    except BaseException:
        pass  # Diagnostic output must not replace the scenario's result or cancellation.
try:
    faulthandler.dump_traceback_later(18)
except BaseException:
    pass
lcs_phase("child-bootstrap")
"""
    replacements = (
        (
            "    app = QGuiApplication(argv)",
            """    lcs_phase("application-construction-entry")
    app = QGuiApplication(argv)
    lcs_phase("application-construction-return")
    actual_exec = QGuiApplication.exec
    def diagnostic_exec():
        lcs_phase("selected-exec-entry")
        try:
            return actual_exec()
        finally:
            lcs_phase("selected-exec-return")
    app.exec = diagnostic_exec""",
        ),
        ("    def checks():", '    def checks():\n        lcs_phase("checks-body-entry")'),
        (
            '            wait_until(lambda: opened.count() > 0, "The current configuration popup did not open")',
            (
                '            wait_until(lambda: opened.count() > 0, "The current configuration popup d'
                'id not open")\n'
                '            lcs_phase("current-popup-opened")'
            ),
        ),
        (
            "            queued.append((generation, error))",
            (
                "            queued.append((generation, error))\n"
                '            lcs_phase("configuration-reply:" + str(generation) + ":" + error)'
            ),
        ),
        (
            '            wait_for_native_layout(window, lambda: (panel.property("contentItem"),))',
            (
                '            lcs_phase("review-layout-entry")\n'
                '            wait_for_native_layout(window, lambda: (panel.property("contentItem"),))\n'
                '            lcs_phase("review-layout-return")'
            ),
        ),
        (
            "                tap(window, device, configure)",
            (
                '                lcs_phase("configure-tap-entry")\n'
                "                tap(window, device, configure)\n"
                '                lcs_phase("configure-tap-return")'
            ),
        ),
        ("                top(flick)", '                lcs_phase("review-scroll-entry")\n                top(flick)'),
        (
            (
                '                assert flick.property("contentY") > 20, "Review scrolling must work w'
                'hile the transport waits"'
            ),
            (
                '                assert flick.property("contentY") > 20, "Review scrolling must work w'
                'hile the transport waits"\n'
                '                lcs_phase("review-scroll-return")'
            ),
        ),
        (
            "                tap(window, device, bell)",
            (
                '                lcs_phase("bell-tap-entry")\n'
                "                tap(window, device, bell)\n"
                '                lcs_phase("bell-tap-return")'
            ),
        ),
        (
            "                controller.close()",
            (
                '                lcs_phase("product-close-entry")\n'
                "                controller.close()\n"
                '                lcs_phase("product-close-return")'
            ),
        ),
        (
            "                unblock.set()",
            '                lcs_phase("explicit-transport-release")\n                unblock.set()',
        ),
        (
            "                finish_deliveries(selected)",
            (
                '                lcs_phase("selected-delivery-wait-entry")\n'
                "                finish_deliveries(selected)\n"
                '                lcs_phase("selected-delivery-wait-return")'
            ),
        ),
        (
            "                assert isValid(controller) and id(controller._command_sender) not in normal_errors",
            (
                "                assert isValid(controller) and id(controller._command_sender) not in "
                "normal_errors\n"
                '                lcs_phase("selected-original-worker-returned")'
            ),
        ),
        (
            "        except BaseException:\n            traceback.print_exc()",
            (
                "        except BaseException:\n"
                '            lcs_phase("checks-body-failed")\n'
                "            traceback.print_exc()"
            ),
        ),
        (
            "        finally:\n            unblock.set()",
            '        finally:\n            lcs_phase("cleanup-entry")\n            unblock.set()',
        ),
        (
            "                finish_deliveries(tuple(records) + tuple(bell_records))",
            (
                '                lcs_phase("cleanup-deliveries-entry")\n'
                "                finish_deliveries(tuple(records) + tuple(bell_records))\n"
                '                lcs_phase("cleanup-deliveries-return")'
            ),
        ),
        (
            "                    ordinary_recorders.clear()",
            (
                "                    ordinary_recorders.clear()\n"
                '                    lcs_phase("cleanup-observers-cleared")'
            ),
        ),
        (
            "                    app.quit()",
            (
                '                    lcs_phase("quit-request-entry")\n'
                "                    app.quit()\n"
                '                    lcs_phase("quit-request-return")'
            ),
        ),
        (
            "    result = run_deck(CommandScope.ENGINE, 1, [], full_screen=False)",
            (
                '    lcs_phase("run-deck-entry")\n'
                "    result = run_deck(CommandScope.ENGINE, 1, [], full_screen=False)\n"
                '    lcs_phase("run-deck-return")'
            ),
        ),
        ("        started.set()", '        lcs_phase("selected-send-entry")\n        started.set()'),
        ("            expired.set()", '            expired.set()\n            lcs_phase("transport-watchdog-expired")'),
        (
            "    elif request.scope == CommandScope.ENGINE:",
            '        lcs_phase("selected-send-return")\n    elif request.scope == CommandScope.ENGINE:',
        ),
        ("        other_command.set()", '        other_command.set()\n        lcs_phase("other-send-return")'),
        (
            "            returned.set()",
            '            returned.set()\n            lcs_phase("observed-original-worker-return")',
        ),
    )
    replacements += (
        (
            '                assert controller.configureState == "", '
            '"A late send completion must not reopen closed feedback"',
            '                assert controller.configureState == "", '
            '"A late send completion must not reopen closed feedback"\n'
            '                lcs_phase("checks-body-complete")',
        ),
        (
            "                    normal_returns.clear()",
            '                    normal_returns.clear()\n                    lcs_phase("cleanup-complete")',
        ),
    )
    for original, diagnostic in replacements:
        # Match complete lines: product close must not borrow the more-indented cleanup close.
        selected = "\n" + original + "\n"
        if source.count(selected) != 1 or source.count("\n" + original) != 1:
            raise ValueError("Expected exactly one LCS diagnostic seam: " + original)
        source = source.replace(selected, "\n" + diagnostic + "\n", 1)
    return prefix + source


# All diagnostic output failures, including cancellation during reporting, are secondary.
# noinspection PyBroadException
def report_lcs_delivery_timeout(error):
    """Best-effort diagnostic output; never replace the original timeout/cancellation."""
    for label, value in (("STDOUT", error.stdout), ("STDERR", error.stderr)):
        try:
            if isinstance(value, bytes):
                value = value.decode("utf-8", errors="replace")
            print("LCS_TIMEOUT_PARTIAL_" + label, value or "", file=sys.stderr, flush=True)
        except BaseException:
            pass


# Completed child output is diagnostic data; reporting must not change its outcome.
# noinspection PyBroadException
def report_lcs_delivery_completed(result):
    for label, value, stream in (("STDOUT", result.stdout, sys.stdout), ("STDERR", result.stderr, sys.stderr)):
        try:
            if isinstance(value, bytes):
                value = value.decode("utf-8", errors="replace")
            print("LCS_COMPLETED_" + label, value or "", file=stream, flush=True)
        except BaseException:
            pass


# Reporting must not replace the already captured TimeoutExpired instance.
# noinspection PyBroadException
def run_lcs_delivery_child():
    diagnostic = os.environ.get("PYTRAIN_QT_LCS_PHASE_DIAGNOSTIC") == "1"
    source = lcs_delivery_diagnostic_source(LCS_DELIVERY_CHILD) if diagnostic else LCS_DELIVERY_CHILD
    try:
        result = subprocess.run(
            [sys.executable, "-c", source],
            env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        if diagnostic:
            try:
                report_lcs_delivery_timeout(error)
            except BaseException:
                pass
        raise
    if diagnostic:
        try:
            report_lcs_delivery_completed(result)
        except BaseException:
            pass
    return result


@pytest.mark.qt_gui
def test_lcs_configuration_transport_wait_keeps_scroll_other_pane_and_shutdown_responsive() -> None:
    result = run_lcs_delivery_child()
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
    item, point, root, device = SimpleNamespace(clicked=object()), object(), object(), object()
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

    input_api = SimpleNamespace(touchEvent=lambda _window, _device: Touch(), qWait=operations.spacing)
    # The extracted helper resolves the actual Qt API identifier through this namespace.
    # noinspection SpellCheckingInspection
    namespace = {
        "wait_for_native_target": target,
        "QSignalSpy": spy,
        # noinspection SpellCheckingInspection
        "QTest": input_api,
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
            "spacing",
            "release",
            "commit",
            "wait",
            "paint",
        ]
        operations.press.assert_called_once_with(0, point, window)
        operations.release.assert_called_once_with(0, point, window)
        operations.spacing.assert_called_once_with(16)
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
    namespace = {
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
