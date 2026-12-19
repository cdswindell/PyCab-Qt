#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Real layout controls remain interactive during blocked power/launch delivery."""

# Test dependencies are declared separately in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest

from tests.ui.native_deck_support import run_native_program

from tests.ui.test_qt_layout_native import LAYOUT_CHILD

# Embedded Qt identifiers and protocol names retain their public API spelling.
# noinspection SpellCheckingInspection
DELIVERY_CHILD = (
    LAYOUT_CHILD[: LAYOUT_CHILD.index("def app_factory(argv):")]
    + r"""
from threading import Event, get_ident, current_thread
from tests.ui.sender_queue_receipts import ExplicitReleaseGate, finish_normal_queue
from tests.ui.test_qt_command_sender import sender_thread_returned
from tests.ui.worker_return_receipts import cleanup_owned
from tests.ui.native_snapshot_steps import SnapshotScenario, NativeTargetStep
applications = []
delivery_workers=[]
delivery_gates=[]
delivery_senders=[]
def retire_delivery_test():
    def returned():
        cleanup_owned(*(lambda worker=worker: sender_thread_returned(worker) for worker in delivery_workers))
    def closed():
        assert delivery_workers, "The current blocked transport must actually be admitted"
        assert all(sender._closed for sender in delivery_senders)
        assert all(not gate.expired for gate in delivery_gates)
    cleanup_owned(returned,closed)
    print("LAYOUT_DELIVERY_WORKERS_RETURNED",flush=True)
def app_factory(argv):
    app = QGuiApplication(argv)
    applications.append(app)
    entered, release, finished, halted = Event(), ExplicitReleaseGate(), Event(), Event()
    delivery_gates.append(release)
    def wait_for(event):
        # These receipts are produced by transport workers, independently of Qt.
        # Preserve the original guard while requiring the actual producer call.
        assert event.wait(3), "The selected transport producer did not acknowledge its call"
        assert event.is_set()
    def descendants(item):
        yield item
        for child in item.childItems():
            yield from descendants(child)
    def named(name, parent):
        return next(item for item in descendants(parent) if item.objectName()==name and item.isVisible())
    def click(item, window):
        QTest.mouseClick(window,Qt.LeftButton,pos=item.mapToScene(item.boundingRect().center()).toPoint())
    def checks():
        return SnapshotScenario(steps())
    def steps():
        window = native_window(app, 'layout')
        try:
            panes = [named("layoutPane"+str(i),window.contentItem()) for i in (0,1)]
            controller = panes[0].property("controller")
            normal_sender=controller._request_sender.__self__
            delivery_senders.append(normal_sender)
            controller.selectPanel("launch")
            yield NativeTargetStep(window, lambda: next((item for item in descendants(panes[0])
                if item.objectName()=="layoutLaunchPower" and item.isVisible()),None))
            def blocked(request, **_kwargs):
                assert get_ident()!=gui_thread
                if current_thread() not in delivery_workers: delivery_workers.append(current_thread())
                if request.is_halt or request.is_system_halt:
                    halted.set()
                    return
                entered.set()
                assert release.wait(8)
                finished.set()
            gui_thread = get_ident()
            with patch.object(CommandReq,"send",blocked):
                if sys.argv[-1]=="launch":
                    click(named("layoutLaunchPower",panes[0]),window)
                    assert controller.launch.model["powered"]
                else:
                    controller.selectPanel("power")
                    controller.activate(controller.rows[0]["key"])
                wait_for(entered)
                click(named("layoutAllStop",panes[1]),window)
                wait_for(halted)
                assert not finished.is_set()
                controller.selectPanel("routes")
                assert controller.panel=="routes" and not window.grabWindow().isNull()
                window.close()
                assert not finished.is_set(), "Closing must not join blocked transport"
                release.set()
                wait_for(finished)
                finish_normal_queue(normal_sender)
                assert not release.expired
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            cleanup_owned(release.set,window.close,app.quit)
    when_native_ready(app, checks,
                      window_query=lambda: native_window(app, 'layout'),
                      on_failure=failures.append)
    return app
"""
    + LAYOUT_CHILD[LAYOUT_CHILD.index("panes = [tuple(PANELS)]") :]
    .replace("full_screen=len(sys.argv) > 2", "full_screen=False")
    .replace(
        "assert not failures, failures",
        "try:\n    assert not failures, failures\nfinally:\n    retire_delivery_test()",
    )
)


@pytest.mark.qt_gui
@pytest.mark.parametrize("entry", ["launch", "power"])
def test_layout_controls_repaint_and_close_while_delivery_is_blocked(entry):
    result = run_native_program(
        DELIVERY_CHILD,
        timeout=25,
        arguments=(
            "2",
            entry,
        ),
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.count("LAYOUT_DELIVERY_WORKERS_RETURNED") == 1, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr


@pytest.mark.parametrize("marker", [False, True])
def test_actual_layout_delivery_parent_rejects_success_without_worker_retirement(monkeypatch, marker):
    from types import SimpleNamespace

    result = SimpleNamespace(returncode=0, stdout="LAYOUT_DELIVERY_WORKERS_RETURNED\n" if marker else "", stderr="")
    monkeypatch.setitem(globals(), "run_native_program", lambda *_args, **_kwargs: result)
    if marker:
        test_layout_controls_repaint_and_close_while_delivery_is_blocked("launch")
    else:
        with pytest.raises(AssertionError):
            test_layout_controls_repaint_and_close_while_delivery_is_blocked("launch")
