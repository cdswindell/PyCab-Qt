#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Actual navigation helpers acknowledge current data, display, then one input."""

import ast
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from tests.ui.test_qt_deck_accessory_navigation import ACCESSORY_NAVIGATION_CHILD


def actual(name, namespace):
    matches = [
        node
        for node in ast.walk(ast.parse(ACCESSORY_NAVIGATION_CHILD))
        if isinstance(node, ast.FunctionDef) and node.name == name
    ]
    assert len(matches) == 1
    exec(compile(ast.Module(body=matches, type_ignores=[]), "<actual accessory navigation>", "exec"), namespace)
    return namespace[name]


# Keep the exact Qt property/lookup spelling at this mocked graphics seam.
# noinspection PyPep8Naming
class Item:
    def __init__(self, **properties):
        self.properties, self.named, self.children = properties, {}, []

    def property(self, name):
        return self.properties.get(name)

    def findChild(self, _kind, name):
        return self.named.get(name)

    def findChildren(self, _kind):
        return self.children

    def metaObject(self):
        return SimpleNamespace(className=lambda: self.properties.get("metaClass", "Item"))


def context():
    key, row = "current:7", {"key": "current:7", "kind": "TMCC", "tmccId": 7}
    controller = SimpleNamespace(operatingView=Mock(return_value=row))
    workspace = Item(
        activeScope="ACCESSORY", activeAccessoryKey=key, accessoryOperatingVisible=True, stateInfoVisible=False
    )
    view, roster, back = Item(controller=controller, accessory=dict(row)), Item(controller=controller), Item()
    view.named["accessoryBackButton"] = back
    values = {"window.controllerRoster": roster, "accessoryOperatingView": view}
    pane = SimpleNamespace(
        workspace=workspace,
        input_state={"scope": "ACCESSORY"},
        evaluate=lambda source: values[source],
        controllers={},
        _input=SimpleNamespace(call=Mock()),
    )
    namespace = {"QObject": object, "plain": lambda value: value, "observed_graph": [], "patch": patch}
    current = actual("navigation_items", namespace)
    return SimpleNamespace(
        key=key,
        row=row,
        pane=pane,
        workspace=workspace,
        view=view,
        roster=roster,
        back=back,
        controller=controller,
        values=values,
        namespace=namespace,
        current=current,
    )


@pytest.mark.parametrize(
    "case",
    [
        "current",
        "wrong-pane",
        "wrong-scope",
        "wrong-controller",
        "missing-view",
        "stale-binding",
        "wrong-key",
        "hidden",
    ],
)
def test_actual_navigation_requires_current_origin_and_complete_bound_content(case: str):
    c = context()
    if case == "wrong-pane":
        c.pane.workspace = Item()
    elif case == "wrong-scope":
        c.pane.input_state["scope"] = "ENGINE"
    elif case == "wrong-controller":
        c.roster.properties["controller"] = object()
    elif case == "missing-view":
        c.values["accessoryOperatingView"] = None
    elif case == "stale-binding":
        c.view.properties["accessory"] = dict(c.row, tmccId=99)
    elif case == "wrong-key":
        c.workspace.properties["activeAccessoryKey"] = "prior"
    elif case == "hidden":
        c.workspace.properties["accessoryOperatingVisible"] = False
    result = c.current(c.pane, c.workspace, c.controller, "operating", c.key)
    assert result == ([c.workspace, c.view, c.back] if case == "current" else None)


def test_actual_display_call_holds_bound_model_then_paints_before_return():
    c, ledger, window = context(), [], object()
    c.view.properties["accessory"] = {}

    def display(owner, resolve):
        assert owner is window
        ledger.append("request-display")
        assert resolve() is None
        ledger.append("release-current-model")
        c.view.properties["accessory"] = dict(c.row)
        result = resolve()
        assert result == [c.workspace, c.view, c.back]
        ledger.append("current-items")
        ledger.append("paint")
        return tuple(result)

    c.namespace.update(window=window, display_navigation=display)
    observe = actual("observe_navigation", c.namespace)
    assert observe(c.pane, c.workspace, c.controller, "operating", c.key) == (c.workspace, c.view, c.back)
    assert ledger == ["request-display", "release-current-model", "current-items", "paint"]


def test_retired_graph_cannot_acknowledge_replacement_during_paint():
    c = context()

    def display(_window, resolve):
        result = resolve()
        c.pane.workspace = Item()
        return tuple(result)

    c.namespace.update(window=object(), display_navigation=display)
    observe = actual("observe_navigation", c.namespace)
    with pytest.raises(AssertionError, match="current originating graph"):
        observe(c.pane, c.workspace, c.controller, "operating", c.key)


@pytest.mark.parametrize("phase", ["closed", "opened-only", "captured"])
def test_options_display_requires_owned_open_and_scope_capture(phase: str):
    c = context()
    content, close = Item(), Item()
    scope = Item(geometryActive=phase == "captured", metaClass="PanePopupScopeMock")
    panel = Item(opened=phase != "closed", contentItem=content)
    panel.children = [scope]
    panel.named["accessoryOptionsCloseButton"] = close
    c.roster.named["accessoryOptionsPanel"] = panel
    assert c.current(c.pane, c.workspace, c.controller, "options", c.key) == (
        [c.workspace, content, close] if phase == "captured" else None
    )


@pytest.mark.parametrize("case", ["current", "no-op", "foreign-pane", "wrong-method", "duplicate"])
def test_one_original_input_requires_its_fresh_originating_named_return(case: str):
    c, ledger = context(), []
    c.pane._input.call = lambda method, *arguments: ledger.append((method, arguments))
    invoke = actual("invoke_navigation", c.namespace)
    foreign = SimpleNamespace(_input=SimpleNamespace(call=Mock()))

    def issue():
        ledger.append("input")
        if case == "foreign-pane":
            foreign._input.call("toggleRosterOptions")
        elif case != "no-op":
            c.pane._input.call("wrong" if case == "wrong-method" else "toggleRosterOptions")
            if case == "duplicate":
                c.pane._input.call("toggleRosterOptions")

    if case == "current":
        assert invoke(c.pane, issue, "toggleRosterOptions") == [("toggleRosterOptions", ())]
        assert ledger == ["input", ("toggleRosterOptions", ())]
    else:
        with pytest.raises(AssertionError, match="single original navigation input"):
            invoke(c.pane, issue, "toggleRosterOptions")


def test_input_error_restores_graphics_collaborator_and_keeps_cancellation():
    c = context()
    original = c.pane._input.call
    primary = KeyboardInterrupt("original input cancellation")
    invoke = actual("invoke_navigation", c.namespace)

    def issue():
        raise primary

    with pytest.raises(KeyboardInterrupt) as caught:
        invoke(c.pane, issue, "toggleRosterOptions")
    assert caught.value is primary and c.pane._input.call is original


@pytest.mark.parametrize(
    "case", ["current", "unpublished", "wrong-address", "wrong-record", "wrong-owner", "stale-binding"]
)
def test_info_requires_current_live_publication_and_its_actual_view_binding(case: str):
    from pytrain.protocol.constants import CommandScope

    c, record = context(), object()
    model = {"identity": [{"key": "name", "value": "current"}]}
    info = SimpleNamespace(_scope=CommandScope.ACC, _id=7, _record_state=record, model=model)
    current = Item(controller=info, record=model)
    c.pane.controllers["stateInfoController"] = info
    c.values["window.controllerInfo"] = current
    c.workspace.properties.update(stateInfoVisible=True, stateInfoFromTab=True)
    c.namespace.update(CommandScope=CommandScope, store=SimpleNamespace(get_state=lambda *_args, **_kwargs: record))
    if case == "unpublished":
        info._record_state = None
    elif case == "wrong-address":
        info._id = 8
    elif case == "wrong-record":
        info._record_state = object()
    elif case == "wrong-owner":
        current.properties["controller"] = object()
    elif case == "stale-binding":
        current.properties["record"] = {"identity": []}
    assert c.current(c.pane, c.workspace, c.controller, "info", c.key) == (
        [c.workspace, c.view, current] if case == "current" else None
    )


def test_observation_retains_only_the_current_wrapper_graph_without_accepting_old_owner():
    c = context()
    for _ in range(8):
        assert c.current(c.pane, c.workspace, c.controller, "operating", c.key)
        assert len(c.namespace["observed_graph"]) == 4
    prior = c.values["window.controllerRoster"]
    c.values["window.controllerRoster"] = Item(controller=object())
    assert c.current(c.pane, c.workspace, c.controller, "operating", c.key) is None
    assert prior is c.roster  # Retention cannot substitute for the newly resolved owner.


@pytest.mark.parametrize(
    "options,info,name,button,method,phase",
    [
        (False, False, "scope_catalog", 7, "toggleRosterOptions", "options"),
        (True, False, "scope_catalog", 7, "toggleRosterOptions", "operating"),
        (True, False, "bell", 1, "accessoryBack", "operating"),
        (True, False, "reset", 2, "closePopup", "operating"),
        (True, True, "bell", 1, "accessoryBack", "info"),
        (False, False, "bell", 1, "accessoryBack", "roster"),
    ],
)
def test_actual_press_orders_one_native_pair_named_return_then_originating_display(
    options: bool, info: bool, name: str, button: int, method: str, phase: str
):
    c, ledger = context(), []
    c.pane.input_state["blocked"] = options
    previous = {"key": c.key, "info": info}
    c.values.update({"accessoryCatalog.optionsOpen": options, "window.controllerAccessoryOptionsReturn": previous})
    c.pane.controllers["accessoryCatalogController"] = c.controller

    def called(actual_method, *arguments):
        ledger.append(("named-return", actual_method, arguments))

    c.pane._input.call = called

    def handle(action):
        ledger.append(("native-edge", action.phase))
        if action.phase == "pressed":
            c.pane._input.call(method)

    def displayed(origin, workspace, controller, actual_phase, key):
        assert origin is c.pane and workspace is c.workspace and controller is c.controller
        assert actual_phase == phase and key == c.key
        ledger.append(("display", phase))

    c.namespace.update(
        deck=SimpleNamespace(left=c.pane, right=object(), focusedPane="left", _router=SimpleNamespace(handle=handle)),
        DeckAction=lambda _name, _target, _value, edge, _button: SimpleNamespace(phase=edge),
        observe_navigation=displayed,
    )
    actual("invoke_navigation", c.namespace)
    press = actual("press", c.namespace)
    press(name, button)
    assert ledger == [
        ("native-edge", "pressed"),
        ("named-return", method, ()),
        ("native-edge", "released"),
        ("display", phase),
    ]


@pytest.mark.parametrize("side", ["left", "right"])
@pytest.mark.parametrize(
    "name,button,expected",
    [("scope_catalog", 7, "toggleRosterOptions"), ("bell", 1, "accessoryBack"), ("reset", 2, "closePopup")],
)
def test_actual_qt_router_and_pane_keep_modal_accessory_named_dispatch(
    side: str, name: str, button: int, expected: str
):
    from contextlib import nullcontext
    from functools import partial
    from pytrain_ui.controls.steam_deck_input import ControlProfile, DeckAction
    from pytrain_ui.qt.deck import QtDeckInputRouter, QtDeckPane

    ledger, panes = [], {}

    def display(display_origin, method, *arguments):
        ledger.append((display_origin, method, arguments))
        return True

    for origin in ("left", "right"):
        cab = SimpleNamespace(_state_port=None, _target_generation=0, _controller_throttle_generation=0)
        pane = QtDeckPane({"cabController": cab})
        pane._input = SimpleNamespace(
            state={"scope": "ACCESSORY", "blocked": True},
            call=partial(display, origin),
            operation=nullcontext,
            workspace=None,
        )
        pane.on_engine_command = Mock()
        panes[origin] = pane
    router = QtDeckInputRouter(
        ControlProfile.load(),
        left=lambda: panes["left"],
        right=lambda: panes["right"],
        focused=lambda: panes[side],
        global_actions={},
    )
    router.handle(DeckAction(name, "focused", 1.0, "pressed", button))
    router.handle(DeckAction(name, "focused", 0.0, "released", button))
    assert ledger == [(side, expected, ())]
    for pane in panes.values():
        pane.on_engine_command.assert_not_called()
