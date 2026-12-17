#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Current profile/model receipts precede independent geometry, never wanted bounds."""

import ast
import json
from types import SimpleNamespace
from typing import Any

import pytest

from tests.ui.test_qt_deck import DECK_CHILD


def actual(name, namespace):
    matches = [
        node for node in ast.walk(ast.parse(DECK_CHILD)) if isinstance(node, ast.FunctionDef) and node.name == name
    ]
    assert len(matches) == 1
    function = matches[0]
    assert isinstance(function, ast.FunctionDef)
    exec(compile(ast.Module(body=[function], type_ignores=[]), "<actual Deck profile observation>", "exec"), namespace)
    return namespace[name]


def actual_assert(expression, namespace):
    matches = [
        node
        for node in ast.walk(ast.parse(DECK_CHILD))
        if isinstance(node, ast.Assert) and ast.unparse(node.test) == expression
    ]
    assert len(matches) == 1
    assertion = matches[0]
    assert isinstance(assertion, ast.Assert)
    exec(compile(ast.Module(body=[assertion], type_ignores=[]), "<original Deck bounds assertion>", "exec"), namespace)


# Retain the actual Qt methods queried by the extracted native observation.
# noinspection PyPep8Naming
class Item:
    def __init__(self, *, name="", width=100, height=100, y=0, parent=None, **properties):
        self.name = name
        self.item_width, self.item_height, self.item_y = width, height, y
        self.parent = parent
        self.properties = properties
        self.named = {}
        self.model_json = "{}"

    def property(self, name):
        return self.properties.get(name)

    def objectName(self):
        return self.name

    def parentItem(self):
        return self.parent

    def width(self):
        return self.item_width

    def height(self):
        return self.item_height

    def y(self):
        return self.item_y


@pytest.mark.parametrize("case", ["current", "old-profile", "wrong-scope", "wrong-workspace", "missing", "none"])
def test_actual_profile_resolver_requires_current_metadata_and_all_measured_items(case):
    workspace = Item(activeScope="ENGINE", previewProfile="deck")
    pane = SimpleNamespace(workspace=workspace)
    child = Item(width=999)  # Wrong geometry must not delay observation.
    calls = []
    if case == "old-profile":
        workspace.properties["previewProfile"] = "pi"
    elif case == "wrong-scope":
        workspace.properties["activeScope"] = "TRAIN"
    elif case == "wrong-workspace":
        pane.workspace = Item()

    def resolve():
        calls.append("resolve-current-items")
        return None if case == "none" else [None if case == "missing" else child]

    observe = actual("current_profile_items", {})
    result = observe(pane, workspace, "ENGINE", "deck", resolve)
    assert result == ([workspace, child] if case == "current" else None)
    assert calls == ([] if case in {"old-profile", "wrong-scope", "wrong-workspace"} else ["resolve-current-items"])


def test_actual_profile_display_call_holds_metadata_before_items_and_paint():
    workspace = Item(activeScope="ENGINE", previewProfile="pi")
    pane, child, window = SimpleNamespace(workspace=workspace), Item(width=999), object()
    ledger = []

    def items():
        ledger.append("current-items")
        return [child]

    def display(owner, resolve):
        assert owner is window
        ledger.append("display")
        assert resolve() is None
        ledger.append("release-current-profile")
        workspace.properties["previewProfile"] = "deck"
        measured = resolve()
        ledger.append("fresh-paint")
        return measured

    namespace: dict[str, Any] = {"window": window, "observe_roster_layout": display}
    actual("current_profile_items", namespace)
    observe = actual("observe_profile", namespace)
    assert observe(pane, workspace, "ENGINE", "deck", items) == [workspace, child]
    assert ledger == ["display", "release-current-profile", "current-items", "fresh-paint"]
    assert child.width() == 999


def model_context():
    expected = {"scope": "ENGINE", "tmccId": 12, "roadName": "Current"}
    selection = SimpleNamespace(selectedEngines=[expected, {"scope": "TRAIN", "tmccId": 41}])
    left = Item(activeScope="ENGINE", steamDeckLayout=True)
    target_list = Item(count=1, contentY=0)
    sidebar = Item(selection=selection, links=None)
    left.named = {"deckTargetList": target_list, "deckTargetSidebar": sidebar}
    state: dict[str, str | None] = {"displayed": json.dumps([expected])}
    namespace: dict[str, Any] = {
        "left": left,
        "deck": SimpleNamespace(left=SimpleNamespace(workspace=left)),
        "target_list": target_list,
        "selection": selection,
        "json": json,
        "visual_named": lambda owner, name: owner.named.get(name),
        "list_expression": lambda _source: state["displayed"],
    }
    return actual("current_active_model", namespace), namespace, state, expected


@pytest.mark.parametrize(
    "case",
    [
        "current",
        "wrong-pane",
        "wrong-scope",
        "old-profile",
        "other-view",
        "other-selection",
        "linked-view",
        "old-data",
        "old-count",
        "missing-model",
    ],
)
def test_actual_active_model_matches_current_origin_and_displayed_content(case):
    observe, namespace, state, expected = model_context()
    if case == "wrong-pane":
        namespace["deck"].left.workspace = Item()
    elif case == "wrong-scope":
        namespace["left"].properties["activeScope"] = "TRAIN"
    elif case == "old-profile":
        namespace["left"].properties["steamDeckLayout"] = False
    elif case == "other-view":
        namespace["left"].named["deckTargetList"] = Item()
    elif case == "other-selection":
        namespace["left"].named["deckTargetSidebar"].properties["selection"] = object()
    elif case == "linked-view":
        namespace["left"].named["deckTargetSidebar"].properties["links"] = object()
    elif case == "old-data":
        state["displayed"] = json.dumps([dict(expected, tmccId=8)])
    elif case == "old-count":
        namespace["target_list"].properties["count"] = 0
    elif case == "missing-model":
        state["displayed"] = None
    assert observe() == ([expected] if case == "current" else None)


def card_context():
    expected = {"scope": "ENGINE", "tmccId": 12}
    layout = Item()
    name, state = Item(parent=layout, height=10), Item(parent=layout, y=12)
    dismiss = Item(width=44, height=44)
    card = Item(name="deckTarget-ENGINE-12", height=88)
    card.model_json = json.dumps(expected)
    card.named = {"activeTargetName": name, "activeTargetState": state, "deckDismiss-ENGINE-12": dismiss}
    stage: dict[str, object | None] = {"model": [expected], "delegate": card}
    queries = []

    def expression(source):
        queries.append(source)
        assert source == "itemAtIndex(0)", "An observation must not position or mutate its ListView"
        return stage["delegate"]

    # The exact Qt expression methods are consumed by the compiled native helper.
    # noinspection PyPep8Naming
    class Expression:
        def __init__(self, _context, candidate, source):
            assert source == "JSON.stringify(modelData)"
            self.candidate = candidate

        def evaluate(self):
            return self.candidate.model_json

        @staticmethod
        def hasError():
            return False

    namespace: dict[str, Any] = {
        "current_active_model": lambda: stage["model"],
        "target_index": 0,
        "list_expression": expression,
        "QQmlExpression": Expression,
        "QQmlEngine": SimpleNamespace(contextForObject=lambda item: item),
        "json": json,
        "visual_named": lambda owner, key: owner.named.get(key),
        "left": Item(),
        "target_list": Item(height=100, contentY=0),
    }
    return actual("current_active_items", namespace), namespace, stage, card, dismiss, queries


@pytest.mark.parametrize(
    "case", ["current", "held-model", "missing-delegate", "old-row", "missing-name", "missing-state", "missing-dismiss"]
)
def test_actual_active_card_observes_exact_current_delegate_without_positioning(case):
    observe, _namespace, stage, card, dismiss, queries = card_context()
    if case == "held-model":
        stage["model"] = None
    elif case == "missing-delegate":
        stage["delegate"] = None
    elif case == "old-row":
        card.model_json = json.dumps({"scope": "ENGINE", "tmccId": 8})
    elif case.startswith("missing-"):
        key = {
            "missing-name": "activeTargetName",
            "missing-state": "activeTargetState",
            "missing-dismiss": "deckDismiss-ENGINE-12",
        }[case]
        del card.named[key]
    measured = observe()
    assert (measured is not None) == (case == "current")
    if measured:
        assert measured[2] is card and measured[-1] is dismiss
    assert queries == ([] if case == "held-model" else ["itemAtIndex(0)"])


def test_actual_active_display_call_waits_model_delegate_then_paint_without_repositioning():
    observe, namespace, stage, card, _dismiss, queries = card_context()
    expected, stage["model"], stage["delegate"] = stage["model"], None, None
    ledger = []

    def display(_window, resolve):
        ledger.append("display")
        assert resolve() is None
        stage["model"] = expected
        ledger.append("current-model")
        assert resolve() is None
        stage["delegate"] = card
        ledger.append("current-delegate")
        measured = resolve()
        ledger.append("fresh-paint")
        return measured

    namespace.update(window=object(), observe_roster_layout=display, current_active_items=observe)
    parsed = ast.parse(DECK_CHILD)
    calls = [
        node
        for node in ast.walk(parsed)
        if isinstance(node, ast.Assign)
        and isinstance(node.value, ast.Subscript)
        and isinstance(node.value.value, ast.Call)
        and ast.unparse(node.value.value) == "observe_roster_layout(window, current_active_items)"
    ]
    assert len(calls) == 1
    display_call = calls[0]
    assert isinstance(display_call, ast.Assign)
    exec(
        compile(ast.Module(body=[display_call], type_ignores=[]), "<actual Active card display call>", "exec"),
        namespace,
    )
    assert namespace["target"] is card
    assert ledger == ["display", "current-model", "current-delegate", "fresh-paint"]
    assert queries == ["itemAtIndex(0)", "itemAtIndex(0)"]


@pytest.mark.parametrize("bad", ["dismiss-width", "row-height", "outside-viewport", "line-gap"])
def test_stable_bad_active_geometry_reaches_the_independent_assertion(bad):
    observe, namespace, _stage, card, dismiss, _queries = card_context()
    if bad == "dismiss-width":
        dismiss.item_width = 99
    elif bad == "row-height":
        card.item_height = 140
    elif bad == "outside-viewport":
        card.item_y = 500
    else:
        card.named["activeTargetState"].item_y = 50
    assert observe()[2] is card
    namespace.update(target=card, dismiss=dismiss, top=card.y(), gap=50, gap_diagnostic={})
    condition = {
        "dismiss-width": "dismiss.width() == dismiss.height() == 44",
        "row-height": "target.height() < 106",
        "outside-viewport": "top >= -0.5 and top + target.height() <= target_list.height() + 0.5",
        "line-gap": "0 <= gap <= 3",
    }[bad]
    with pytest.raises(AssertionError):
        actual_assert(condition, namespace)
