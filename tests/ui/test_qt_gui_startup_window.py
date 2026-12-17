#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Real-window coverage of buttons-file startup and committed GUI selections."""

import subprocess
from time import monotonic
from types import SimpleNamespace

import pytest

from tests.ui.native_liveness_support import NATIVE_PROCESS_WATCHDOG_SECONDS, record_native_elapsed

from tests.ui.native_deck_support import run_native_program


# The embedded child program uses valid Qt API class names.
# noinspection SpellCheckingInspection
WINDOW_CHECK = r"""import sys
import faulthandler
from time import monotonic as diagnostic_clock

diagnostic_started = diagnostic_clock()

def phase(name, *details):
    print("NATIVE_PHASE", round(diagnostic_clock() - diagnostic_started, 3), name, *details,
          file=sys.stderr, flush=True)

faulthandler.enable()
phase("child-enter")
import traceback
from types import SimpleNamespace
from unittest.mock import Mock, patch
from PySide6.QtCore import QCoreApplication, QTimer, QPointF, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from pytrain.cli.pytrain import PyTrain
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.components import ConsistComponent
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt import QtCabGui
from tests.ui.native_deck_support import when_native_ready, wait_for_native_layout
from tests.ui.native_cab_readiness import current_cab_frame
from tests.ui.native_deck_support import wait_until
from tests.ui.native_liveness_support import guard_selected_mainloop

phase("qt-imports-complete")
store = ComponentStateStore.build()
for scope, address in (
    (CommandScope.ENGINE, 37),
    (CommandScope.ENGINE, 12),
    (CommandScope.TRAIN, 502),
    (CommandScope.SWITCH, 4),
    (CommandScope.ROUTE, 6),
):
    state = store.get_state(scope, address)
    state.initialize(scope, address)
    if scope in (CommandScope.ENGINE, CommandScope.TRAIN):
        state.comp_data.road_name = "Test"
        state.comp_data.control_type = 2
        state.comp_data.engine_type = 5 if address == 12 else 0
store.get_state(CommandScope.TRAIN, 502).comp_data.consist_comps = [ConsistComponent(12, 10)]
runtime = SimpleNamespace(
    register_startup_gui=lambda run, close: None,
    set_gui_restart_command=lambda command: None,
    set_gui_update_handler=lambda update: None,
    is_server=False,
    server_version=None,
    admin_exit_requested=False,
    debug=False,
    echo=False,
    is_synchronized=lambda: True,
)
failures = []
completed_checks = []
deck = sys.argv[1] == "deck"
seen = []


def descendants(item):
    for child in item.childItems():
        yield child
        yield from descendants(child)


def named(name, parent):
    # Overlay keys retain QObject ownership in their source header, while their
    # visual parent is the window overlay so modal panels cannot block them.
    if name == "allStopButton":
        item = parent.findChild(QQuickItem, name)
        assert item is not None, name
        return item
    return next(item for item in descendants(parent) if item.objectName() == name)


def check_all_stop(button):
    assert button.property("beveled")
    assert button.property("text") == "ALL\nSTOP"
    base_size = 18 if button.property("compact") else 22
    assert button.property("font").pixelSize() == base_size, "All Stop must preserve the shared header font size"
    caption = button.property("contentItem")
    assert caption.property("lineCount") == 2 and not caption.property("truncated")
    expression = QQmlExpression(QQmlEngine.contextForObject(caption), caption, "fontInfo.pixelSize")
    assert expression.evaluate()[0] > base_size, "The fitted All Stop label must use a larger font"
    assert not expression.hasError(), expression.error().toString()
    surface = named("raisedButtonSurface", button)
    text_top = caption.mapToItem(button, QPointF(0, (caption.height() - caption.property("contentHeight")) / 2)).y()
    text_bottom = text_top + caption.property("contentHeight")
    assert text_top >= surface.y() - 1
    assert text_bottom <= surface.y() + surface.height() + 1, "Both lines must stay on the main button face"


def admit_scene(workspace, cab=None):
    # Observe current scene layout independently of every bounds/font assertion.
    window = workspace.window()
    if cab is not None:
        pane = SimpleNamespace(workspace=workspace, cab=cab)
        wait_until(lambda: current_cab_frame(pane, workspace, "ENGINE", 37) is not None,
                   "The selected startup engine must reach its current QML owner")
    def items():
        return [workspace, *(item for item in descendants(workspace)
                             if item.isVisible() and item.width() > 0 and item.height() > 0)]
    wait_for_native_layout(window, items)
    if cab is not None:
        assert current_cab_frame(pane, workspace, "ENGINE", 37) is not None


def check_cab_keys(workspace, cab):
    phase("cab-keys-enter")
    workspace.setProperty("engineCatalogVisible", False)
    admit_scene(workspace, cab)
    view = named("operatingCabView", workspace)
    assert view.isVisible()
    assert not view.property("compact")
    assert view.property("keyCab").property("roadNumber") == "0037"
    assert view.property("titleRoadNumber") == "37"
    assert named("cabOperatingTitle", view).property("title") == "Engine  #37"
    band_heights = []
    for name in (
        "actionControl_startup",
        "actionControl_shutdown",
        "actionControl_front_coupler",
        "actionControl_boost",
    ):
        key = named(name, view)
        assert key.isVisible(), name
        assert key.property("beveled")
        assert named("buttonBevel", key).property("beveled")
        band = key.property("lowerBevelHeight")
        assert 0 < band <= key.height() * 0.34, "Main keys need a shallow bevel"
        band_heights.append(band)
        if name in ("actionControl_startup", "actionControl_shutdown"):
            artwork = next(
                item
                for item in key.property("contentItem").childItems()
                if item.isVisible() and item.width() > 0 and item.height() > 0
            )
            bottom = artwork.mapToItem(key, QPointF(0, artwork.height())).y()
            assert bottom <= key.height() - band - 4, "Power icons must stay above the bevel"
            assert artwork.width() >= 40, "Power icons must remain readable"
    assert max(band_heights) - min(band_heights) <= 1
    auxiliary = [
        item
        for item in descendants(view)
        if item.isVisible() and item.objectName().startswith("auxControl_") and item.property("auxFace")
    ]
    assert len(auxiliary) == 3
    populated = 0
    for key in auxiliary:
        primary = named("functionButtonAuxLabel", key)
        subtitle = named("functionButtonSubtitle", key)
        edge = key.height() - key.property("lowerBevelHeight")
        primary_bottom = primary.mapToItem(key, QPointF(0, primary.height())).y()
        assert primary_bottom < edge, "Aux identifiers belong on the main face"
        assert primary.property("perspectiveTilt") == 0
        assert subtitle.property("perspectiveTilt") == 30
        assert subtitle.isVisible() == bool(key.property("subtitle"))
        if subtitle.isVisible():
            populated += 1
            assert subtitle.property("text") == key.property("subtitle")
            assert subtitle.mapToItem(key, QPointF(0, 0)).y() >= edge
            assert not subtitle.property("truncated")
    assert populated >= 2, "Exercise the Sequence and Lights sublabels"
    picker = named("variableControlSelector", view)
    assert picker.property("contentItem").property("perspectiveTilt") == 0
    assert picker.property("background").property("beveled") is False
    reset = next(
        item
        for item in descendants(view)
        if item.property("text") == "Reset" and item.metaObject().indexOfSignal("clicked()") >= 0
    )
    assert reset.property("beveled")
    assert named("functionButtonLabel", reset).property("perspectiveTilt") == 0
    check_all_stop(named("allStopButton", view))
    view.setProperty("effectsVisible", True)
    admit_scene(workspace)
    master = named("actionControl_master_volume_up", view)
    assert master.isVisible()
    assert abs(master.property("lowerBevelHeight") - band_heights[0]) <= 1
    controls = [
        item for item in descendants(view) if item.isVisible() and item.objectName().startswith("actionControl_")
    ]
    assert all(abs(item.property("lowerBevelHeight") - band_heights[0]) <= 1 for item in controls)
    address_key = named("actionControl_set_address", view)
    assert named("functionButtonLabel", address_key).property("perspectiveTilt") == 0
    view.setProperty("effectsVisible", False)
    admit_scene(workspace)


def factory(argv):
    phase("application-factory-enter")
    app = QGuiApplication(argv)
    app.aboutToQuit.connect(lambda: phase("application-about-to-quit"))

    def check():
        phase("checks-enter")
        try:
            window = next(window for window in app.allWindows() if window.property("activeTarget") is not None)
            context = QQmlEngine.contextForObject(window)
            if deck:
                workspace = window.property("rightPane")
                cab = context.contextProperty("rightCabController")
                links = context.contextProperty("rightTrainLinkController")
            else:
                assert (window.width(), window.height()) == (800, 1280)
                workspace = window.property("workspace")
                cab = context.contextProperty("cabController")
                links = context.contextProperty("trainLinkController")
            assert gui.scope == CommandScope.TRAIN
            assert gui.tmcc_id == 502, gui.selection
            assert gui.active_engine_state is store.get_state(CommandScope.TRAIN, 502)
            assert links.select(12)
            app.processEvents()
            assert (gui.scope, gui.tmcc_id) == (CommandScope.ENGINE, 12), gui.selection
            assert cab.tmccId == 502, "Selecting a car must preserve the train throttle target"
            links.clearSelection()
            app.processEvents()
            assert (gui.scope, gui.tmcc_id) == (CommandScope.TRAIN, 502)
            if deck:
                left = context.contextProperty("leftCabController")
                left.selectAddress("ENGINE", 37)
                window.property("leftPane").setProperty("activeScope", "ENGINE")
                context.contextProperty("deckController").focusPane("left")
                app.processEvents()
                assert (gui.scope, gui.tmcc_id) == (CommandScope.ENGINE, 37), gui.selection
            else:
                cab.selectAddress("ENGINE", 37)
                workspace.setProperty("activeScope", "ENGINE")
                app.processEvents()
                assert (gui.scope, gui.tmcc_id) == (CommandScope.ENGINE, 37), gui.selection
                check_cab_keys(workspace, cab)
                window.setHeight(800)
                admit_scene(workspace)
                retained_view = named("operatingCabView", workspace)
                retained_stop = named("allStopButton", retained_view)
                check_all_stop(retained_stop)
                window.setHeight(1280)
                admit_scene(workspace)
                switches = context.contextProperty("switchOpsController")
                switches.select(4)
                workspace.setProperty("activeScope", "SWITCH")
                app.processEvents()
                assert (gui.scope, gui.tmcc_id) == (CommandScope.SWITCH, 4), gui.selection
                add = next(
                    item for item in descendants(workspace) if item.property("text") == "Add…" and item.isVisible()
                )
                assert add.property("beveled")
                for scope_name in ("SWITCH", "ACCESSORY"):
                    workspace.setProperty("activeScope", scope_name)
                    for height, expected_font in ((800, 18), (1280, 22)):
                        window.setHeight(height)
                        admit_scene(workspace)
                        header_buttons = [
                            item
                            for item in descendants(workspace)
                            if item.isVisible()
                            and item.property("text") in ("Add…", "LCS…")
                            and item.metaObject().indexOfSignal("clicked()") >= 0
                        ]
                        assert len(header_buttons) == 2
                        assert all(item.property("font").pixelSize() == expected_font for item in header_buttons), (
                            "Enlarging All Stop must not enlarge Add or LCS labels"
                        )
                for item in descendants(workspace):
                    if item.property("text") in ("Thru", "Out") and item.metaObject().indexOfProperty("beveled") >= 0:
                        assert item.property("beveled") is False
                routes = context.contextProperty("routeOpsController")
                routes.select(6)
                workspace.setProperty("activeScope", "ROUTE")
                app.processEvents()
                assert (gui.scope, gui.tmcc_id) == (CommandScope.ROUTE, 6), gui.selection
                for width, height in ((800, 1280), (720, 1000), (720, 900), (800, 800), (480, 800)):
                    workspace.setProperty("activeScope", "ENGINE")
                    workspace.setProperty("engineCatalogVisible", False)
                    window.resize(width, height)
                    admit_scene(workspace)
                    operating_view = named("operatingCabView", workspace)
                    operating_stop = named("allStopButton", operating_view)
                    expected_position = operating_stop.mapToScene(QPointF(0, 0))
                    expected_size = (operating_stop.width(), operating_stop.height())
                    expected_left = operating_view.mapToScene(
                        QPointF(operating_view.property("operatingEdgeInset"), 0)
                    ).x()
                    expected_right = expected_position.x() + operating_stop.width()
                    for scope_name in ("SWITCH", "ROUTE", "ACCESSORY", "ENGINE", "TRAIN"):
                        workspace.setProperty("activeScope", scope_name)
                        workspace.setProperty("engineCatalogVisible", scope_name in ("ENGINE", "TRAIN"))
                        admit_scene(workspace)
                        stops = [
                            item
                            for item in workspace.findChildren(QQuickItem, "allStopButton")
                            if item.isVisible()
                        ]
                        assert len(stops) == 1
                        stop = stops[0]
                        position = stop.mapToScene(QPointF(0, 0))
                        assert abs(position.x() - expected_position.x()) <= 1, (
                            width,
                            height,
                            scope_name,
                            position,
                            expected_position,
                            stop.width(),
                            operating_stop.width(),
                            workspace.width(),
                        )
                        assert abs(position.y() - expected_position.y()) <= 1, (
                            "All Stop must keep its position when switching between operation and rosters",
                            width,
                            height,
                            scope_name,
                            position,
                            expected_position,
                        )
                        assert (stop.width(), stop.height()) == expected_size
                        rosters = [
                            item
                            for item in descendants(workspace)
                            if item.isVisible()
                            and item.objectName() in ("operationsRoster", "accessoryRoster", "engineRoster")
                        ]
                        assert len(rosters) == 1
                        roster = rosters[0]
                        assert abs(roster.mapToScene(QPointF(0, 0)).x() - expected_left) <= 1
                        assert abs(roster.mapToScene(QPointF(roster.width(), 0)).x() - expected_right) <= 1
                if sys.platform == "darwin":
                    assert workspace.property("previewControlsAvailable")
                    preview_bar = window.findChild(QQuickItem, "devicePreviewBar")
                    viewport = named("cabPreviewViewport", workspace)
                    preview_positions = {}
                    for scope_name in ("SWITCH", "ROUTE", "ACCESSORY", "ENGINE", "TRAIN"):
                        previous_size = (window.width(), window.height())
                        previous_profile = workspace.property("previewProfile")
                        workspace.setProperty("activeScope", scope_name)
                        workspace.setProperty("engineCatalogVisible", scope_name in ("ENGINE", "TRAIN"))
                        admit_scene(workspace)
                        assert preview_bar.isVisible() and preview_bar.isEnabled()
                        assert workspace.property("previewProfile") == previous_profile
                        assert (window.width(), window.height()) == previous_size
                        for key, dimensions in (("pi", (720, 1280)), ("pycab", (800, 1280)), ("deck", (639, 800))):
                            button = named("previewProfile-" + key, preview_bar)
                            point = button.mapToScene(button.boundingRect().center()).toPoint()
                            QTest.mouseClick(window, Qt.LeftButton, pos=point)
                            admit_scene(workspace)
                            assert workspace.property("previewProfile") == key
                            assert button.property("checked")
                            assert workspace.property("devicePreviewActive")
                            assert (viewport.width(), viewport.height()) == dimensions
                            assert preview_bar.mapToScene(QPointF(0, preview_bar.height())).y() <= window.height()
                            stop = next(
                                item
                                for item in workspace.findChildren(QQuickItem, "allStopButton")
                                if item.isVisible()
                            )
                            position = stop.mapToScene(QPointF(0, 0))
                            actual = (position.x(), position.y(), stop.width(), stop.height())
                            if key not in preview_positions:
                                preview_positions[key] = actual
                            assert all(abs(a - b) <= 1 for a, b in zip(actual, preview_positions[key])), (
                                "Preview profiles must preserve header alignment across scopes",
                                scope_name,
                                key,
                            )
                    workspace.setProperty("manageVisible", True)
                    admit_scene(workspace)
                    button = named("previewProfile-pi", preview_bar)
                    QTest.mouseClick(
                        window, Qt.LeftButton, pos=button.mapToScene(button.boundingRect().center()).toPoint()
                    )
                    admit_scene(workspace)
                    assert preview_bar.isVisible() and workspace.property("previewProfile") == "pi"
                    assert (viewport.width(), viewport.height()) == (720, 1280)
                    workspace.setProperty("manageVisible", False)
                    workspace.setProperty("activeScope", "SWITCH")
                    admit_scene(workspace)
                    options = next(
                        item
                        for item in descendants(workspace)
                        if item.isVisible() and item.objectName() == "operationsOptionsTab"
                    )
                    QTest.mouseClick(
                        window, Qt.LeftButton, pos=options.mapToScene(options.boundingRect().center()).toPoint()
                    )
                    admit_scene(workspace)
                    assert options.property("optionsOpen")
                    button = named("previewProfile-pycab", preview_bar)
                    QTest.mouseClick(
                        window, Qt.LeftButton, pos=button.mapToScene(button.boundingRect().center()).toPoint()
                    )
                    admit_scene(workspace)
                    assert preview_bar.isVisible() and workspace.property("previewProfile") == "pycab", (
                        "Preview controls must remain usable while a modal panel is open"
                    )
            assert seen, "The startup handle must notify subscribers"
            completed_checks.append(sys.argv[1])
        except Exception:
            failures.append(traceback.format_exc())
        finally:
            phase("gui-close-enter")
            gui.close()
            phase("gui-close-return")

    def start_checks():
        when_native_ready(
            app, check,
            window_query=lambda: next((window for window in app.allWindows()
                                       if window.property("activeTarget") is not None), None),
            on_failure=failures.append,
        )

    start_checks()
    def quit_timer():
        phase("startup-quit-timer-fired")
        QCoreApplication.quit()

    phase("startup-readiness-registered", 15000)
    guard_selected_mainloop(app, quit_timer, interval_ms=15000)
    return app


with (
    patch("pytrain.comm.command_listener.CommandDispatcher.get", return_value=Mock()),
    patch.object(PyTrain, "current", return_value=runtime),
    patch("pytrain_ui.qt.session.restore_engine", return_value=37),
    patch("pytrain_ui.qt.session.save_engine"),
    patch("PySide6.QtGui.QGuiApplication", factory),
):
    gui = QtCabGui(
        tmcc_id=502,
        scope=CommandScope.TRAIN,
        deck=deck,
        width=1280 if deck else 800,
        height=800 if deck else 1280,
        full_screen=False,
    )
    gui.subscribe(seen.append)
    phase("gui-run-enter")
    assert gui.run() == 0
    phase("gui-run-return")
assert not failures, "\n".join(failures)
assert completed_checks == [sys.argv[1]], "Startup native checks did not complete"
print("STARTUP_GUI_OK")
phase("python-tail")
"""


@pytest.mark.qt_gui
@pytest.mark.qt_smoke
@pytest.mark.parametrize("mode", ["cab", "deck"])
def test_startup_window_preserves_runtime_selection_and_cab_key_geometry(mode, request):
    pytest.importorskip("PySide6")
    started_at = monotonic()
    try:
        result = run_native_program(
            WINDOW_CHECK,
            arguments=(mode,),
            timeout=NATIVE_PROCESS_WATCHDOG_SECONDS,
            periodic_tracebacks=True,
            traceback_interval=15,
        )
    except subprocess.TimeoutExpired as error:
        output = error.stdout or b""
        diagnostic = error.stderr or b""
        if isinstance(output, bytes):
            output = output.decode(errors="replace")
        if isinstance(diagnostic, bytes):
            diagnostic = diagnostic.decode(errors="replace")
        pytest.fail(f"Native child watchdog expired after {error.timeout}s\n{output}\n{diagnostic}", pytrace=False)
    finally:
        record_native_elapsed(request.node.user_properties, started_at, reference_seconds=20)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "STARTUP_GUI_OK" in result.stdout
    assert "Error:" not in result.stderr, result.stderr


def test_native_watchdog_keeps_partial_phase_and_stack_output(monkeypatch):
    def expired(*_args, **_kwargs):
        raise subprocess.TimeoutExpired("native child", 20, output=b"last phase", stderr=b"native stack")

    monkeypatch.setitem(globals(), "run_native_program", expired)
    with pytest.raises(pytest.fail.Exception) as failure:
        test_startup_window_preserves_runtime_selection_and_cab_key_geometry(
            "cab", SimpleNamespace(node=SimpleNamespace(user_properties=[]))
        )
    message = str(failure.value)
    assert "watchdog expired after 20s" in message
    assert "last phase" in message
    assert "native stack" in message


@pytest.mark.qt_gui
def test_startup_cannot_pass_when_the_event_loop_quits_without_running_checks(request):
    pytest.importorskip("PySide6")
    # Arm the intentional early quit only when the selected main executor runs.
    # Constructor event dispatch must not consume it before the real main loop.
    replacement = r"""    from PySide6.QtCore import QCoreApplication
    original_exec = app.exec
    def quit_without_checks():
        print("STARTUP_NEGATIVE_EXEC_ENTER", flush=True)
        QTimer.singleShot(0, QCoreApplication.quit)
        return original_exec()
    app.exec = quit_without_checks
    app.processEvents()
"""
    assert WINDOW_CHECK.count("    start_checks()") == 1
    source = WINDOW_CHECK.replace("    start_checks()", replacement)
    assert source != WINDOW_CHECK
    started_at = monotonic()
    try:
        result = run_native_program(
            source,
            arguments=("cab",),
            timeout=NATIVE_PROCESS_WATCHDOG_SECONDS,
            periodic_tracebacks=True,
            traceback_interval=15,
        )
    finally:
        record_native_elapsed(request.node.user_properties, started_at, reference_seconds=20)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "STARTUP_NEGATIVE_EXEC_ENTER" in result.stdout
    assert "Startup native checks did not complete" in result.stderr, result.stdout + result.stderr
    assert "STARTUP_GUI_OK" not in result.stdout
