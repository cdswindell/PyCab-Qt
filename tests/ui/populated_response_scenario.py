#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Event-driven native responsiveness scenario with target-qualified frame receipts."""

from tests.ui.native_deck_support import DECK_RUN, DECK_SETUP


# Embedded code retains the actual Qt and production identifiers.
# noinspection SpellCheckingInspection
POPULATED_RESPONSE_CHILD = (
    DECK_SETUP
    + r"""
import json
import os
from threading import Event, Thread
from time import perf_counter
from PySide6.QtCore import Signal, Slot, qVersion
from PySide6.QtQml import QJSValue, QQmlEngine
from shiboken6 import isValid
from pytrain.db.state_changes import state_changes
from tests.ui.native_deck_support import when_native_ready, wait_for_native_target
from tests.ui.response_metrics import HeartbeatMetrics, ResponseMetrics

for address in range(9,257):
    state=store.get_state(CommandScope.ENGINE,address)
    state.initialize(CommandScope.ENGINE,address)
    state.comp_data.control_type=2
    state.comp_data.engine_type=0
for address in range(1,99):
    state=store.get_state(CommandScope.ACC,address)
    state.initialize(CommandScope.ACC,address)
engine_state=store.get_state(CommandScope.ENGINE,1)
engine_state.comp_data.control_type=2
applications=[]
drivers=[]

def publish_feedback(state, stop):
    value=0
    while not stop.wait(.004):
        value=value%31+1
        with state.synchronizer:
            state.comp_data.speed=value
        state_changes.publish(CommandScope.ENGINE,1)

def primitive_failure(error):
    stack="".join(traceback.format_list(traceback.extract_tb(error.__traceback__)))
    arguments=tuple(arg for arg in error.args if type(arg) in (str,int,float,bool,type(None)))
    return stack+type(error).__name__+": "+str(arguments)

class ResponseScenario(QObject):
    advance_requested=Signal()
    painted=Signal(object)

    def __init__(self,app,window,deck):
        super().__init__(app)
        self.app,self.window,self.deck=app,window,deck
        self.metrics=ResponseMetrics()
        self.stop=Event()
        self.worker=Thread(target=publish_feedback,args=(engine_state,self.stop),daemon=True)
        self.phase="feedback"
        self.advance_queued=False
        self.done=False
        self.observation_done=False
        self.values=set()
        self.started=0.0
        self.heartbeat=None
        self.heartbeat_timer=QTimer(self)
        self.heartbeat_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.heartbeat_timer.setInterval(16)
        self.heartbeat_timer.timeout.connect(self.heartbeat_tick)
        self.observation=QTimer(self)
        self.observation.setSingleShot(True)
        self.observation.setTimerType(Qt.TimerType.PreciseTimer)
        self.observation.setInterval(1500)
        self.observation.timeout.connect(self.observation_ended)
        self.watchdog=QTimer(self)
        self.watchdog.setSingleShot(True)
        self.watchdog.setInterval(10000)
        self.watchdog.timeout.connect(lambda:self.fail("Outcome/render watchdog expired in "+self.phase))
        self.advance_requested.connect(self.advance,Qt.ConnectionType.QueuedConnection)
        self.painted.connect(self.frame_received,Qt.ConnectionType.QueuedConnection)
        window.beforeSynchronizing.connect(self.render_sync,Qt.ConnectionType.DirectConnection)
        window.frameSwapped.connect(self.render_swap,Qt.ConnectionType.DirectConnection)
        window.afterAnimating.connect(self.observe_target)
        deck._timer.stop()
        for pane in (deck.left,deck.right):
            assert pane.cab.selectAddress("ENGINE",1)
            pane.evaluate('window.engineCatalogVisible=false')
        self.route_view=deck.right.evaluate('routeOpsView')
        assert not self.route_view.isVisible(), "The measured Route visit must remain cold"
        self.route_roster=self.route_view.findChild(QObject,"operationsRoster")
        assert self.route_roster is not None
        self.route,self.route_point=wait_for_native_target(window,lambda:visual_named(deck.right.workspace,"scopeButton-ROUTE"))
        self.bell,self.bell_point=wait_for_native_target(window,lambda:visual_named(deck.left.workspace,"actionControl_bell"))
        assert deck.right.workspace.property("activeScope")=="ENGINE"
        deck.right.workspace.activeScopeChanged.connect(self.scope_changed)
        self.bell.visualPressedChanged.connect(self.bell_changed)
        deck.left.cab.stateChanged.connect(self.feedback_changed)
        self.started=perf_counter()
        self.heartbeat=HeartbeatMetrics(.016)
        self.watchdog.start()
        self.heartbeat_timer.start()
        self.observation.start()
        self.worker.start()

    def request_advance(self):
        if not self.advance_queued and not self.done:
            self.advance_queued=True
            self.advance_requested.emit()

    @Slot()
    def feedback_changed(self):
        if self.done:
            return
        self.values.add(self.deck.left.cab.speed)
        if self.phase=="feedback" and len(self.values)>=3:
            self.request_advance()

    @Slot()
    def scope_changed(self):
        if self.phase=="route" and self.deck.right.workspace.property("activeScope")=="ROUTE":
            self.metrics.acknowledge("route")

    @Slot()
    def bell_changed(self):
        if self.phase in ("bell_press","bell_release"):
            expected=self.phase=="bell_press"
            if self.bell.property("visualPressed") is expected:
                self.metrics.acknowledge(self.phase)

    def target_signature(self):
        if self.phase=="route":
            if self.deck.right.workspace.property("activeScope")!="ROUTE" or not self.route_view.isVisible():
                return None
            row=self.route_roster.property("currentItem")
            if row is None or not isValid(row) or not row.isVisible() or not row.isComponentComplete():
                return None
            if row.width()<=0 or row.height()<=0 or not row.property("isRoute"):
                return None
            data=row.property("rowData")
            if isinstance(data,QJSValue):
                data=data.toVariant()
            address=data.get("tmccId") if isinstance(data,dict) else data.property("tmccId")
            return ("ROUTE",12) if address==12 else None
        if self.phase in ("bell_press","bell_release"):
            pressed=self.phase=="bell_press"
            if isValid(self.bell) and self.bell.isVisible() and self.bell.property("visualPressed") is pressed:
                return ("bell",pressed)
        return None

    @Slot()
    def observe_target(self):
        if self.done or self.phase not in ("route","bell_press","bell_release"):
            return
        try:
            signature=self.target_signature()
            if signature is not None:
                self.metrics.target_ready(self.phase,signature)
            self.window.update()
        except Exception as error:
            self.fail(primitive_failure(error))

    @Slot()
    def render_sync(self):
        if not self.done:
            self.metrics.before_synchronizing()

    @Slot()
    def render_swap(self):
        if not self.done:
            self.painted.emit(self.metrics.frame_swapped())

    @Slot(object)
    def frame_received(self,receipt):
        if self.done or self.phase not in ("route","bell_press","bell_release"):
            return
        try:
            name=self.metrics.accept_frame(receipt,self.target_signature())
            if name==self.phase and self.metrics.complete(self.phase):
                self.request_advance()
        except Exception as error:
            self.fail(primitive_failure(error))

    @Slot()
    def advance(self):
        if self.done:
            return
        self.advance_queued=False
        try:
            if self.phase=="feedback":
                self.phase="route"
                self.metrics.begin(self.phase)
                QTest.mouseClick(self.window,Qt.LeftButton,pos=self.route_point,delay=0)
            elif self.phase=="route" and self.metrics.complete("route"):
                self.phase="bell_press"
                self.metrics.begin(self.phase)
                QTest.mousePress(self.window,Qt.LeftButton,pos=self.bell_point,delay=0)
            elif self.phase=="bell_press" and self.metrics.complete("bell_press"):
                self.phase="bell_release"
                self.metrics.begin(self.phase)
                QTest.mouseRelease(self.window,Qt.LeftButton,pos=self.bell_point,delay=0)
            elif self.phase=="bell_release" and self.metrics.complete("bell_release"):
                self.phase="complete"
                self.maybe_finish()
                return
            else:
                raise AssertionError("Input advanced before its observable outcome and qualified frame")
            self.metrics.dispatch_returned(self.phase)
            if self.metrics.complete(self.phase):
                self.request_advance()
        except Exception as error:
            self.fail(primitive_failure(error))

    @Slot()
    def heartbeat_tick(self):
        if not self.done:
            self.heartbeat.tick()

    @Slot()
    def observation_ended(self):
        self.observation_done=True
        try:
            self.maybe_finish()
        except Exception as error:
            self.fail(primitive_failure(error))

    def maybe_finish(self):
        if self.done or self.phase!="complete" or not self.observation_done:
            return
        self.heartbeat_timer.stop()
        observation_seconds=perf_counter()-self.started
        self.stop.set()
        retirement_started=perf_counter()
        self.worker.join(1)
        retirement_ms=(perf_counter()-retirement_started)*1000
        assert not self.worker.is_alive(), "Feedback worker must retire before Qt teardown"
        assert len(self.values)>=3 and self.heartbeat.report()["samples"]>0
        report={
            "definition":"qualified-input-response-v1",
            "runtime":{"platform":sys.platform,"python":sys.version.split()[0],"qt":qVersion(),
                       "qpa":self.app.platformName(),"graphics_api":self.window.rendererInterface().graphicsApi().name,
                       "collector_budget":os.environ.get("QV4_GC_TIMELIMIT","Qt default"),
                       "cpu_count":os.cpu_count()},
            "feedback_period_ms":4,
            "observation_seconds":observation_seconds,
            "cold_route_visit":True,
            "responses":self.metrics.report(),
            "heartbeat":self.heartbeat.report(),
            "feedback_values":len(self.values),
            "worker_retirement_ms":retirement_ms,
            "budget_policy":"Diagnostic data only; no new response pass/fail budget is assigned",
        }
        # Screenshot work is outside response and heartbeat observation.
        capture_started=perf_counter()
        assert not self.window.grabWindow().isNull()
        report["post_observation_capture_ms"]=(perf_counter()-capture_started)*1000
        print("RESPONSE_DIAGNOSTIC "+json.dumps(report,sort_keys=True),flush=True)
        self.done=True
        self.watchdog.stop()
        self.window.close()
        self.app.quit()

    def fail(self,message):
        if self.done:
            return
        self.done=True
        failures.append(message)
        print("RESPONSE_DIAGNOSTIC_FAILURE",message,flush=True)
        self.stop.set()
        self.heartbeat_timer.stop()
        self.observation.stop()
        self.watchdog.stop()
        if self.worker.ident is not None:
            self.worker.join(1)
        if isValid(self.window):
            self.window.close()
        self.app.exit(1)

def factory(argv):
    app=QGuiApplication(argv)
    applications.append(app)
    def start():
        window=next(window for window in app.allWindows() if window.isVisible())
        deck=QQmlEngine.contextForObject(window).contextProperty("deckController")
        drivers.append(ResponseScenario(app,window,deck))
    when_native_ready(app,start,window_query=lambda:next((w for w in app.allWindows() if w.isVisible()),None),
                      on_failure=failures.append)
    return app
"""
    + DECK_RUN
)
