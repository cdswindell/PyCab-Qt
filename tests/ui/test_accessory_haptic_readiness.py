#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Current catalog data does not acknowledge an absent accessory delegate."""

import ast
from types import SimpleNamespace

import pytest

from tests.ui.test_qt_haptic_buttons import ROSTER_HAPTIC_CHILD


# These doubles retain the exact Qt lookup/visibility method names consumed by
# the extracted native resolver; no graphics or substitute resolver is used.
# noinspection PyPep8Naming
class Item:
    def __init__(self, name, children=(), visible=True, **properties):
        self.name = name
        self.children = list(children)
        self.visible = visible
        self.properties = properties

    def objectName(self):
        return self.name

    def isVisible(self):
        return self.visible

    def childItems(self):
        return self.children

    def property(self, name):
        return self.properties[name]

    def findChild(self, _kind, name):
        return next((item for item in descendants(self) if item.name == name), None)


def descendants(item):
    yield item
    for child in item.childItems():
        yield from descendants(child)


def actual_functions(view, *, scope="ACCESSORY", operating=False, rows=None, ready=None):
    workspace = Item(
        "right", [view] if view is not None else [], activeScope=scope, accessoryOperatingVisible=operating
    )
    controller = SimpleNamespace(rows=[{"key": "acc:12"}] if rows is None else rows)
    tree = ast.parse(ROSTER_HAPTIC_CHILD)
    factory = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "factory")
    checks = next(node for node in factory.body if isinstance(node, ast.FunctionDef) and node.name == "checks")
    protected_body = next(node for node in checks.body if isinstance(node, ast.Try))
    functions = [
        node
        for node in protected_body.body
        if isinstance(node, ast.FunctionDef) and node.name in ("accessory_row_target", "current_accessory_row")
    ]
    assert {node.name for node in functions} == {"accessory_row_target", "current_accessory_row"}
    namespace = dict(
        pane=SimpleNamespace(workspace=workspace, controllers={"accessoryCatalogController": controller}),
        QObject=object,
        descendants=descendants,
        window=object(),
        ready_accessory_target=ready,
    )
    exec(compile(ast.Module(body=functions, type_ignores=[]), "<actual native accessory resolver>", "exec"), namespace)
    return namespace


def test_real_model_can_be_ready_before_actual_delegate_and_native_input():
    view = Item("accessoryRoster")
    row = Item("accessoryRosterRow-acc:12")
    events = []

    def ready(_window, resolve):
        events.append("native-readiness")
        assert resolve() is None
        events.append("delegate-pending")
        view.children.append(row)
        assert resolve() is row
        events.append("delegate-released")
        return row, object()

    actual = actual_functions(view, ready=ready)
    # The old exact lookup fails even with its one-row controller/model ready.
    with pytest.raises(StopIteration):
        next(
            item
            for item in descendants(actual["pane"].workspace)
            if item.isVisible() and item.objectName().startswith("accessoryRosterRow-")
        )
    target = actual["current_accessory_row"]()
    events.append("tap-current-row")
    assert target is row
    assert events == ["native-readiness", "delegate-pending", "delegate-released", "tap-current-row"]


@pytest.mark.parametrize(
    "fault",
    ["wrong-pane", "wrong-scope", "operating", "no-view", "hidden-view", "hidden-row", "empty-model", "stale-key"],
)
def test_current_accessory_resolver_rejects_absent_wrong_or_retired_targets(fault):
    row = Item("accessoryRosterRow-acc:12", visible=fault != "hidden-row")
    view = Item("accessoryRoster", [] if fault == "wrong-pane" else [row], visible=fault != "hidden-view")
    rows = [] if fault == "empty-model" else [{"key": "acc:13"}] if fault == "stale-key" else None
    actual = actual_functions(
        None if fault == "no-view" else view,
        scope="ENGINE" if fault == "wrong-scope" else "ACCESSORY",
        operating=fault == "operating",
        rows=rows,
    )
    if fault == "wrong-pane":
        # A visible row really exists, but only in a different workspace.
        other = Item("left", [Item("accessoryRoster", [row])])
        assert list(descendants(other))[-1] is row
    assert actual["accessory_row_target"]() is None


@pytest.mark.parametrize("replaced", [False, True])
def test_readiness_cannot_return_a_cached_or_other_pane_delegate(replaced):
    row = Item("accessoryRosterRow-acc:12")
    other = Item("accessoryRosterRow-acc:12")
    view = Item("accessoryRoster", [row])

    def ready(_window, resolve):
        assert resolve() is row
        if replaced:
            view.children[:] = [other]
            return row, object()
        return other, object()

    actual = actual_functions(view, ready=ready)
    with pytest.raises(AssertionError, match="stale or other-pane accessory row"):
        actual["current_accessory_row"]()
