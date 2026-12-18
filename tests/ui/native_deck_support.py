#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Explicit setup and isolated execution helpers for native Deck scenarios."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from contextlib import ExitStack
import os
import subprocess
import sys
from time import monotonic, sleep
from tempfile import TemporaryDirectory
import traceback
from unittest.mock import Mock, patch


def populate_deck_store():
    """Return the realistic roster shared by the native two-pane scenarios."""
    from pytrain.db.component_state_store import ComponentStateStore
    from pytrain.db.components import ConsistComponent
    from pytrain.protocol.constants import CommandScope

    store = ComponentStateStore.build()
    for address in range(1, 9):
        state = store.get_state(CommandScope.ENGINE, address)
        assert state is not None
        state.initialize(CommandScope.ENGINE, address)
        state.comp_data.road_name = f"Deck engine {address}"
        state.comp_data.control_type = 1
        state.comp_data.engine_type = 0
    train = store.get_state(CommandScope.TRAIN, 41)
    assert train is not None
    train.initialize(CommandScope.TRAIN, 41)
    train.comp_data.road_name = "Deck train"
    train.comp_data.control_type = 1
    train.comp_data.engine_type = 0
    train.comp_data.consist_comps = [ConsistComponent(1, 1), ConsistComponent(8, 10)]
    for scope in (CommandScope.SWITCH, CommandScope.ROUTE, CommandScope.ACC):
        state = store.get_state(scope, 12)
        assert state is not None
        state.initialize(scope, 12)
        state.comp_data.road_name = "Deck roster target"
    return store


def wait_until(predicate, message="Background Deck delivery did not complete"):
    from PySide6.QtCore import QCoreApplication

    deadline = monotonic() + 3
    while not predicate() and monotonic() < deadline:
        QCoreApplication.processEvents()
        sleep(0.002)
    assert predicate(), message


def visual_named(parent, name):
    """Find visual delegates whose QObject ownership differs from their layout."""
    if parent.objectName() == name:
        return parent
    for child in parent.childItems():
        found = visual_named(child, name)
        if found is not None:
            return found
    return None


def native_window(app, kind):
    """Resolve the visible scenario owner without admitting an unrelated popup."""
    markers = {"deck": "leftPane", "cab": "workspace", "layout": "focusedPane"}
    if kind not in (*markers, "standalone"):
        raise ValueError(f"Unknown native scenario window kind: {kind}")
    matches = []
    for window in app.allWindows():
        if not window.isVisible():
            continue
        matches_kind = (
            window.objectName() == "standalonePanelWindow"
            if kind == "standalone"
            else window.property(markers[kind]) is not None
        )
        if matches_kind:
            matches.append(window)
    if len(matches) > 1:
        raise AssertionError(f"Multiple visible {kind} scenario owners")
    return matches[0] if matches else None


def when_native_ready(
    app, checks: Callable[[], Any], *, window_query: Callable[[], Any], on_failure: Callable[[str], None], timeout=10
):
    """Schedule checks after the real window is exposed and has painted.

    Each probe returns to Qt instead of nesting an event loop during application
    construction. The unchanged readiness budget begins when the dispatcher
    first probes inside the selected app.exec, after construction can finish. The
    caller's process watchdog still bounds construction itself. A replacement
    window does not reset that budget. Never force-show a production-hidden view.
    """
    from PySide6.QtCore import QTimer

    # PySide6 supplies and pins this matching binding dependency.
    # noinspection PyPackageRequirements
    from shiboken6 import isValid
    from tests.ui.native_mainloop_support import mainloop_admission

    admission = mainloop_admission(app)
    step_runner: list[Any] = [None]
    timer = QTimer(app)
    timer.setInterval(10)
    registered_at = monotonic()
    started_at = None
    deadline = None
    observed: list[Any] = [None]
    frames = [0]
    stopped = [False]

    def painted():
        frames[0] += 1

    def stop():
        if step_runner[0] is not None:
            step_runner[0].close()
            step_runner[0] = None
        if stopped[0]:
            return
        stopped[0] = True
        timer.stop()
        window = observed[0]
        if window is not None and isValid(window):
            window.frameSwapped.disconnect(painted)
        timer.deleteLater()

    registration = admission.register(stop)

    def report_failure(message):
        registration.outcome = "failed"
        print(message, file=sys.stderr, flush=True)
        on_failure(message)
        app.exit(1)

    def check_window():
        nonlocal started_at, deadline
        if deadline is None:
            started_at = monotonic()
            deadline = started_at + timeout
        assert started_at is not None
        window = window_query()
        if window is not observed[0]:
            old = observed[0]
            if old is not None and isValid(old):
                old.frameSwapped.disconnect(painted)
            observed[0], frames[0] = window, 0
            if window is not None:
                window.frameSwapped.connect(painted)
        if window is not None and isValid(window):
            ready = window.isVisible() and window.isExposed() and window.isSceneGraphInitialized()
            if ready:
                window.update()
                if frames[0]:
                    stop()
                    result = checks()
                    from types import GeneratorType

                    from tests.ui.native_snapshot_steps import NativeSnapshotSteps, SnapshotScenario

                    if isinstance(result, (GeneratorType, SnapshotScenario)):
                        from tests.ui.native_row_size_steps import NativeRowSizeSteps

                        def completed_steps():
                            registration.outcome = "completed"
                            step_runner[0] = None
                            # Keep the registered stop closure alive while steps run.
                            assert stopped[0] and callable(stop)

                        def failed_steps(error):
                            step_runner[0] = None
                            stack = "".join(traceback.format_list(traceback.extract_tb(error.__traceback__)))
                            arguments = tuple(
                                arg for arg in error.args if type(arg) in (str, int, float, bool, type(None))
                            )
                            report_failure(f"{stack}Native scenario steps failed: {type(error).__name__}: {arguments}")

                        if isinstance(result, SnapshotScenario):
                            step_runner[0] = NativeSnapshotSteps(app, result.steps, completed_steps, failed_steps)
                        else:
                            step_runner[0] = NativeRowSizeSteps(app, result, completed_steps, failed_steps)
                    else:
                        registration.outcome = "completed"
                    return
        if monotonic() >= deadline:
            detail = (
                None
                if window is None
                else {
                    "visible": window.isVisible(),
                    "exposed": window.isExposed(),
                    "scene_graph": window.isSceneGraphInitialized(),
                    "frames": frames[0],
                }
            )
            stop()
            report_failure(
                "Native window did not become exposed and painted: "
                f"{detail}; construction_elapsed_seconds={started_at - registered_at:.3f}; "
                f"readiness_elapsed_seconds={monotonic() - started_at:.3f}"
            )

    def probe():
        if not admission.running or stopped[0]:
            return
        # Qt would otherwise print a callback exception without failing the test.
        # noinspection PyBroadException
        try:
            check_window()
        except Exception as error:
            stop()
            # AttributeError suggestion formatting can inspect a retired Qt object.
            # Capture locations and primitive arguments without formatting its owner.
            stack = "".join(traceback.format_list(traceback.extract_tb(error.__traceback__)))
            arguments = tuple(arg for arg in error.args if type(arg) in (str, int, float, bool, type(None)))
            report_failure(f"{stack}{type(error).__name__}: {arguments}")

    timer.timeout.connect(probe)
    timer.start()
    return timer


def wait_for_native_target(window, resolve_item, *, timeout=3):
    """Reacquire a usable pointer target after its own layout survives two frames.

    Visibility alone includes unlaid-out items and items in hidden windows. The
    predicate observes readiness, never the action or result being asserted.
    """
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtQuick import QQuickItem

    # PySide6 supplies and pins this matching binding dependency.
    # noinspection PyPackageRequirements
    from shiboken6 import getCppPointer, isValid

    frames = [0]
    previous = None
    stable_frames = 0
    sampled_frame = -1
    detail = "No target resolved"
    deadline = monotonic() + timeout

    def painted():
        frames[0] += 1

    window.frameSwapped.connect(painted)
    try:
        while monotonic() < deadline:
            item = resolve_item()
            usable = (
                window.isVisible()
                and window.isExposed()
                and window.isSceneGraphInitialized()
                and item is not None
                and isValid(item)
                and item.isVisible()
                and item.isEnabled()
                and item.isComponentComplete()
                and item.width() > 0
                and item.height() > 0
                and item.window() is not None
                and getCppPointer(item.window())[0] == getCppPointer(window)[0]
            )
            if usable and item is not None:
                point = item.mapToScene(item.boundingRect().center())
                pointer = item.property("pointerTarget")
                pointer = pointer if isinstance(pointer, QQuickItem) else item
                usable = pointer.isVisible() and pointer.isEnabled() and pointer.width() > 0 and pointer.height() > 0
                usable = usable and pointer.contains(pointer.mapFromScene(point))
                ancestor = item
                while usable and ancestor is not None:
                    if ancestor.clip() and not ancestor.contains(ancestor.mapFromScene(point)):
                        usable = False
                    ancestor = ancestor.parentItem()
                usable = usable and window.contentItem().contains(point)
                geometry = (getCppPointer(item)[0], point.x(), point.y(), item.width(), item.height())
                detail = {"target": item.objectName(), "geometry": geometry, "usable": usable, "frames": frames[0]}
                if not usable:
                    stable_frames, previous = 0, None
                if usable and frames[0] > 0 and frames[0] != sampled_frame:
                    sampled_frame = frames[0]
                    stable_frames = stable_frames + 1 if geometry == previous else 1
                    previous = geometry
                    if stable_frames >= 2:
                        return item, point.toPoint()
            else:
                stable_frames, previous = 0, None
                detail = {
                    "window_visible": window.isVisible(),
                    "window_exposed": window.isExposed(),
                    "target": None if item is None or not isValid(item) else item.objectName(),
                    "size": None if item is None or not isValid(item) else [item.width(), item.height()],
                }
            window.update()
            QCoreApplication.processEvents()
            sleep(0.002)
        raise AssertionError(f"Native pointer target did not acquire positive visible hit geometry: {detail}")
    finally:
        if isValid(window):
            window.frameSwapped.disconnect(painted)


def wait_for_native_layout(window, resolve_items, *, timeout=3):
    """Reacquire positive layout items and observe local and scene geometry over two frames.

    Bounds, gaps, and expected dimensions belong to the caller's assertions. A
    stable bad layout is returned for inspection rather than waited into passing.
    Pending polish invalidates the current receipt; only subsequent painted
    receipts may establish stability after the actual layout work has completed.
    """
    from PySide6.QtCore import QCoreApplication

    # PySide6 supplies and pins this matching binding dependency.
    # noinspection PyPackageRequirements
    from shiboken6 import getCppPointer, isValid

    from tests.ui.native_polish_support import polish_pending

    frames = [0]
    sampled_frame = -1
    previous = None
    stable_frames = 0
    detail = "No layout resolved"
    deadline = monotonic() + timeout

    def painted():
        frames[0] += 1

    window.frameSwapped.connect(painted)
    try:
        while monotonic() < deadline:
            items = resolve_items()
            ready = window.isVisible() and window.isExposed() and window.isSceneGraphInitialized() and bool(items)
            if ready:
                ready = all(
                    item is not None
                    and isValid(item)
                    and item.isComponentComplete()
                    and item.isVisible()
                    and item.width() > 0
                    and item.height() > 0
                    and item.window() is not None
                    and getCppPointer(item.window())[0] == getCppPointer(window)[0]
                    for item in items
                )
            pending = ready and polish_pending(window)
            if ready and not pending:
                geometry = []
                for item in items:
                    scene = item.mapRectToScene(item.boundingRect())
                    geometry.append(
                        (
                            getCppPointer(item)[0],
                            item.x(),
                            item.y(),
                            item.width(),
                            item.height(),
                            scene.x(),
                            scene.y(),
                            scene.width(),
                            scene.height(),
                        )
                    )
                geometry = tuple(geometry)
                pending = polish_pending(window)
                detail = {"geometry": geometry, "frames": frames[0], "polish_pending": pending}
                if pending:
                    previous, stable_frames = None, 0
                    sampled_frame = frames[0]
                elif frames[0] > 0 and frames[0] != sampled_frame:
                    sampled_frame = frames[0]
                    stable_frames = stable_frames + 1 if geometry == previous else 1
                    previous = geometry
                    if stable_frames >= 2:
                        return tuple(items)
            else:
                previous, stable_frames = None, 0
                if pending:
                    # A cleared flag must not make an earlier frame eligible again.
                    sampled_frame = frames[0]
                detail = {
                    "polish_pending": pending,
                    "frames": frames[0],
                    "items": [
                        None
                        if item is None or not isValid(item)
                        else {
                            "name": item.objectName(),
                            "visible": item.isVisible(),
                            "complete": item.isComponentComplete(),
                            "size": [item.width(), item.height()],
                            "window": item.window() is not None,
                        }
                        for item in items or ()
                    ],
                }
            window.update()
            QCoreApplication.processEvents()
            sleep(0.002)
        raise AssertionError(f"Native layout did not complete across two painted frames: {detail}")
    finally:
        if isValid(window):
            window.frameSwapped.disconnect(painted)


def run_deck_checks(checks, *, controller_profile=None):
    """Start a real two-pane app, run checks, and verify normal provider teardown.

    Call only inside an isolated native subprocess. Checks receive the original
    application, its window, and the production Deck controller explicitly.
    Hardware delivery is disabled; the subprocess uses isolated session settings.
    """
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlEngine

    from pytrain.protocol.constants import CommandScope
    from pytrain_ui.qt.app import run_deck

    failures, completed = [], []

    def create_application(argv):
        app = QGuiApplication(argv)

        def checked_steps(check_result):
            # Only scenarios with explicit row-size yields take this path.
            # noinspection PyBroadException
            try:
                yield from check_result
                completed.append(True)
            except Exception:
                traceback.print_exc()
                failures.append(True)
            finally:
                app.quit()

        def run_checks():
            # Preserve the original ordinary-checks callback and timing. Merely
            # supporting step generators must not reschedule unrelated scenarios.
            steps = None
            # noinspection PyBroadException
            try:
                window = next(window for window in app.allWindows() if window.property("leftPane") is not None)
                context = QQmlEngine.contextForObject(window)
                assert context is not None
                controller = context.contextProperty("deckController")
                check_result = checks(app, window, controller)
                from types import GeneratorType

                if isinstance(check_result, GeneratorType):
                    steps = check_result
                    return checked_steps(check_result)
                completed.append(True)
            except Exception:
                traceback.print_exc()
                failures.append(True)
            finally:
                if steps is None:
                    app.quit()
            return None

        when_native_ready(
            app,
            run_checks,
            window_query=lambda: next((w for w in app.allWindows() if w.property("leftPane") is not None), None),
            on_failure=failures.append,
        )
        return app

    with ExitStack() as stack:
        stack.enter_context(patch("PySide6.QtGui.QGuiApplication", side_effect=create_application))
        stack.enter_context(patch("pytrain.comm.command_listener.CommandDispatcher.get", return_value=Mock()))
        for method in (
            "pytrain.protocol.command_req.CommandReq.send",
            "pytrain.protocol.sequence.ramp_speed_req.RampSpeedReq.send",
            "pytrain.pdi.pdi_req.PdiReq.send",
            "pytrain_ui.qt.session.save_engine",
            "pytrain_ui.qt.deck.SteamDeckInputProvider.start",
        ):
            stack.enter_context(patch(method))
        stack.enter_context(patch("pytrain_ui.qt.session.restore_engine", return_value=None))
        stop = stack.enter_context(patch("pytrain_ui.qt.deck.SteamDeckInputProvider.stop"))
        result = run_deck(CommandScope.ENGINE, 1, [], full_screen=False, controller_profile=controller_profile)
        stop.assert_called_once_with()
    assert result == 0
    assert not failures, "Native Deck scenario failed; see the child traceback"
    assert completed == [True], "Native Deck checks did not complete"


# TemporaryDirectory propagates child exceptions; every actual path returns or raises.
# noinspection PyInconsistentReturns
def run_native_program(
    source,
    *,
    arguments=(),
    environment=None,
    timeout=60,
    periodic_tracebacks=False,
    traceback_interval=5,
    repeat_tracebacks=True,
):
    """Run a native program with deterministic rendering and captured diagnostics."""
    with TemporaryDirectory(prefix="pycab-native-settings-") as settings_directory:
        child_environment = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software")
        child_environment.update(environment or {})
        # Isolate native scenarios from personal settings while preserving each scenario's overrides.
        bootstrap = (
            "from PySide6.QtCore import QSettings\n"
            "QSettings.setDefaultFormat(QSettings.IniFormat)\n"
            f"QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, {settings_directory!r})\n"
            f"_native_scenario = {source!r}\n"
            "exec(compile(_native_scenario, '<native Qt scenario>', 'exec'))"
        )
        if periodic_tracebacks:
            from tests.ui.periodic_tracebacks import traceback_program

            bootstrap = traceback_program(bootstrap, interval=traceback_interval, repeat=repeat_tracebacks)
        try:
            return subprocess.run(
                [sys.executable, "-c", bootstrap, *arguments],
                env=child_environment,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            # TimeoutExpired retains captured streams, but its ordinary message
            # omits them. Attach diagnostics without replacing the original failure.
            def captured(value):
                if isinstance(value, bytes):
                    return value.decode(errors="replace")
                return value or "(no captured output)"

            # Annotation is diagnostic only; preserve any original process timeout.
            # noinspection PyBroadException
            try:
                error.add_note(
                    "Native Qt child stdout:\n"
                    + captured(error.stdout)
                    + "\nNative Qt child stderr:\n"
                    + captured(error.stderr)
                )
            except Exception:
                # A reporting failure must not conceal the original timeout.
                pass
            raise


# Named source sections keep existing large scenario bodies independent of other
# tests' contents. New scenarios can use run_deck_checks directly instead.
# noinspection SpellCheckingInspection
DECK_SETUP = r"""
import sys
import traceback
from time import monotonic, sleep
from unittest.mock import Mock, patch

from PySide6.QtCore import QObject, QPointF, QTimer, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.db.components import ConsistComponent
from pytrain_ui.controls.steam_deck_input import DeckAction
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt.app import run_deck
from tests.ui.native_deck_support import native_window, populate_deck_store, visual_named, wait_until, when_native_ready
from tests.ui.native_row_size_steps import row_size_step

store = populate_deck_store()
failures = []

"""


# Preserve the legacy scenario teardown checks and argument-replacement seam.
# noinspection SpellCheckingInspection
DECK_RUN = r"""
with patch("PySide6.QtGui.QGuiApplication", side_effect=factory), \
     patch("pytrain.comm.command_listener.CommandDispatcher.get", return_value=Mock()), \
     patch("pytrain.protocol.command_req.CommandReq.send"), \
     patch("pytrain.protocol.sequence.ramp_speed_req.RampSpeedReq.send"), \
     patch("pytrain.pdi.pdi_req.PdiReq.send"), \
     patch("pytrain_ui.qt.session.restore_engine", return_value=None), \
     patch("pytrain_ui.qt.session.save_engine"), \
     patch("pytrain_ui.qt.deck.SteamDeckInputProvider.start"), \
     patch("pytrain_ui.qt.deck.SteamDeckInputProvider.stop") as stop:
    result = run_deck(CommandScope.ENGINE, 1, [], full_screen=False)
    stop.assert_called_once_with()
assert result == 0
sys.exit(1 if failures else 0)
"""
