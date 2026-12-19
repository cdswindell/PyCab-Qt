#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Layout power snapshots coalesce reads and never wait for live state on Qt."""

from textwrap import indent
from threading import Event, get_ident
from unittest.mock import Mock, call

# Test dependencies are declared separately in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest

from tests.ui.native_deck_support import run_native_program

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1AuxCommandEnum
from pytrain_ui.qt.layout_controller import LayoutController
from pytrain_ui.qt.snapshot_loader import SnapshotLoader
from tests.ui.test_qt_info_snapshot import PendingSnapshots, require_release
from tests.ui.test_qt_layout_controller import create_layout as create_layout
from tests.ui.test_qt_layout_controller import layout as layout
from tests.ui.test_qt_layout_controller import power_state
from tests.ui.test_qt_layout_native import LAYOUT_CHILD


@pytest.fixture
def application():
    return QCoreApplication.instance() or QCoreApplication([])


# Inspect only the selected reader's scheduled follow-up, never create one
# merely because the test expects another completed snapshot.
# noinspection PyProtectedMember
def start_scheduled_follow_up(pending):
    assert pending.loader._dirty and pending.loader._timer.isActive(), "The current follow-up was not scheduled"
    return pending.start()


@pytest.mark.parametrize("schedule_follow_up", [False, True])
def test_layout_follow_up_requires_actual_scheduling_before_capture(application, monkeypatch, schedule_follow_up):
    queued = []
    first, second = object(), object()
    read = Mock(side_effect=[first, second])
    loader = SnapshotLoader(read, submit=queued.append, publish_intermediate=True)
    pending = PendingSnapshots(loader)
    try:
        loader.refresh()
        selected = pending.start()
        pending.receipts.run_inline(queued.pop(0))
        assert pending.receipts.worker_complete(selected)
        loader.refresh()
        if schedule_follow_up:
            pending.deliver(selected)
        else:
            # Model a lost scheduler request at the actual timer boundary.
            # noinspection PyProtectedMember
            # Replace the real runtime-owned callback at this deliberate test seam.
            # noinspection PyUnresolvedReferences
            monkeypatch.setattr(loader._timer, "start", Mock())
            pending.deliver(selected)
        assert pending.receipts.delivered(selected)
        if not schedule_follow_up:
            with pytest.raises(AssertionError, match="follow-up was not scheduled"):
                start_scheduled_follow_up(pending)
            assert not queued and len(pending.receipts.requests) == 1
        else:
            follow_up = start_scheduled_follow_up(pending)
            assert follow_up is not selected
            pending.receipts.run_inline(queued.pop(0))
            assert pending.receipts.worker_complete(follow_up)
            pending.deliver(follow_up)
            assert pending.receipts.delivered(follow_up)
            assert selected.result is first and follow_up.result is second
            assert read.call_args_list == [call(), call()]
    finally:
        pending.close(application)


@pytest.mark.parametrize("close_pending", [False, True])
@pytest.mark.parametrize("close_phase", ["read", "delivery"])
def test_layout_live_read_is_coalesced_and_close_ignores_blocked_reader(
    layout, monkeypatch, close_pending: bool, close_phase: str, create_layout
):
    old, bundle, states = layout
    old.close()
    states[CommandScope.ACC, 8] = power_state(CommandScope.ACC, 8, False)
    entered, release, armed, expired = Event(), Event(), Event(), Event()
    calls = []
    # Preserve the real capture while controlling only its blocking boundary.
    # noinspection PyProtectedMember
    read = LayoutController._read_live

    def capture():
        if armed.is_set():
            calls.append(get_ident())
            entered.set()
            require_release(release, expired, 2)
        return read()

    monkeypatch.setattr(LayoutController, "_read_live", staticmethod(capture))
    controller = create_layout(bundle, ("power", "routes"), background_refresh=True)
    # Only this live reader is queued; no unrelated controller jobs are drained.
    # noinspection PyProtectedMember
    pending = PendingSnapshots(controller._live_loader)
    app = QCoreApplication.instance()
    changes = []
    controller.rowsChanged.connect(lambda: changes.append(True))
    try:
        armed.set()
        for _ in range(1000):
            controller.refresh()
        selected = pending.start()
        assert entered.wait(1)
        assert len(calls) == 1
        assert controller.property("rows")[0]["state"] == 0
        for _ in range(1000):
            controller.refresh()
        assert len(calls) == 1 and not pending.receipts.worker_complete(selected)
        states[CommandScope.ACC, 8].is_aux_on = True
        if close_phase == "delivery":
            release.set()
            pending.returned(app, selected)
            assert pending.results == [(selected.result, None)]
            assert controller.property("rows")[0]["state"] == 0 and not changes
        if close_pending:
            controller.close()
            if close_phase == "read":
                assert not pending.receipts.worker_complete(selected)
        assert not expired.is_set()
        release.set()
        pending.returned(app, selected)
        if pending.results:
            pending.deliver(selected)
        if close_pending:
            pending.receipts.assert_discarded(selected)
            assert not changes
            assert controller.property("rows")[0]["state"] == 0
        else:
            assert pending.receipts.delivered(selected)
            assert controller.property("rows")[0]["state"] == 1
            follow_up = start_scheduled_follow_up(pending)
            pending.returned(app, follow_up)
            assert follow_up is not selected and not pending.receipts.delivered(follow_up)
            pending.deliver(follow_up)
            assert pending.receipts.delivered(follow_up)
            assert len(calls) == 2, "An invalidation burst should need one follow-up capture"
            assert changes == [True]
            # No third read was silently scheduled after the current follow-up.
            # noinspection PyProtectedMember
            assert not pending.loader._timer.isActive() and not pending.loader._dirty
            assert len(pending.receipts.requests) == 2
            controller.selectPanel("routes")
            assert controller.panel == "routes"
        assert all(thread != get_ident() for thread in calls)
    finally:
        release.set()
        controller.close()
        pending.close(app)
        assert not expired.is_set()


# Hold a real ACC state lock while its layout snapshot worker is active.
# noinspection SpellCheckingInspection
SNAPSHOT_FACTORY = r"""
from threading import Event, Thread, get_ident
from pytrain_ui.qt.layout_controller import LayoutController
from PySide6.QtCore import QCoreApplication,QEvent,QObject,Signal
from tests.ui.native_snapshot_steps import SnapshotScenario,SnapshotStep,snapshot_idle
from tests.ui.snapshot_read_receipts import SnapshotReadReceipts
from tests.ui.test_qt_info_snapshot import require_release
class CaptureCalls(QObject):
    entered=Signal()
calls=CaptureCalls()
entered,release,armed,expired=Event(),Event(),Event(),Event()
receipts=None
halted=Event()
original_capture=capture
def capture(request,**kwargs):
    original_capture(request,**kwargs)
    if getattr(request,"is_halt",False): halted.set()
completed=[]
read_threads=[]
original_read=LayoutController._read_live.__func__
def capture_live(cls):
    if armed.is_set() and receipts is not None and receipts.current is not None:
        entered.set()
        calls.entered.emit()
        read_threads.append(get_ident())
    return original_read(cls)
applications=[]
def app_factory(argv):
    app=QGuiApplication(argv)
    applications.append(app)
    locked=Event()
    def checks():
        global receipts
        window=native_window(app, 'layout')
        def hold():
            with store.get_state(CommandScope.ACC,1).synchronizer:
                locked.set()
                require_release(release,expired,8)
        holder=Thread(target=hold,daemon=True)
        def descendants(item):
            yield item
            for child in item.childItems(): yield from descendants(child)
        def named(name,parent):
            return next(item for item in descendants(parent) if item.objectName()==name and item.isVisible())
        try:
            panes=[named("layoutPane"+str(i),window.contentItem()) for i in (0,1)]
            controller=panes[0].property("controller")
            loader=controller._live_loader
            yield snapshot_idle((loader,))
            receipts=SnapshotReadReceipts(loader._read,loader._submit,loader._closed)
            loader._read,loader._submit=receipts.read,receipts.submit
            loader.ready.connect(receipts.published)
            holder.start()
            assert locked.wait(1)
            armed.set()
            controller.refresh()
            yield SnapshotStep(entered.is_set,(calls.entered,))
            assert len(receipts.requests)==1
            selected=receipts.requests[0]
            assert not receipts.worker_complete(selected)
            assert controller.layoutName=="Sprucewood Lines"
            controller.selectPanel("routes")
            assert controller.panel=="routes"
            stop=named("layoutAllStop",panes[1])
            checkpoint=len(sent)
            QTest.mouseClick(window,Qt.LeftButton,pos=stop.mapToScene(stop.boundingRect().center()).toPoint())
            assert halted.wait(3)
            assert any(getattr(request,"is_halt",False) for request in sent[checkpoint:])
            assert not window.grabWindow().isNull() and not receipts.worker_complete(selected)
            window.close()
            assert not expired.is_set() and not receipts.worker_complete(selected)
            release.set()
            receipts.wait_returned((selected,),timeout=3)
            QCoreApplication.sendPostedEvents(loader,QEvent.MetaCall)
            if loader._closed.is_set():
                receipts.assert_discarded(selected)
            else:
                assert receipts.delivered(selected)
            assert controller.panel=="routes"
            assert read_threads and all(thread!=get_ident() for thread in read_threads)
            completed.append(True)
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            release.set()
            if holder.ident is not None:
                holder.join(1)
                assert not holder.is_alive()
            assert not expired.is_set()
            if receipts is not None:
                receipts.wait_returned(receipts.requests,timeout=3)
            window.close()
            app.quit()
    when_native_ready(app, lambda:SnapshotScenario(checks()),
                      window_query=lambda: native_window(app, 'layout'),
                      on_failure=failures.append)
    return app
"""


@pytest.mark.qt_gui
def test_real_layout_keeps_header_other_pane_and_close_responsive_during_state_lock():
    # Python decorator syntax is required in the embedded program.
    # noinspection SpellCheckingInspection
    child = (
        LAYOUT_CHILD[: LAYOUT_CHILD.index("def app_factory(argv):")]
        + SNAPSHOT_FACTORY
        + 'with patch.object(LayoutController,"_read_live",classmethod(capture_live)):\n'
        + indent(LAYOUT_CHILD[LAYOUT_CHILD.index("panes = [tuple(PANELS)]") :], "    ")
        + '\nassert completed == [True], "Layout snapshot checks did not complete"\n'
    )
    result = run_native_program(child, timeout=25, arguments=("2",))
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr


def test_power_delivery_preserves_requested_action_if_feedback_changes_before_delivery(
    layout, monkeypatch, create_layout
):
    old, bundle, states = layout
    old.close()
    state = power_state(CommandScope.ACC, 8, False)
    states[CommandScope.ACC, 8] = state
    queued, delivered = [], []
    controller = create_layout(bundle, ("power",), request_sender=queued.append)
    monkeypatch.setattr(CommandReq, "send", lambda packet, **kwargs: delivered.append((packet, kwargs)))
    try:
        controller.activate(controller.property("rows")[0]["key"])
        assert len(queued) == 1 and not delivered
        state.is_aux_on = True
        queued[0].send()
        assert len(delivered) == 1
        request, options = delivered[0]
        assert request.command == TMCC1AuxCommandEnum.AUX1_OPT_ONE
        assert request.address == 8 and request.scope == CommandScope.ACC
        assert options == {"repeat": 2}
    finally:
        controller.close()
