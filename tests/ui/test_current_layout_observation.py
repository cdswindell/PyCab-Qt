#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Current-model layout observation never waits for the expected geometry."""

import ast
import json
from types import SimpleNamespace

import pytest

from tests.ui.test_qt_deck import DECK_CHILD
from tests.ui.test_qt_deck_roster_overflow import ROSTER_OVERFLOW_CHILD


# Keep the exact Qt method names consumed by the extracted native resolvers.
# noinspection PyPep8Naming
class Item:
    def __init__(self, *, visible=True, width=100, parent=None, **properties):
        self.visible = visible
        self.item_width = width
        self.parent = parent
        self.properties = properties
        self.title = None
        self.named: dict[str, Item | None] = {}

    def property(self, name):
        return self.properties.get(name)

    def isVisible(self):
        return self.visible

    def width(self):
        return self.item_width

    def parentItem(self):
        return self.parent

    def findChild(self, _kind, _name):
        return self.named[_name] if _name in self.named else self.title


def extract(source, name, namespace):
    function = next(
        node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.FunctionDef) and node.name == name
    )
    exec(compile(ast.Module(body=[function], type_ignores=[]), "<actual native layout resolver>", "exec"), namespace)
    return namespace[name]


def roster_context(address=12):
    ledger = []
    row = Item(width=999)  # Deliberately wrong: observation must not wait for good bounds.
    roster = Item()
    panel = Item(inputRoster=roster, directTmccId=address)
    workspace = Item(activeScope="ACCESSORY")
    state = dict(
        owner=panel,
        published=[{"key": "acc:12", "label": "Current"}],
        displayed=[{"key": "acc:12", "label": "Current"}],
        rows=[row],
    )

    def query(_source):
        ledger.append("current-owner")
        return state["owner"]

    pane = SimpleNamespace(workspace=workspace, evaluate=query)

    def evaluate(item, _source):
        if item is panel:
            ledger.append("published-model")
            return json.dumps(state["published"])
        assert item is roster
        ledger.append("displayed-model")
        return json.dumps(state["displayed"])

    def rows(item):
        assert item is roster
        ledger.append("current-delegates")
        return state["rows"]

    namespace = dict(evaluate=evaluate, json=json, roster_rows=rows)
    resolve = extract(ROSTER_OVERFLOW_CHILD, "current_roster_layout_items", namespace)
    return SimpleNamespace(
        resolve=lambda: resolve(pane, "ACCESSORY", panel, roster, address),
        raw_resolve=resolve,
        resolve_for=lambda scope: resolve(pane, scope, panel, roster, 12),
        state=state,
        pane=pane,
        panel=panel,
        roster=roster,
        row=row,
        ledger=ledger,
    )


@pytest.mark.parametrize("call_index,address", [(0, 12), (1, 0)])
def test_model_and_delegate_phase_release_precedes_actual_display_observation(call_index, address):
    context = roster_context(address)
    actual = context.state["displayed"]
    context.state["displayed"] = [{"key": "acc:12", "label": "Prior"}]
    context.state["rows"] = []

    def mocked_display(window, resolve):
        assert window is context
        assert resolve() is None
        assert context.ledger == ["current-owner", "published-model", "displayed-model"]
        context.state["displayed"] = actual
        assert resolve() is None  # Data arriving is not delegate completion.
        context.state["rows"] = [context.row]
        assert resolve() == [context.panel, context.roster, context.row]
        return tuple(resolve())

    calls = sorted(
        (
            node
            for node in ast.walk(ast.parse(ROSTER_OVERFLOW_CHILD))
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "observe_roster_layout"
        ),
        key=lambda node: node.lineno,
    )
    assert len(calls) == 2
    call = calls[call_index]
    namespace = dict(
        observe_roster_layout=mocked_display,
        window=context,
        current_roster_layout_items=context.raw_resolve,
        pane=context.pane,
        scope="ACCESSORY",
        panel=context.panel,
        roster=context.roster,
        address=address,
    )
    exec(compile(ast.Expression(body=call), "<actual current roster display call>", "eval"), namespace)


@pytest.mark.parametrize("fault", ["scope", "owner", "view", "filter", "old-model", "no-delegate", "hidden-delegate"])
def test_actual_resolver_rejects_wrong_or_unpublished_current_display(fault):
    context = roster_context()
    if fault == "scope":
        context.pane.workspace.properties["activeScope"] = "SWITCH"
    elif fault == "owner":
        context.state["owner"] = Item()
    elif fault == "view":
        context.panel.properties["inputRoster"] = Item()
    elif fault == "filter":
        context.panel.properties["directTmccId"] = 0
    elif fault == "old-model":
        context.state["displayed"] = [{"key": "acc:12", "label": "Prior"}]
    elif fault == "no-delegate":
        context.state["rows"] = []
    else:
        context.row.visible = False
    assert context.resolve() is None


def test_independent_display_boundary_returns_bad_geometry_to_original_assertion():
    context = roster_context()
    assert context.resolve() == [context.panel, context.roster, context.row]
    assertion = next(
        node
        for node in ast.walk(ast.parse(ROSTER_OVERFLOW_CHILD))
        if isinstance(node, ast.Assert)
        and any(isinstance(part, ast.Constant) and part.value == "clipped row" for part in ast.walk(node))
    )
    with pytest.raises(AssertionError, match="clipped row"):
        exec(
            compile(ast.Module(body=[assertion], type_ignores=[]), "<original roster bounds assertion>", "exec"),
            dict(row=context.row, roster=context.roster, expected=0, scope="ACCESSORY", address=12),
        )


@pytest.mark.parametrize("fault", [None, "scope", "owner", "missing-title", "current-owner", "workspace"])
def test_actual_title_resolver_reads_current_graph_and_is_not_a_centering_oracle(fault):
    workspace = Item(activeScope="SWITCH")
    owner = Item()
    title = Item(parent=Item(), width=999)
    key = Item()
    tools = Item(parent=owner)
    tools.properties["parent"] = owner
    prefix = "deckSwitchRoster"
    owner.named = {
        prefix + "SearchSortPopup": tools,
        prefix + "SearchSortKey": key,
        prefix + "SearchControls": Item(visible=False),
        prefix + "SortControls": Item(visible=False),
        "cabMenuTitleLabel": title,
    }
    current = dict(owner=owner)
    pane = SimpleNamespace(workspace=workspace, evaluate=lambda _source: current["owner"])
    if fault == "scope":
        workspace.properties["activeScope"] = "ROUTE"
    elif fault == "owner":
        tools.properties["parent"] = Item()
    elif fault == "missing-title":
        owner.named["cabMenuTitleLabel"] = None
    elif fault == "current-owner":
        current["owner"] = Item()  # The old graph remains alive and self-consistent.
    elif fault == "workspace":
        pane.workspace = Item()
    namespace = dict(pane=pane, workspace=workspace, scope="SWITCH", prefix=prefix, QObject=object)
    resolve = extract(DECK_CHILD, "current_title_items", namespace)
    assert resolve() == ([workspace, owner, title.parentItem(), title, key] if fault is None else None)


@pytest.mark.parametrize("scope", ["ENGINE", "TRAIN"])
@pytest.mark.parametrize("current", [False, True])
def test_shared_engine_catalog_must_acknowledge_current_scope_before_model(scope, current):
    context = roster_context()
    context.pane.workspace.properties["activeScope"] = scope
    context.panel.properties["scope"] = scope if current else ("TRAIN" if scope == "ENGINE" else "ENGINE")
    result = context.resolve_for(scope)
    assert result == ([context.panel, context.roster, context.row] if current else None)
    if not current:
        assert "published-model" not in context.ledger
