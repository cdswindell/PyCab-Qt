#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""The actual native child distinguishes model completeness from virtualization."""

import ast
from copy import deepcopy
from pathlib import Path
import textwrap
from typing import Any

import pytest


def native_function(name):
    source = Path(__file__).with_name("test_qt_layout_accessory_density.py").read_text()
    module = ast.parse(source)
    value = next(
        node.value.value
        for node in module.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "DENSITY_CHECKS" for target in node.targets)
    )
    body = ast.parse(textwrap.dedent(value))
    function = next(node for node in body.body if isinstance(node, ast.FunctionDef) and node.name == name)
    namespace = {}
    exec(
        compile(ast.Module([function], []), "<actual density child helper>", "exec"),
        namespace,
    )
    return namespace[name]


@pytest.fixture
def model():
    rows = [{"key": "ACC:" + str(index + 1), "state": 0} for index in range(18)]
    actual = [{"tileKey": row["key"], "rowData": dict(row)} for row in rows]
    delegates = [
        {
            "key": row["key"],
            "rowData": dict(row),
            "index": index,
            "owned": True,
            "x": (index % 2) * 100,
            "y": (index // 2) * 54,
        }
        for index, row in enumerate(rows)
    ]
    return rows, actual, delegates


def test_virtual_model_accepts_uninstantiated_offscreen_last_delegate(model):
    rows, actual, delegates = model
    visible = native_function("visible_uniform_indexes")(18, 2, 0, 0, 400, 54, 4)
    assert visible == list(range(16))
    assert native_function("required_indexes_present")(visible, {d["index"]: d for d in delegates[:-1]})
    native_function("verify_tile_projection")(rows, actual, delegates[:-1], False)


def test_missing_visible_delegate_cannot_admit_the_measured_view(model):
    _, _, delegates = model
    visible = native_function("visible_uniform_indexes")(18, 2, 0, 0, 400, 54, 4)
    assert not native_function("required_indexes_present")(
        visible, {d["index"]: d for d in delegates if d["index"] != 3}
    )


def test_compact_repeater_still_requires_every_published_row(model):
    rows, actual, delegates = model
    with pytest.raises(AssertionError):
        native_function("verify_tile_projection")(rows, actual, delegates[:-1], True)
    native_function("verify_tile_projection")(rows, actual, delegates, True)


@pytest.mark.parametrize(
    "mutation",
    [
        "missing-model",
        "wrong-data",
        "reordered-model",
        "duplicate-key",
        "wrong-owner",
        "wrong-index",
        "bool-index",
        "row-order",
    ],
)
def test_current_model_and_delegate_oracles_reject_corruption(model, mutation):
    rows, actual, delegates = deepcopy(model)
    if mutation == "missing-model":
        actual.pop()
    elif mutation == "wrong-data":
        actual[0]["rowData"]["state"] = 1
    elif mutation == "reordered-model":
        actual[0], actual[1] = actual[1], actual[0]
    elif mutation == "duplicate-key":
        delegates[1]["key"] = delegates[0]["key"]
    elif mutation == "wrong-owner":
        delegates[0]["owned"] = False
    elif mutation == "wrong-index":
        delegates[0]["index"] = 17
    elif mutation == "bool-index":
        delegates[0]["index"] = False
    elif mutation == "row-order":
        delegates[0]["y"] = 999
    with pytest.raises(AssertionError):
        native_function("verify_tile_projection")(rows, actual, delegates, False)


@pytest.mark.parametrize(
    "top,origin,height,expected",
    [
        (0, 0, 50, [0, 1]),
        (49, 0, 10, [0, 1, 2, 3]),
        (54, 0, 50, [2, 3]),
        (154, 100, 50, [2, 3]),
    ],
)
def test_visible_indexes_derive_from_complete_model_and_measured_cells(top, origin, height, expected):
    assert native_function("visible_uniform_indexes")(18, 2, top, origin, height, 54, 4) == expected


def test_deliberate_last_index_requires_its_actual_delegate(model):
    _, _, delegates = model
    present = native_function("required_indexes_present")
    assert not present([17], {d["index"]: d for d in delegates[:-1]})
    assert present([17], {d["index"]: d for d in delegates})


class NotAdmitted(Exception):
    pass


def actual_observer_fixture(mutation=None):
    import json
    from types import SimpleNamespace

    rows: list[dict[str, Any]] = [
        {"key": "ACC:1", "name": "One", "state": 0},
        {"key": "ACC:2", "name": "Two", "state": 0},
    ]
    state: dict[str, Any] = {
        "panel": "power",
        "compact": False,
        "rows": deepcopy(rows),
        "controllerRows": deepcopy(rows),
        "typeFilter": "ALL",
        "stateFilter": -2,
        "bound": True,
        "viewCount": 2,
        "model": [{"tileKey": row["key"], "rowData": dict(row)} for row in rows],
    }
    if mutation == "same-key-stale-view":
        state["controllerRows"][0]["state"] = 1
    elif mutation == "model-stale":
        state["model"][0]["rowData"]["state"] = 1
    controller = SimpleNamespace(panel="power", rows=state["controllerRows"])
    content = SimpleNamespace(childItems=lambda: tiles)

    class Active:
        @staticmethod
        def property(name):
            return {"contentItem": content, "contentY": 0, "originY": 0, "height": 400, "cellHeight": 54}[name]

        @staticmethod
        def height():
            return 400

    active = Active()

    class Tile:
        def __init__(self, index):
            self.index = index

        def property(self, name):
            assert name == "index"
            return self.index

        # This double preserves the public Qt method name.
        # noinspection PyPep8Naming
        @staticmethod
        def parentItem():
            return content

        # This double preserves the public Qt method name.
        # noinspection PyPep8Naming
        def objectName(self):
            return "layoutTile:" + rows[self.index]["key"]

        @staticmethod
        def height():
            return 50

    tiles = [Tile(0), Tile(1)]
    grid = SimpleNamespace(property=lambda name: 2 if name == "columns" else None)
    pane = SimpleNamespace(property=lambda name: controller)
    events = []

    def evaluate(source, target):
        if source == "root.controller":
            return controller
        if source.startswith("JSON.stringify("):
            return json.dumps(state)
        if source == "root.activeView":
            return active
        if source == "root.rowGap":
            return 4
        if source == "index":
            return target.index
        if source.startswith("itemAtIndex("):
            index = int(source.partition("(")[2].partition(")")[0])
            return None if mutation == "missing-visible" and index == 1 else tiles[index]
        raise AssertionError(source)

    def display(_window, resolve, timeout):
        assert timeout == 2
        items = resolve()
        if items is None:
            raise NotAdmitted()
        events.append("independent-layout")

    def instantiated_pool(_item):
        events.append("complete-instantiated-pool")
        return iter(tiles)

    observer = native_function("observe_tile_view")
    observer.__globals__.update(
        json=json,
        pane=pane,
        controller=controller,
        grid=grid,
        window=object(),
        named=lambda *_args: grid,
        evaluate=evaluate,
        descendants=instantiated_pool,
        wait_for_native_layout=display,
        visible_uniform_indexes=native_function("visible_uniform_indexes"),
        required_indexes_present=native_function("required_indexes_present"),
        published_rows_current=native_function("published_rows_current"),
    )
    return observer, state, tiles, events


@pytest.mark.parametrize("mutation", ["same-key-stale-view", "model-stale", "missing-visible"])
def test_actual_current_capture_rejects_stale_same_key_data_or_missing_viewport_delegate(mutation):
    observer, _, _, events = actual_observer_fixture(mutation)
    with pytest.raises(NotAdmitted):
        observer("power", False)
    assert events == []


def test_actual_current_capture_accepts_already_current_binding_before_independent_layout():
    observer, _, _, events = actual_observer_fixture()
    graph = observer("power", False)
    assert graph["indexes"] == [0, 1] and events == ["independent-layout", "complete-instantiated-pool"]


def test_stable_bad_bounds_pass_actual_capture_then_fail_actual_native_assertion():
    observer, _, tiles, events = actual_observer_fixture()
    graph = observer("power", False, 1)
    assert events == ["independent-layout", "complete-instantiated-pool"]
    source = Path(__file__).with_name("test_qt_layout_accessory_density.py").read_text()
    module = ast.parse(source)
    value = next(
        node.value.value
        for node in module.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "DENSITY_CHECKS" for target in node.targets)
    )
    statements = ast.parse(textwrap.dedent(value))
    oracle = next(
        node
        for node in ast.walk(statements)
        if isinstance(node, ast.Assert)
        and "last.height()" in ast.unparse(node.test)
        and "top >=" in ast.unparse(node.test)
    )
    with pytest.raises(AssertionError):
        exec(
            compile(ast.Module([oracle], []), "<actual native containment oracle>", "exec"),
            {"top": 390, "last": tiles[1], "graph": graph},
        )
