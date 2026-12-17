#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Switch commands and emergency halt delivery cannot hold Qt's input loop."""

from threading import Event, get_ident
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication

from pytrain.comm.command_listener import CommandDispatcher
from pytrain.db.component_state_store import ComponentStateStore
from pytrain.pdi.pdi_listener import PdiDispatcher
from pytrain.protocol.command_req import CommandReq
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1HaltCommandEnum, TMCC1SwitchCommandEnum
from pytrain_ui.qt.accessory_controller import AccessoryCatalogController
from pytrain_ui.qt import accessory_controller as accessory_module
from pytrain_ui.qt.ops_controller import OpsController
from pytrain_ui.qt import cab_controller as cab_module
from tests.ui.test_qt_cab_selection import DelayedStateAdapter
from tests.ui.test_qt_switch_filters import FILTER_CHILD
from tests.ui.native_deck_support import run_native_program
from tests.ui.test_qt_command_sender import held_gate as held_gate, sender_threads as sender_threads
from tests.ui.worker_return_receipts import cleanup_owned


def assert_finished(finished):
    assert finished.wait(1)


@pytest.fixture
def states(monkeypatch, sender_threads):
    assert isinstance(sender_threads, list)
    app = QCoreApplication.instance() or QCoreApplication([])
    monkeypatch.setattr(CommandDispatcher, "get", Mock(return_value=Mock()))
    monkeypatch.setattr(PdiDispatcher, "is_built", lambda: False)
    # Isolate real state objects so the fixture cannot leave records in later tests.
    # noinspection PyProtectedMember
    monkeypatch.setattr(ComponentStateStore, "_instance", None)
    store = ComponentStateStore.build()
    switch = store.get_state(CommandScope.SWITCH, 1)
    assert switch is not None
    switch.initialize(CommandScope.SWITCH, 1)
    switch.update(CommandReq.build(TMCC1SwitchCommandEnum.THRU, 1))
    accessory = store.get_state(CommandScope.ACC, 10)
    assert accessory is not None
    accessory.initialize(CommandScope.ACC, 10)
    monkeypatch.setattr(
        accessory_module.ConfiguredAccessorySet, "from_file", lambda: SimpleNamespace(configured_all=list)
    )
    monkeypatch.setitem(vars(accessory_module), "occupants", lambda **_kwargs: [])
    monkeypatch.setitem(vars(accessory_module), "occupants_of", lambda *_args, **_kwargs: [])
    yield store, app


@pytest.mark.parametrize("entry", ["selected", "explicit", "toggle", "halt"])
def test_standalone_switch_commands_and_close_do_not_wait_for_delivery(states, monkeypatch, entry, held_gate):
    _store, app = states
    started, release, finished = Event(), held_gate(), Event()
    delivered = []

    def send(request):
        delivered.append((get_ident(), request.command, request.address))
        started.set()
        assert release.wait(2)
        finished.set()

    monkeypatch.setattr(CommandReq, "send", send)
    controller = OpsController(CommandScope.SWITCH)
    try:
        controller.select(1)
        if entry == "selected":
            controller.operate("THRU")
        elif entry == "explicit":
            controller.operateSwitch(1, "OUT")
        elif entry == "toggle":
            controller.toggleSwitch(1)
        else:
            controller.halt()
        assert started.wait(1)
        assert not finished.is_set() and delivered[0][0] != get_ident()
        expected = {
            "selected": TMCC1SwitchCommandEnum.THRU,
            "explicit": TMCC1SwitchCommandEnum.OUT,
            "toggle": TMCC1SwitchCommandEnum.OUT,
            "halt": TMCC1HaltCommandEnum.HALT,
        }[entry]
        assert delivered[0][1] == expected
        app.processEvents()
        controller.close()
        assert not finished.is_set(), "Closing must not join a blocked sender"
    finally:
        cleanup_owned(release.set, controller.close, lambda: assert_finished(finished))


def test_standalone_accessory_halt_bypasses_its_blocked_normal_sender(states, monkeypatch, held_gate):
    _store, app = states
    started, release, halted = Event(), held_gate(), Event()
    halt_threads = []

    def send(request):
        if request.command == TMCC1HaltCommandEnum.HALT:
            halt_threads.append(get_ident())
            halted.set()
        else:
            started.set()
            assert release.wait(2)

    monkeypatch.setattr(CommandReq, "send", send)
    controller = AccessoryCatalogController()
    try:
        controller.tmccCommand("acc:10", 10, "NUMERIC", 2)
        assert started.wait(1)
        controller.halt()
        assert halted.wait(1)
        assert len(halt_threads) == 1 and halt_threads[0] != get_ident()
        assert not release.is_set()
        app.processEvents()
        controller.close()
        assert not release.is_set()
    finally:
        cleanup_owned(release.set, controller.close)


def test_standalone_cab_halt_and_close_do_not_wait_for_transport(states, monkeypatch, held_gate):
    _store, app = states
    started, release, finished = Event(), held_gate(), Event()
    threads = []
    monkeypatch.setitem(vars(cab_module), "PyTrainCabStateAdapter", DelayedStateAdapter)

    def send(request):
        assert request.command == TMCC1HaltCommandEnum.HALT
        threads.append(get_ident())
        started.set()
        assert release.wait(2)
        finished.set()

    monkeypatch.setattr(CommandReq, "send", send)
    controller = cab_module.CabController(CommandScope.ENGINE, 1, remember_initial=False)
    try:
        controller.halt()
        assert started.wait(1)
        assert len(threads) == 1 and threads[0] != get_ident()
        app.processEvents()
        controller.close()
        assert not finished.is_set()
    finally:
        cleanup_owned(release.set, controller.close, lambda: assert_finished(finished))


# Use the actual shared UI and sender; embedded Qt API names retain their spelling.
# noinspection SpellCheckingInspection
SAFETY_CHILD = (
    FILTER_CHILD[: FILTER_CHILD.index("def app_factory(argv):")]
    + r"""
from contextlib import ExitStack
from threading import Event, get_ident
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1HaltCommandEnum
from pytrain_ui.qt.command_sender import QueuedCommandSender
from tests.ui.native_accessory_timing import observe_scene, observed_signal
from tests.ui.sender_queue_receipts import ExplicitReleaseGate, finish_normal_queue
from tests.ui.worker_return_receipts import cleanup_owned

original_submit = QueuedCommandSender.submit
halt_deliveries = []
def submit(owner, request, *, on_complete=None, **kwargs):
    if request.command != TMCC1HaltCommandEnum.HALT:
        return original_submit(owner, request, on_complete=on_complete, **kwargs)
    returned, errors = Event(), []
    halt_deliveries.append((returned, errors))
    def completed(error):
        if on_complete is not None:
            on_complete(error)
        errors.append(error)
        returned.set()
    return original_submit(owner, request, on_complete=completed, **kwargs)

applications = []
def app_factory(argv):
    app = QGuiApplication(argv)
    applications.append(app)
    started, release, finished, halted = Event(), ExplicitReleaseGate(), Event(), Event()
    def checks():
        window = native_window(app, "cab")
        try:
            workspace = window.property("workspace")
            context = QQmlEngine.contextForObject(workspace.childItems()[0])
            switches = context.contextProperty("switchOpsController")
            sender = switches._request_sender.__self__
            assert isinstance(sender, QueuedCommandSender)
            gui_thread = get_ident()
            halt_threads = []
            def evaluate(source):
                expression = QQmlExpression(context,workspace,source)
                result = expression.evaluate()
                assert not expression.hasError(), expression.error().toString()
                return result[0] if isinstance(result,tuple) else result
            def descendants(item):
                yield item
                for child in item.childItems():
                    yield from descendants(child)
            def wait_for(predicate):
                deadline = monotonic() + 1.5
                while not predicate() and monotonic() < deadline:
                    QGuiApplication.processEvents()
                    sleep(0.002)
                assert predicate()
            def send(request, **_kwargs):
                if request.command == TMCC1HaltCommandEnum.HALT:
                    assert request.as_bytes == bytes.fromhex("fe ff ff")
                    halt_threads.append(get_ident())
                    halted.set()
                elif request.command in (TMCC1SwitchCommandEnum.THRU,TMCC1SwitchCommandEnum.OUT):
                    started.set()
                    assert release.wait(10)
                    finished.set()
            with patch.object(CommandReq,"send",send):
                for profile,width,height in (("pi",720,1280),("pycab",720,1280),("deck",639,800)):
                    window.resize(width,height+44)
                    workspace.setProperty("previewProfile",profile)
                    workspace.setProperty("previewWidth",width)
                    workspace.setProperty("previewHeight",height)
                    started.clear(); release.clear(); finished.clear()
                    switches.operateSwitch(2,"THRU")
                    wait_for(started.is_set)
                    for scope in ("SWITCH","ROUTE","ACCESSORY","ENGINE"):
                        evaluate('window.changeScope("'+scope+'",false)')
                        popup = None
                        if scope == "ENGINE":
                            evaluate('window.engineCatalogVisible=false')
                            popup = evaluate('cabMenu')
                            open_popup = lambda: evaluate('cabMenu.open()')
                        else:
                            view = {"SWITCH":"switchOpsView","ROUTE":"routeOpsView",
                                    "ACCESSORY":"accessoryCatalog"}[scope]
                            owner = evaluate(view)
                            if owner.property("deckLayout"):
                                popup = owner.findChild(QObject, owner.property("deckObjectPrefix") + "SearchSortPopup")
                                assert popup is not None and popup.property("popupOwner") is owner
                            open_popup = lambda: evaluate(view+'.openSearchSort()')
                        if popup is not None:
                            with observed_signal(popup.opened) as opened:
                                open_popup()
                                opened.wait(timeout=1.5)
                            assert popup.property("opened")
                        else:
                            open_popup()
                        observe_scene(window)
                        stop = next(item for item in descendants(window.contentItem())
                                    if item.objectName()=="allStopButton" and item.isVisible())
                        assert stop.isEnabled()
                        before = len(halt_threads)
                        halted.clear()
                        with ExitStack() as phases:
                            closed = phases.enter_context(observed_signal(popup.closed)) if popup is not None else None
                            QTest.mouseClick(window,Qt.LeftButton,
                                pos=stop.mapToScene(stop.boundingRect().center()).toPoint())
                            wait_for(halted.is_set)
                            assert len(halt_deliveries) == before + 1
                            returned, errors = halt_deliveries[-1]
                            wait_for(returned.is_set)
                            assert errors == [None], errors
                            assert len(halt_threads) == before + 1
                            assert not finished.is_set(), (profile,scope,"Ordinary transport must remain blocked")
                            assert halt_threads[-1] != gui_thread
                            assert not window.grabWindow().isNull()
                            evaluate('window.closeOpenPanels(); cabMenu.close()')
                            if closed is not None:
                                closed.wait(timeout=1.5)
                        observe_scene(window)
                    release.set()
                    wait_for(finished.is_set)
                    finish_normal_queue(sender, timeout=1.5)
                    assert not release.expired, "The held transport guard expired before explicit release"
                assert len(halt_threads) == 12, "Each Stop press must send one global halt"
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            def verify_gate():
                assert not release.expired, "The held transport guard expired before explicit release"
            try:
                cleanup_owned(release.set, window.close, verify_gate)
            except BaseException:
                traceback.print_exc()
                failures.append(True)
            finally:
                app.exit(1 if failures else 0)
    when_native_ready(app, checks,
                      window_query=lambda: native_window(app, 'cab'),
                      on_failure=failures.append)
    return app
"""
    + FILTER_CHILD[FILTER_CHILD.index('with (\n    patch("PySide6.QtGui.QGuiApplication"') :].replace(
        "with (\n", 'with (\n    patch.object(QueuedCommandSender, "submit", submit),\n', 1
    )
)


@pytest.mark.qt_gui
def test_every_scope_all_stop_delivers_during_blocked_switch_transport_and_popups():
    result = run_native_program(SAFETY_CHILD, timeout=40)
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
