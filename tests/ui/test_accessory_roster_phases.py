#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Execute the real accessory fixture resolvers with display and phase delivery mocked."""

import ast
import json
from types import SimpleNamespace

import pytest

from tests.ui.test_qt_deck_accessory_roster import DECK_ROSTER_CHILD


def extracted(name, namespace):
    nodes = [
        node
        for node in ast.walk(ast.parse(DECK_ROSTER_CHILD))
        if isinstance(node, ast.FunctionDef) and node.name == name
    ]
    assert len(nodes) == 1
    function = nodes[0]
    assert isinstance(function, ast.FunctionDef)
    exec(compile(ast.Module(body=[function], type_ignores=[]), "actual accessory fixture function", "exec"), namespace)
    return namespace[name]


# The extracted fixture consumes these exact public Qt method names.
# noinspection PyPep8Naming
class Item:
    def __init__(self, *, parent=None, visible=True, name="", **properties):
        self.parent, self.visible, self.name = parent, visible, name
        self.properties = properties
        self.children = []

    def parentItem(self):
        return self.parent

    def isVisible(self):
        return self.visible

    def objectName(self):
        return self.name

    def childItems(self):
        return self.children

    def property(self, name):
        return self.properties.get(name)

    def setProperty(self, name, value):
        self.properties[name] = value


def context():
    ledger = []
    window = Item(filterKey="ASC2")
    catalog = Item(typeFilter="ASC2")
    focus = Item(category="ASC2", updating=False, defaultPending=False)
    view = Item(count=1)
    row = Item(parent=Item(parent=view), name="accessoryRosterRow-ASC2")
    state = dict(
        published=[{"key": "ASC2", "kind": "ASC2", "version": 2}],
        displayed=[{"key": "ASC2", "kind": "ASC2", "version": 2}],
        row=row,
        row_data={"key": "ASC2", "kind": "ASC2", "version": 2},
    )

    def evaluate(owner, expression):
        if owner is catalog:
            assert expression == "JSON.stringify(rosterRows)"
            ledger.append("published")
            return json.dumps(state["published"])
        if owner is view:
            if expression == "JSON.stringify(model)":
                ledger.append("view-model")
                return json.dumps(state["displayed"])
            assert expression == "itemAtIndex(0)"
            ledger.append("delegate")
            return state["row"]
        assert owner is state["row"] and expression == "JSON.stringify(modelData)"
        ledger.append("delegate-data")
        return json.dumps(state["row_data"])

    namespace = dict(
        focus=focus,
        window=window,
        catalog=catalog,
        viewport=view,
        preferences=SimpleNamespace(pending=False),
        json=json,
        evaluate=evaluate,
    )
    for name in ("descendants", "row_geometry_items", "current_row_items", "observe_rows", "row_for"):
        extracted(name, namespace)
    return SimpleNamespace(
        namespace=namespace,
        window=window,
        catalog=catalog,
        view=view,
        row=row,
        state=state,
        ledger=ledger,
        resolve=lambda: namespace["current_row_items"]("ASC2"),
    )


def test_actual_row_action_orders_publication_view_delegate_then_display():
    c = context()
    c.catalog.properties["typeFilter"] = "TMCC"
    c.state["displayed"] = [{"key": "ASC2", "kind": "ASC2", "version": 1}]
    c.state["row"] = None
    c.namespace["focus"].properties["defaultPending"] = True
    phases = []

    def current_data(predicate, _message):
        assert c.view.property("currentIndex") is None, "Selection must not clear before model admission"
        assert not predicate()
        phases.append("current-filter-publication")
        c.catalog.properties["typeFilter"] = "ASC2"
        assert not predicate()
        phases.append("current-view-model")
        c.state["displayed"] = list(c.state["published"])
        assert not predicate()
        phases.append("current-delegate")
        c.state["row"] = c.row
        assert not predicate(), "Model and delegate cannot acknowledge queued category-focus restoration"
        phases.append("category-focus-returned")
        c.namespace["focus"].properties["defaultPending"] = False
        assert predicate()

    def display(window, resolve):
        assert window is c.window
        assert c.view.property("currentIndex") == -1
        assert resolve() == [c.view, c.row]
        phases.append("display")
        return tuple(resolve())

    c.namespace["wait_until"] = current_data
    c.namespace["wait_for_native_layout"] = display
    assert c.namespace["row_for"]("ASC2") is c.row
    assert phases == [
        "current-filter-publication",
        "current-view-model",
        "current-delegate",
        "category-focus-returned",
        "display",
    ]


@pytest.mark.parametrize(
    "fault",
    [
        "pending-preference",
        "window-filter",
        "catalog-filter",
        "stale-model",
        "wrong-key",
        "count",
        "missing",
        "hidden",
        "foreign",
        "old-row-data",
        "pending-category-focus",
        "updating-focus",
        "wrong-focus-category",
    ],
)
def test_actual_resolver_rejects_stale_or_foreign_display(fault):
    c = context()
    if fault == "pending-preference":
        c.namespace["preferences"].pending = True
    elif fault == "window-filter":
        c.window.properties["filterKey"] = "TMCC"
    elif fault == "catalog-filter":
        c.catalog.properties["typeFilter"] = "TMCC"
    elif fault == "stale-model":
        c.state["displayed"][0]["version"] = 1
    elif fault == "wrong-key":
        c.state["published"][0]["key"] = c.state["displayed"][0]["key"] = "TMCC"
    elif fault == "count":
        c.view.properties["count"] = 0
    elif fault == "missing":
        c.state["row"] = None
    elif fault == "hidden":
        c.row.visible = False
    elif fault == "foreign":
        c.row.parent = Item()
    elif fault == "pending-category-focus":
        c.namespace["focus"].properties["defaultPending"] = True
    elif fault == "updating-focus":
        c.namespace["focus"].properties["updating"] = True
    elif fault == "wrong-focus-category":
        c.namespace["focus"].properties["category"] = "TMCC"
    else:
        c.state["row_data"]["version"] = 1
    assert c.resolve() is None


def test_actual_observer_rejects_replacement_after_mocked_display():
    c = context()

    def display(_window, resolve):
        before = tuple(resolve())
        c.state["row"] = Item(parent=c.row.parent, name=c.row.name)
        return before

    c.namespace["wait_for_native_layout"] = display
    with pytest.raises(AssertionError, match="replaced"):
        c.namespace["observe_rows"]("ASC2")


def test_current_row_observation_does_not_filter_oversized_geometry():
    c = context()
    c.row.properties["width"] = 999
    assert c.resolve() == [c.view, c.row]
    function = next(
        node
        for node in ast.walk(ast.parse(DECK_ROSTER_CHILD))
        if isinstance(node, ast.FunctionDef) and node.name == "inside_row"
    )
    assertion = next(
        node for node in function.body if isinstance(node, ast.Assert) and "bottom" in ast.unparse(node.test)
    )
    with pytest.raises(AssertionError):
        exec(
            compile(ast.Module(body=[assertion], type_ignores=[]), "unchanged row bounds", "exec"),
            dict(
                bottom=SimpleNamespace(x=lambda: 999, y=lambda: 70),
                row=SimpleNamespace(width=lambda: 692, height=lambda: 76),
                item=c.row,
            ),
        )


def test_visible_lookup_never_returns_hidden_prior_child():
    parent = Item()
    parent.children = [Item(name="key", visible=False)]
    namespace = {}
    extracted("descendants", namespace)
    named = extracted("named", namespace)
    declared = extracted("declared", namespace)
    with pytest.raises(StopIteration):
        named(parent, "key")
    assert declared(parent, "key") is parent.children[0]
    current = Item(name="key")
    parent.children.append(current)
    assert declared(parent, "key") is current
    assert named(parent, "key") is current


@pytest.mark.parametrize("cancellation", [False, True])
def test_actual_failure_boundary_preserves_primary_after_cleanup_failure(cancellation):
    tree = ast.parse(DECK_ROSTER_CHILD)
    boundary = next(
        node
        for node in tree.body
        if isinstance(node, ast.Try)
        and any(isinstance(part, ast.Name) and part.id == "exercise" for part in ast.walk(node))
    )
    primary = KeyboardInterrupt("original cancellation") if cancellation else RuntimeError("original body failure")
    ledger = []

    def exercise():
        raise primary

    def retire():
        ledger.append("retire")
        raise ValueError("controlled cleanup failure")

    with pytest.raises(type(primary)) as caught:
        exec(
            compile(ast.Module(body=[boundary], type_ignores=[]), "actual failure retirement boundary", "exec"),
            dict(exercise=exercise, retire_fixture=retire),
        )
    assert caught.value is primary
    assert ledger == ["retire"]
    assert primary.__notes__ == ["Accessory fixture retirement failed: ValueError"]


@pytest.mark.parametrize("close_failure", [False, True])
def test_actual_gui_retirement_orders_root_context_engine_then_gc(close_failure):
    ledger, retired = [], []

    class Owned:
        def __init__(self, name):
            self.name, self.valid, self.pending = name, True, False

        def close(self):
            ledger.append("close:" + self.name)
            if close_failure:
                raise ValueError("controlled root-close failure")

        # noinspection PyPep8Naming
        def deleteLater(self):
            ledger.append("defer:" + self.name)
            self.pending = True

    root, engine, component, qml_context = (Owned(name) for name in ("root", "engine", "component", "context"))

    def deferred(item, _kind):
        assert item.pending
        ledger.append("destroy:" + item.name)
        item.valid = False
        retired.append((item.name, 1))
        if item is engine:
            component.valid = qml_context.valid = False
            retired.append(("component", 1))

    def collect():
        assert not any(item.valid for item in (root, engine, component, qml_context))
        ledger.append("worker-gc")
        return 0

    class Worker:
        def __init__(self, target):
            self.target = target

        def start(self):
            self.target()

        @staticmethod
        def join(timeout):
            assert timeout == 3

        @staticmethod
        def is_alive():
            return False

    namespace = dict(
        window=root,
        engine=engine,
        component=component,
        context=qml_context,
        preferences=SimpleNamespace(close=lambda: ledger.append("close:preferences")),
        QCoreApplication=SimpleNamespace(sendPostedEvents=deferred),
        QEvent=SimpleNamespace(Type=SimpleNamespace(DeferredDelete="deferred")),
        retired=retired,
        gui_thread=1,
        isValid=lambda item: item.valid,
        Thread=Worker,
        gc=SimpleNamespace(collect=collect),
    )
    extracted("retirement_assertions", namespace)
    retire = extracted("retire_fixture", namespace)
    if close_failure:
        with pytest.raises(ValueError, match="root-close"):
            retire()
    else:
        retire()
    assert ledger[:6] == [
        "close:preferences",
        "close:root",
        "defer:root",
        "destroy:root",
        "defer:engine",
        "destroy:engine",
    ]
    assert ledger[6:] == ([] if close_failure else ["worker-gc"])
    assert not any(item.valid for item in (root, engine, component, qml_context))


@pytest.mark.parametrize("case", ["ready", "old-ready", "current-loading", "never-current"])
def test_actual_artwork_readiness_uses_source_and_status_with_original_budget(case):
    state = dict(
        source="old.svg" if case in {"old-ready", "never-current"} else "current.svg",
        status=2 if case == "current-loading" else 1,
    )
    ledger = []
    clock = iter([0.0, 1.01] if case == "never-current" else [0.0, 0.25])

    def delivery():
        ledger.append("current-loader-completion")
        state.update(source="current.svg", status=1)

    namespace = dict(
        monotonic=lambda: next(clock),
        sleep=lambda interval: ledger.append(interval),
        QCoreApplication=SimpleNamespace(processEvents=delivery),
        evaluate=lambda _image, _query: state["status"],
    )
    wait = extracted("await_current_artwork", namespace)
    image = SimpleNamespace(property=lambda _name: SimpleNamespace(toString=lambda: state["source"]))
    if case == "never-current":
        with pytest.raises(AssertionError, match="did not finish"):
            wait(image, "current.svg")
        assert ledger == []
    else:
        wait(image, "current.svg")
        assert ledger == ([] if case == "ready" else ["current-loader-completion", 0.002])


class FixtureSignal:
    def __init__(self, ledger, name):
        self.ledger, self.name, self.callbacks = ledger, name, []
        self.stale = None
        self.disconnect_result = None
        self.fail_connect = False

    def connect(self, callback):
        self.ledger.append("connect:" + self.name)
        if self.fail_connect:
            raise RuntimeError("controlled response-connect failure")
        self.callbacks.append(callback)
        if self.stale is not None:
            callback(*self.stale)

    def disconnect(self, callback):
        self.ledger.append("disconnect:" + self.name)
        self.callbacks.remove(callback)
        return self.disconnect_result

    def emit(self, *arguments):
        self.ledger.append("emit:" + self.name)
        for callback in tuple(self.callbacks):
            callback(*arguments)


def response_context(mode, *, press=False, clicked=True):
    from functools import partial

    ledger = []
    source = SimpleNamespace(
        valid=True,
        destroyed=FixtureSignal(ledger, "source.destroyed"),
        observed=FixtureSignal(ledger, "source.response"),
    )
    source.actionObserved = source.observed
    source.accessoryPressChanged = source.observed
    button = SimpleNamespace(
        valid=True, destroyed=FixtureSignal(ledger, "button.destroyed"), clicked=FixtureSignal(ledger, "button.clicked")
    )
    other = FixtureSignal(ledger, "wrong-source")
    expected = (True,) if press else ("ON", 12, "ASC2", False)
    state = {"returned": False, "calls": "ON12ASC2"}  # Old desired data is never an admission receipt.
    primary = KeyboardInterrupt("original action cancellation")
    if mode == "stale":
        source.observed.stale = expected
    elif mode == "connect-error":
        source.observed.fail_connect = True
    elif mode in {"cleanup-error", "cancel"}:
        source.observed.disconnect_result = False

    def current_response():
        source.observed.emit(*expected)
        if clicked:
            button.clicked.emit()

    def action():
        ledger.append("native-input")
        if mode in {"accepted", "cleanup-error", "retired-control", "retired-owner", "missing-retirement", "withheld"}:
            current_response()
        elif mode == "clicked-first":
            button.clicked.emit()
            source.observed.emit(*expected)
        elif mode == "wrong-source":
            other.emit(*expected)
            if clicked:
                button.clicked.emit()
        elif mode == "wrong-tuple":
            source.observed.emit("ON", 99, "BPC2", False)
            if clicked:
                button.clicked.emit()
        elif mode == "duplicate":
            current_response()
            source.observed.emit(*expected)
        elif mode == "held-clicked":
            source.observed.emit(*expected)
        if mode in {"retired-control", "missing-retirement"}:
            if mode == "retired-control":
                button.destroyed.emit()
                button.clicked.callbacks.clear()
                button.destroyed.callbacks.clear()
            button.valid = False
        elif mode == "retired-owner":
            source.destroyed.emit()
            source.observed.callbacks.clear()
            source.destroyed.callbacks.clear()
            source.valid = False
        ledger.append("input-returned")
        state["returned"] = True

    def wait(predicate, message):
        assert state["returned"], "No response may resume the fixture before its original input returns"
        ledger.append("wait-originating-response")
        if mode == "held":
            assert not predicate()
            ledger.append("release-response")
            current_response()
        elif mode == "held-clicked":
            assert not predicate()
            ledger.append("release-originating-click")
            button.clicked.emit()
        elif mode == "cancel":
            raise primary
        assert predicate(), message

    namespace = dict(
        partial=partial,
        isValid=lambda item: item.valid,
        wait_until=wait,
        os=SimpleNamespace(environ={"PYTRAIN_ACCESSORY_RESPONSE_NEGATIVE": "1"} if mode == "withheld" else {}),
        window=SimpleNamespace(property=lambda _name: state["calls"]),
    )
    invoke = extracted("fixture_action", namespace)
    return SimpleNamespace(
        run=lambda: invoke(
            source,
            "accessoryPressChanged" if press else "actionObserved",
            expected,
            action,
            button if clicked else None,
        ),
        source=source,
        button=button,
        ledger=ledger,
        primary=primary,
        state=state,
    )


@pytest.mark.parametrize("mode", ["accepted", "clicked-first", "held", "held-clicked", "retired-control"])
def test_actual_action_step_waits_exact_source_tuple_and_originating_acceptance(mode):
    c = response_context(mode)
    c.run()
    assert (
        c.ledger.index("native-input") < c.ledger.index("input-returned") < c.ledger.index("wait-originating-response")
    )
    assert not c.source.observed.callbacks and not c.source.destroyed.callbacks
    assert not c.button.clicked.callbacks and not c.button.destroyed.callbacks


@pytest.mark.parametrize("mode", ["accepted", "held"])
def test_actual_pressed_admission_uses_current_control_before_feedback(mode):
    c = response_context(mode, press=True, clicked=False)
    c.run()
    assert "emit:source.response" in c.ledger
    assert not any("button" in entry for entry in c.ledger)


@pytest.mark.parametrize(
    "mode",
    [
        "no-op",
        "stale",
        "wrong-source",
        "wrong-tuple",
        "duplicate",
        "retired-owner",
        "missing-retirement",
        "cleanup-error",
        "connect-error",
        "withheld",
    ],
)
def test_actual_action_step_rejects_old_value_wrong_origin_and_incomplete_cleanup(mode):
    c = response_context(mode)
    with pytest.raises((AssertionError, RuntimeError)):
        c.run()
    assert c.state["calls"] == "ON12ASC2", "Matching old output data cannot replace a new receipt"
    assert not c.source.observed.callbacks and not c.source.destroyed.callbacks
    if c.button.valid:
        assert not c.button.clicked.callbacks and not c.button.destroyed.callbacks
    if mode == "connect-error":
        assert "native-input" not in c.ledger


def test_actual_action_step_preserves_cancellation_and_attempts_every_disconnect():
    c = response_context("cancel")
    with pytest.raises(KeyboardInterrupt) as caught:
        c.run()
    assert caught.value is c.primary
    assert c.primary.__notes__ == ["Accessory action observation cleanup failed: AssertionError"]
    assert not c.source.observed.callbacks and not c.source.destroyed.callbacks
    assert not c.button.clicked.callbacks and not c.button.destroyed.callbacks


@pytest.mark.parametrize(
    "function,call,expected",
    [
        (
            "holdQuickAction",
            "holdQuickAction(12,true);holdQuickAction(12,false)",
            [["12+", ["HOLD", 12, "ASC2", True]], ["12+12-", ["HOLD", 12, "ASC2", False]]],
        ),
        ("quickAction", "quickAction('ON',12,'ASC2')", [["ON12ASC2", ["ON", 12, "ASC2", False]]]),
        ("toggleQuickAction", "toggleQuickAction(12,'ASC2')", [["TOGGLE12ASC2", ["TOGGLE", 12, "ASC2", False]]]),
    ],
)
def test_actual_mock_backend_notifies_only_after_its_original_side_effect(function, call, expected):
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtQml import QJSEngine
    from shiboken6 import isValid
    from tests.ui.test_qt_roster_menu_sequences import qml_block

    tree = ast.parse(DECK_ROSTER_CHILD)
    qml = next(
        node.args[0].value.decode()
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "setData"
    )
    actual = qml_block(qml, "function " + function + "(")
    application = QCoreApplication.instance() or QCoreApplication([])
    engine = QJSEngine(application)
    try:
        program = (
            "var win={calls:''},events=[];function actionObserved(){events.push([win.calls,Array.from(arguments)]);};"
            + actual
            + ";"
            + call
            + ";JSON.stringify(events)"
        )
        result = engine.evaluate(program)
        assert not result.isError(), result.toString()
        assert json.loads(result.toString()) == expected
    finally:
        engine.deleteLater()
        QCoreApplication.sendPostedEvents(engine, QEvent.Type.DeferredDelete)
        assert not isValid(engine)
