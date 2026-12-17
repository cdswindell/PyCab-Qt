#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Execute actual current-map expiry logic with an isolated clock and display receipts."""

import ast
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtQml import QJSEngine
from shiboken6 import isValid

from tests.ui.test_qt_deck_accessory_roster import DECK_ROSTER_CHILD


@pytest.fixture
def preview_engine():
    application = QCoreApplication.instance() or QCoreApplication([])
    source = (Path(__file__).resolve().parents[2] / "src/pytrain_ui/qt/qml/AccessoryCatalog.qml").read_text()

    def block(anchor):
        start = source.index(anchor)
        opening = source.index("{", start)
        depth, quote, escaped = 0, None, False
        for index in range(opening, len(source)):
            character = source[index]
            if quote:
                if escaped:
                    escaped = False
                elif character == "\\":
                    escaped = True
                elif character == quote:
                    quote = None
            elif character in ("'", '"', "`"):
                quote = character
            elif character == "{":
                depth += 1
            elif character == "}":
                depth -= 1
                if not depth:
                    return source[start : index + 1]
        raise AssertionError(anchor)

    script = """
var originalDateNow=Date.now;
var clock={now:1000}, root={visible:true, powerFeedbackRevision:0, momentaryPreviews:{},
 reportedPowerByKey:{ASC2:'off',witness:'off'}};
(function(Date){
"""
    for name in ("previewMomentary", "clearPendingMomentary", "reconcileMomentaryPreviews", "powerStateFor"):
        script += "root." + name + "=(function(){with(root){return (" + block("function " + name + "(") + ");}})();\n"
    timer_anchor = source.index("running: Object.values(root.momentaryPreviews)")
    handler = block(source[timer_anchor : source.index("onTriggered:", timer_anchor)] + "onTriggered:")
    script += "root.expire=function()" + handler[handler.index("{") :] + ";\n"
    script += (
        "})({now:function(){return clock.now;}});if(Date.now!==originalDateNow)throw Error('ambient clock changed');"
    )
    engine = QJSEngine(application)
    try:
        result = engine.evaluate(script)
        assert not result.isError(), result.toString()
        yield engine
    finally:
        engine.deleteLater()
        QCoreApplication.sendPostedEvents(engine, QEvent.Type.DeferredDelete)
        assert not isValid(engine)


def run(engine, commands, expression="root.momentaryPreviews"):
    result = engine.evaluate(commands + ";JSON.stringify(" + expression + ")")
    assert not result.isError(), result.toString()
    return json.loads(result.toString())


@pytest.mark.parametrize("offset,expired", [(-1, False), (0, True), (1, True)])
def test_actual_expiry_uses_the_current_released_deadline_with_inclusive_boundary(preview_engine, offset, expired):
    released = run(
        preview_engine, "root.previewMomentary('ASC2','short',true);root.previewMomentary('ASC2','short',false)"
    )
    entry = released["ASC2"]
    assert entry["owner"] == "short" and not entry["active"]
    assert entry["expiresAt"] == 2500
    current = run(preview_engine, f"clock.now={entry['expiresAt'] + offset};root.expire()")
    assert ("ASC2" not in current) is expired


@pytest.mark.parametrize("offset", [0, 1])
def test_executed_old_deadline_pass_removes_witness_but_not_current_active_owner(preview_engine, offset):
    run(
        preview_engine,
        """
root.previewMomentary('ASC2','old',true);root.previewMomentary('ASC2','old',false);
root.previewMomentary('witness','old-only',true);root.previewMomentary('witness','old-only',false);
clock.now=1400;root.previewMomentary('ASC2','new',true)
""",
    )
    before = run(preview_engine, "")
    assert before["ASC2"]["owner"] == "new" and before["ASC2"]["active"]
    after = run(preview_engine, f"clock.now={2500 + offset};root.expire()")
    assert "witness" not in after, "Actual expiry execution must be witnessed, not inferred from elapsed time"
    assert after["ASC2"] == before["ASC2"]
    unchanged = run(preview_engine, "root.previewMomentary('ASC2','old',false)")
    assert unchanged == after, "The old owner cannot release a newer hold"
    released = run(preview_engine, "root.previewMomentary('ASC2','new',false)")
    assert released["ASC2"]["expiresAt"] == 4000 + offset
    assert not released["ASC2"]["active"]


def test_noop_expiry_cannot_pass_the_executed_old_deadline_witness(preview_engine):
    run(
        preview_engine,
        "root.previewMomentary('witness','old-only',true);root.previewMomentary('witness','old-only',false)",
    )
    current = run(preview_engine, "clock.now=2500;root.expire=function(){};root.expire()")
    with pytest.raises(AssertionError, match="Expiry did not execute"):
        assert "witness" not in current, "Expiry did not execute"


def test_noop_expiry_cannot_acknowledge_the_current_released_entry(preview_engine):
    run(preview_engine, "root.previewMomentary('ASC2','short',true);root.previewMomentary('ASC2','short',false)")
    current = run(preview_engine, "clock.now=2500;root.expire=function(){};root.expire()")
    with pytest.raises(AssertionError, match="Current preview did not expire"):
        assert not current, "Current preview did not expire"


def test_current_feedback_reconciliation_is_distinct_from_expiry(preview_engine):
    run(preview_engine, "root.previewMomentary('ASC2','new',true);root.previewMomentary('ASC2','new',false)")
    current = run(
        preview_engine,
        "root.reportedPowerByKey.ASC2='on';++root.powerFeedbackRevision;root.reconcileMomentaryPreviews()",
    )
    assert not current["ASC2"]["active"] and current["ASC2"]["sawOn"]
    current = run(
        preview_engine,
        "root.reportedPowerByKey.ASC2='off';++root.powerFeedbackRevision;root.reconcileMomentaryPreviews()",
    )
    assert not current, "New Off feedback confirms release without waiting for expiry"


class Signal:
    def __init__(self):
        self.callbacks, self.stale = [], False
        self.disconnect_result = None
        self.disconnects = 0

    def connect(self, callback):
        self.callbacks.append(callback)
        if self.stale:
            callback()
        return self, callback

    def emit(self):
        for callback in tuple(self.callbacks):
            callback()

    def disconnect(self, callback):
        self.callbacks.remove(callback)
        self.disconnects += 1
        return self.disconnect_result


# Exact Qt property/metaobject spellings are required by the extracted observer.
# noinspection PyPep8Naming
class Timer:
    def __init__(self):
        self.triggered = Signal()

    @staticmethod
    def property(name):
        return {"interval": 100, "repeat": True}.get(name)

    @staticmethod
    def metaObject():
        return SimpleNamespace(indexOfSignal=lambda name: 0 if name == "triggered()" else -1)


def observer_context():
    timer, changed = Timer(), Signal()
    state = {"map": {}, "now": 1000}
    catalog = SimpleNamespace(children=lambda: [timer], momentaryPreviewsChanged=changed)

    def evaluate(owner, expression):
        assert owner is catalog
        if expression == "JSON.stringify(momentaryPreviews)":
            return json.dumps(state["map"])
        assert expression == "Date.now()"
        return state["now"]

    def disconnect(connection):
        signal, callback = connection
        return signal.disconnect(callback)

    namespace = dict(json=json, evaluate=evaluate, QObject=SimpleNamespace(disconnect=disconnect))
    matches = [
        node
        for node in ast.walk(ast.parse(DECK_ROSTER_CHILD))
        if isinstance(node, ast.FunctionDef) and node.name == "await_current_preview_expiry"
    ]
    assert len(matches) == 1
    function = matches[0]
    assert isinstance(function, ast.FunctionDef)
    exec(compile(ast.Module(body=[function], type_ignores=[]), "<actual momentary expiry observer>", "exec"), namespace)
    return SimpleNamespace(
        timer=timer,
        changed=changed,
        state=state,
        catalog=catalog,
        namespace=namespace,
        observe=namespace["await_current_preview_expiry"],
    )


@pytest.mark.parametrize("order", ["map-first", "timer-first", "metadata-update"])
def test_actual_observer_requires_release_then_both_current_expiry_receipts(order):
    c, calls = observer_context(), []
    c.changed.stale = c.timer.triggered.stale = True

    def issue():
        calls.append("release-once")
        c.state["map"] = {"ASC2": {"owner": "short", "active": False, "expiresAt": 2500}}
        c.changed.emit()

    def wait(predicate, _message):
        assert not predicate()
        c.state["now"] = 2499
        c.timer.triggered.emit()
        assert not predicate(), "A current timer tick before expiry cannot acknowledge removal"
        if order == "metadata-update":
            c.state["map"]["ASC2"]["sawOn"] = True
            c.changed.emit()
            assert not predicate(), "Current metadata does not replace or expire the release"
        c.state["now"] = 2500
        if order in {"map-first", "metadata-update"}:
            c.state["map"] = {}
            c.changed.emit()
            assert not predicate(), "Map removal alone is not timer execution"
            c.timer.triggered.emit()
        else:
            c.timer.triggered.emit()
            assert not predicate(), "Timer execution alone is not current map removal"
            c.state["map"] = {}
            c.changed.emit()
        assert predicate()

    c.namespace["wait_until"] = wait
    c.observe(c.catalog, "ASC2", "short", issue)
    assert calls == ["release-once"]
    assert c.changed.disconnects == c.timer.triggered.disconnects == 1
    assert not c.changed.callbacks and not c.timer.triggered.callbacks


@pytest.mark.parametrize(
    "failure",
    [
        "no-input",
        "wrong-owner",
        "wrong-key",
        "no-release-signal",
        "no-timer",
        "no-map-signal",
        "replacement",
        "new-deadline",
        "early-removal",
        "stale",
    ],
)
def test_actual_observer_rejects_stale_missing_or_wrong_operation_receipts(failure):
    c = observer_context()
    c.changed.stale = c.timer.triggered.stale = failure == "stale"

    def issue():
        if failure in {"no-input", "stale"}:
            return
        c.state["map"] = {
            "wrong" if failure == "wrong-key" else "ASC2": {
                "owner": "other" if failure == "wrong-owner" else "short",
                "active": False,
                "expiresAt": 2500,
            }
        }
        if failure != "no-release-signal":
            c.changed.emit()

    def wait(predicate, message):
        c.state["now"] = 2500
        if failure == "new-deadline":
            c.state["map"]["ASC2"]["expiresAt"] = 2600
            c.changed.emit()
        if failure == "replacement":
            c.state["map"]["ASC2"] = {"owner": "new", "active": True, "expiresAt": 0}
            c.changed.emit()
        c.state["map"] = {}
        if failure == "early-removal":
            c.state["now"] = 2499
        if failure != "no-map-signal":
            c.changed.emit()
        c.state["now"] = 2500
        if failure != "no-timer":
            c.timer.triggered.emit()
        assert predicate(), message

    c.namespace["wait_until"] = wait
    with pytest.raises(AssertionError, match="current short release"):
        c.observe(c.catalog, "ASC2", "short", issue)
    assert not c.changed.callbacks and not c.timer.triggered.callbacks


def test_actual_observer_preserves_cancellation_and_retires_both_connections_after_cleanup_error():
    c = observer_context()
    c.changed.disconnect_result = False
    primary = KeyboardInterrupt("cancel")

    def issue():
        raise primary

    with pytest.raises(KeyboardInterrupt) as caught:
        c.observe(c.catalog, "ASC2", "short", issue)
    assert caught.value is primary
    assert primary.__notes__ == ["Momentary expiry observer cleanup failed: AssertionError"]
    assert c.changed.disconnects == c.timer.triggered.disconnects == 1
    assert not c.changed.callbacks and not c.timer.triggered.callbacks
