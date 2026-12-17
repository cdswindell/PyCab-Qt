#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Exercise the real single-pane and widescreen Qt layout host at Pi resolution."""

import ast
import os
import subprocess
import sys
from collections.abc import Callable
from time import monotonic
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock, call

import pytest

from tests.ui.periodic_tracebacks import traceback_program
from tests.ui.native_liveness_support import (
    NATIVE_PROCESS_WATCHDOG_SECONDS,
    record_native_elapsed,
)

# Embedded Qt identifiers and protocol names retain their public API spelling.
# noinspection SpellCheckingInspection
LAYOUT_CHILD = r"""import sys, traceback
import faulthandler
from time import monotonic as diagnostic_clock

diagnostic_started = diagnostic_clock()

def phase(name, *details):
    print("NATIVE_PHASE", round(diagnostic_clock() - diagnostic_started, 3), name, *details,
          file=sys.stderr, flush=True)

faulthandler.enable()
phase("child-enter")
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from weakref import ref
from tests.ui.paint_receipts import PaintReceipts
from types import SimpleNamespace
from unittest.mock import Mock, PropertyMock, patch
from PySide6.QtCore import QObject, QTimer, QPointF, Qt, QSettings, qInstallMessageHandler
from PySide6.QtGui import QGuiApplication, QWindow
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from tests.ui.native_deck_support import native_window, wait_for_native_layout, when_native_ready
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.state_changes import StateChange
from pytrain.db.comp_data import RouteData, SwitchData
from pytrain.db.components import RouteComponent
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1SwitchCommandEnum, TMCC1EngineCommandEnum
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1SyncCommandEnum as Sync
from pytrain.pdi.pdi_req import PdiReq
from pytrain.pdi.amc2_req import Amc2Req, Amc2Motor, Direction, OutputType, AccessType
from pytrain.pdi.bpc2_req import Bpc2Req
from pytrain.pdi.base_req import BaseReq
from pytrain.pdi.irda_req import IrdaReq, IrdaSequence
from pytrain.pdi.constants import PdiCommand, Amc2Action, Bpc2Action, IrdaAction
from pytrain.accessories.accessory_registry import AccessoryRegistry
from pytrain.accessories.configured_accessory import ConfiguredAccessory
from pytrain.gui.accessories.accessory_gui_catalog import AccessoryGuiCatalog
from pytrain_ui.qt.app import run_layout
from pytrain_ui.qt.layout_config import PANELS
from pytrain_ui.qt.admin_controller import AdminController
from tests.ui.native_view_timing import observe_scene, observed_signal, event_fence, timer_at, wait_count
from tests.ui.native_input_timing import tick_running
from tests.ui.native_layout_timing import (
    layout_reads as create_layout_reads, frozen_ops_clock, active_beacon_step, color_progress,
)
from PySide6.QtCore import Slot
from pytrain_ui.qt.layout_controller import LayoutController as OriginalLayout
from pytrain_ui.qt.ops_controller import OpsController as OriginalOps

from tests.ui.test_qt_relative_throttles import RECORDED_SENDERS_SETUP
exec(RECORDED_SENDERS_SETUP, globals())
layout_delivery_checkpoints = {}

def finish_new_commands():
    for sender, observer in tuple(ordinary_recorders.items()):
        start = layout_delivery_checkpoints.get(sender, 0)
        current = tuple(observer.admitted[start:])
        if current:
            finish_deliveries(current, waiter=lambda predicate, _message: wait_until(predicate))
            layout_delivery_checkpoints[sender] = start + len(current)

layout_publications = None
info_observation = None

class ObservedLayout(OriginalLayout):
    @Slot(object)
    def applyStateChanges(self, changes):
        super().applyStateChanges(changes)
        if layout_publications is not None:
            for owner in (self, self.accessories, self.admin):
                layout_publications.invalidated(owner, changes)

from pytrain_ui.qt.launch_controller import LaunchPadController as OriginalLaunch
launch_receipts = []

class ObservedLaunch(OriginalLaunch):
    @Slot(object)
    def _receive(self, request):
        super()._receive(request)
        launch_receipts.append((id(self), id(request)))

class ObservedOps(OriginalOps):
    @Slot(object)
    def applyStateChanges(self, changes):
        super().applyStateChanges(changes)
        if layout_publications is not None:
            layout_publications.invalidated(self, changes)

def mark_state(state):
    if layout_publications is not None:
        layout_publications.arm(state.scope, state.tmcc_id)

def settle_publications():
    if layout_publications is not None:
        layout_publications.settle()


settings_directory = TemporaryDirectory(prefix="pytrain-tile-view-")
store = ComponentStateStore.build()
base_state = store.get_state(CommandScope.BASE, 0)
layout_name_value = PropertyMock(return_value="Sprucewood Lines")
for scope, address, name in [
    (CommandScope.ENGINE, 1, "Test engine"),
    (CommandScope.ENGINE, 39, "Launch Pad"),
    (CommandScope.ACC, 26, "Wind turbine"),
    (CommandScope.ACC, 29, "Fluid loader"),
]:
    state = store.get_state(scope, address)
    state.initialize(scope, address)
    state.comp_data.road_name = name
config = Amc2Req(26, PdiCommand.AMC2_RX, Amc2Action.CONFIG)
# Seed a real CONFIG reply through its serializer; no hardware is involved.
config._access_type = AccessType.ACC
config._motor1 = Amc2Motor(1, OutputType.AC, Direction.AC, True, True, 60)
config._motor2 = Amc2Motor(2, OutputType.AC, Direction.AC, True, False, 95)
store.get_state(CommandScope.ACC, 26).update(Amc2Req(config.as_bytes))
for address in range(1, 19):
    state = store.get_state(CommandScope.ACC, address)
    state.initialize(CommandScope.ACC, address)
    state.update(Bpc2Req(address, PdiCommand.BPC2_RX, Bpc2Action.CONTROL3, state=address % 2))
    state.comp_data.road_name = "North Passenger Terminal to Yard" if address == 1 else f"Power district {address}"
    state.comp_data.road_number = "9999" if address == 1 else str(address)
for address in (1, 2):
    state = store.get_state(CommandScope.SWITCH, address)
    state.initialize(CommandScope.SWITCH, address)
    state.comp_data.road_name = f"Turnout {address}"
    state.update(CommandReq.build(TMCC1SwitchCommandEnum.THRU, address))
    route = RouteData(None, address)
    route.road_name = f"Route {address}"
    route.components = [RouteComponent(address, 0)]
    request = BaseReq(address, PdiCommand.BASE_MEMORY, scope=CommandScope.ROUTE, data_bytes=route.as_bytes())
    store.get_state(CommandScope.ROUTE, address).update(BaseReq(request.as_bytes))
sensor = store.get_state(CommandScope.ACC, 50)
sensor.initialize(CommandScope.ACC, 50)
sensor.comp_data.road_name = "Upper Main West"
sensor.comp_data.road_number = "0050"
sensor_state = store.get_state(CommandScope.IRDA, 50)
sensor_state.update(
    IrdaReq(50, PdiCommand.IRDA_RX, IrdaAction.SEQUENCE, sequence=IrdaSequence.JOURNEY_BEGIN_JOURNEY_END)
)
registry = AccessoryRegistry.get()
registry.bootstrap()
configured = ConfiguredAccessory(
    {"gui": "smoke", "tmcc_id": 29, "instance_id": "loader"}, registry, AccessoryGuiCatalog()
)
failures = []
qml_warnings = []
native_trace_written = False
sent = []
def capture_qml_warning(_type, _context, message):
    global native_trace_written
    if (".qml" in message or "TypeError" in message or "ReferenceError" in message
            or ('missing font family "monospace"' in message.casefold())):
        # Retain the interaction that triggered the warning, including event delivery.
        qml_warnings.append(message + "\n" + "".join(traceback.format_stack(limit=4)))
    if sys.platform == "linux" and "Cannot find member data" in message and not native_trace_written:
        native_trace_written = True
        # Capture Qt's original C++ call stack while its message callback is active.
        import ctypes
        native = ctypes.CDLL(None)
        if not hasattr(native, "backtrace") or not hasattr(native, "backtrace_symbols_fd"):
            return
        frames = (ctypes.c_void_p * 80)()
        native.backtrace.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_int]
        native.backtrace.restype = ctypes.c_int
        native.backtrace_symbols_fd.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_int, ctypes.c_int]
        native.backtrace_symbols_fd.restype = None
        native.backtrace_symbols_fd(frames, native.backtrace(frames, len(frames)), 2)


qInstallMessageHandler(capture_qml_warning)


def pump_events(milliseconds):
    deadline = monotonic() + milliseconds / 1000
    while monotonic() < deadline:
        QGuiApplication.processEvents()
        sleep(.002)


def wait_until(predicate):
    deadline = monotonic() + 2
    while not predicate() and monotonic() < deadline:
        pump_events(5)
    assert predicate()


def capture(request, **kwargs):
    sent.append(request)
    if isinstance(request, Amc2Req) and request.pdi_command == PdiCommand.AMC2_SET:
        store.get_state(CommandScope.ACC, 26).update(Amc2Req(request.as_bytes))


def finish_layout_observers(actions, failures=None):
    # Active cancellation wins; otherwise cleanup cancellation propagates even
    # over an ordinary body failure. Ordinary cleanup never replaces that body.
    active = sys.exception()
    primary = active
    if primary is None and failures:
        primary = next((error for error in reversed(failures) if isinstance(error, BaseException)), None)
    problems = []
    for name, action in actions:
        try:
            if action() is False:
                raise RuntimeError(name + " disconnect returned False")
        except BaseException as error:
            problems.append((name, error))
            if failures is not None:
                failures.append(error)
    if not problems:
        if primary is not active and isinstance(primary, (KeyboardInterrupt, SystemExit)):
            raise primary
        return
    cancellation = lambda error: isinstance(error, (KeyboardInterrupt, SystemExit))
    if cancellation(primary):
        selected = primary
        propagate = selected is not active
    else:
        selected = next((error for _name, error in problems if cancellation(error)), None)
        if selected is not None:
            propagate = True
        elif primary is not None:
            selected, propagate = primary, False
        else:
            selected, propagate = problems[0][1], True
    notes = ([] if primary is None else [("body failure", primary)]) + problems
    for name, error in notes:
        if error is not selected:
            try:
                selected.add_note(name + ": " + repr(error))
            except BaseException:
                pass
    if propagate:
        raise selected


def app_factory(argv):
    phase("application-factory-enter")
    app = QGuiApplication(argv)
    app.aboutToQuit.connect(lambda: phase("application-about-to-quit"))

    def checks():
        global layout_publications, info_observation
        phase("checks-enter")
        paints = None
        try:
            window = native_window(app, "layout")
            if len(sys.argv) > 2:
                screen_size = app.primaryScreen().size()
                assert window.width() == screen_size.width()
                assert window.height() == screen_size.height()
                assert window.visibility() == QWindow.Visibility.FullScreen, "The window must be fullscreen"
                layouts = QQmlEngine.contextForObject(window).contextProperty("layoutPaneControllers")
                assert all(item.tileView.preferredColumns == 3 for item in layouts)
                print("LAYOUT_NATIVE_OK")
                return

            def descendants(item):
                yield item
                for child in item.childItems():
                    yield from descendants(child)

            def named(name, parent=None):
                option_names = {"layoutShowUnnamed", "layoutColumnPicker", "layoutOptionsCloseButton"}
                if parent is not None and name in option_names:
                    tab = next(item for item in descendants(parent) if item.objectName() == "layoutOptionsTab")
                    popup = tab.findChild(QObject, "layoutOptionsPanel")
                    parent = popup.property("contentItem")
                return next(item for item in descendants(parent or window.contentItem()) if item.objectName() == name)

            def current_options():
                tab = named("layoutOptionsTab", pane)
                return tab if tab.isVisible() else named("layoutOptionsButton", pane)

            def open_options():
                tab = named("layoutOptionsTab", pane)
                if not tab.property("optionsOpen"):
                    click(current_options())
                settle_geometry(lambda: named("layoutColumnPicker", pane))

            def close_options():
                click(named("layoutOptionsCloseButton", pane))
                settle_geometry("layoutTileGrid")

            def evaluate(source, target):
                expression = QQmlExpression(QQmlEngine.contextForObject(target), target, source)
                result = expression.evaluate()
                assert not expression.hasError(), expression.error().toString()
                return result[0] if isinstance(result, tuple) else result

            def settle_geometry(*targets):
                # Observe current measured items and their explicit layout owners,
                # never expected dimensions. A deliberately collapsed viewport
                # is not a required positive target when only its header is tested.
                def current_items():
                    items = [window.contentItem(), pane]
                    try:
                        for target in targets:
                            current = named(target, pane) if isinstance(target, str) else target()
                            items.extend(current if isinstance(current, (list, tuple)) else [current])
                    except StopIteration:
                        # A required delegate may still be incubating; never accept
                        # the remaining subset as a completed geometry receipt.
                        return None
                    return items
                wait_for_native_layout(window, current_items, timeout=2)

            paints = PaintReceipts()
            # Direct render callbacks perform primitive locked bookkeeping only.
            window.afterSynchronizing.connect(paints.synchronized, Qt.ConnectionType.DirectConnection)
            window.frameSwapped.connect(paints.swapped, Qt.ConnectionType.DirectConnection)
            def committed_paint():
                generation = paints.commit()
                window.update()
                wait_until(lambda: paints.complete(generation))

            def open_accessory_detail(key):
                # This existing caller transitions from the catalog's empty detail.
                # A prior model or Ready view cannot acknowledge its new publication.
                before_revision = controller.detailsRevision
                receipts = []
                owner_ref = ref(controller)
                def published():
                    owner = owner_ref()
                    if owner is not None:
                        receipts.append((owner.detailsRevision, owner.detail.get("key")))
                controller.detailChanged.connect(published)
                try:
                    controller.openAccessory(key)
                    def current_view():
                        detail = controller.detail
                        revision = controller.detailsRevision
                        if (detail.get("key") != key or not any(actual_revision > before_revision
                                and actual_revision == revision and actual_key == key
                                for actual_revision, actual_key in receipts)
                                or pane.property("loadedAccessoryKey") != key):
                            return None
                        try:
                            header = named("layoutAccessoryHeader", pane)
                        except StopIteration:
                            return None
                        root = header.parentItem()
                        loader = root.parentItem()
                        if not evaluate("status === Loader.Ready && item !== null", loader):
                            return None
                        if loader.property("item") is not root or root.property("controller") is not controller:
                            return None
                        accessory = root.property("accessory")
                        if hasattr(accessory, "toVariant"):
                            accessory = accessory.toVariant()
                        return root if accessory == detail else None
                    wait_until(lambda: current_view() is not None)
                    def current_geometry():
                        current = current_view()
                        if current is None:
                            raise StopIteration
                        return [current]
                    settle_geometry(current_geometry)
                    view = current_view()
                    committed_paint()
                    if view is None or current_view() is not view:
                        raise AssertionError("The current accessory view changed during committed paint")
                    return view
                finally:
                    finish_layout_observers((("detail publication", lambda:
                        controller.detailChanged.disconnect(published)),), failures)

            def motor_geometry():
                boards = named("layoutMotorBoards", pane)
                controls = [item for item in descendants(boards)
                            if item.isVisible() and item.objectName().startswith(
                                ("layoutMotorSlider", "layoutMotorOn", "layoutMotorOff"))]
                return [boards, named("layoutMotorTabs", pane), named("layoutMotorBoardTitle", pane), *controls]

            def operating_geometry():
                controls = named("layoutOperatingControls", pane)
                return [controls, named("accessoryOperationFrame", controls),
                        *[item for item in descendants(controls)
                          if item.isVisible() and item.objectName().startswith("accessoryOperation-")]]

            def accessory_keypad_geometry():
                page = named("layoutOperatingAcc", pane)
                return [page, *[named(name, page) for name in (
                    "accessoryKeypadViewport", "accessoryCabKey_AUX2_OPT_ONE", "accessoryCabKey_1",
                    "tmccAccessoryThrottle")]]

            def launch_geometry():
                toolbar = named("layoutLaunchToolbar", pane)
                keys = [item for item in descendants(toolbar)
                        if item.isVisible() and item.objectName().startswith("layoutLaunchArtwork")]
                return [toolbar, named("layoutLaunchViewport", pane), named("layoutLaunchStatus", pane),
                        named("layoutLaunchButton", pane), named("layoutAbortButton", pane),
                        named("layoutLaunchPower", pane), *keys,
                        *[named("launchArtworkImage", key) for key in keys]]

            def admin_geometry():
                actions = named("layoutAdminActions", pane)
                buttons = [item for item in descendants(actions)
                           if item.isVisible() and item.metaObject().indexOfSignal("held()") >= 0]
                return [actions, named("managePyTrainBody", pane), named("managePyTrainScroll", pane),
                        named("managePyTrainScopeLocal", pane), named("managePyTrainScopeAll", pane),
                        named("managePyTrainHoldHint", pane), named("layoutAdminVersion", pane), *buttons,
                        *[named("functionButtonLabel", button) for button in buttons]]

            def receive_launch(request):
                before = len(launch_receipts)
                controller.launch.commandReceived.emit(request)
                wait_until(lambda: (id(controller.launch), id(request)) in launch_receipts[before:])
                finish_new_commands()

            def settled_ui(*targets):
                settle_geometry(*targets)
                finish_new_commands()

            def click(item, wait=60, x=0.5):
                point = item.mapToScene(QPointF(item.width() * x, item.height() / 2)).toPoint()
                QTest.mouseClick(window, Qt.LeftButton, pos=point)
                if wait:
                    settled_ui()

            def double_tap_motor_control(item):
                from PySide6.QtCore import QCoreApplication, QEvent
                from PySide6.QtGui import QMouseEvent

                receipts = []
                queued_work = []
                timer = next(child for child in item.children()
                    if child.metaObject().indexOfProperty("firstTapTime") >= 0)
                assert timer.property("interval") == 400
                assert not timer.property("running"), "The previous single action must finish before the next gesture"
                original_clock = timer.property("timeSource")

                def completed():
                    receipts.append(item)

                item.doubleClicked.connect(completed)
                QTimer.singleShot(0, lambda: queued_work.append(True))
                try:
                    # Send actual window events in sequence, without QTest's hidden
                    # event-loop pump. The existing clock hook makes admission
                    # independent of wall time; the real 400 ms rule is unchanged.
                    for logical_time, x in ((10000, 0.2), (10100, 0.8)):
                        evaluate("timeSource = () => " + str(logical_time), timer)
                        point = item.mapToScene(QPointF(item.width() * x, item.height() / 2))
                        for event_type, buttons in (
                            (QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton),
                            (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton),
                        ):
                            event = QMouseEvent(event_type, point, QPointF(window.mapToGlobal(point.toPoint())),
                                Qt.MouseButton.LeftButton, buttons, Qt.KeyboardModifier.NoModifier)
                            QCoreApplication.sendEvent(window, event)
                            assert item.property("pressed") == (event_type == QEvent.Type.MouseButtonPress)
                    assert queued_work == [], "Gesture delivery must not process unrelated queued work"
                    assert receipts == [item], "The current motor control did not acknowledge its double tap"
                finally:
                    item.doubleClicked.disconnect(completed)
                    timer.setProperty("timeSource", original_clock)

            def check_motor_controls():
                boards = named("layoutMotorBoards", pane)
                for control in descendants(boards):
                    name = control.objectName()
                    if not control.isVisible() or not name.startswith(
                        ("layoutMotorSlider", "layoutMotorOn", "layoutMotorOff")
                    ):
                        continue
                    top = control.mapToItem(boards, QPointF(0, 0))
                    bottom = control.mapToItem(boards, QPointF(control.width(), control.height()))
                    assert top.x() >= -1 and top.y() >= -1
                    assert bottom.x() <= boards.width() + 1
                    assert bottom.y() <= boards.height() + 1, "Motor and light controls must fit without scrolling"
                    if name.startswith("layoutMotorSlider"):
                        thumb = named("throttleThumb", control)
                        assert control.height() - thumb.height() >= 50, "Sliders need usable travel beyond the thumb"
                    else:
                        assert bottom.y() - top.y() >= 48, "Power keys must remain large enough to tap"
                        label = named("layoutMotorPowerLabel", control)
                        assert evaluate("font.pixelSize", label) >= 22
                        assert label.property("truncated") is False

            panes = [named("layoutPane" + str(index)) for index in range(int(sys.argv[1]))]
            pane = panes[0]
            controller = pane.property("controller")
            layout_publications = create_layout_reads(controller)
            assert controller.tileView.preferredColumns == 1
            controller.tileView.setPreferredColumns(2)
            settle_geometry("layoutTileGrid", "layoutSortRow", "layoutFilterBar", current_options)
            grid = named("layoutTileGrid", pane)
            assert grid.property("columns") == 2
            initial_cell_height = grid.property("cellHeight")
            assert initial_cell_height >= 44
            sort_row = named("layoutSortRow", pane)
            filter_bar = named("layoutFilterBar", pane)
            sort_bottom = sort_row.mapToScene(QPointF(0, sort_row.height())).y()
            open_options()
            show_unnamed = named("layoutShowUnnamed", pane)
            assert show_unnamed.property("text") == "Show Unnamed"
            assert evaluate("font.pixelSize", show_unnamed) == 18
            sort_row = named("layoutSortRow", pane)
            sort_faces = [item for item in descendants(sort_row)
                          if item.objectName() == "buttonBevel" and item.isVisible()]
            assert len(sort_faces) == 3
            assert all(face.property("beveled") is False for face in sort_faces)
            assert all(face.property("sideBevelWidth") == 0 for face in sort_faces)
            assert all(
                item.property("perspectiveTilt") == 0
                for item in descendants(sort_row)
                if item.objectName() == "cabButtonLabel"
            )
            assert not grid.isEnabled() and grid.opacity() < 1
            close_options()
            assert grid.isEnabled() and grid.opacity() == 1
            assert filter_bar.mapToScene(QPointF(0, 0)).y() >= sort_bottom
            controller.tileView.setScale(1.25)
            settle_geometry("layoutTile:ACC:1", "layoutFilterBar")
            assert grid.property("cellHeight") >= initial_cell_height
            assert grid.property("columns") <= 2
            for factor in [1.0, 1.5]:
                controller.tileView.setScale(factor)
                settle_geometry("layoutFilterAll")
                filter_tab = named("layoutFilterAll", pane)
                assert filter_tab.height() == 45 * factor
                assert evaluate("font.pixelSize", filter_tab.property("contentItem")) == int(16.5 * factor + 0.5)
            controller.tileView.setScale(1.0)
            settle_geometry("layoutTileGrid", "layoutFilterBar")
            assert grid.property("count") == 18
            unnamed = store.get_state(CommandScope.ACC, 19)
            mark_state(unnamed)
            unnamed.initialize(CommandScope.ACC, 19)
            unnamed.update(Bpc2Req(19, PdiCommand.BPC2_RX, Bpc2Action.CONTROL3, state=0))
            settle_publications()
            settled_ui("layoutTileGrid")
            assert not unnamed.is_user_defined
            assert grid.property("count") == 18, "Generated power-district names must remain hidden"
            open_options()
            click(show_unnamed)
            assert grid.property("count") == 19
            click(show_unnamed)
            assert grid.property("count") == 18
            close_options()
            column_picker = named("layoutColumnPicker", pane)

            def choose_columns(count):
                open_options()
                click(column_picker, 30)
                click(named("layoutColumnOption" + str(count)), 60)
                close_options()

            choose_columns(1)
            assert grid.property("columns") == 1
            assert grid.property("cellHeight") == initial_cell_height
            first_name = named("layoutRoadName:ACC:1", grid)
            assert evaluate("font.pixelSize", first_name) >= 18
            assert first_name.property("text") == "North Passenger Terminal to Yard", first_name.property("text")
            assert first_name.property("truncated") is False
            badge = named("layoutTileBadge:ACC:1", pane)
            assert badge.width() >= 36
            number_label = named("layoutTileNumber:ACC:1", badge)
            badge_text = [item for item in descendants(badge) if item.property("text") is not None]
            road_label = named("layoutTileRoadNumber:ACC:1", badge)
            assert badge_text == [number_label, road_label]
            assert road_label.property("text") == "#9999"
            assert (
                road_label.mapToItem(badge, QPointF(road_label.width(), road_label.height())).y() <= badge.height() + 1
            )
            assert number_label.property("text") == "1"
            assert abs(number_label.mapToItem(badge, QPointF(number_label.width()/2, 0)).x() - badge.width()/2) <= 1
            assert number_label.mapToItem(badge, QPointF(0, 0)).y() >= 0
            assert evaluate("String(color)", badge) == "#116947"
            for other_pane in panes:
                assert other_pane.property("controller").tileView.preferredColumns == 1
            controller.selectPanel("routes")
            settle_geometry("layoutTileGrid")
            assert named("layoutFilterUnset", pane).property("text") == "Unset"
            mark_state(store.get_state(CommandScope.SWITCH, 2))
            store.get_state(CommandScope.SWITCH, 2).update(CommandReq.build(TMCC1SwitchCommandEnum.OUT, 2))
            settle_publications()
            settled_ui("layoutTileGrid")
            assert named("layoutTile:ROUTE:2", pane).property("stateText") == "Unset", (
                store.get_state(CommandScope.SWITCH, 2).is_out,
                store.get_state(CommandScope.ROUTE, 2).is_aligned,
                controller.rows,
            )
            route_tile = named("layoutTile:ROUTE:2", pane)
            click(route_tile)
            settled_ui(lambda: route_tile)
            assert route_tile.property("routePending")
            route_glow = named("layoutRoutePendingGlow:2", route_tile)
            animation = route_glow.findChild(QObject, "layoutRoutePendingAnimation")
            assert route_glow.isVisible() and animation.property("running")
            assert route_tile.property("stateText") == "Activating"
            assert 2 in controller.routes.pendingRouteIds
            mark_state(store.get_state(CommandScope.SWITCH, 2))
            store.get_state(CommandScope.SWITCH, 2).update(CommandReq.build(TMCC1SwitchCommandEnum.THRU, 2))
            settle_publications()
            settled_ui(lambda: route_tile)
            assert route_tile.property("stateText") == "Aligned"
            assert not route_tile.property("routePending")
            assert not route_glow.isVisible() and not animation.property("running")
            assert evaluate("String(color)", route_tile) == "#264c40"
            assert grid.property("columns") == 1
            controller.selectPanel("power")
            settle_geometry("layoutTileGrid")
            window.setWidth(1920 * len(panes))
            settle_geometry("layoutTileGrid", current_options)
            assert column_picker.property("count") == 4
            choose_columns(4)
            assert grid.property("columns") == 4
            window.setWidth(720 * len(panes))
            # The chooser may hide when only one column fits; the Grid remains measured.
            settle_geometry("layoutTileGrid")
            assert grid.property("columns") <= 2
            assert controller.tileView.preferredColumns == 4
            window.setWidth(1920 * len(panes))
            settle_geometry("layoutTileGrid", current_options)
            assert grid.property("columns") == 4
            window.setWidth(800 * len(panes))
            settle_geometry("layoutTileGrid", current_options)
            choose_columns(2)
            scroll_bar = named("layoutTileScrollBar", pane)
            assert scroll_bar.isVisible()
            window.setHeight(1800)
            settle_geometry("layoutTileGrid")
            wait_until(lambda: not scroll_bar.isVisible() and evaluate("gutterWidth", scroll_bar) == 0)
            assert not scroll_bar.isVisible()
            assert evaluate("gutterWidth", scroll_bar) == 0
            assert abs(grid.property("cellWidth") * 2 - grid.width()) <= 1
            window.setHeight(480)
            settle_geometry("layoutTileGrid")
            assert scroll_bar.isVisible()
            header = named("layoutPanelChooser", pane)
            stop = named("layoutAllStop", pane)
            header_pos = header.mapToScene(QPointF(header.width(), header.height() / 2))
            stop_pos = stop.mapToScene(QPointF(0, 0))
            assert stop_pos.x() - header_pos.x() >= 11, "The screen chooser is too close to ALL STOP"
            assert header.width() <= 420
            assert evaluate("font.pixelSize", header.property("contentItem")) == 20
            header_bottom = stop.mapToScene(QPointF(0, stop.height())).y()
            assert sort_row.mapToScene(QPointF(0, 0)).y() - header_bottom >= 6
            pane_center = pane.mapToScene(QPointF(pane.width() / 2, 0)).x()
            assert abs(header.mapToScene(QPointF(header.width() / 2, 0)).x() - pane_center) <= 1
            title = named("layoutTitle", pane)
            assert abs(title.mapToScene(QPointF(title.width() / 2, 0)).x() - pane_center) <= 1
            assert evaluate("font.pixelSize", title) == 22
            assert stop.height() >= header.height() + 25, "ALL STOP does not span both title rows"
            assert stop.property("text") == "ALL\nSTOP"
            assert stop.property("contentItem").property("lineCount") == 2
            assert evaluate("fontInfo.pixelSize", stop.property("contentItem")) >= 22
            assert evaluate("border.width", pane) == 6
            for label, expected in [("On", 9), ("Off", 9), ("All", 18)]:
                click(named("layoutFilter" + label, pane))
                assert grid.property("count") == expected, (label, grid.property("count"), expected)
            for columns in [1, 2]:
                choose_columns(columns)
                evaluate("positionViewAtIndex(14, GridView.Beginning)", grid)
                settle_geometry("layoutTileGrid")
                active_tile = named("layoutTile:ACC:15", pane)
                scroll_y = grid.property("contentY")
                tile_y = active_tile.mapToScene(QPointF(0, 0)).y()
                assert scroll_y > 0
                previous_commands = len(sent)
                next_state = 0 if store.get_state(CommandScope.ACC, 15).is_aux_on else 1
                click(active_tile)
                assert any(
                    isinstance(request, CommandReq) and request.address == 15 for request in sent[previous_commands:]
                )
                mark_state(store.get_state(CommandScope.ACC, 15))
                store.get_state(CommandScope.ACC, 15).update(
                    Bpc2Req(15, PdiCommand.BPC2_RX, Bpc2Action.CONTROL3, state=next_state)
                )
                controller.refresh()
                # The background reader may need its coalesced follow-up after an in-flight capture.
                # Wait for authoritative feedback; delegate and viewport assertions remain unchanged.
                settle_publications()
                settled_ui(lambda: active_tile)
                assert named("layoutTile:ACC:15", pane) is active_tile
                assert evaluate("modelData.state", active_tile) == next_state
                assert active_tile.property("stateText") == ("On" if next_state else "Off")
                assert evaluate("String(color)", active_tile) == ("#264c40" if next_state else "#51442f")
                assert abs(grid.property("contentY") - scroll_y) <= 1
                assert abs(active_tile.mapToScene(QPointF(0, 0)).y() - tile_y) <= 1
                mark_state(store.get_state(CommandScope.ACC, 3))
                store.get_state(CommandScope.ACC, 3).update(
                    Bpc2Req(3, PdiCommand.BPC2_RX, Bpc2Action.CONTROL3, state=0)
                )
                controller.refresh()
                settle_publications()
                settled_ui("layoutTileGrid")
                assert next(row["state"] for row in controller.rows if row["key"] == "ACC:3") == 0
                assert abs(grid.property("contentY") - scroll_y) <= 1
            choose_columns(1)
            click(named("layoutFilterOn", pane))
            evaluate("positionViewAtIndex(5, GridView.Beginning)", grid)
            settle_geometry("layoutTileGrid")
            filtered_y = grid.property("contentY")
            assert filtered_y > 0
            click(named("layoutTile:ACC:13", pane))
            mark_state(store.get_state(CommandScope.ACC, 13))
            store.get_state(CommandScope.ACC, 13).update(Bpc2Req(13, PdiCommand.BPC2_RX, Bpc2Action.CONTROL3, state=0))
            controller.refresh()
            settle_publications()
            settled_ui("layoutTileGrid")
            assert grid.property("count") == 7
            assert abs(grid.property("contentY") - filtered_y) <= grid.property("cellHeight")
            assert grid.property("contentY") > 0
            mark_state(store.get_state(CommandScope.ACC, 13))
            for address in [3, 13]:
                store.get_state(CommandScope.ACC, address).update(
                    Bpc2Req(address, PdiCommand.BPC2_RX, Bpc2Action.CONTROL3, state=1)
                )
            controller.refresh()
            settle_publications()
            settled_ui("layoutTileGrid")
            assert sum(row["state"] == 1 for row in controller.rows) == 9
            click(named("layoutFilterAll", pane))
            choose_columns(2)
            controller.selectPanel("switches")
            settle_geometry("layoutTileGrid")
            switch_tile = named("layoutTile:SWITCH:1", pane)
            rename = SwitchData(None, 1)
            rename.road_name = "Renamed Gantry"
            rename.road_number = "0001"
            reply = BaseReq(1, PdiCommand.BASE_MEMORY, scope=CommandScope.SWITCH, data_bytes=rename.as_bytes())
            mark_state(store.get_state(CommandScope.SWITCH, 1))
            store.get_state(CommandScope.SWITCH, 1).update(BaseReq(reply.as_bytes))
            settle_publications()
            settled_ui("layoutTileGrid")
            assert named("layoutTile:SWITCH:1", pane) is switch_tile
            assert named("layoutRoadName:SWITCH:1", pane).property("text") == "Renamed Gantry", controller.rows
            controller.selectPanel("accessories")
            for pane_width, pane_height, columns, factor in [
                (720, 1280, 1, 1.0),
                (720, 1280, 2, 1.0),
                (480, 800, 1, 1.25),
                (800, 480, 2, 1.25),
            ]:
                controller.tileView.setScale(factor)
                window.setWidth(pane_width * len(panes))
                window.setHeight(pane_height)
                settle_geometry(
                    lambda: [
                        named("layoutTileSummary:irda:50", pane),
                        named("layoutTileSummary:irda:50", pane).parentItem().parentItem(),
                    ]
                )
                if column_picker.property("count") > 1:
                    choose_columns(columns)
                else:
                    assert columns == grid.property("columns") == 1
                summary = named("layoutTileSummary:irda:50", pane)
                sensor_tile = summary.parentItem().parentItem()
                assert not any(item.objectName() == "layoutTileStatus:irda:50" for item in descendants(pane))
                expected = next(row["stateSummary"] for row in controller.accessories.rows if row["key"] == "irda:50")
                assert summary.property("text") == expected
                assert summary.isVisible() and not summary.property("truncated")
                assert summary.property("contentHeight") <= summary.height() + 1
                bottom = summary.mapToItem(sensor_tile, QPointF(summary.width(), summary.height()))
                assert bottom.x() <= sensor_tile.width() + 1 and bottom.y() <= sensor_tile.height() + 1, (
                    pane_width,
                    pane_height,
                    columns,
                    factor,
                    bottom.x(),
                    bottom.y(),
                    sensor_tile.width(),
                    sensor_tile.height(),
                    summary.width(),
                    summary.height(),
                )
                assert evaluate("String(color)", sensor_tile) == "#27343f"
                assert "Unknown" not in evaluate("Accessible.name", sensor_tile)
            mark_state(sensor_state)
            sensor_state.update(IrdaReq(50, PdiCommand.IRDA_RX, IrdaAction.SEQUENCE, sequence=IrdaSequence.NONE_BELL))
            settle_publications()
            settled_ui(lambda: [summary, sensor_tile])
            assert summary.property("text") == "R → L: None · L → R: Bell"
            assert summary.parentItem().parentItem() is sensor_tile
            controller.tileView.setScale(1.0)
            window.setWidth(800 * len(panes))
            controller.selectPanel("motors")
            window.setHeight(900)
            settle_geometry(motor_geometry)
            board_title = named("layoutMotorBoardTitle", pane)
            assert evaluate("font.pixelSize", board_title) == 30
            assert evaluate("font.bold", board_title) is True
            title_bottom = board_title.mapToScene(QPointF(0, board_title.height())).y()
            tab_strip = named("layoutMotorTabs", pane)
            assert title_bottom <= tab_strip.mapToScene(QPointF(0, 0)).y()
            assert abs(board_title.mapToItem(pane, QPointF(board_title.width() / 2, 0)).x() - pane.width() / 2) <= 1
            assert board_title.property("text").endswith("#0026")
            key = controller.rows[0]["key"]
            assert controller.motorView(key)["motors"][0] == {"level": 60, "on": True}
            synchronize = named("layoutMotorSynchronize", pane)
            assert synchronize.isVisible() and synchronize.isEnabled()
            previous_commands = len(sent)
            position = synchronize.mapToScene(synchronize.boundingRect().center()).toPoint()
            mark_state(store.get_state(CommandScope.ACC, 26))
            QTest.mousePress(window, Qt.LeftButton, pos=position)
            assert len(sent) == previous_commands
            QTest.mouseRelease(window, Qt.LeftButton, pos=position)
            finish_new_commands()
            settle_publications()
            settled_ui(motor_geometry)
            packets = [packet for packet in sent[previous_commands:] if isinstance(packet, Amc2Req)]
            assert len(packets) == 1 and packets[0].motor == 2 and packets[0].speed == 60
            assert controller.motorView(key)["motors"] == [{"level": 60, "on": True}] * 2
            assert not synchronize.isEnabled()
            boards = named("layoutMotorBoards", pane)
            assert synchronize.mapToItem(boards, QPointF(0, synchronize.height())).y() <= 0
            motor_options = named("layoutMotorOptionsTab", pane)
            assert motor_options.isVisible()
            click(motor_options)
            wait_until(lambda: motor_options.property("optionsOpen"))
            assert not boards.isEnabled() and boards.opacity() < 1
            assert named("layoutAllStop", pane).isEnabled()
            settings = motor_options.findChild(QObject, "layoutOptionsPanel").property("contentItem")
            for hidden_setting in ("layoutShowTabs", "layoutShowUnnamed", "layoutColumnPicker"):
                assert not next(
                    item for item in descendants(settings) if item.objectName() == hidden_setting
                ).isVisible()
            increase_scale = named("layoutScaleIncrease", settings)
            assert increase_scale.width() >= 48 and increase_scale.height() >= 48
            click(increase_scale)
            wait_until(lambda: controller.tileView.scale == 1.1)
            click(named("layoutScaleDecrease", settings))
            wait_until(lambda: controller.tileView.scale == 1.0)
            click(next(item for item in descendants(settings) if item.objectName() == "layoutOptionsCloseButton"))
            wait_until(lambda: boards.isEnabled())
            # Real pointer release must send speed, channel selection, and power On.
            controller.accessories.setAmc2Output(key, True, 1, 0)
            wait_until(lambda: not controller.motorView(key)["motors"][0]["on"])
            slider = named("layoutMotorSlider1", pane)
            settle_geometry(motor_geometry)
            previous_commands = len(sent)
            point = slider.mapToScene(QPointF(slider.width() / 2, 0)).toPoint()
            QTest.mousePress(window, Qt.LeftButton, pos=point)
            QTest.mouseRelease(window, Qt.LeftButton, pos=point)
            wait_until(lambda: controller.motorView(key)["motors"][0] == {"level": 100, "on": True})
            # Optimistic UI publication precedes the background sender. Observe the
            # final power command before checking the complete three-packet sequence.
            wait_until(lambda: any(
                isinstance(request, CommandReq)
                and request.address == controller.rows[0]["tmccId"]
                and request.command.name == "AUX1_OPT_ONE"
                for request in sent[previous_commands:]
            ))
            requests = sent[previous_commands:]
            assert len(requests) == 3, [
                (type(request).__name__, str(getattr(request, "command", ""))) for request in requests
            ]
            assert isinstance(requests[0], Amc2Req) and requests[0].speed == 100
            assert requests[1].command.name == "NUMERIC" and requests[1].data == 1
            assert requests[2].command.name == "AUX1_OPT_ONE"
            assert named("layoutMotorOn1", pane).property("selected")
            assert not named("layoutMotorOff1", pane).property("selected")
            assert synchronize.isEnabled()
            controller.accessories.setAmc2Output(key, True, 1, 60)
            off = named("layoutMotorOff1", pane)
            assert off.height() >= 144
            power_icon = named("layoutMotorPowerIcon", off)
            power_label = named("layoutMotorPowerLabel", off)
            assert power_icon.width() == 64 and power_icon.height() == 64
            assert evaluate("font.pixelSize", power_label) == 28
            label_bottom = power_label.mapToScene(QPointF(0, power_label.height())).y()
            button_bottom = off.mapToScene(QPointF(0, off.height())).y()
            assert button_bottom - label_bottom >= 12
            controller.tileView.setScale(1.25)
            settle_geometry(
                lambda: [
                    named("layoutMotorOff1", pane),
                    named("layoutMotorPowerIcon", named("layoutMotorOff1", pane)),
                    named("layoutMotorPowerLabel", named("layoutMotorOff1", pane)),
                ]
            )
            assert off.height() >= 180
            assert power_icon.width() == 80
            assert evaluate("font.pixelSize", power_label) == 35
            controller.tileView.setScale(1.0)
            for pane_width, pane_height, factor in [
                (800, 480, 1.0),
                (800, 480, 1.25),
                (480, 800, 1.0),
                (720, 1280, 1.0),
            ]:
                window.setWidth(pane_width * len(panes))
                window.setHeight(pane_height)
                controller.tileView.setScale(factor)
                settle_geometry(motor_geometry)
                check_motor_controls()
            window.setWidth(800 * len(panes))
            window.setHeight(480)
            settle_geometry(motor_geometry)
            assert controller.motorView(key)["motors"][0] == {"level": 60, "on": True}
            click(off, 0)
            wait_until(lambda: controller.motorView(key)["motors"][0] == {"level": 60, "on": False})
            # The completed single precedes a separate gesture at two points on the same key.
            off = named("layoutMotorOff1", pane)
            double_tap_motor_control(off)
            assert controller.motorView(key)["motors"][0] == {"level": 0, "on": False}
            on = named("layoutMotorOn1", pane)
            double_tap_motor_control(on)
            assert controller.motorView(key)["motors"][0] == {"level": 100, "on": True}
            assert any(isinstance(request, Amc2Req) and request.speed == 100 for request in sent)
            assert named("layoutMotorSlider1", pane).height() > 65
            # Select Lights, then return to Motors without losing per-output state.
            tabs = [item for item in descendants(pane) if item.property("text") == "Lights" and item.isVisible()]
            click(tabs[0])
            settle_geometry(motor_geometry)
            assert not named("layoutMotorSynchronize", pane).isVisible()
            assert named("layoutMotorSlider4", pane).isVisible()
            check_motor_controls()
            window.setWidth(480 * len(panes))
            settle_geometry(motor_geometry)
            first_lights = named("layoutLightsFirstTab", pane)
            second_lights = named("layoutLightsSecondTab", pane)
            assert first_lights.property("text") == "Lights 1–2"
            assert not named("layoutMotorSynchronize", pane).isVisible()
            assert second_lights.isVisible()
            narrow_center = pane.mapToScene(QPointF(pane.width() / 2, 0)).x()
            assert abs(header.mapToScene(QPointF(header.width() / 2, 0)).x() - narrow_center) <= 1

            def visible_outputs():
                return sorted(
                    item.objectName()
                    for item in descendants(pane)
                    if item.isVisible() and item.objectName().startswith("layoutMotorSlider")
                )

            assert visible_outputs() == ["layoutMotorSlider1", "layoutMotorSlider2"]
            strip = named("layoutMotorTabs", pane)
            boards = named("layoutMotorBoards", pane)
            assert strip.height() == 60, "Tabs that fit must not reserve scrollbar space"
            assert not any(item.objectName() == "buttonBevel" for item in descendants(strip))
            assert evaluate("font.pixelSize", first_lights.property("contentItem")) == 22
            gap = boards.mapToScene(QPointF(0, 0)).y() - strip.mapToScene(QPointF(0, strip.height())).y()
            assert abs(gap - 4) <= 1, "Measure the content gap from the visible tab edge"
            click(second_lights)
            assert not named("layoutMotorSynchronize", pane).isVisible()
            assert visible_outputs() == ["layoutMotorSlider3", "layoutMotorSlider4"]
            click(named("layoutMotorOn3", pane), 40, x=0.2)
            click(named("layoutMotorOn3", pane), 70, x=0.8)
            assert any(isinstance(packet, Amc2Req) and packet.lamp == 3 and packet.level == 100 for packet in sent)
            assert controller.motorView(key)["lights"][2]["on"]
            assert not controller.motorView(key)["lights"][0]["on"]
            click(first_lights)
            assert visible_outputs() == ["layoutMotorSlider1", "layoutMotorSlider2"]
            window.setWidth(800 * len(panes))
            settle_geometry(motor_geometry)
            assert first_lights.property("text") == "Lights"
            assert not second_lights.isVisible()
            assert visible_outputs() == [
                "layoutMotorSlider1",
                "layoutMotorSlider2",
                "layoutMotorSlider3",
                "layoutMotorSlider4",
            ]
            assert controller.motorView(key)["lights"][2]["on"]
            assert controller.motorView(key)["motors"][0]["level"] == 100
            if len(panes) > 1:
                assert panes[1].property("controller").panel == "power"
            controller.selectPanel("operating")
            settle_geometry("layoutTileGrid")
            thumbnail = named("layoutThumbnail:configured:loader", pane)
            open_options()
            assert not named("layoutShowUnnamed", pane).isVisible()
            assert named("layoutColumnPicker", pane).isVisible()
            close_options()
            assert named("layoutTileBadge:configured:loader", pane).width() >= 36
            window.setWidth(720 * len(panes))
            settle_geometry(
                "layoutTileGrid", current_options, "layoutPanelChooser",
                "layoutThumbnail:configured:loader", "layoutRoadName:configured:loader",
            )
            assert named("layoutColumnPicker", pane).property("count") >= 2
            choose_columns(2)
            road_name = named("layoutRoadName:configured:loader", pane)
            assert thumbnail.mapToScene(QPointF(thumbnail.width(), 0)).x() <= road_name.mapToScene(QPointF(0, 0)).x()
            assert not any(item.objectName() == "layoutTileStatus:configured:loader" for item in descendants(pane))
            assert thumbnail.isVisible()
            assert thumbnail.width() == 48 and thumbnail.height() == 37.5
            assert thumbnail.property("source").toString()
            assert header.property("contentItem").property("truncated") is False, "The longest panel title must fit"
            window.setWidth(480 * len(panes))
            settle_geometry("layoutPanelChooser", "layoutTitle")
            assert header.property("contentItem").property("truncated") is False, "The title must fit a narrow pane"
            window.setWidth(800 * len(panes))
            settle_geometry("layoutTileGrid", "layoutPanelChooser")
            open_accessory_detail("configured:loader")
            assert controller.detail["operations"][-1]["imageSource"].endswith("smoke-fluid.png")
            fixed_controls = named("layoutOperatingControls", pane)
            assert fixed_controls.property("controlsOnly")
            assert not evaluate("parent instanceof Flickable", fixed_controls)
            settle_geometry("layoutOperatingBody", "layoutOperatingArtwork", "layoutOperatingControls")
            illustration = named("layoutOperatingArtwork", pane)
            assert illustration.isVisible()
            assert illustration.property("source").toString() == controller.detail["artworkSource"]
            assert not fixed_controls.property("showArtworkHeader")
            picture_right = illustration.mapToScene(QPointF(illustration.width(), 0)).x()
            controls_left = fixed_controls.mapToScene(QPointF(0, 0)).x()
            assert picture_right + 11 <= controls_left, "The roster illustration belongs outside the controls"
            accessory_tabs = named("layoutAccessoryTabs", pane)
            accessory_header = named("layoutAccessoryHeader", pane)
            back = named("layoutAccessoryBack", pane)
            assert back.isVisible() and back.property("beveled")
            assert back.mapToItem(pane, QPointF(0, 0)).y() < header.mapToItem(pane, QPointF(0, 0)).y()
            accessory_title = named("layoutAccessoryTitle", pane)
            assert (
                abs(accessory_title.mapToItem(pane, QPointF(accessory_title.width() / 2, 0)).x() - pane.width() / 2)
                <= 1
            )
            assert accessory_header.height() == 56
            wait_until(lambda: accessory_tabs.height() == 46)
            assert accessory_tabs.height() == 46, (accessory_tabs.width(), accessory_tabs.height())
            controls_tab = next(item for item in descendants(accessory_tabs) if item.property("text") == "Controls")
            controller.tileView.setScale(1.5)
            settle_geometry("layoutAccessoryTabs", "layoutAccessoryTitle", "layoutAccessoryBack")
            wait_until(lambda: accessory_tabs.height() == 69)
            assert accessory_tabs.height() == 69, (accessory_tabs.width(), accessory_tabs.height())
            assert evaluate("font.pixelSize", controls_tab.property("contentItem")) == 33
            controller.tileView.setScale(1.0)
            settle_geometry(operating_geometry, "layoutAccessoryTabs", "layoutAccessoryHeader")
            header_bottom = accessory_header.mapToScene(QPointF(0, accessory_header.height())).y()
            assert accessory_tabs.mapToScene(QPointF(0, 0)).y() - header_bottom >= 12
            for button in descendants(fixed_controls):
                if not button.isVisible() or not button.objectName().startswith("accessoryOperation-"):
                    continue
                bottom = button.mapToItem(fixed_controls, QPointF(0, button.height())).y()
                assert bottom <= fixed_controls.height() + 1, "Fixed controls must fit without scrolling"
                if button.property("text") in ("On", "Off"):
                    assert button.property("font").pixelSize() >= 20
                    caption = next(
                        item
                        for item in descendants(button)
                        if item != button and item.property("text") == button.property("text")
                    )
                    caption_bottom = caption.mapToItem(button, QPointF(0, caption.height())).y()
                    assert caption_bottom <= button.height() - 6, "Caption ink must stay clear of the button border"
            window.setHeight(1280)
            settle_geometry(operating_geometry, "layoutOperatingArtwork")
            assert illustration.isVisible(), "Wide portrait panels also keep artwork beside the controls"
            assert not fixed_controls.property("showArtworkHeader")
            window.setWidth(480 * len(panes))
            settle_geometry(operating_geometry, "accessoryArtwork")
            assert not illustration.isVisible()
            assert fixed_controls.property("showArtworkHeader")
            artwork = named("accessoryArtwork", fixed_controls)
            controls_frame = named("accessoryOperationFrame", fixed_controls)
            image_bottom = artwork.mapToItem(fixed_controls, QPointF(0, artwork.height())).y()
            controls_top = controls_frame.mapToItem(fixed_controls, QPointF(0, 0)).y()
            assert 0 <= controls_top - image_bottom <= 20, "Controls must sit directly below the image"
            window.setWidth(800 * len(panes))
            settle_geometry(operating_geometry, "layoutOperatingArtwork")
            acc = next(item for item in descendants(pane) if item.property("text") == "ACC" and item.isVisible())
            click(acc)
            acc_page = named("layoutOperatingAcc", pane)
            keypad = named("accessoryCabKey_1", acc_page)
            throttle = named("tmccAccessoryThrottle", acc_page)
            assert evaluate("font.pixelSize", keypad) >= 32
            assert keypad.property("iconSize") >= 80
            viewport = named("accessoryKeypadViewport", acc_page)
            assert not evaluate("this instanceof Flickable", viewport)
            assert keypad.height() >= 150
            last_key = named("accessoryCabKey_AUX2_OPT_ONE", acc_page)
            bottom = last_key.mapToItem(viewport, QPointF(0, last_key.height())).y()
            assert bottom <= viewport.height() + 1, "All keypad rows must fit without scrolling"
            brake_key = named("accessoryCabKey_BRAKE", acc_page)
            caption = named("functionButtonLabel", brake_key)
            assert caption.property("truncated") is False
            coupler_key = named("accessoryCabKey_FRONT_COUPLER", acc_page)
            coupler_caption = named("functionButtonLabel", coupler_key)
            assert coupler_caption.property("truncated") is False
            assert abs(coupler_key.width() - keypad.width()) <= 1
            assert abs(coupler_key.height() - keypad.height()) <= 1
            key_face = named("buttonBevel", coupler_key)
            surface = named("raisedButtonSurface", coupler_key)
            assert key_face.property("lowerDepth") >= 8
            surface_bottom = surface.mapToItem(coupler_key, QPointF(0, surface.height())).y()
            caption_bottom = coupler_caption.mapToItem(coupler_key, QPointF(0, coupler_caption.height())).y()
            caption_top = coupler_caption.mapToItem(coupler_key, QPointF(0, 0)).y()
            assert caption_top >= surface_bottom - 1, "Captions belong on the lower bevel"
            assert caption_bottom <= coupler_key.height() - 4
            assert key_face.property("sideBevelWidth") == 0
            assert surface.x() <= 2
            assert surface.width() >= coupler_key.width() - 4
            assert coupler_caption.property("perspectiveTilt") == 30
            top_right = coupler_caption.mapToItem(coupler_key, QPointF(coupler_caption.width(), 0))
            top_left = coupler_caption.mapToItem(coupler_key, QPointF(0, 0))
            bottom_right = coupler_caption.mapToItem(
                coupler_key, QPointF(coupler_caption.width(), coupler_caption.height())
            )
            bottom_left = coupler_caption.mapToItem(coupler_key, QPointF(0, coupler_caption.height()))
            ratio = (bottom_right.x() - bottom_left.x()) / (top_right.x() - top_left.x())
            # A 30-degree tilt projects the bottom edge at half the caption height over a 220-pixel distance.
            expected_ratio = 220 / (220 + coupler_caption.height() * 0.5)
            assert abs(ratio - expected_ratio) < 0.001, "Captions must use the shared 30-degree projection"
            assert abs(bottom_right.x() + bottom_left.x() - top_right.x() - top_left.x()) < 0.01, (
                "Perspective must keep captions centered on their keys"
            )
            assert any(
                item.property("source") and str(item.property("source").toString()).endswith("front-coupler-relief.png")
                for item in descendants(coupler_key)
            )
            surface_top = surface.mapToItem(coupler_key, QPointF(0, 0)).y()
            key_size = (coupler_key.width(), coupler_key.height())
            border_color = evaluate("this.border.color.toString()", key_face)
            border_width = evaluate("this.border.width", key_face)
            assert coupler_caption.opacity() == 1
            sample = coupler_key.mapToScene(QPointF(coupler_key.width() * 0.25, coupler_key.height() * 0.45)).toPoint()
            normal_pixel = window.grabWindow().pixelColor(sample)

            point = coupler_key.mapToScene(coupler_key.boundingRect().center()).toPoint()
            QTest.mousePress(window, Qt.LeftButton, pos=point)
            committed_paint()
            assert key_face.property("depressed")
            assert coupler_caption.opacity() == 0.6
            assert evaluate("this.border.color.toString()", key_face) == border_color
            assert evaluate("this.border.width", key_face) == border_width
            pressed_pixel = window.grabWindow().pixelColor(sample)
            assert pressed_pixel.lightnessF() < normal_pixel.lightnessF(), "Pressing must remove the center glow"
            assert surface.mapToItem(coupler_key, QPointF(0, 0)).y() > surface_top
            assert (coupler_key.width(), coupler_key.height()) == key_size
            QTest.mouseRelease(window, Qt.LeftButton, pos=point)
            committed_paint()
            finish_new_commands()
            assert not key_face.property("depressed")
            assert coupler_caption.opacity() == 1
            assert keypad.width() >= 70, "ACC keys must retain a useful touch width"
            assert 108 <= throttle.width() <= 164, "The throttle must stay in its own bounded column"
            slider = named("tmccAccessoryThrottleSlider", acc_page)
            assert slider.height() >= 70
            window.setHeight(480)
            settle_geometry(accessory_keypad_geometry)
            bottom = last_key.mapToItem(viewport, QPointF(0, last_key.height())).y()
            assert bottom <= viewport.height() + 1, "Short screens must fit all keypad rows"
            assert last_key.height() > 0
            assert not evaluate("this instanceof Flickable", viewport)
            assert throttle.mapToScene(QPointF(0, 0)).x() > keypad.mapToScene(QPointF(0, 0)).x() + keypad.width()
            info = next(item for item in descendants(pane) if item.property("text") == "Info" and item.isVisible())
            from tests.ui.test_qt_state_info import InfoPublication, admit_info_view, info_panel
            info_observation = InfoPublication(controller.info)
            info_checkpoint = info_observation.checkpoint()
            click(info)

            def current_info_view():
                candidates = []
                for details in descendants(pane):
                    if details.objectName() != "stateInfoDetails" or not details.isVisible():
                        continue
                    owner = info_panel(details, controller.info)
                    if owner is not None and owner.isVisible():
                        candidates.append((owner, details))
                assert len(candidates) <= 1, "The current pane must own one visible Info view"
                return list(candidates[0]) if candidates else None

            record = store.get_state(CommandScope.ACC, 29, create=False)
            admit_info_view(info_observation, window, pane, current_info_view, "ACC", 29, record,
                after=info_checkpoint, waiter=lambda predicate, _message: wait_until(predicate),
                layout=lambda surface, resolver: wait_for_native_layout(surface, resolver, timeout=2))
            wait_until(lambda: all(info_observation.reads.worker_returned(request)
                                  for request in info_observation.reads.requests[info_checkpoint[1]:]))
            finish_new_commands()
            assert controller.info.model["tmccId"] == 29
            assert not any(item.isVisible() and item.property("text") == "Close" for item in descendants(pane))
            # PyControls displays identity information but delegates editing to PyCab.
            number_button = next(
                item
                for item in descendants(pane)
                if str(item.property("text") or "").startswith("Road Number\n") and item.isVisible()
            )
            assert not number_button.isEnabled()
            details = named("stateInfoDetails", pane)
            assert details.property("interactive"), "Short PyControls Info pages must scroll rather than shrink fields"
            assert details.property("contentHeight") > details.height()
            evaluate("contentY = contentHeight - height", details)
            wait_until(lambda: details.property("contentY") > 0)
            board_information = named("lcsBoardInformation", pane)
            bottom = board_information.mapToItem(details, QPointF(0, board_information.height())).y()
            assert bottom <= details.height() + 1, "The last board information row must be reachable"
            evaluate("contentY = 0", details)
            before = len(sent)
            click(number_button)
            assert not any(
                item.isVisible() and item.objectName() == "stateInfoFieldEntry"
                for item in descendants(window.contentItem())
            )
            assert not any(
                item.isVisible() and item.objectName() in {"stateInfoClearButton", "saveAccessoryIdentity"}
                for item in descendants(pane)
            )
            assert len(sent) == before, "Read-only information must not send identity edits or Clear"
            click(named("layoutAccessoryBack", pane))
            assert not controller.detail
            controller.selectPanel("routes")
            controller.selectPanel("launch")
            settled_ui(launch_geometry)
            assert named("layoutLaunchCountdown", pane).property("text") == "-00:00"
            status = named("layoutLaunchStatus", pane)
            toolbar = named("layoutLaunchToolbar", pane)
            launch_key = named("layoutLaunchButton", pane)
            assert status.height() >= 84
            assert evaluate("font.pixelSize", status) == 60
            assert launch_key.width() >= 185
            assert named("layoutAbortButton", pane).width() >= 185
            power_key = named("layoutLaunchPower", pane)
            assert power_key.width() >= 106 and power_key.height() >= 104
            for artwork_key in descendants(toolbar):
                if artwork_key.objectName().startswith("layoutLaunchArtwork"):
                    picture = named("launchArtworkImage", artwork_key)
                    top_left = picture.mapToItem(artwork_key, QPointF(0, 0))
                    assert top_left.x() >= 3.99 and top_left.y() >= 3.99
                    assert top_left.x() + picture.width() <= artwork_key.width() - 3.99
                    assert top_left.y() + picture.height() <= artwork_key.height() - 3.99
            assert toolbar.mapToScene(QPointF(0, 0)).y() > status.mapToScene(QPointF(0, status.height())).y()
            window.setWidth(720 * len(panes))
            settle_geometry(launch_geometry)
            row_keys = [
                named(name, pane)
                for name in [
                    "layoutLaunchPower",
                    "layoutLaunchLights",
                    "layoutLaunchArtworksiren",
                    "layoutLaunchArtworkklaxon",
                    "layoutLaunchArtworkleft",
                    "layoutLaunchArtworkright",
                ]
            ]
            row_top = row_keys[0].mapToScene(QPointF(0, 0)).y()
            for key_button in row_keys:
                assert abs(key_button.mapToScene(QPointF(0, 0)).y() - row_top) <= 1
                left_edge = key_button.mapToItem(toolbar, QPointF(0, 0)).x()
                assert left_edge >= -0.01 and left_edge + key_button.width() <= toolbar.width() + 1
                assert key_button.width() >= 100, "The Pi row must retain large control buttons"
            window.setWidth(800 * len(panes))
            settle_geometry(launch_geometry)
            window.setHeight(900)
            settle_geometry(launch_geometry)
            assert status.height() >= 84
            assert evaluate("font.pixelSize", status) == 60
            launch_viewport = named("layoutLaunchViewport", pane)
            assert not evaluate("this instanceof Flickable", launch_viewport)
            toolbar_bottom = toolbar.mapToItem(launch_viewport, QPointF(0, toolbar.height())).y()
            assert toolbar_bottom <= launch_viewport.height() + 1
            assert (
                toolbar.mapToScene(QPointF(0, 0)).y() - launch_key.mapToScene(QPointF(0, launch_key.height())).y()
                <= status.height() + 14
            )
            window.setHeight(480)
            settle_geometry(launch_geometry)
            controller.launch.togglePower()
            settled_ui(launch_geometry)
            assert controller.launch.model["powered"]
            receive_launch(CommandReq.build(TMCC1EngineCommandEnum.REAR_COUPLER, 39))
            assert status.property("text") == "All Systems Nominal"
            assert status.property("truncated") is False
            assert toolbar.mapToScene(QPointF(0, 0)).y() >= status.mapToScene(QPointF(0, status.height())).y()
            receive_launch(CommandReq.build(TMCC1EngineCommandEnum.BLOW_HORN_ONE, 39))
            siren = named("layoutLaunchArtworksiren", pane)
            assert siren.property("flashing")
            active_beacon_step(siren)
            assert not siren.property("flashOn"), "The active beacon must visibly alternate frames"
            assert named("launchArtworkImage", siren).property("source").toString().endswith("red_light_off.jpg")
            receive_launch(CommandReq.build(TMCC1EngineCommandEnum.RING_BELL, 39))
            assert named("layoutLaunchArtworkklaxon", pane).property("flashing")
            assert any(
                request.command.name == "START_UP_IMMEDIATE" for request in sent if isinstance(request, CommandReq)
            )
            for panel in PANELS:
                phase("layout-panel", panel)
                controller.selectPanel(panel)
                settle_geometry("layoutPanelChooser")
                assert evaluate("String(border.color)", pane) == PANELS[panel][1]
                if panel in ["power", "switches", "routes", "accessories", "operating"]:
                    open_options()
                    assert named("layoutShowUnnamed", pane).isVisible() == (
                        panel in ["power", "switches", "accessories"]
                    )
                    close_options()
                    for badge in [item for item in descendants(pane)
                                  if item.isVisible() and item.objectName().startswith("layoutTileBadge:")]:
                        texts = [item for item in descendants(badge)
                                 if item.property("text") is not None and item.isVisible()]
                        assert len(texts) in (1, 2)
                        assert texts[0].objectName().startswith("layoutTileNumber:")
                        assert texts[0].height() <= badge.height()
                if panel in ("operating", "admin"):
                    assert header.property("contentItem").property("truncated") is False
                if panel == "admin":
                    assert header.property("currentText") == "Manage PyTrain"
                    reload_button = named("layoutAdminRESYNC", pane)
                    assert reload_button.property("text") == "Reload Database"
                    assert reload_button.property("holdThreshold") == 1000
                    quit_button = named("layoutAdminQUIT", pane)
                    assert quit_button.property("text") == "Quit"
                    assert quit_button.property("holdThreshold") == 3000
                    assert quit_button.property("deferForHold") is True
                    actions = named("layoutAdminActions", pane)
                    assert actions.property("columns") == 2
                    body = named("managePyTrainBody", pane)
                    scroll = named("managePyTrainScroll", pane)
                    local_scope = named("managePyTrainScopeLocal", pane)
                    all_scope = named("managePyTrainScopeAll", pane)
                    hold_hint = named("managePyTrainHoldHint", pane)
                    database_status = named("managePyTrainDatabaseStatus", pane)
                    database_card = named("managePyTrainDatabaseStatusCard", pane)
                    assert database_status.property("text") == controller.admin.databaseStatus
                    assert local_scope.property("selected") and not all_scope.property("selected")
                    assert not any(item.objectName() == "layoutAllNodes" for item in descendants(pane))
                    assert named("layoutAdminVersion", pane).property("text") == controller.admin.versionSummary
                    captions = {item.property("text") for item in descendants(pane) if item.isVisible()}
                    assert {
                        "Reload Accessories",
                        "Refresh Images",
                        "Logging",
                        "Debugging",
                        "Maintenance Scope",
                    } <= captions
                    sync_state = store.get_state(CommandScope.SYNC, 99)
                    for start_command in (Sync.SYNCHRONIZING, Sync.RESYNC):
                        before = len(sent)
                        mark_state(sync_state)
                        sync_state.update(CommandReq.build(start_command))
                        settle_publications()
                        settled_ui(admin_geometry)
                        assert database_status.property("text") == "Reloading…"
                        assert database_card.property("flashing") and not reload_button.isEnabled()
                        color = database_card.property("color")
                        with color_progress(database_card, wait_until):
                            assert database_card.property("color") != color, "Reloading must visibly flash during sync"
                        controller.admin.run("RESYNC", False)
                        assert len(sent) == before, "A second reload must be blocked throughout sync"
                        mark_state(sync_state)
                        sync_state.update(CommandReq.build(Sync.SYNCHRONIZED))
                        settle_publications()
                        settled_ui(admin_geometry)
                        assert database_status.property("text") == "Loaded"
                        assert not database_card.property("flashing") and reload_button.isEnabled()
                        assert evaluate("String(color)", database_card) == "#16376b"
                    for pane_width, pane_height, factor in [
                        (800, 480, 1.0),
                        (480, 800, 1.0),
                        (720, 1280, 1.0),
                        (800, 480, 1.25),
                        (480, 800, 1.25),
                        (720, 1280, 1.25),
                    ]:
                        controller.admin.finished.emit("PyTrain administration request completed")
                        controller.tileView.setScale(factor)
                        window.setWidth(pane_width * len(panes))
                        window.setHeight(pane_height)
                        settle_geometry(admin_geometry)
                        flick = scroll.property("contentItem")
                        if pane_height == 1280 and factor == 1:
                            assert not evaluate("root.contentOverflows", scroll)
                            assert not flick.property("interactive"), "Tall windows must keep administration fixed"
                        elif pane_height == 480:
                            assert evaluate("root.contentOverflows", scroll)
                            assert flick.property("interactive"), "Short windows must allow scrolling to every action"
                        assert evaluate("font.pixelSize", named("layoutAdminVersion", pane)) == 24 * factor
                        assert abs(local_scope.width() - all_scope.width()) <= 1
                        assert local_scope.height() == all_scope.height() >= 60 * factor
                        assert evaluate("font.pixelSize", all_scope) == 20 * factor
                        scope_bottom = all_scope.mapToItem(body, QPointF(0, all_scope.height())).y()
                        assert hold_hint.mapToItem(body, QPointF(0, 0)).y() > scope_bottom
                        for button, expected in ((all_scope, True), (local_scope, False)):
                            y = button.mapToItem(body, QPointF(0, 0)).y()
                            flick.setProperty("contentY", max(0, min(y, body.height() - flick.height())))
                            settle_geometry(lambda: [button, scroll, flick])
                            click(button)
                            assert evaluate("root.allNodes", button) is expected
                            assert all_scope.property("selected") is expected
                            assert local_scope.property("selected") is (not expected)
                        admin_buttons = [
                            item for item in descendants(actions) if item.metaObject().indexOfSignal("held()") >= 0
                        ]
                        assert len(admin_buttons) == 6
                        for button in [reload_button, *admin_buttons]:
                            label = named("functionButtonLabel", button)
                            assert button.height() >= 60
                            assert evaluate("font.pixelSize", label) >= 20
                            assert label.property("truncated") is False
                            y = button.mapToItem(body, QPointF(0, 0)).y()
                            flick.setProperty("contentY", max(0, min(y, body.height() - flick.height())))
                            settle_geometry(lambda: [button, scroll, flick])
                            top = button.mapToItem(scroll, QPointF(0, 0))
                            bottom = button.mapToItem(scroll, QPointF(button.width(), button.height()))
                            assert top.x() >= -1 and top.y() >= -1
                            assert bottom.x() <= scroll.width() + 1
                            assert bottom.y() <= scroll.height() + 1, "Every administration action must be reachable"
                        stop = named("layoutAllStop", pane)
                        assert stop.property("contentItem").property("truncated") is False
                    controller.admin.finished.emit("")
                    controller.tileView.setScale(1.0)
                    window.setWidth(800 * len(panes))
                    window.setHeight(480)
                    settle_geometry(admin_geometry)
            for layout_name in ["Sprucewood Lines", "North Valley Railroad", "A Very Long Railroad Layout Name"]:
                layout_name_value.return_value = layout_name
                mark_state(base_state)
                controller.applyStateChanges(frozenset({StateChange(CommandScope.BASE, 0)}))
                settle_publications()
                settled_ui("layoutTitle")
                assert title.property("text") == layout_name
                for pane_width in [720, 480, 440, 400, 360, 800]:
                    window.setWidth(pane_width * len(panes))
                    settle_geometry("layoutPanelChooser", "layoutTitle")
                    assert header.height() > 0 and title.height() > 0
                    assert title.property("text") == layout_name
            assert not qml_warnings, "\n".join(qml_warnings)
            print("LAYOUT_NATIVE_OK")
        except Exception as error:
            traceback.print_exc()
            failures.append(error)
        finally:
            retirements = []
            info_owner = globals().get("info_observation")
            if info_owner is not None:
                retirements.append(("Info publication", info_owner.close))
                globals()["info_observation"] = None
            publication_owner = globals().get("layout_publications")
            if publication_owner is not None:
                retirements.append(("layout publications", publication_owner.close))
                globals()["layout_publications"] = None
            if paints is not None:
                retirements.extend((
                    ("paint synchronization", lambda: window.afterSynchronizing.disconnect(paints.synchronized)),
                    ("paint swap", lambda: window.frameSwapped.disconnect(paints.swapped))))
            retirements.extend((
                ("exit phase", lambda: phase("application-exit-request", bool(failures))),
                ("application exit", lambda: app.exit(1 if failures else 0))))
            finish_layout_observers(retirements, failures)

    when_native_ready(app, checks,
                      window_query=lambda: native_window(app, 'layout'),
                      on_failure=failures.append)
    return app


panes = [tuple(PANELS)] * int(sys.argv[1])
with (
    frozen_ops_clock(),
    patch.object(QueuedCommandSender, "submit", observed_submit),
    patch("pytrain_ui.qt.layout_controller.LayoutController", ObservedLayout),
    patch("pytrain_ui.qt.layout_controller.LaunchPadController", ObservedLaunch),
    patch("pytrain_ui.qt.ops_controller.OpsController", ObservedOps),
    patch.object(type(base_state), "base_name", layout_name_value),
    patch(
        "pytrain_ui.qt.tile_view_preferences.QSettings",
        lambda: QSettings(settings_directory.name + "/tile-view.ini", QSettings.Format.IniFormat),
    ),
    patch("PySide6.QtGui.QGuiApplication", side_effect=app_factory),
    patch(
        "pytrain_ui.qt.admin_controller.PyTrain.current",
        return_value=SimpleNamespace(
            is_server=False,
            server_version=None,
            admin_exit_requested=False,
            is_synchronized=lambda: True,
            echo=False,
            debug=False,
        ),
    ),
    patch("pytrain.comm.command_listener.CommandDispatcher.get", return_value=Mock()),
    patch("pytrain.pdi.pdi_listener.PdiDispatcher.is_built", return_value=False),
    patch(
        "pytrain.accessories.configured_accessory.ConfiguredAccessorySet.from_file",
        return_value=SimpleNamespace(configured_all=lambda: [configured]),
    ),
    patch.object(CommandReq, "send", capture),
    patch.object(PdiReq, "send", capture),
):
    phase("run-layout-enter")
    code = run_layout(
        panes,
        width=800 * len(panes),
        height=480,
        full_screen=len(sys.argv) > 2,
        columns=3 if len(sys.argv) > 2 else None,
    )
phase("run-layout-return")
assert not failures, failures
assert code == 0, code
"""


# Only this separate control delays the production callback in copied QML.
# The ordinary Layout scenario loads unchanged QML and remains automatic.
# noinspection SpellCheckingInspection
LAYOUT_DETAIL_HELD_CHILD = (
    LAYOUT_CHILD.replace(
        "from tempfile import TemporaryDirectory",
        r"""from tempfile import TemporaryDirectory
from pathlib import Path
import shutil
import pytrain_ui.qt.app as qt_app
qml_directory = TemporaryDirectory(prefix="layout-detail-control-")
diagnostic_qml = Path(qml_directory.name) / "qml"
shutil.copytree(Path(qt_app.__file__).parent / "qml", diagnostic_qml)
pane_qml = diagnostic_qml / "LayoutPane.qml"
qml = pane_qml.read_text().replace('    property string loadedAccessoryKey: ""',
    '    property string loadedAccessoryKey: ""\n'
    '    property bool diagnosticHoldAccessoryLoad: false\n'
    '    property bool diagnosticAccessoryLoadPending: false\n'
    '    onDiagnosticHoldAccessoryLoadChanged: {\n'
    '        if (!diagnosticHoldAccessoryLoad && diagnosticAccessoryLoadPending) Qt.callLater(root.loadAccessory)\n'
    '    }')
qml = qml.replace('    function loadAccessory() {',
    '    function loadAccessory() {\n'
    '        if (diagnosticHoldAccessoryLoad) { diagnosticAccessoryLoadPending = true; return }\n'
    '        diagnosticAccessoryLoadPending = false')
qml = qml.replace('                id: detailLoader',
    '                id: detailLoader\n                objectName: "diagnosticDetailLoader"')
pane_qml.write_text(qml)""",
        1,
    )
    .replace(
        '    patch.object(type(base_state), "base_name", layout_name_value),',
        '    patch("pytrain_ui.qt.app.files", return_value=diagnostic_qml),\n'
        '    patch.object(type(base_state), "base_name", layout_name_value),',
        1,
    )
    .replace(
        "                    controller.openAccessory(key)",
        r"""                    pane.setProperty("diagnosticHoldAccessoryLoad", True)
                    with observed_signal(pane.diagnosticAccessoryLoadPendingChanged) as pending_load:
                        controller.openAccessory(key)
                        wait_until(lambda: any(actual_revision > before_revision and actual_key == key
                                               for actual_revision, actual_key in receipts))
                        pending_load.wait(timeout=2)
                    loader = named("diagnosticDetailLoader", pane)
                    assert pane.property("diagnosticAccessoryLoadPending")
                    assert pane.property("loadedAccessoryKey") != key
                    assert not evaluate("status === Loader.Ready", loader) and loader.property("item") is None
                    print("DETAIL_PUBLISHED_WITHOUT_VIEW", key, flush=True)
                    pane.setProperty("diagnosticHoldAccessoryLoad", False)""",
        1,
    )
    .replace(
        '            open_accessory_detail("configured:loader")',
        '            diagnostic_view = open_accessory_detail("configured:loader")\n'
        '            loader = named("diagnosticDetailLoader", pane)\n'
        '            assert pane.property("loadedAccessoryKey") == "configured:loader"\n'
        '            assert evaluate("status === Loader.Ready", loader)\n'
        '            assert loader.property("item") is diagnostic_view\n'
        '            bound = diagnostic_view.property("accessory")\n'
        '            bound = bound.toVariant() if hasattr(bound, "toVariant") else bound\n'
        "            assert bound == controller.detail\n"
        '            assert not qml_warnings, "\\n".join(qml_warnings)\n'
        '            print("CURRENT_DETAIL_VIEW_READY", flush=True)\n'
        '            print("LAYOUT_NATIVE_OK")\n'
        "            return",
        1,
    )
)


@pytest.mark.qt_gui
def test_layout_detail_publication_cannot_acknowledge_a_deferred_accessory_view():
    result = subprocess.run(
        [sys.executable, "-c", traceback_program(LAYOUT_DETAIL_HELD_CHILD, interval=15, repeat=True), "1"],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=NATIVE_PROCESS_WATCHDOG_SECONDS,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "DETAIL_PUBLISHED_WITHOUT_VIEW configured:loader" in result.stdout
    assert "CURRENT_DETAIL_VIEW_READY" in result.stdout


@pytest.mark.qt_gui
@pytest.mark.qt_smoke
@pytest.mark.parametrize("panes,fullscreen", [(1, False), (2, False), (1, True)])
def test_layout_host_at_pi_resolution_preserves_controls_and_pane_independence(panes, fullscreen, request):
    started_at = monotonic()
    try:
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                traceback_program(LAYOUT_CHILD, interval=15, repeat=True),
                str(panes),
                *(["fullscreen"] if fullscreen else []),
            ],
            env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
            capture_output=True,
            text=True,
            timeout=NATIVE_PROCESS_WATCHDOG_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        output = error.stdout or b""
        diagnostic = error.stderr or b""
        if isinstance(output, bytes):
            output = output.decode(errors="replace")
        if isinstance(diagnostic, bytes):
            diagnostic = diagnostic.decode(errors="replace")
        pytest.fail(
            f"Native child watchdog expired after {error.timeout}s\n{output}\n{diagnostic}",
            pytrace=False,
        )
    finally:
        record_native_elapsed(request.node.user_properties, started_at, reference_seconds=35)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "LAYOUT_NATIVE_OK" in result.stdout


def test_native_watchdog_keeps_partial_phase_and_stack_output(monkeypatch):
    def expired(*_args, **_kwargs):
        raise subprocess.TimeoutExpired("native child", 20, output=b"last phase", stderr=b"native stack")

    monkeypatch.setattr("subprocess.run", expired)
    with pytest.raises(pytest.fail.Exception) as failure:
        test_layout_host_at_pi_resolution_preserves_controls_and_pane_independence(
            1, False, SimpleNamespace(node=SimpleNamespace(user_properties=[]))
        )
    message = str(failure.value)
    assert "watchdog expired after 20s" in message
    assert "last phase" in message
    assert "native stack" in message


def geometry_boundary(namespace: dict[str, Any]) -> Callable[..., None]:
    definition = next(
        node
        for node in ast.walk(ast.parse(LAYOUT_CHILD))
        if isinstance(node, ast.FunctionDef) and node.name == "settle_geometry"
    )
    # Exercise the exact child helper, replacing only the graphics boundary.
    exec(
        compile(
            ast.Module(body=[definition], type_ignores=[]),
            "<geometry sequence>",
            "exec",
        ),
        namespace,
    )
    return namespace["settle_geometry"]


def test_geometry_boundary_retries_an_absent_required_delegate_without_accepting_the_subset():
    owner, pane, target = object(), object(), object()
    window = Mock()
    window.contentItem.return_value = owner
    named = Mock(side_effect=[StopIteration, target])
    calls = []

    def wait(actual_window, resolve, *, timeout):
        calls.append("wait")
        assert actual_window is window and timeout == 2
        assert resolve() is None
        calls.append("required absent")
        assert resolve() == [owner, pane, target]
        calls.append("required present")

    boundary = geometry_boundary({"window": window, "pane": pane, "named": named, "wait_for_native_layout": wait})
    boundary("required")
    assert named.call_args_list == [call("required", pane), call("required", pane)]
    assert calls == ["wait", "required absent", "required present"]


def test_geometry_boundary_preserves_unrelated_context_errors():
    error = AttributeError("retired context")
    window = Mock()

    def wait(_window, resolve, *, timeout):
        assert timeout == 2
        resolve()

    boundary = geometry_boundary(
        {
            "window": window,
            "pane": object(),
            "named": Mock(side_effect=error),
            "wait_for_native_layout": wait,
        }
    )
    with pytest.raises(AttributeError) as caught:
        boundary("required")
    assert caught.value is error


def accessory_detail_boundary(namespace: dict[str, Any]) -> Callable[[str], Any]:
    definition = next(
        node
        for node in ast.walk(ast.parse(LAYOUT_CHILD))
        if isinstance(node, ast.FunctionDef) and node.name == "open_accessory_detail"
    )
    # Exercise the exact child orchestration with plain graphics observations.
    namespace.setdefault("failures", [])
    namespace["finish_layout_observers"] = layout_observer_cleanup()
    exec(
        compile(
            ast.Module(body=[definition], type_ignores=[]),
            "<accessory detail sequence>",
            "exec",
        ),
        namespace,
    )
    return namespace["open_accessory_detail"]


class DetailControllerDouble:
    def __init__(self):
        self.detailsRevision = 1
        self.detail = {"key": "previous"}
        self.detailChanged = Mock()
        self.openAccessory = Mock()


@pytest.mark.parametrize("lose_view_after_paint", [False, True])
def test_accessory_detail_boundary_reacquires_current_view_through_layout_and_paint(
    lose_view_after_paint,
):
    from weakref import ref

    controller = DetailControllerDouble()
    pane, header, root, loader = Mock(), Mock(), Mock(), Mock()
    header.parentItem.return_value = root
    root.parentItem.return_value = loader
    current = {"key": "configured:loader", "name": "Current"}
    prior = {"key": "previous"}
    loaded, ready, binding = ["previous"], [False], [prior]
    item: list[object | None] = [None]
    calls = []
    pane.property.side_effect = lambda _name: loaded[0]
    loader.property.side_effect = lambda _name: item[0]
    root.property.side_effect = lambda name: controller if name == "controller" else binding[0]
    controller.detailChanged.connect.side_effect = lambda _callback: calls.append("connect")

    def opened(key):
        calls.append("open")
        assert key == "configured:loader"
        controller.detailsRevision = 2
        controller.detail = current
        controller.detailChanged.connect.call_args.args[0]()
        calls.append("publication")

    controller.openAccessory.side_effect = opened
    named = Mock(return_value=header)

    def wait(predicate):
        assert calls == ["connect", "open", "publication"]
        assert not predicate(), "The previous loaded key must not acknowledge the new detail"
        loaded[0] = "configured:loader"
        named.side_effect = StopIteration
        assert not predicate(), "Publication must not imply the deferred view exists"
        named.side_effect = None
        assert not predicate(), "An unready Loader must not acknowledge its item"
        ready[0] = True
        item[0] = object()
        assert not predicate(), "A different item must not acknowledge the current root"
        item[0] = root
        assert not predicate(), "The current item must bind the current accessory model"
        binding[0] = current
        assert predicate()
        calls.append("view ready")

    replacement = Mock()
    replacement.parentItem.return_value = loader
    replacement.property.side_effect = root.property.side_effect

    def settled(resolve):
        assert resolve() == [root]
        assert calls[-1] == "view ready"
        named.side_effect = StopIteration
        with pytest.raises(StopIteration):
            resolve()
        named.side_effect = None
        header.parentItem.return_value = replacement
        item[0] = replacement
        assert resolve() == [replacement], "Geometry must reacquire a replaced current view"
        calls.append("layout")

    def paint():
        calls.append("paint")
        if lose_view_after_paint:
            named.side_effect = StopIteration

    boundary = accessory_detail_boundary(
        {
            "controller": controller,
            "pane": pane,
            "ref": ref,
            "named": named,
            "evaluate": lambda _expression, actual: ready[0] if actual is loader else False,
            "wait_until": wait,
            "settle_geometry": settled,
            "committed_paint": paint,
        }
    )
    if lose_view_after_paint:
        with pytest.raises(
            AssertionError,
            match="current accessory view changed during committed paint",
        ):
            boundary("configured:loader")
    else:
        assert boundary("configured:loader") is replacement
    assert calls == ["connect", "open", "publication", "view ready", "layout", "paint"]
    controller.detailChanged.disconnect.assert_called_once_with(controller.detailChanged.connect.call_args.args[0])


def test_accessory_detail_boundary_rejects_a_cached_prior_revision_without_a_current_publication():
    from weakref import ref

    controller = DetailControllerDouble()
    controller.detail = {"key": "configured:loader"}
    layout, paint = Mock(), Mock()

    def wait(predicate):
        assert not predicate()
        raise AssertionError("No current detail publication")

    boundary = accessory_detail_boundary(
        {
            "controller": controller,
            "pane": Mock(),
            "ref": ref,
            "wait_until": wait,
            "settle_geometry": layout,
            "committed_paint": paint,
        }
    )
    with pytest.raises(AssertionError, match="No current detail publication"):
        boundary("configured:loader")
    layout.assert_not_called()
    paint.assert_not_called()
    controller.detailChanged.disconnect.assert_called_once()


def test_accessory_detail_boundary_preserves_loader_context_errors_and_disconnects_observation():
    from weakref import ref

    controller = DetailControllerDouble()
    pane = Mock()
    pane.property.return_value = "configured:loader"
    error = RuntimeError("Retired Loader context")

    def opened(_key):
        controller.detailsRevision = 2
        controller.detail = {"key": "configured:loader"}
        controller.detailChanged.connect.call_args.args[0]()

    controller.openAccessory.side_effect = opened
    boundary = accessory_detail_boundary(
        {
            "controller": controller,
            "pane": pane,
            "ref": ref,
            "named": Mock(side_effect=error),
            "wait_until": lambda predicate: predicate(),
        }
    )
    with pytest.raises(RuntimeError) as caught:
        boundary("configured:loader")
    assert caught.value is error
    controller.detailChanged.disconnect.assert_called_once()


def layout_observer_cleanup() -> Callable[..., Any]:
    definition = next(
        node
        for node in ast.parse(LAYOUT_CHILD).body
        if isinstance(node, ast.FunctionDef) and node.name == "finish_layout_observers"
    )
    namespace: dict[str, Any] = {"sys": sys}
    exec(
        compile(
            ast.fix_missing_locations(ast.Module(body=[definition], type_ignores=[])),
            "<actual Layout observer retirement>",
            "exec",
        ),
        namespace,
    )
    return namespace["finish_layout_observers"]


@pytest.mark.parametrize("primary", [None, AssertionError("original publication failure")])
@pytest.mark.parametrize("failure", [False, RuntimeError("disconnect"), KeyboardInterrupt(), SystemExit(4)])
def test_actual_detail_cleanup_cancellation_wins_but_ordinary_cleanup_preserves_body(primary, failure):
    from weakref import ref

    controller = DetailControllerDouble()
    controller.detailChanged.disconnect.side_effect = None if failure is False else failure
    controller.detailChanged.disconnect.return_value = failure
    pane, header, root, loader = Mock(), Mock(), Mock(), Mock()
    pane.property.return_value = "configured:loader"
    header.parentItem.return_value = root
    root.parentItem.return_value = loader
    loader.property.return_value = root
    root.property.side_effect = lambda name: controller if name == "controller" else controller.detail

    def opened(_key):
        controller.detailsRevision = 2
        controller.detail = {"key": "configured:loader"}
        controller.detailChanged.connect.call_args.args[0]()

    controller.openAccessory.side_effect = opened

    def wait(predicate):
        if primary is not None:
            Mock(side_effect=primary)()
        assert predicate()

    boundary = accessory_detail_boundary(
        {
            "controller": controller,
            "pane": pane,
            "ref": ref,
            "named": Mock(return_value=header),
            "evaluate": lambda *_args: True,
            "wait_until": wait,
            "settle_geometry": Mock(),
            "committed_paint": Mock(),
        }
    )
    expected = failure if isinstance(failure, (KeyboardInterrupt, SystemExit)) else primary
    if expected is None:
        expected = RuntimeError if failure is False else failure
    expected_type: type[BaseException] = RuntimeError if expected is RuntimeError else type(expected)
    with pytest.raises(expected_type) as caught:
        boundary("configured:loader")
    if not isinstance(expected, type):
        assert caught.value is expected
    controller.detailChanged.disconnect.assert_called_once()
    if primary is not None:
        assert caught.value.__notes__, "The displaced body or secondary cleanup must remain recorded"


@pytest.mark.parametrize("primary", [None, AssertionError("body"), KeyboardInterrupt(), SystemExit(3)])
@pytest.mark.parametrize("fault", [False, RuntimeError("disconnect"), KeyboardInterrupt(), SystemExit(4)])
def test_actual_checks_finally_attempts_both_callbacks_and_exit_preserving_primary(primary, fault):
    tree = ast.parse(LAYOUT_CHILD)
    checks = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "checks")
    guarded = next(node for node in checks.body if isinstance(node, ast.Try))
    actual = compile(
        ast.fix_missing_locations(ast.Module(body=guarded.finalbody, type_ignores=[])),
        "<actual Layout checks finally>",
        "exec",
    )
    ledger, failures = [], []

    def synchronized(_callback):
        ledger.append("synchronization")
        if fault is False:
            return False
        raise fault

    def swapped(_callback):
        ledger.append("swap")

    namespace = {
        "paints": SimpleNamespace(synchronized=object(), swapped=object()),
        "window": SimpleNamespace(
            afterSynchronizing=SimpleNamespace(disconnect=synchronized),
            frameSwapped=SimpleNamespace(disconnect=swapped),
        ),
        "app": SimpleNamespace(exit=lambda code: ledger.append(("exit", code))),
        "phase": lambda label, failed: ledger.append((label, failed)),
        "failures": failures,
        "finish_layout_observers": layout_observer_cleanup(),
    }

    def cleanup():
        exec(actual, namespace)

    if isinstance(primary, (KeyboardInterrupt, SystemExit)):
        expected = primary
    elif isinstance(fault, (KeyboardInterrupt, SystemExit)):
        expected = fault
    elif primary is not None:
        expected = primary
    else:
        expected = RuntimeError if fault is False else fault
    expected_type: type[BaseException] = RuntimeError if expected is RuntimeError else type(expected)
    with pytest.raises(expected_type) as caught:
        if primary is None:
            cleanup()
        else:
            try:
                Mock(side_effect=primary)()
            finally:
                cleanup()
    if not isinstance(expected, type):
        assert caught.value is expected
    assert ledger == [
        "synchronization",
        "swap",
        ("application-exit-request", True),
        ("exit", 1),
    ]


def test_observer_cleanup_attempts_exit_after_second_callback_failure_and_keeps_cancellation():
    cleanup = layout_observer_cleanup()
    cancellation = KeyboardInterrupt()
    later = Mock()
    with pytest.raises(KeyboardInterrupt) as caught:
        cleanup(
            (
                ("first", Mock(side_effect=ValueError("first"))),
                ("second", Mock(side_effect=cancellation)),
                ("exit", later),
            )
        )
    assert caught.value is cancellation
    later.assert_called_once_with()


def test_held_layout_control_retains_original_qml_warning_oracle_before_return():
    tree = ast.parse(LAYOUT_DETAIL_HELD_CHILD)
    checks = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "checks")
    guarded = next(node for node in checks.body if isinstance(node, ast.Try))
    early = next(index for index, node in enumerate(guarded.body) if isinstance(node, ast.Return))
    preceding = guarded.body[:early]
    warnings = [
        node
        for node in preceding
        if isinstance(node, ast.Assert)
        and isinstance(node.test, ast.UnaryOp)
        and isinstance(node.test.operand, ast.Name)
        and node.test.operand.id == "qml_warnings"
    ]
    assert len(warnings) == 1
    with pytest.raises(AssertionError, match="unexpected QML warning"):
        exec(
            compile(
                ast.fix_missing_locations(ast.Module(body=warnings, type_ignores=[])),
                "<original warning oracle before held return>",
                "exec",
            ),
            {"qml_warnings": ["unexpected QML warning"]},
        )


def test_saved_body_failure_survives_cleanup_and_exit_when_except_has_returned():
    primary = AssertionError("original body")
    failures = [primary]
    later = Mock()
    layout_observer_cleanup()(
        (("disconnect", Mock(side_effect=RuntimeError("close"))), ("exit", later)),
        failures,
    )
    assert failures[0] is primary and len(failures) == 2
    assert primary.__notes__
    later.assert_called_once_with()


@pytest.mark.parametrize("cancellation", [KeyboardInterrupt(), SystemExit(4)])
def test_saved_ordinary_body_does_not_suppress_cleanup_cancellation(cancellation):
    body = AssertionError("saved body")
    failures = [body]
    later = Mock()
    with pytest.raises(type(cancellation)) as caught:
        layout_observer_cleanup()((("disconnect", Mock(side_effect=cancellation)), ("exit", later)), failures)
    assert caught.value is cancellation and failures == [body, cancellation]
    assert cancellation.__notes__ and "saved body" in cancellation.__notes__[-1]
    later.assert_called_once_with()


@pytest.mark.parametrize("cancellation", [KeyboardInterrupt(), SystemExit(4)])
def test_saved_cancellation_still_propagates_after_healthy_cleanup(cancellation):
    later = Mock()
    with pytest.raises(type(cancellation)) as caught:
        layout_observer_cleanup()((("exit", later),), [cancellation])
    assert caught.value is cancellation
    later.assert_called_once_with()
