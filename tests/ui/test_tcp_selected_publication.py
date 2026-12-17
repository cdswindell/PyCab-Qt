#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Source-bound publication controls; native transport/rendering stays separate."""

from __future__ import annotations

import ast
import inspect
from types import SimpleNamespace
from subprocess import CompletedProcess
from unittest.mock import Mock

from PySide6.QtCore import QObject, Signal
import pytest

from pytrain.protocol.constants import CommandScope
from pytrain_ui.contracts import EngineViewState
from pytrain_ui.qt.cab_controller import CabController
from pytrain_ui.qt.cab_snapshot import CabFrame, CachedCabStateAdapter
from tests.ui.test_qt_deck import FOCUSED_TCP_RUN, TCP_FEEDBACK_CHILD, close_tcp_fixture, focused_tcp_source


class PublishedCache(QObject):
    changed = Signal()

    def __init__(self, initial_frame):
        super().__init__()
        self.frame = initial_frame
        self.requests = []

    def get(self, scope, address):
        self.requests.append((scope, address))
        return self.frame


def selected_assertion():
    tree = ast.parse(TCP_FEEDBACK_CHILD)
    matches: list[ast.stmt] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Assert)
            and isinstance(node.msg, ast.Constant)
            and node.msg.value == "Published Reset feedback must reach the selected cab"
        ):
            matches.append(node)
    assert len(matches) == 1
    return compile(
        ast.fix_missing_locations(ast.Module(body=matches, type_ignores=[])),
        "<original selected-publication assertion>",
        "exec",
    )


def frame(speed, live):
    return CabFrame(SimpleNamespace(speed=speed), EngineViewState("ENGINE", 1, speed=speed), live)


def publication_case():
    live = object()
    original = frame(7, live)
    published = frame(0, live)
    cache = PublishedCache(original)
    ledger = []
    port = CachedCabStateAdapter(original)
    cab = SimpleNamespace(
        _closed=False,
        _pending_target=None,
        _cab_cache=cache,
        _state_port=port,
        _target_generation=4,
        scope="ENGINE",
        tmccId=1,
        _reload_roster=lambda: ledger.append("roster"),
        _on_state=lambda generation, view: ledger.append((generation, view)),
    )

    # Execute the actual production consumer, not a copied model setter.
    # The control intentionally executes the actual private consumer seam.
    # noinspection PyProtectedMember
    def apply():
        CabController._apply_cab_cache(cab)

    cache.changed.connect(apply)
    return cab, cache, original, published, live, ledger, apply


# The selected adapter is the exact original native assertion subject.
# noinspection PyProtectedMember
def assert_selected(cab, original, live, publications):
    exec(
        selected_assertion(),
        {
            "selected_frame": cab._state_port.frame,
            "initial_frame": original,
            "live_state": live,
            "publications": publications,
        },
    )


def test_actual_apply_after_publication_is_required_for_original_assertion():
    cab, cache, original, published, live, ledger, apply = publication_case()
    cache.changed.disconnect(apply)
    cache.frame = published
    cache.changed.emit()
    assert cab._state_port.frame is original
    assert ledger == []
    with pytest.raises(AssertionError, match="Published Reset feedback"):
        assert_selected(cab, original, live, [published])
    cache.changed.connect(apply)
    cache.changed.emit()
    assert cache.requests == [(CommandScope.ENGINE, 1)]
    assert ledger == ["roster", (4, published.view)]
    assert cab._state_port.frame is published
    assert_selected(cab, original, live, [published])


@pytest.mark.parametrize("invalid", ["original", "wrong-live", "wrong-speed", "unpublished"])
def test_original_assertion_rejects_stale_or_unattributed_selected_frame(invalid):
    cab, cache, original, published, live, _, _ = publication_case()
    candidate = {
        "original": original,
        "wrong-live": frame(0, object()),
        "wrong-speed": frame(7, live),
        "unpublished": frame(0, live),
    }[invalid]
    cache.frame = candidate
    cache.changed.emit()
    with pytest.raises(AssertionError, match="Published Reset feedback"):
        assert_selected(
            cab, original, live, [candidate] if invalid in ("wrong-live", "wrong-speed", "original") else [published]
        )


def test_later_equal_republication_accepts_actual_earlier_selected_receipt():
    cab, cache, original, published, live, _, apply = publication_case()
    cache.frame = published
    cache.changed.emit()
    cache.changed.disconnect(apply)
    equal_later = frame(0, live)
    assert equal_later == published and equal_later is not published
    cache.frame = equal_later
    cache.changed.emit()
    assert cab._state_port.frame is published
    assert_selected(cab, original, live, [published, equal_later])


def test_closed_consumer_cannot_acknowledge_publication():
    cab, cache, original, published, live, ledger, _ = publication_case()
    cab._closed = True
    cache.frame = published
    cache.changed.emit()
    assert ledger == [] and cache.requests == []
    with pytest.raises(AssertionError, match="Published Reset feedback"):
        assert_selected(cab, original, live, [published])


# Qt framework API names in the extracted input AST remain unchanged.
# noinspection SpellCheckingInspection
def test_focused_body_keeps_all_original_assertions_and_native_gestures():
    original = ast.parse(TCP_FEEDBACK_CHILD)
    focused = ast.parse(focused_tcp_source())

    def checks(tree):
        return next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "checks")

    def assertions(tree):
        return [ast.dump(node) for node in ast.walk(checks(tree)) if isinstance(node, ast.Assert)]

    # Preserve the actual Qt input API name in this source-bound scan.
    # noinspection SpellCheckingInspection
    def inputs(tree):
        return [
            ast.dump(node)
            for node in ast.walk(checks(tree))
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and (
                isinstance(node.func.value, ast.Name)
                and node.func.value.id == "QTest"
                or node.func.attr in ("commit", "press", "release")
            )
        ]

    assert assertions(focused) == assertions(original)
    assert inputs(focused) == inputs(original)
    # Only owner acquisition and initial full-workspace navigation differ.
    assert "configure_qml_memory()" in focused_tcp_source()
    assert focused_tcp_source().index("configure_qml_memory()") < focused_tcp_source().index(
        "from PySide6.QtQml import QQmlApplicationEngine"
    )


@pytest.mark.parametrize("primary", [AssertionError("body"), KeyboardInterrupt(), SystemExit(3), None])
def test_fixture_cleanup_attempts_all_and_preserves_primary(primary):
    later = Mock()
    first = ValueError("close")

    def cleanup():
        close_tcp_fixture((Mock(side_effect=first), later))

    if primary is None:
        with pytest.raises(ValueError) as caught:
            cleanup()
        assert caught.value is first
    else:
        with pytest.raises(type(primary)) as caught:
            try:
                Mock(side_effect=primary)()
            finally:
                cleanup()
        assert caught.value is primary
    later.assert_called_once_with()


def test_fixture_cleanup_cancellation_wins_over_earlier_ordinary_error():
    cancellation = KeyboardInterrupt()
    later = Mock()
    with pytest.raises(KeyboardInterrupt) as caught:
        close_tcp_fixture((Mock(side_effect=ValueError("first")), Mock(side_effect=cancellation), later))
    assert caught.value is cancellation
    later.assert_called_once_with()


@pytest.mark.parametrize("fault", [KeyboardInterrupt(), ValueError("note")])
def test_cleanup_reporting_fault_never_replaces_original(fault):
    class Original(AssertionError):
        def add_note(self, note):
            raise fault

    original = Original("body")
    with pytest.raises(Original) as caught:
        try:
            Mock(side_effect=original)()
        finally:
            close_tcp_fixture((Mock(side_effect=ValueError("cleanup")),))
    assert caught.value is original


@pytest.mark.parametrize("failed", ["sender", "cab", "bridge", "selection", "info", "engine"])
def test_partial_construction_retires_every_previously_created_owner(failed):
    tree = ast.parse(FOCUSED_TCP_RUN)
    body = next(node for node in tree.body if isinstance(node, ast.With)).body
    guarded = next(node for node in body if isinstance(node, ast.Try))
    actual = compile(
        ast.fix_missing_locations(ast.Module(body=[guarded], type_ignores=[])),
        "<actual focused constructor/finally>",
        "exec",
    )
    closes = []
    error = ValueError("construction")

    def construct(name):
        if name == failed:
            raise error
        return SimpleNamespace(
            close=lambda: closes.append(name),
            shutdown=lambda: closes.append(name),
            submit=Mock(),
            cancel_throttle=Mock(),
            throttle_pending=Mock(),
            applyStateChanges=Mock(),
            applyTrainStateChanges=Mock(),
            changesReady=SimpleNamespace(connect=Mock()),
        )

    owned = {
        "server shutdown": lambda: closes.append("server shutdown"),
        "server close": lambda: closes.append("server close"),
    }
    constructors = {
        "QueuedCommandSender": "sender",
        "CabController": "cab",
        "QtStateChangeBridge": "bridge",
        "SelectedEngineController": "selection",
        "StateInfoController": "info",
        "QQmlApplicationEngine": "engine",
    }
    namespace: dict[str, object] = {
        key: Mock(side_effect=lambda *args, _name=value, **kwargs: construct(_name))
        for key, value in constructors.items()
    }
    namespace.update(owned=owned, app=object(), CommandScope=CommandScope, close_tcp_fixture=close_tcp_fixture)
    with pytest.raises(ValueError) as caught:
        exec(actual, namespace)
    assert caught.value is error
    created = list(constructors.values())[: list(constructors.values()).index(failed)]
    expected = [name for name in ("bridge", "engine", "info", "selection", "cab", "sender") if name in created]
    assert closes == expected + ["server shutdown", "server close"]


@pytest.mark.parametrize("cleanup_complete", [False, True])
def test_actual_negative_parent_requires_successful_cleanup_receipt(cleanup_complete):
    from tests.ui import test_qt_deck

    tree = ast.parse(inspect.getsource(test_qt_deck.test_tcp_receipt_cannot_acknowledge_a_held_selected_presentation))
    parent = next(node for node in tree.body if isinstance(node, ast.FunctionDef))
    parent.decorator_list = []
    output = "TCP_RESET_PUBLICATION deck pane_speed 7\n"
    if cleanup_complete:
        output += "TCP_FOCUSED_CLEANUP_COMPLETE\n"
    result = CompletedProcess([], 1, output, "AssertionError: Published Reset feedback must reach the selected cab")
    runner = Mock(return_value=result)
    namespace = {"run_native_program": runner, "focused_tcp_source": lambda: "original focused source"}
    exec(
        compile(
            ast.fix_missing_locations(ast.Module(body=[parent], type_ignores=[])), "<actual negative parent>", "exec"
        ),
        namespace,
    )
    invoke = namespace[parent.name]
    if cleanup_complete:
        invoke()
    else:
        # The old four assertions all pass on this exact CP; the new oracle must reject it.
        with pytest.raises(AssertionError):
            invoke()
    runner.assert_called_once_with("original focused source", arguments=("deck", "hold-publication"), timeout=20)


@pytest.mark.parametrize("failure", [ValueError("close"), KeyboardInterrupt()])
def test_actual_cleanup_failure_cannot_emit_completion_marker(failure):
    tree = ast.parse(FOCUSED_TCP_RUN)
    guarded = next(
        node
        for node in next(node for node in tree.body if isinstance(node, ast.With)).body
        if isinstance(node, ast.Try)
    )
    marker = next(
        node
        for node in tree.body
        if isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
        and node.value.func.id == "print"
    )
    source = ast.fix_missing_locations(ast.Module(body=[*guarded.finalbody, marker], type_ignores=[]))
    report = Mock()
    namespace = {
        "owned": {"sender": Mock(side_effect=failure)},
        "close_tcp_fixture": close_tcp_fixture,
        "print": report,
    }
    with pytest.raises(type(failure)) as caught:
        exec(compile(source, "<actual cleanup and following marker>", "exec"), namespace)
    assert caught.value is failure
    report.assert_not_called()
