#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Exercise Set Address discovery timing through the real cab keypad."""

# Test dependencies are declared separately in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest

from tests.ui.native_deck_support import run_native_program


# Embedded Qt identifiers and protocol names retain their public API spelling.
# noinspection SpellCheckingInspection
DISCOVERY_CHILD = r"""
import sys
import traceback
from time import monotonic
from unittest.mock import Mock, patch

from PySide6.QtCore import QObject, QPointF, QSettings, QTimer, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QSignalSpy, QTest

from pytrain.db.component_state_store import ComponentStateStore
from pytrain.pdi.base_req import BaseReq
from pytrain.pdi.constants import PdiCommand
from pytrain.pdi.pdi_req import PdiReq
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt.app import run_cab
from pytrain_ui.qt.state_info_controller import StateInfoController
from tests.ui.native_pointer_trace import NativePointerTrace
from tests.ui.native_deck_support import when_native_ready, wait_for_native_target, wait_for_native_layout
from tests.ui.native_snapshot_steps import SnapshotScenario,snapshot_idle
from tests.ui.snapshot_read_receipts import SnapshotReadReceipts
from tests.ui.worker_return_receipts import TransactionCalls,cleanup_owned
from PySide6.QtCore import QCoreApplication,QEvent

store = ComponentStateStore.build()
mode = sys.argv[1]
failures = []


def report(address, complete=True):
    state = store.get_state(CommandScope.ENGINE, address)
    if state.comp_data is None:
        state.initialize(CommandScope.ENGINE, address)
    state.comp_data.road_name = "Discovered Locomotive" if address == 8 else "Initial Locomotive"
    state.comp_data.road_number = "0084" if address == 8 and complete else "0001" if address == 1 else ""
    state.comp_data.control_type = 2
    state.comp_data.engine_type = 1
    state.comp_data.sound_type = 3
    request = BaseReq(address, PdiCommand.BASE_MEMORY, scope=CommandScope.ENGINE,
                      data_bytes=state.comp_data.as_bytes())
    state.update(BaseReq(request.as_bytes))


report(1)
original_needs_record = StateInfoController.needsEngineRecord


def needs_record(controller, address):
    missing = original_needs_record(controller, address)
    if mode == "before_open" and address == 8 and missing:
        # The reply arrives after the roster decides a draft is needed but before it opens.
        report(8)
    return missing


def factory(argv):
    app = QGuiApplication(argv)

    def checks():
        pointer_trace = None
        actions = None
        observations = []
        try:
            window = next(surface for surface in app.allWindows() if surface.property("workspace") is not None)
            assert isinstance(window, QQuickWindow)
            workspace = window.property("workspace")
            context = QQmlEngine.contextForObject(workspace.childItems()[0])
            controller = context.contextProperty("stateInfoController")
            cab=context.contextProperty("cabController")
            catalog=context.contextProperty("engineCatalogController")
            loaders=(controller._snapshot_loader,controller._availability_loader,
                     cab.presentation_cache._loader,catalog._loader)
            yield snapshot_idle(loaders)
            for loader in loaders:
                reads=SnapshotReadReceipts(loader._read,loader._submit,loader._closed)
                observations.append((loader,reads))
                loader._read,loader._submit=reads.read,reads.submit
                loader.ready.connect(reads.published)
            actions=TransactionCalls(controller._tasks)
            controller._submit_action=actions.submit
            ready = []
            refreshes = []
            controller.recordReady.connect(lambda scope, address: ready.append((scope, address)))
            controller.refreshRequested.connect(lambda: refreshes.append(controller.model.get("tmccId")))

            def descendants(item):
                yield item
                for child in item.childItems():
                    yield from descendants(child)

            def named(name):
                return next(item for item in descendants(window.contentItem()) if item.objectName() == name)

            def value(source, target=workspace):
                target_context = context if target is workspace else QQmlEngine.contextForObject(target)
                expression = QQmlExpression(target_context, target, source)
                result = expression.evaluate()
                assert not expression.hasError(), expression.error().toString()
                return result[0]

            def click(resolve_item):
                item, point = wait_for_native_target(window, resolve_item)
                pointer_trace.phase = "click:" + (item.objectName() or str(item.property("text")))
                pointer_trace.record("click-begin", {
                    "selected": pointer_trace.describe_target(item),
                    "windows": pointer_trace.window_state(), "controls": pointer_trace.snapshot()})
                QTest.mouseMove(window, point)
                # Hover can change delegates; reacquire the live target after its next layout/paint.
                item, point = wait_for_native_target(window, resolve_item)
                assert pointer_trace.target_window_matches(item), (
                    "Native pointer coordinates require the target item's scene window",
                    pointer_trace.describe_target(item), pointer_trace.window_state())
                clicked = QSignalSpy(item.clicked) if item.metaObject().indexOfSignal("clicked()") >= 0 else None
                assert window.contentItem().contains(QPointF(point)), (item.objectName(), point, window.size())
                pointer_trace.record("before-click", {
                    "point": [point.x(), point.y()], "selected": pointer_trace.describe_target(item),
                    "windows": pointer_trace.window_state(), "controls": pointer_trace.snapshot(QPointF(point))})
                if item.objectName() == "closeStateInfoButton":
                    assert not BaseReq.process_sync_reqs.called, "Programming preceded the final Close pointer event"
                QTest.mouseClick(window, Qt.LeftButton, pos=point)
                pointer_trace.record("after-click", pointer_trace.snapshot(QPointF(point)))
                if clicked is not None:
                    wait_for(lambda: clicked.count() == 1)

            def text_buttons(text):
                return [item for item in descendants(window.contentItem())
                        if item.isVisible() and item.property("text") == text
                        and item.metaObject().indexOfSignal("clicked()") >= 0]

            def click_text(text):
                wait_for(lambda: bool(text_buttons(text)))
                click(lambda: next(iter(text_buttons(text)), None))

            def report_feedback(address, complete=True):
                from tests.ui.native_accessory_timing import observed_signal

                with observed_signal(controller.refreshRequested) as refreshed:
                    report(address,complete)
                    refreshed.wait(timeout=2)

            def wait_for(predicate):
                deadline = monotonic() + 2
                # Process the actual queued notifications and their scheduled captures;
                # the displayed value is checked only after those source calls finish.
                QCoreApplication.sendPostedEvents(None,QEvent.Type.MetaCall)
                actions.deliver(timeout=max(0,deadline-monotonic()))
                for loader,reads in observations:
                    if not loader._closed.is_set():
                        reads.settle(loader,timeout=max(0,deadline-monotonic()))
                wait_for_native_layout(window,lambda:(window.contentItem(),),
                                       timeout=max(0,deadline-monotonic()))
                assert predicate(), (mode, controller.model, ready)

            pointer_trace = NativePointerTrace(window, {
                "tmccKeypadSetAddressButton", "tmccKeypadCloseButton",
                "closeStateInfoButton", "addEngineButton"})
            settings = QSettings()
            pointer_trace.record("settings", {
                "file": settings.fileName(),
                "values": {key: settings.value(key) for key in settings.allKeys()}})
            BaseReq.process_sync_reqs.side_effect = pointer_trace.programming
            value('changeScope("ENGINE", true)')
            click_text("8")
            keypad_closed = QSignalSpy(workspace.findChild(QObject, "engineTmccKeypad").closed)
            click(lambda: next((item for item in descendants(window.contentItem())
                       if item.isVisible() and item.objectName() == "tmccKeypadSetAddressButton"), None))
            wait_for(lambda: keypad_closed.count() == 1)
            pointer_trace.record("keypad-closed", pointer_trace.window_state())

            if mode != "before_open":
                wait_for(lambda: workspace.property("stateInfoVisible"))
                assert workspace.property("stateInfoVisible")
                assert controller.model["creating"]
                wait_for(lambda: bool(controller.model.get("identity")))
                assert controller.model["identity"][0]["value"] == "Engine 8"
                if mode == "edited":
                    assert controller.edit("name", "My Locomotive")
                if mode == "editor_open":
                    click(lambda: named("stateInfoIdentity-control"))
                    wait_for(lambda: value("controllerInfo.controllerChoiceVisible"))
                report_feedback(8, complete=False)
                wait_for(lambda: any(field["key"] == "control" and field["value"] == 2
                                     for field in controller.model.get("identity", [])))
                assert refreshes and all(address == 8 for address in refreshes)
                assert workspace.property("stateInfoVisible"), "Partial metadata must keep the creation panel open"
                fields = {field["key"]: field["value"] for field in controller.model["identity"]}
                assert fields["name"] == ("My Locomotive" if mode == "edited" else "Discovered Locomotive")
                assert fields["type"] == 1 and fields["sound"] == 3
                report_feedback(8)
                if mode == "edited":
                    wait_for(lambda: any(field["key"] == "number" and field["value"] == "0084"
                                         for field in controller.model.get("identity", [])))
                    assert workspace.property("stateInfoVisible") and controller.model["creating"]
                    assert controller.model["identity"][0]["value"] == "My Locomotive"
                    assert not ready
                    pointer_trace.phase = "before-final-Close"
                    pointer_trace.record("programming-count", BaseReq.process_sync_reqs.call_count)
                    assert not BaseReq.process_sync_reqs.called, "Discovery must not program the engine before Close"
                    assert not controller.model.get("busy"), "Discovery must not program the draft engine"
                    # Info views share control names; target the active controller's view.
                    click(lambda: next((item for item in descendants(value("controllerInfo"))
                               if item.isVisible() and item.objectName() == "closeStateInfoButton"), None))
                    click_text("Discard")
                elif mode == "editor_open":
                    wait_for(lambda: any(field["key"] == "number" and field["value"] == "0084"
                                         for field in controller.model.get("identity", [])))
                    assert workspace.property("stateInfoVisible") and not ready
                    QTest.keyClick(window, Qt.Key_Escape)

            wait_for(lambda: not workspace.property("stateInfoVisible"))
            if mode == "edited":
                assert workspace.property("engineCatalogVisible"), "Cancel returns to the roster that opened the draft"
                wait_for(lambda: not value("discardChanges.visible"))
                click_text("Cab")
                wait_for(lambda: not workspace.property("engineCatalogVisible"))
                assert context.contextProperty("cabController").tmccId == 1
            if mode != "edited":
                # Before-open discovery can start with the editor already hidden.
                # Wait for record completion and navigation, not that initial state.
                wait_for(lambda: ready == [("ENGINE", 8)] and not workspace.property("engineCatalogVisible"))
            title = named("cabOperatingTitle")
            assert title.isVisible(), "The operating cab must always restore its header"
            assert title.property("title").strip()
            if mode == "edited":
                assert not ready
            else:
                assert ready == [("ENGINE", 8)], "Discovery must finish exactly once"
                wait_for(lambda: title.property("title") == "Discovered Locomotive  #84")
                assert title.property("title") == "Discovered Locomotive  #84"
            assert controller.model == {}, "Closing the creation panel must clear its draft model"
            controller.openFor("ENGINE", 9, True)
            assert not workspace.property("stateInfoVisible") and controller.model["creating"]
            assert title.isVisible(), "A hidden creation model must not hide the operating header"
            controller.close()
            print("ENGINE_DISCOVERY_OK")
        except Exception:
            failures.append(traceback.format_exc())
            if pointer_trace is not None:
                for pointer_event in pointer_trace.events:
                    print("NATIVE_POINTER_TRACE", pointer_event, flush=True)
        finally:
            def retire_reads():
                for loader,reads in observations:
                    reads.wait_returned(reads.requests,timeout=2)
                    loader.ready.disconnect(reads.published)
                    loader._read,loader._submit=reads._read,reads._submit
            cleanup_owned(lambda:actions.restore() if actions is not None else None,
                          retire_reads,lambda:app.exit(1 if failures else 0))

    when_native_ready(app, lambda:SnapshotScenario(checks()),
                      window_query=lambda: next((surface for surface in app.allWindows()
                          if surface.property("workspace") is not None), None),
                      on_failure=failures.append)
    return app


with (
    patch("PySide6.QtGui.QGuiApplication", side_effect=factory),
    patch("pytrain.comm.command_listener.CommandDispatcher.get", return_value=Mock()),
    patch("pytrain_ui.qt.session.restore_engine", return_value=1),
    patch("pytrain_ui.qt.session.save_engine"),
    patch("pytrain.protocol.command_req.CommandReq.send"),
    patch.object(PdiReq, "send"),
    patch("pytrain.comm.comm_buffer.CommBuffer.build", return_value=Mock()),
    patch("pytrain.pdi.base_req.BaseReq.process_sync_reqs"),
    patch.object(StateInfoController, "needsEngineRecord", needs_record),
):
    result = run_cab(CommandScope.ENGINE, 1, [])
assert not failures, failures
assert result == 0, result
"""


@pytest.mark.qt_gui
@pytest.mark.parametrize("mode", ["before_open", "after_open", "edited", "editor_open"])
def test_set_address_handles_identity_discovery_without_reentrant_navigation(mode):
    # Keep saved preferences and concurrent native scenarios out of this fixture.
    result = run_native_program(DISCOVERY_CHILD, arguments=(mode,), timeout=25)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ENGINE_DISCOVERY_OK" in result.stdout
    assert "RangeError" not in result.stderr, result.stderr
    assert "RecursionError" not in result.stderr, result.stderr
    assert "KeyError" not in result.stderr, result.stderr
