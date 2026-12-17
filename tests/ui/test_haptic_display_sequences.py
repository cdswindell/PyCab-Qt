#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Run real QML haptic functions with display, pointer and timer collaborators mocked."""

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtQml import QJSEngine
from shiboken6 import isValid

ROOT = Path(__file__).resolve().parents[2]


def qml_function(source, name):
    start = source.index("function " + name + "(")
    opening = source.index("{", start)
    depth, quote, escaped = 0, None, False
    for index in range(opening, len(source)):
        char = source[index]
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
        elif char in ("'", '"', "`"):
            quote = char
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return source[start : index + 1]
    raise AssertionError(name)


@pytest.fixture
def script_engine():
    application = QCoreApplication.instance() or QCoreApplication([])
    engine = QJSEngine(application)
    try:
        yield engine
    finally:
        engine.deleteLater()
        QCoreApplication.sendPostedEvents(engine, QEvent.Type.DeferredDelete)
        assert not isValid(engine)


def install(engine, filename, names):
    source = (ROOT / "src/pytrain_ui/qt/qml" / filename).read_text()
    script = """
var events=[],root={armed:false,pulsed:false,held:false,holdEnabled:false,acceptsTap:null,
                   target:{pressed:false,point:{position:{x:10}}}};
var allowed=true;
var hapticFeedback={pointerFeedbackAllowed:function(){events.push('pointerAllowed');return allowed;},
                    press:function(){events.push('feedback');}};
root.finishTimer={stop:function(){events.push('timer.stop');},
                  restart:function(){events.push('timer.restart');}};
"""
    for name in names:
        script += "\nroot." + name + "=(function(){with(root){return (" + qml_function(source, name) + ");}})();"
    result = engine.evaluate(script)
    assert not result.isError(), result.toString()


def run(engine, source):
    result = engine.evaluate(source + ";JSON.stringify(events)")
    assert not result.isError(), result.toString()
    import json

    return json.loads(result.toString())


@pytest.mark.parametrize(
    "actions,expected",
    [
        ("root.begin();root.commit()", ["timer.stop", "pointerAllowed", "feedback"]),
        ("root.begin();root.commit();root.commit()", ["timer.stop", "pointerAllowed", "feedback"]),
        ("root.begin(false);root.commit()", ["timer.stop"]),
        ("allowed=false;root.begin();root.commit()", ["timer.stop", "pointerAllowed"]),
        ("root.begin();root.cancel();root.commit()", ["timer.stop", "pointerAllowed", "timer.stop"]),
        ("root.begin();root.finish();root.commit()", ["timer.stop", "pointerAllowed", "timer.restart", "feedback"]),
        (
            "root.begin();root.finish();root.cancel();root.commit()",
            ["timer.stop", "pointerAllowed", "timer.restart", "timer.stop"],
        ),
        (
            "root.begin();root.commit();events.push('source.destroy');root.finish();root.cancel();root.commit()",
            ["timer.stop", "pointerAllowed", "feedback", "source.destroy", "timer.restart", "timer.stop"],
        ),
        (
            "root.begin();root.commit();root.begin();root.commit()",
            ["timer.stop", "pointerAllowed", "feedback", "timer.stop", "pointerAllowed", "feedback"],
        ),
    ],
)
def test_actual_button_haptics_acceptance_order(script_engine, actions, expected):
    install(script_engine, "ButtonHaptics.qml", ("begin", "commit", "cancel", "finish"))
    assert run(script_engine, actions) == expected


@pytest.mark.parametrize(
    "actions,expected",
    [
        ("root.onTapped({position:{x:10}})", ["feedback"]),
        ("root.held=true;root.onTapped({position:{x:10}})", []),
        ("root.onLongPressed();root.onTapped({position:{x:10}})", []),
        ("root.holdEnabled=true;root.onLongPressed();root.onTapped({position:{x:10}})", ["feedback"]),
        ("root.acceptsTap=function(p){return p.x<100;};root.onTapped({position:{x:120}})", []),
        ("root.acceptsTap=function(p){return p.x<100;};root.onTapped({position:{x:10}})", ["feedback"]),
        (
            "root.held=true;root.target.pressed=true;root.onPressedChanged();root.onTapped({position:{x:10}})",
            ["feedback"],
        ),
        ("root.held=true;root.onPressedChanged();root.onTapped({position:{x:10}})", []),
    ],
)
def test_actual_tap_haptics_acceptance_order(script_engine, actions, expected):
    install(script_engine, "TapHaptics.qml", ("pulse", "onPressedChanged", "onLongPressed", "onTapped"))
    assert run(script_engine, actions) == expected


def actual_function(source, name, namespace, *, scope=None):
    import ast

    tree = ast.parse(source)
    if scope is not None:
        tree = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == scope)
    matches = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == name]
    assert len(matches) == 1, (name, scope, len(matches))
    function = matches[0]
    assert isinstance(function, ast.FunctionDef)
    exec(compile(ast.Module(body=[function], type_ignores=[]), "<actual native haptic step>", "exec"), namespace)
    return namespace[name]


def pointer_context(action, touch, *, delivery="current"):
    from types import SimpleNamespace
    from tests.ui.test_qt_haptic_coverage import WIDGET_COVERAGE

    ledger, counts = [], {}
    types = SimpleNamespace(
        MouseButtonPress=1, MouseMove=2, MouseButtonRelease=3, TouchBegin=4, TouchUpdate=5, TouchEnd=6
    )
    kind = ({"press": 4, "move": 5, "release": 6} if touch else {"press": 1, "move": 2, "release": 3})[action]
    counts[kind] = 1  # A previous delivery cannot acknowledge this invocation.

    def delivered():
        ledger.append("input")
        if delivery == "current":
            counts[kind] += 1
        elif delivery == "wrong-kind":
            counts[99] = counts.get(99, 0) + 1

    class Touch:
        def __getattr__(self, _name):
            return lambda *_args: self

        @staticmethod
        def commit():
            delivered()

    def wait(predicate, message):
        ledger.append("wait-current-input")
        if delivery == "held":
            assert not predicate()
            ledger.append("release-current-input")
            counts[kind] += 1
        assert predicate(), message

    # Preserve the exact native API names used by the extracted function.
    # noinspection SpellCheckingInspection
    namespace = {
        "QEvent": SimpleNamespace(Type=types),
        "pointer_events": SimpleNamespace(receipts=counts),
        "window": object(),
        "device": object(),
        "Qt": SimpleNamespace(LeftButton=1),
        "QTest": SimpleNamespace(
            touchEvent=lambda *_args: Touch(),
            mousePress=lambda *_args, **_kwargs: delivered(),
            mouseRelease=lambda *_args, **_kwargs: delivered(),
            mouseMove=lambda *_args, **_kwargs: delivered(),
        ),
        "wait_until": wait,
    }
    return actual_function(WIDGET_COVERAGE, "event", namespace), ledger


@pytest.mark.parametrize("action", ["press", "move", "release"])
@pytest.mark.parametrize("touch", [False, True])
def test_actual_pointer_step_observes_its_new_delivery(action, touch):
    dispatch, ledger = pointer_context(action, touch)
    dispatch(action, (10, 20), touch)
    assert ledger == ["input", "wait-current-input"]


@pytest.mark.parametrize("delivery", ["held", "stale-only", "wrong-kind"])
def test_actual_pointer_step_cannot_use_prior_or_other_input(delivery):
    dispatch, ledger = pointer_context("press", False, delivery=delivery)
    if delivery == "held":
        dispatch("press", (10, 20), False)
        assert ledger == ["input", "wait-current-input", "release-current-input"]
    else:
        with pytest.raises(AssertionError, match="actual window"):
            dispatch("press", (10, 20), False)
        assert ledger == ["input", "wait-current-input"]


class Signal:
    def __init__(self, ledger, name, *, on_connect=None, disconnect_result=None):
        self.ledger, self.name = ledger, name
        self.callbacks = []
        self.on_connect = on_connect
        self.disconnect_result = disconnect_result

    def connect(self, callback):
        self.ledger.append("connect:" + self.name)
        self.callbacks.append(callback)
        if callable(self.on_connect):
            self.on_connect(callback)
        elif self.on_connect:
            callback()

    def disconnect(self, callback):
        self.ledger.append("disconnect:" + self.name)
        self.callbacks.remove(callback)
        return self.disconnect_result

    def emit(self):
        for callback in tuple(self.callbacks):
            callback()


def roster_step(*, mode="accepted", expected=1):
    from types import SimpleNamespace
    from tests.ui.test_qt_haptic_coverage import ROSTER_COVERAGE

    ledger = []
    clicked = Signal(ledger, "clicked", on_connect=mode == "stale-before-input")
    destroyed = Signal(ledger, "destroyed")
    target = SimpleNamespace(
        clicked=clicked,
        destroyed=destroyed,
        valid=True,
        width=lambda: 10,
        height=lambda: 10,
        objectName=lambda: "originating-key",
        mapToScene=lambda _point: SimpleNamespace(toPoint=lambda: (1, 2)),
    )
    output = SimpleNamespace(calls=5)

    def display(_window, resolver):
        ledger.append("display")
        if mode == "held-display":
            raise AssertionError("held display")
        assert resolver() is target
        return target, (1, 2)

    def deliver():
        clicked.emit()
        output.calls += expected
        if mode == "retired":
            destroyed.emit()
            target.valid = False

    def click(*_args, **_kwargs):
        ledger.append("native-input")
        if mode == "wrong-source":
            Signal(ledger, "other-source").emit()
            output.calls += 1
        elif mode not in {"no-op", "stale-before-input", "held-response", "cancel"}:
            deliver()
        if mode == "duplicate":
            clicked.emit()

    primary = KeyboardInterrupt("original cancellation")

    def response(predicate, message):
        ledger.append("response")
        if mode == "held-response":
            assert not predicate()
            ledger.append("release-current-response")
            deliver()
        if mode == "cancel":
            clicked.disconnect_result = False
            raise primary
        assert predicate(), message

    # Preserve the exact native API names used by the extracted function.
    # noinspection SpellCheckingInspection
    namespace = {
        "wait_for_native_target": display,
        "window": object(),
        "QPointF": lambda *_args: None,
        "output": output,
        "feedback_clock": [0.0],
        "original_feedback": SimpleNamespace(MIN_PRESS_INTERVAL=0.03),
        "QTest": SimpleNamespace(mouseClick=click),
        "Qt": SimpleNamespace(LeftButton=1),
        "wait_until": response,
        "isValid": lambda item: item.valid,
    }
    return actual_function(ROSTER_COVERAGE, "tap", namespace, scope="checks"), target, ledger, primary, namespace


@pytest.mark.parametrize("mode", ["accepted", "held-response", "retired"])
@pytest.mark.parametrize("expected", [0, 1])
def test_actual_roster_haptic_step_orders_display_input_current_acceptance(mode, expected):
    tap, target, ledger, _primary, namespace = roster_step(mode=mode, expected=expected)
    tap(target, expected=expected)
    assert ledger[:4] == ["display", "connect:clicked", "connect:destroyed", "native-input"]
    assert ledger.index("response") > ledger.index("native-input")
    assert namespace["feedback_clock"] == [0.031]
    if mode != "retired":
        assert ledger[-2:] == ["disconnect:clicked", "disconnect:destroyed"]
        assert not target.clicked.callbacks and not target.destroyed.callbacks


@pytest.mark.parametrize("mode", ["held-display", "no-op", "wrong-source", "stale-before-input", "duplicate"])
def test_actual_roster_haptic_step_rejects_uncompleted_or_unrelated_action(mode):
    expected = 1 if mode == "wrong-source" else 0
    tap, target, ledger, _primary, _namespace = roster_step(mode=mode, expected=expected)
    with pytest.raises(AssertionError):
        tap(target, expected=expected)
    if mode == "held-display":
        assert ledger == ["display"]
    else:
        assert ledger[-2:] == ["disconnect:clicked", "disconnect:destroyed"]
    assert not target.clicked.callbacks and not target.destroyed.callbacks


def test_actual_roster_haptic_step_preserves_cancellation_and_attempts_all_cleanup():
    tap, target, ledger, primary, _namespace = roster_step(mode="cancel", expected=0)
    with pytest.raises(KeyboardInterrupt) as error:
        tap(target, expected=0)
    assert error.value is primary
    assert primary.__notes__ == ["Haptic source cleanup failed: AssertionError"]
    assert ledger[-2:] == ["disconnect:clicked", "disconnect:destroyed"]
    assert not target.clicked.callbacks and not target.destroyed.callbacks


# Exact Qt names are consumed by the extracted native resolver.
# noinspection PyPep8Naming
class VisualItem:
    def __init__(self, *, children=(), visible=True, **properties):
        self.children = list(children)
        self.visible = visible
        self.properties = properties

    def childItems(self):
        return self.children

    def property(self, name):
        return self.visible if name == "visible" else self.properties.get(name)

    def isVisible(self):
        return self.visible


@pytest.mark.parametrize("case", ["workspace", "popup", "hidden-popup", "other-pane", "wrong-scope", "foreign-owner"])
def test_actual_roster_display_resolver_uses_only_current_pane_and_owned_popup(case):
    from types import SimpleNamespace
    from tests.ui.test_qt_haptic_coverage import ROSTER_COVERAGE

    key = VisualItem()
    foreign = VisualItem(children=[key])
    content = VisualItem(children=[key] if case in {"popup", "hidden-popup"} else [])
    workspace = VisualItem(children=[key] if case == "workspace" else [], activeScope="ACCESSORY")
    popup = VisualItem(visible=case != "hidden-popup", contentItem=content)
    if case == "wrong-scope":
        workspace.properties["activeScope"] = "ENGINE"
    ledger = []

    def display(_window, resolver):
        ledger.append("display-current-pane")
        target = resolver()
        assert target is not None, "No current owned target"
        return target, (1, 2)

    namespace = {
        "pane": SimpleNamespace(workspace=workspace, evaluate=lambda _source: popup),
        "window": object(),
        "wait_for_native_target": display,
    }
    actual_function(ROSTER_COVERAGE, "descendants", namespace)
    find = actual_function(ROSTER_COVERAGE, "find", namespace, scope="checks")
    if case in {"workspace", "popup"}:
        assert find(lambda item: item is key) is key
    else:
        with pytest.raises(AssertionError, match="current owned target"):
            find(lambda item: item is key, foreign if case == "foreign-owner" else None)
    assert ledger == ["display-current-pane"]


@pytest.mark.parametrize(
    "case", ["current", "already-current", "held", "stale-signal", "stale-current-before-action", "wrong-value"]
)
def test_actual_availability_step_requires_current_owner_notification_when_changed(case):
    from types import SimpleNamespace
    from tests.ui.test_qt_haptic_coverage import ROSTER_COVERAGE

    ledger = []
    requested = False
    feedback = SimpleNamespace(available=case != "already-current")

    def stale_current(callback):
        feedback.available = requested
        callback()

    feedback.availabilityChanged = Signal(
        ledger,
        "availability",
        on_connect=stale_current if case == "stale-current-before-action" else case == "stale-signal",
    )

    def deliver():
        feedback.available = requested
        feedback.availabilityChanged.emit()

    def output(available):
        assert available is requested
        ledger.append("output-set")
        if case == "current":
            deliver()
        elif case == "wrong-value":
            feedback.availabilityChanged.emit()

    def wait(predicate, message):
        ledger.append("current-notification")
        if case == "held":
            assert not predicate()
            ledger.append("release-current-notification")
            deliver()
        assert predicate(), message

    namespace = {"feedback": feedback, "output": SimpleNamespace(set_available=output), "wait_until": wait}
    change = actual_function(ROSTER_COVERAGE, "set_available", namespace, scope="checks")
    if case in {"stale-signal", "stale-current-before-action", "wrong-value"}:
        with pytest.raises(AssertionError):
            change(requested)
    else:
        change(requested)
        assert feedback.available is requested
    assert ledger[0] == "connect:availability"
    assert ledger[-1] == "disconnect:availability"
    assert not feedback.availabilityChanged.callbacks


@pytest.mark.parametrize("case", ["current", "held", "stale", "wrong-owner", "no-op"])
@pytest.mark.parametrize("phase", ["opened", "closed"])
def test_actual_widget_popup_phase_orders_current_owner_receipt(case, phase):
    from types import SimpleNamespace
    from tests.ui.test_qt_haptic_coverage import WIDGET_COVERAGE

    ledger = []
    signal = Signal(ledger, phase, on_connect=case == "stale")
    owner = SimpleNamespace(**{phase: signal})
    selected: list[object] = [owner]

    def action():
        ledger.append("display-action")
        if case in {"current", "wrong-owner"}:
            signal.emit()
        if case == "wrong-owner":
            selected[0] = object()

    def wait(predicate, message):
        ledger.append("current-phase")
        if case == "held":
            assert not predicate()
            ledger.append("release-current-phase")
            signal.emit()
        assert predicate(), message

    namespace = {"wait_until": wait}
    observe = actual_function(WIDGET_COVERAGE, "popup_phase", namespace)
    if case in {"current", "held"}:
        observe(lambda: selected[0], phase, action)
    else:
        with pytest.raises(AssertionError):
            observe(lambda: selected[0], phase, action)
    assert ledger[:2] == ["connect:" + phase, "display-action"]
    assert ledger[-1] == "disconnect:" + phase
    assert not signal.callbacks
