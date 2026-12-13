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
main_thread = get_ident()
def lookup():
    queries.append(True)
    return window
def checks():
    assert get_ident() == main_thread
    assert mainloop_admission(app).running
    checks_seen.append(len(checks_seen) + 1)
    app.exit(0)
when_native_ready(app, checks, window_query=lookup, on_failure=failures.append)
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
if mode == 'early-return':
    QTimer.singleShot(0, app.quit)
    try:
        app.exec()
    except AssertionError as error:
        assert 'before scheduled checks were admitted' in str(error)
    else:
        raise AssertionError('A zero-return without admission must fail')
    app.processEvents()
    assert not queries and not checks_seen
elif mode == 'nonzero':
    QTimer.singleShot(0, lambda: app.exit(7))
    assert app.exec() == 7
    app.processEvents()
    assert not checks_seen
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
@pytest.mark.parametrize("mode", ["ready-reuse", "early-return", "nonzero"])
def test_real_painted_constructor_loop_cannot_admit_main_loop_checks(mode):
    result = run_native_program(MAINLOOP_CHILD, arguments=(mode,), timeout=12)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "MAINLOOP_ADMISSION_OK" in result.stdout
