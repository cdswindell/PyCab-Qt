#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Main-loop admission preserves selected execution and rejects lost checks."""

import gc
from types import SimpleNamespace
from weakref import ref

import pytest

from tests.ui.native_deck_support import run_native_program
from tests.ui.native_mainloop_support import mainloop_admission


def test_selected_executor_controls_return_and_current_registration_completion():
    calls = []
    app = SimpleNamespace(exec=lambda: calls.append("selected") or 0)
    gate = mainloop_admission(app)
    assert mainloop_admission(app) is gate
    stopped = []

    def stop():
        stopped.append(True)

    first = gate.register(stop)
    with pytest.raises(AssertionError, match="before scheduled checks were admitted"):
        app.exec()
    assert calls == ["selected"] and stopped == [True] and not gate.running
    first.outcome = "completed"
    # A prior completed generation cannot acknowledge a newly registered check.
    gate.register(stop)
    with pytest.raises(AssertionError, match="before scheduled checks were admitted"):
        app.exec()
    assert calls == ["selected", "selected"] and stopped == [True, True]


@pytest.mark.parametrize("result", [1, 7])
def test_selected_nonzero_executor_result_is_preserved_with_unadmitted_checks(result):
    app = SimpleNamespace(exec=lambda: result)
    gate = mainloop_admission(app)
    calls = []

    def stop():
        calls.append("stopped")

    gate.register(stop)
    assert app.exec() == result
    assert calls == ["stopped"] and not gate.running


@pytest.mark.parametrize("error_type", [ValueError, KeyboardInterrupt, SystemExit])
def test_selected_executor_exception_is_preserved_and_cleanup_runs(error_type):
    failure = error_type("selected executor failure")

    def execute():
        raise failure

    app = SimpleNamespace(exec=execute)
    gate = mainloop_admission(app)
    calls = []

    def stop():
        calls.append("stopped")

    gate.register(stop)
    with pytest.raises(error_type) as caught:
        app.exec()
    assert caught.value is failure
    assert calls == ["stopped"] and not gate.running


def test_executor_bound_to_a_separate_adapter_preserves_its_lifetime():
    class Adapter:
        return_code = 7

        def execute(self):
            return self.return_code

    adapter = Adapter()
    weak_adapter = ref(adapter)
    app = SimpleNamespace(exec=adapter.execute)
    mainloop_admission(app)
    del adapter
    gc.collect()
    assert weak_adapter() is not None
    assert app.exec() == 7


def test_bound_executor_does_not_keep_application_alive():
    class Application:
        return_code = 0

        def exec(self):
            return self.return_code

    app = Application()
    gate = mainloop_admission(app)
    weak_app = ref(app)
    del app
    gc.collect()
    assert weak_app() is None
    with pytest.raises(AssertionError, match="executor was retired"):
        gate.execute()


# Qt API names retain the framework's public spelling in this native control.
# noinspection SpellCheckingInspection
MAINLOOP_CHILD = r"""
import sys
from threading import get_ident
from PySide6.QtCore import QEventLoop, QThread, QTimer, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow
from shiboken6 import delete, isValid
from tests.ui.native_deck_support import when_native_ready
from tests.ui.native_mainloop_support import mainloop_admission
app = QGuiApplication([])
engine = QQmlApplicationEngine(app)
engine.loadData(b'import QtQuick\nWindow { width: 200; height: 200; visible: true }',
                QUrl('file:///MainLoopAdmission.qml'))
window = engine.rootObjects()[0]
assert isinstance(window, QQuickWindow)
mode = sys.argv[1]
checks_seen, failures, queries, frames = [], [], [], []
execution_order = []
actual_executor = app.exec
def selected_executor():
    execution_order.append("selected-enter")
    result = actual_executor()
    execution_order.append(("selected-return", result))
    return result
app.exec = selected_executor
main_thread = get_ident()
def lookup():
    execution_order.append("query")
    queries.append(True)
    return window
def checks():
    assert get_ident() == main_thread
    assert mainloop_admission(app).running
    checks_seen.append(len(checks_seen) + 1)
    app.exit(0)
probe_timer = when_native_ready(app, checks, window_query=lookup, on_failure=failures.append)
# A real nested event loop can paint an exposed scene during construction.
# It must not consume readiness budget or admit checks into that wrong loop.
nested = QEventLoop()
def painted():
    frames.append(True)
    assert QThread.currentThread().loopLevel() > 0
    if len(frames) >= 2:
        nested.quit()
    else:
        window.update()
window.frameSwapped.connect(painted)
window.update()
nested.exec()
window.frameSwapped.disconnect(painted)
assert len(frames) >= 2 and window.isExposed() and window.isSceneGraphInitialized()
assert not checks_seen and not queries and not failures
if mode in ('early-return', 'probe-then-return', 'nonzero'):
    # Hold only this readiness probe, independent of the event queue's timer order.
    # The selected executor below still enters the actual Qt application loop.
    probe_timer.stop()
    probe_timer.timeout.emit()
    assert not queries and not checks_seen, "A pre-executor probe cannot inspect the scene"
    phase_queries = []
    def return_without_admission():
        assert mainloop_admission(app).running and execution_order == ["selected-enter"]
        execution_order.append("selected-phase")
        if mode == 'probe-then-return':
            probe_timer.timeout.emit()
        phase_queries.append(len(queries))
        assert not checks_seen and not failures
        app.exit(7 if mode == 'nonzero' else 0)
    QTimer.singleShot(0, return_without_admission)
    if mode == 'nonzero':
        assert app.exec() == 7
    else:
        try:
            app.exec()
        except AssertionError as error:
            assert 'before scheduled checks were admitted' in str(error)
        else:
            raise AssertionError('A zero-return without admission must fail')
    expected_queries = 1 if mode == 'probe-then-return' else 0
    assert phase_queries == [expected_queries] and len(queries) == expected_queries
    assert execution_order == (["selected-enter", "selected-phase"] +
                               (["query"] if expected_queries else []) +
                               [("selected-return", 7 if mode == 'nonzero' else 0)])
    assert not probe_timer.isActive() and not checks_seen and not failures
    # A captured stale probe must not query after the selected executor returned.
    probe_timer.timeout.emit()
    assert len(queries) == expected_queries
    app.processEvents()
    assert len(queries) == expected_queries and not checks_seen and not failures
else:
    assert app.exec() == 0
    assert checks_seen == [1] and not failures
    query_count = len(queries)
    app.processEvents()
    assert len(queries) == query_count
    when_native_ready(app, checks, window_query=lookup, on_failure=failures.append)
    assert app.exec() == 0
    assert checks_seen == [1, 2] and not failures
assert not mainloop_admission(app).running
retired = []
app.destroyed.connect(lambda: retired.append(get_ident()))
window.close()
delete(app)
assert retired == [main_thread] and not isValid(engine) and not isValid(window)
print('MAINLOOP_ADMISSION_OK', mode, flush=True)
"""


@pytest.mark.qt_gui
@pytest.mark.parametrize("mode", ["ready-reuse", "early-return", "probe-then-return", "nonzero"])
def test_real_painted_constructor_loop_cannot_admit_main_loop_checks(mode):
    result = run_native_program(MAINLOOP_CHILD, arguments=(mode,), timeout=12)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "MAINLOOP_ADMISSION_OK" in result.stdout


@pytest.mark.parametrize("result", [0, 7])
@pytest.mark.parametrize("probe_during_executor", [False, True])
def test_current_probe_order_is_bounded_by_selected_executor_and_retired_after_return(
    monkeypatch, result: int, probe_during_executor: bool
):
    from unittest.mock import Mock
    from PySide6 import QtCore
    import shiboken6
    from tests.ui import native_deck_support as support
    from tests.ui.manual_timer import ManualTimer

    app, window, checks, failed = Mock(), Mock(), Mock(), Mock()
    timer = ManualTimer(app, [])
    timer.deleteLater = Mock()
    window.isVisible.return_value = False
    order = []

    def query():
        assert mainloop_admission(app).running
        order.append("query")
        return window

    lookup = Mock(side_effect=query)

    def execute():
        assert mainloop_admission(app).running
        order.append("selected-enter")
        if probe_during_executor:
            timer.fire()
        checks.assert_not_called()
        order.append(("selected-return", result))
        return result

    app.exec.side_effect = execute
    # The constructor seam uses Qt's exact public timer spelling.
    # noinspection SpellCheckingInspection
    monkeypatch.setattr(QtCore, "QTimer", lambda _owner: timer)
    monkeypatch.setattr(shiboken6, "isValid", lambda _window: True)
    monkeypatch.setattr(support, "monotonic", lambda: 100)
    support.when_native_ready(app, checks, window_query=lookup, on_failure=failed, timeout=5)
    stale_probe = timer.callbacks[0]
    timer.fire()
    lookup.assert_not_called()
    checks.assert_not_called()
    assert not order
    if result == 0:
        with pytest.raises(AssertionError, match="before scheduled checks were admitted"):
            app.exec()
    else:
        assert app.exec() == result
    query_count = lookup.call_count
    assert query_count == int(probe_during_executor)
    assert order == ["selected-enter"] + (["query"] if probe_during_executor else []) + [("selected-return", result)]
    assert not timer.active and not mainloop_admission(app).running
    timer.deleteLater.assert_called_once_with()
    stale_probe()
    assert lookup.call_count == query_count
    checks.assert_not_called()
    failed.assert_not_called()
    window.update.assert_not_called()
