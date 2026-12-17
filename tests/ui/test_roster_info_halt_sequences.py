#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Current Info publication precedes owning view/display and original Halt bounds."""

import ast
from types import SimpleNamespace
from functools import partial

import pytest

from tests.ui.test_qt_deck import ALL_STOP_POPUP_CHILD
from tests.ui.test_qt_state_info import admit_info_view


def actual(name, namespace):
    matches = [
        node
        for node in ast.walk(ast.parse(ALL_STOP_POPUP_CHILD))
        if isinstance(node, ast.FunctionDef) and node.name == name
    ]
    assert len(matches) == 1
    exec(compile(ast.Module(body=matches, type_ignores=[]), "<actual roster Info/Halt>", "exec"), namespace)
    return namespace[name]


# Preserve the exact Qt property and graph-query spelling at the mocked display seam.
# noinspection PyPep8Naming
class Item:
    def __init__(self, parent=None, **properties):
        self.parent, self.properties, self.named = parent, properties, {}
        self.stops = []

    def property(self, name):
        return self.properties.get(name)

    def parentItem(self):
        return self.parent

    def findChild(self, _kind, name):
        return self.named.get(name)

    def findChildren(self, _kind, name):
        assert name == "allStopButton"
        return self.stops

    def isVisible(self):
        return self.properties.get("visible", True)


def context():
    workspace = Item(
        activeScope="ENGINE",
        previewProfile="deck",
        stateInfoVisible=True,
        stateInfoFromRoster=True,
        stateInfoFromTab=False,
        stateInfoScope="ENGINE",
        stateInfoId=1,
    )
    record, checkpoint = object(), (3, 7)
    model = {"tmccId": 1, "identity": [{"key": "name", "value": "Current"}]}
    controller = SimpleNamespace(model=model)
    info, body, slot = Item(workspace, controller=controller, record=dict(model)), Item(workspace), Item(workspace)
    stop = Item(slot)
    workspace.stops = [stop]
    workspace.named["operatingCabView"] = body
    pane = SimpleNamespace(
        workspace=workspace,
        input_state={"scope": "ENGINE"},
        controllers={"stateInfoController": controller},
        evaluate=lambda _expression: info,
    )
    state = {"published": True}
    queries = []

    def current(scope, address, actual_record, *, after):
        queries.append((scope, address, actual_record, after))
        return state["published"] and (scope, address, actual_record, after) == ("ENGINE", 1, record, checkpoint)

    observation = SimpleNamespace(
        controller=controller, current=current, token=lambda: (9, 11, "ENGINE", 1), publications=[], applied=[]
    )
    namespace = dict(QObject=object, window=object(), info_graph=[], stop_graph=[])
    for name in ("current_halt_items", "observe_halt", "current_roster_info_items", "admit_roster_info"):
        actual(name, namespace)
    return SimpleNamespace(
        workspace=workspace,
        pane=pane,
        controller=controller,
        info=info,
        body=body,
        stop=stop,
        slot=slot,
        observation=observation,
        record=record,
        checkpoint=checkpoint,
        namespace=namespace,
        state=state,
        queries=queries,
    )


@pytest.mark.parametrize("defect", [None, "workspace", "scope", "profile", "no-stop", "multiple-stops"])
def test_actual_halt_resolver_requires_current_metadata_but_never_waits_for_correct_count(defect: object):
    c = context()
    if defect == "workspace":
        c.pane.workspace = Item()
    elif defect == "scope":
        c.pane.input_state["scope"] = "TRAIN"
    elif defect == "profile":
        c.workspace.properties["previewProfile"] = "pi"
    elif defect == "no-stop":
        c.workspace.stops = []
    elif defect == "multiple-stops":
        c.workspace.stops.append(Item(c.slot))
    result = c.namespace["current_halt_items"](c.pane, c.workspace, "ENGINE", "deck")
    if defect in {None, "multiple-stops"}:
        assert result is not None
        assert result[-len(c.workspace.stops) :] == c.workspace.stops
    else:
        assert result is None


@pytest.mark.parametrize("defect", [None, "workspace", "closed", "not-roster", "tab", "scope", "address", "owner"])
def test_actual_info_resolver_rejects_foreign_or_old_roster_context(defect: object):
    c = context()
    if defect == "workspace":
        c.pane.workspace = Item()
    elif defect == "closed":
        c.workspace.properties["stateInfoVisible"] = False
    elif defect == "not-roster":
        c.workspace.properties["stateInfoFromRoster"] = False
    elif defect == "tab":
        c.workspace.properties["stateInfoFromTab"] = True
    elif defect == "scope":
        c.workspace.properties["stateInfoScope"] = "TRAIN"
    elif defect == "address":
        c.workspace.properties["stateInfoId"] = 2
    elif defect == "owner":
        c.info.properties["controller"] = object()
    result = c.namespace["current_roster_info_items"](c.pane, c.workspace, "ENGINE", 1)
    assert result == ([c.info, c.body, c.stop] if defect is None else None)


@pytest.mark.parametrize("mode", ["current", "prior-publication", "wrong-pane", "held-view", "replaced-after-paint"])
def test_actual_info_call_orders_current_publication_bound_view_then_mocked_display(mode: str):
    c, ledger = context(), []
    c.state["published"] = False
    c.info.properties["record"] = {"status": "Loading…"}

    def wait(predicate, message):
        ledger.append("publication-wait")
        assert not predicate(), "Loading must not acknowledge current publication"
        ledger.append("release-current-publication")
        c.state["published"] = mode != "prior-publication"
        assert not predicate(), "A published controller alone does not acknowledge its QML binding"
        if mode != "held-view":
            c.info.properties["record"] = c.controller.model
        if mode == "wrong-pane":
            c.info.parent = Item()
        assert predicate(), message

    def display(owner, resolve):
        assert owner is c.namespace["window"]
        ledger.append("layout")
        result = resolve()
        assert result == [c.info, c.body, c.stop]
        ledger.append("fresh-paint")
        if mode == "replaced-after-paint":
            c.workspace.named["operatingCabView"] = Item(c.workspace)
        return tuple(result)

    c.namespace["admit_info_view"] = partial(admit_info_view, waiter=wait, layout=display)

    def invoke():
        return c.namespace["admit_roster_info"](c.pane, c.observation, "ENGINE", 1, c.record, c.checkpoint)

    if mode == "current":
        assert invoke() == (c.info, c.body, c.stop)
        assert ledger == ["publication-wait", "release-current-publication", "layout", "fresh-paint"]
    else:
        with pytest.raises(AssertionError):
            invoke()
    assert c.queries and all(query == ("ENGINE", 1, c.record, c.checkpoint) for query in c.queries)


def test_stable_bad_info_bounds_reach_the_original_independent_emergency_stop_assertion():
    c = context()
    assert c.namespace["current_roster_info_items"](c.pane, c.workspace, "ENGINE", 1)
    matches = [
        node
        for node in ast.walk(ast.parse(ALL_STOP_POPUP_CHILD))
        if isinstance(node, ast.Assert) and ast.unparse(node.test).startswith("body.mapToScene")
    ]
    assert len(matches) == 1
    body = SimpleNamespace(mapToScene=lambda _point: SimpleNamespace(y=lambda: 87))
    original = SimpleNamespace(height=lambda: 88, mapToScene=lambda _point: SimpleNamespace(y=lambda: 88))
    with pytest.raises(AssertionError):
        exec(
            compile(ast.Module(body=matches, type_ignores=[]), "<original Info/Halt bounds>", "exec"),
            dict(body=body, original=original, QPointF=lambda *_arguments: None),
        )


@pytest.mark.parametrize("withheld", [False, True])
def test_exact_fault_seam_withholds_only_current_publication_receipt(capsys, withheld: bool):
    c = context()
    c.namespace.update(withheld_info=withheld, SimpleNamespace=SimpleNamespace)
    observe = actual("info_admission_observer", c.namespace)
    selected = observe(c.observation)
    assert selected.controller is c.controller
    for _ in range(2):
        assert selected.current("ENGINE", 1, c.record, after=c.checkpoint) is (not withheld)
    if withheld:
        assert capsys.readouterr().out.count("CURRENT_INFO_PUBLICATION_WITHHELD") == 1
    else:
        assert selected is c.observation and not capsys.readouterr().out


def test_actual_finally_attempts_every_owned_observation_and_render_disconnect_before_quitting():
    from unittest.mock import Mock

    ledger, observations, info_graph, stop_graph, failures = [], [], [object()], [object()], []

    def first():
        ledger.append("first-observer")
        raise KeyboardInterrupt("observer cleanup cancellation")

    observations.extend((SimpleNamespace(close=first), SimpleNamespace(close=lambda: ledger.append("second-observer"))))
    paints = SimpleNamespace(synchronized=object(), swapped=object())
    window = SimpleNamespace(
        afterSynchronizing=SimpleNamespace(disconnect=lambda _callback: ledger.append("sync")),
        frameSwapped=SimpleNamespace(disconnect=lambda _callback: ledger.append("swap")),
    )

    def quit_application():
        assert not observations and not info_graph and not stop_graph
        ledger.append("quit")

    source = ast.parse(ALL_STOP_POPUP_CHILD)
    candidates = [
        node
        for node in ast.walk(source)
        if isinstance(node, ast.Try)
        and any(
            isinstance(child, ast.Name) and child.id == "cleanup_actions"
            for part in node.finalbody
            for child in ast.walk(part)
        )
    ]
    assert len(candidates) == 1
    namespace = dict(
        observations=observations,
        paints=paints,
        window=window,
        info_graph=info_graph,
        stop_graph=stop_graph,
        failures=failures,
        app=SimpleNamespace(quit=quit_application),
        traceback=SimpleNamespace(print_exc=Mock()),
    )
    exec(
        compile(ast.Module(body=candidates[0].finalbody, type_ignores=[]), "<actual Info/Halt cleanup>", "exec"),
        namespace,
    )
    assert ledger == ["first-observer", "second-observer", "sync", "swap", "quit"]
    assert failures == [True]
    namespace["traceback"].print_exc.assert_called_once_with()
