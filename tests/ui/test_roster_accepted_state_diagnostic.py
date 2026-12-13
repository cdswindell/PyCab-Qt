"""Controls for diagnostic provenance and immutable original bound failures."""

import ast
from collections import Counter
from inspect import getsource
from textwrap import dedent
from types import SimpleNamespace

from PySide6.QtCore import QPointF
import pytest

from tests.ui.native_deck_support import wait_for_native_layout
from tests.ui import roster_accepted_state_diagnostic as diagnostic
from tests.ui.test_qt_roster_badges import BADGE_CHILD, ORIGINAL_BADGE_CHILD


class RemovePlainReceipts(ast.NodeTransformer):
    def visit_Assign(self, node):
        if any(isinstance(target, ast.Name) and target.id.startswith("diagnostic_") for target in node.targets):
            return None
        return self.generic_visit(node)

    def visit_Expr(self, node):
        if (
            isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Name)
            and node.value.func.id == "_diagnostic_accept"
        ):
            return None
        return self.generic_visit(node)


def test_observed_helper_retains_every_original_operation_and_acceptance_condition():
    original = dedent(getsource(wait_for_native_layout))
    observed = diagnostic.observed_wait_source(original)
    restored = RemovePlainReceipts().visit(ast.parse(observed))
    assert ast.dump(restored) == ast.dump(ast.parse(original))
    assert observed.count("polish_pending(window)") == original.count("polish_pending(window)")
    assert observed.count("return tuple(items)") == 1
    original_calls = Counter(
        ast.dump(node.func) for node in ast.walk(ast.parse(original)) if isinstance(node, ast.Call)
    )
    observed_calls = Counter(
        ast.dump(node.func) for node in ast.walk(ast.parse(observed)) if isinstance(node, ast.Call)
    )
    assert observed_calls - original_calls == Counter(
        {
            ast.dump(ast.Name(id="dict", ctx=ast.Load())): 1,
            ast.dump(ast.Name(id="_diagnostic_accept", ctx=ast.Load())): 1,
        }
    )


def test_runtime_source_seams_fail_closed_when_missing_or_duplicated():
    with pytest.raises(AssertionError, match="expected once"):
        diagnostic.observed_wait_source("def missing(): pass")
    with pytest.raises(AssertionError, match="expected once"):
        diagnostic.replace_once("same same", "same", "replacement")


def test_healthy_bounds_do_not_query_hints_pending_or_force_polish():
    class NoQtReads:
        def __getattr__(self, name):
            raise AssertionError(f"Unexpected healthy diagnostic Qt read: {name}")

    unused = NoQtReads()
    diagnostic.inspect_bad_bound(unused, unused, unused, (6, 6, 686, 70, 692, 76), [], {}, unused, {})


@pytest.mark.parametrize("probe_failure", [False, True])
def test_probe_repair_cannot_replace_original_saved_746_pixel_bound(probe_failure):
    definition = next(
        node for node in ast.walk(ast.parse(BADGE_CHILD)) if isinstance(node, ast.FunctionDef) and node.name == "inside"
    )
    dimension = [692.0]
    parent = SimpleNamespace(width=lambda: dimension[0], height=lambda: 76.0)
    valid_name = [True]

    def name():
        if not valid_name[0]:
            raise RuntimeError("The diagnostic retired this wrapper")
        return "operationsRosterAction"

    item = SimpleNamespace(width=lambda: 60.0, height=lambda: 64.0, objectName=name)
    item.mapToItem = lambda _parent, point: QPointF(686.0 + point.x(), 6.0 + point.y())
    calls = []

    def probe(_window, _item, _parent, frozen, _receipts, _request, _store, assertion_data):
        assertion_data.update(pending=False, name=_item.objectName())
        calls.append(frozen)
        valid_name[0] = False
        dimension[0] = 1000.0  # Simulate a diagnostic hint/ensure that repairs the live bound.
        if probe_failure:
            raise RuntimeError("Synthetic diagnostic read failure")

    namespace = {
        "QPointF": QPointF,
        "window": object(),
        "store": object(),
        "diagnostic_receipts": [],
        "diagnostic_request": {},
        "inspect_bad_bound": probe,
        "profile": "pi",
        "scope": "SWITCH",
        "size": "small",
        "row_index": 6,
    }
    exec(compile(ast.Module(body=[definition], type_ignores=[]), "<frozen bound control>", "exec"), namespace)
    with pytest.raises(AssertionError) as caught:
        namespace["inside"](item, parent)
    assert calls == [(686.0, 6.0, 746.0, 70.0, 692.0, 76.0)]
    assert caught.value.args[0][-2:] == (692.0, 76.0)
    assert caught.value.args[0][4] == "operationsRosterAction"
    assert caught.value.args[0][5] == QPointF(746.0, 70.0)
    assert dimension[0] == 1000.0
    with pytest.raises(RuntimeError, match="retired this wrapper"):
        item.objectName()


def test_accepted_receipts_copy_primitives_without_retaining_or_reusing_mutable_requests():
    receipts, request = [], {"row_index": 6, "call": 17}
    observed = diagnostic.observed_wait(wait_for_native_layout, receipts, request)
    accept = observed.__globals__["_diagnostic_accept"]
    payload = {"request": dict(request), "geometry": [(100, 1.0, 2.0)], "frames": 2}
    accept(payload)
    request["row_index"] = 7
    payload["request"]["call"] = 18
    payload["geometry"].append((200, 3.0, 4.0))
    assert receipts == [{"request": {"row_index": 6, "call": 17}, "geometry": [[100, 1.0, 2.0]], "frames": 2}]
    with pytest.raises(TypeError):
        accept({"unexpected_object": object()})
    assert len(receipts) == 1


def test_parent_watchdog_preserves_partial_bad_state_and_native_stack(monkeypatch):
    import subprocess

    from tests.ui import test_qt_roster_badges as badge

    def expired(*_args, **_kwargs):
        raise subprocess.TimeoutExpired("diagnostic child", 180, output=b"frozen bad state", stderr=b"native stack")

    monkeypatch.setattr(badge.subprocess, "run", expired)
    with pytest.raises(pytest.fail.Exception) as caught:
        badge.test_stacked_badges_and_wrapped_large_operations_preserve_other_roster_marquees()
    message = str(caught.value)
    assert "watchdog expired after 180s" in message
    assert "frozen bad state" in message and "native stack" in message


def test_entire_healthy_inside_probe_retains_original_framework_call_sequence():
    def calls_for(source):
        calls = []
        parent = SimpleNamespace()
        parent.width = lambda: calls.append("parent width") or 692.0
        parent.height = lambda: calls.append("parent height") or 76.0
        item = SimpleNamespace()
        item.width = lambda: calls.append("item width") or 60.0
        item.height = lambda: calls.append("item height") or 64.0

        def mapped(_parent, point):
            calls.append("map")
            return QPointF(626 + point.x(), 6 + point.y())

        def forbidden_name():
            raise AssertionError("Healthy inside must not read lazy assertion names")

        item.mapToItem = mapped
        item.objectName = forbidden_name
        namespace = {
            "QPointF": QPointF,
            "window": object(),
            "store": object(),
            "diagnostic_receipts": [],
            "diagnostic_request": {},
            "inspect_bad_bound": diagnostic.inspect_bad_bound,
        }
        definition = next(
            node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.FunctionDef) and node.name == "inside"
        )
        exec(compile(ast.Module(body=[definition], type_ignores=[]), "<healthy call sequence>", "exec"), namespace)
        namespace["inside"](item, parent)
        return calls

    original = calls_for(ORIGINAL_BADGE_CHILD)
    assert original == ["map", "item width", "item height", "map", "parent width", "parent height"]
    assert calls_for(BADGE_CHILD) == original


@pytest.mark.parametrize("failure_stage", ["pending", "name", "metadata"])
def test_bad_name_receipt_precedes_hint_errors_and_retains_a_plain_fallback(monkeypatch, failure_stage):
    import shiboken6

    from tests.ui import native_polish_support

    events = []
    data = {"name": "<unavailable-item-name>", "pending": None}

    def pending(_window):
        events.append("pending")
        if failure_stage == "pending":
            raise RuntimeError("No pending receipt")
        return False

    def name():
        events.append("name")
        if failure_stage == "name":
            raise RuntimeError("Name wrapper retired")
        return "operationsRosterAction"

    monkeypatch.setattr(native_polish_support, "polish_pending", pending)
    monkeypatch.setattr(shiboken6, "getCppPointer", lambda obj: (id(obj),))
    item = SimpleNamespace(objectName=name)
    expected = RuntimeError if failure_stage == "pending" else AttributeError
    with pytest.raises(expected):
        diagnostic.inspect_bad_bound(object(), item, object(), (686, 6, 746, 70, 692, 76), [], {}, object(), data)
    assert events == (["pending"] if failure_stage == "pending" else ["pending", "name"])
    assert data["name"] == ("operationsRosterAction" if failure_stage == "metadata" else "<unavailable-item-name>")
    assert data["pending"] is (None if failure_stage == "pending" else False)
