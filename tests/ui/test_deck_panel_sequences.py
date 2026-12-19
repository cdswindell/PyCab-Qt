#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Exact native helpers separate current controller/view, input and display phases."""

import ast
from types import SimpleNamespace
from typing import Any, Literal

# Test dependencies are declared separately in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest

from tests.ui.test_qt_deck import ADMIN_SCROLL_CHILD, PANEL_CHILD


def actual(source: str, name: str, namespace: dict[str, Any]) -> Any:
    matches = [node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.FunctionDef) and node.name == name]
    assert len(matches) == 1
    function = matches[0]
    assert isinstance(function, ast.FunctionDef)
    exec(compile(ast.Module(body=[function], type_ignores=[]), "actual modal/scroll fixture helper", "exec"), namespace)
    return namespace[name]


class Receipt:
    def __init__(self):
        self.callbacks = []
        self.stale = False
        self.disconnect_result = None

    def connect(self, callback):
        self.callbacks.append(callback)
        if self.stale:
            callback()

    def disconnect(self, callback):
        self.callbacks.remove(callback)
        return self.disconnect_result

    def emit(self):
        for callback in tuple(self.callbacks):
            callback()


# Exact Qt public method/property names are used by the extracted fixture.
# noinspection PyPep8Naming
class Item:
    def __init__(self, *, visible=True, **properties):
        self.visible, self.properties, self.named = visible, properties, {}
        self.contentYChanged = Receipt()

    def property(self, name):
        return self.visible if name == "visible" else self.properties.get(name)

    def setProperty(self, name, value):
        old = self.properties.get(name)
        self.properties[name] = value
        if name == "contentY" and old != value:
            self.contentYChanged.emit()

    def findChild(self, _kind, name):
        return self.named.get(name)

    def isVisible(self):
        return self.visible

    def height(self):
        return self.properties.get("height", 100)


def admin_context():
    workspace = Item(manageVisible=True)
    flick = Item(contentY=0, contentHeight=500, height=100, originY=0, moving=False, dragging=False, flicking=False)
    expected_network = SimpleNamespace(as_map=lambda: {"address": "192.0.2.10"})
    network = SimpleNamespace(_generation=4)
    controller = SimpleNamespace(network=network, versionSummary="current version")
    panel, scroll, hint, bar, close = (
        Item(admin=controller, revision=2),
        Item(contentItem=flick, contentHeight=500, availableHeight=100),
        Item(text="▲ More above"),
        Item(),
        Item(),
    )
    body, update, version, network_card = (
        Item(implicitHeight=500),
        Item(text="current update"),
        Item(text=controller.versionSummary),
        Item(reading=expected_network.as_map()),
    )
    workspace.named = dict(
        managePyTrainPanel=panel,
        managePyTrainScroll=scroll,
        managePyTrainScrollHint=hint,
        managePyTrainScrollBar=bar,
        managePyTrainCloseButton=close,
        managePyTrainBody=body,
        managePyCabUpdateStatus=update,
        managePyTrainVersion=version,
        networkCard=network_card,
    )
    pane = SimpleNamespace(workspace=workspace, input_state={"manageScroll": True})
    namespace = dict(
        QObject=object,
        window=object(),
        ADMIN_READING=("fixture",),
        ADMIN_UPDATE="current update",
        ADMIN_NETWORK=expected_network,
        admin_publications={id(controller): {"status": ("fixture",), "update": "current update"}},
        network_publications={id(network): (4, expected_network.as_map())},
    )
    for name in (
        "admin_graph",
        "admin_map",
        "current_admin_publication",
        "admin_extent",
        "admin_layout_items",
        "position_admin",
        "observe_admin_drag",
    ):
        actual(ADMIN_SCROLL_CHILD, name, namespace)
    return SimpleNamespace(
        namespace=namespace,
        pane=pane,
        workspace=workspace,
        controller=controller,
        flick=flick,
        panel=panel,
        hint=hint,
        bar=bar,
        scroll=scroll,
        body=body,
        network=network,
        update=update,
        network_card=network_card,
    )


@pytest.mark.parametrize("case", ["current", "wrong-workspace", "closed", "unpublished", "controller", "missing"])
def test_actual_admin_graph_requires_own_published_controller_view(case):
    c = admin_context()
    if case == "wrong-workspace":
        c.pane.workspace = Item()
    elif case == "closed":
        c.workspace.properties["manageVisible"] = False
    elif case == "unpublished":
        c.pane.input_state["manageScroll"] = False
    elif case == "controller":
        c.panel.properties["admin"] = object()
    elif case == "missing":
        c.workspace.named.pop("managePyTrainScroll")
    graph = c.namespace["admin_graph"](c.pane, c.workspace, c.controller)
    assert (graph is not None) == (case == "current")


def test_hidden_optional_scrollbar_is_not_waited_into_visibility():
    c = admin_context()
    c.hint.visible = c.bar.visible = False
    measured = c.namespace["admin_layout_items"](c.pane, c.workspace, c.controller)
    assert c.flick in measured and c.hint not in measured and c.bar not in measured


@pytest.mark.parametrize("mode", ["current", "held-motion", "no-movement", "stale", "replacement", "cleanup-false"])
def test_actual_drag_requires_new_movement_then_idle_then_display(mode):
    c = admin_context()
    ledger = []
    if mode == "stale":
        c.flick.contentYChanged.stale = True
    if mode == "cleanup-false":
        c.flick.contentYChanged.disconnect_result = False

    def gesture():
        ledger.append("original-drag")
        if mode not in {"no-movement", "stale"}:
            c.flick.setProperty("contentY", 1)  # Bad desired displacement is still a complete movement.
        c.flick.properties["moving"] = mode == "held-motion"

    def wait(predicate, message):
        ledger.append("idle-receipt")
        if mode == "held-motion":
            assert not predicate()
            ledger.append("motion-ended")
            c.flick.properties["moving"] = False
        assert predicate(), message

    def display(window, resolver):
        assert window is c.namespace["window"]
        ledger.append("display")
        assert c.flick in resolver()
        if mode == "replacement":
            c.workspace.named["managePyTrainScroll"].properties["contentItem"] = Item()
        return tuple(resolver())

    c.namespace.update(wait_until=wait, observe_admin_layout=display)

    def invoke():
        return c.namespace["observe_admin_drag"](c.pane, c.workspace, c.controller, c.flick, gesture)

    if mode in {"no-movement", "stale", "replacement", "cleanup-false"}:
        with pytest.raises(AssertionError):
            invoke()
    else:
        invoke()
        assert ledger[-1] == "display"
        assertion = next(
            node
            for node in ast.walk(ast.parse(ADMIN_SCROLL_CHILD))
            if isinstance(node, ast.Assert) and ast.unparse(node.test) == "flick.property('contentY') > 20"
        )
        with pytest.raises(AssertionError):
            assert isinstance(assertion, ast.Assert)
            exec(
                compile(ast.Module(body=[assertion], type_ignores=[]), "original drag displacement", "exec"),
                dict(flick=c.flick, target="left", use_touch=False, start_on_button=True),
            )
    assert not c.flick.contentYChanged.callbacks


@pytest.mark.parametrize("value", [0, 30])
def test_actual_programmatic_scroll_admits_current_value_or_its_actual_change(value):
    c = admin_context()
    ledger = []
    c.namespace["wait_until"] = lambda predicate, _message: ledger.append(bool(predicate()))
    c.namespace["observe_admin_layout"] = lambda window, resolver: ledger.append(tuple(resolver()))
    c.namespace["position_admin"](c.pane, c.workspace, c.controller, c.flick, value)
    assert ledger[0] is True
    assert c.flick.property("contentY") == value
    assert not c.flick.contentYChanged.callbacks


def test_drag_cancellation_remains_primary_even_if_disconnect_fails():
    c = admin_context()
    primary = KeyboardInterrupt("original native cancellation")
    c.flick.contentYChanged.disconnect_result = False

    def gesture():
        raise primary

    with pytest.raises(KeyboardInterrupt) as caught:
        c.namespace["observe_admin_drag"](c.pane, c.workspace, c.controller, c.flick, gesture)
    assert caught.value is primary
    assert primary.__notes__ == ["Admin drag cleanup failed: AssertionError"]
    assert not c.flick.contentYChanged.callbacks


def routed_context(mode: str, side: str):
    from functools import partial
    from contextlib import nullcontext
    from unittest.mock import Mock
    from pytrain_ui.controls.steam_deck_input import ControlProfile
    from pytrain_ui.qt.deck import QtDeckPane, QtDeckInputRouter
    from pytrain_ui.qt.cab_commands import QueuedCabCommands

    ledger, panes, admissions = [], {}, {}
    for name in ("left", "right"):
        state = {
            "scope": "ROUTE" if mode in {"routePicker", "routeBuilder"} else "ENGINE",
            "catalog": False,
            "blocked": True,
            "chooser": mode == "chooser",
            "lcs": mode == "lcs",
            "routePicker": mode == "routePicker",
            "routeBuilder": mode == "routeBuilder",
        }
        admitted = Mock()
        cab = SimpleNamespace(
            _state_port=None,
            _target_generation=1,
            _controller_throttle_generation=0,
            request_sender=admitted,
            _command_port=QueuedCabCommands(SimpleNamespace(), admitted),
            setControllerTargetSpeed=Mock(),
            previewRelativeControllerThrottle=Mock(),
            previewControllerThrottle=Mock(),
            cancelControllerThrottle=Mock(),
            _controller_throttle_engaged=False,
            relativePointerThrottleActive=False,
        )
        pane = QtDeckPane({"cabController": cab})

        def display(owner, method, *arguments):
            ledger.append((owner, method, arguments))
            return method != "accessoryBack"

        pane._input = SimpleNamespace(
            state=state, workspace=object(), operation=nullcontext, call=partial(display, name)
        )
        panes[name], admissions[name] = pane, admitted
    profile = ControlProfile.load()
    router = QtDeckInputRouter(
        profile,
        left=lambda: panes["left"],
        right=lambda: panes["right"],
        focused=lambda: panes[side],
        global_actions={},
    )
    return SimpleNamespace(ledger=ledger, panes=panes, admissions=admissions, router=router, profile=profile)


# Directional pad action names are exact router protocol keys.
# noinspection SpellCheckingInspection
@pytest.mark.parametrize("side", ["left", "right"])
@pytest.mark.parametrize(
    "mode,commands,expected",
    [
        (
            "chooser",
            [("dpad_down", None), ("sequence_control", 0), ("dpad_left", None)],
            [("moveChooser", (1,)), ("selectChooser", ()), ("cancelChooser", ())],
        ),
        (
            "lcs",
            [("dpad_down", None), ("dpad_right", None), ("dpad_left", None), ("sequence_control", 0), ("bell", 1)],
            [
                ("moveLcs", (1,)),
                ("markLcs", ()),
                ("revertLcs", ()),
                ("advanceLcs", ()),
                ("accessoryBack", ()),
                ("backLcs", ()),
            ],
        ),
        (
            "routePicker",
            [("dpad_down", None), ("sequence_control", 0), ("bell", 1), ("dpad_left", None)],
            [
                ("moveRoutePicker", (1,)),
                ("addRoutePicker", ()),
                ("accessoryBack", ()),
                ("cancelRoutePicker", ()),
                ("cancelRoutePicker", ()),
            ],
        ),
    ],
)
def test_real_router_and_pane_name_exact_originating_modal_display_calls(
    side: Literal["left", "right"], mode, commands, expected
):
    from pytrain_ui.controls.steam_deck_input import DeckAction

    c = routed_context(mode, side)
    for name, button in commands:
        for down in (True, False):
            c.router.handle(DeckAction(name, side, float(down), "pressed" if down else "released", button=button))
    assert c.ledger == [(side, name, arguments) for name, arguments in expected]
    for name in ("left", "right"):
        c.admissions[name].assert_not_called()
        c.panes[name].cab.setControllerTargetSpeed.assert_not_called()


@pytest.mark.parametrize("side", ["left", "right"])
def test_engine_scope_modal_lcs_scrolls_display_without_retained_engine_admission(side: Literal["left", "right"]):
    from pytrain_ui.controls.steam_deck_input import DeckAction, CONFIG_SCROLL_RATE

    c = routed_context("lcs", side)
    retained = c.panes[side].cab._command_port
    c.router.handle(DeckAction("throttle", side, 1.0, "changed"))
    c.router.tick(1.0)
    c.router.tick(1.2)
    c.router.handle(DeckAction("throttle", side, 0.0, "changed"))
    c.router.tick(1.3)
    assert c.ledger == [(side, "scrollLcs", (-round(CONFIG_SCROLL_RATE * 0.2),))]
    assert c.panes[side].input_state["scope"] == "ENGINE"
    assert c.panes[side].cab._command_port is retained
    for name in ("left", "right"):
        c.admissions[name].assert_not_called()
        c.panes[name].cab.setControllerTargetSpeed.assert_not_called()


def panel_context(mode):
    from pytrain.protocol.constants import CommandScope

    live = object()
    model = {"identity": [{"key": "type"}]}
    controller = SimpleNamespace(_scope=CommandScope.ENGINE, _id=1, _record_state=live, model=model)
    workspace = Item(stateInfoVisible=mode == "info", activeScope="ENGINE" if mode == "info" else "ACCESSORY")
    info = Item(controller=controller)
    editor = Item(visible=True, opened=True, field={"key": "type"}, contentItem=Item())
    info.named["stateInfoFieldEditor"] = editor
    lcs_controller, choice = object(), Item()
    popup = Item(
        visible=mode == "lcs",
        opened=True,
        controller=lcs_controller,
        contentItem=Item(),
        controllerActive=True,
        controllerHighlight=choice,
    )
    popup.properties["page"] = 0
    popup.named["lcsDeviceSelection"] = Item()
    popup.named["lcsControllerHighlight"] = Item()
    scope = Item(geometryActive=True)
    namespace = dict(
        QObject=object,
        QJSValue=type("UnusedJsValue", (), {}),
        CommandScope=CommandScope,
        store=SimpleNamespace(get_state=lambda *_: live),
        panel_graph=[],
        popup_scope=lambda *_: scope,
    )
    expressions = {
        "window.controllerInfo": info,
        "window.controllerInfo.record": model,
        "window.controllerLcs": popup,
        "window.controllerLcs.controllerChoices()": [choice],
    }
    pane = SimpleNamespace(
        workspace=workspace,
        controllers={"stateInfoController": controller, "lcsConfigController": lcs_controller},
        evaluate=expressions.get,
        input_state={"chooser": True, "lcs": True},
    )
    for name in ("current_info", "current_panel_items"):
        actual(PANEL_CHILD, name, namespace)
    return SimpleNamespace(
        namespace=namespace,
        pane=pane,
        workspace=workspace,
        info=info,
        editor=editor,
        scope=scope,
        popup=popup,
        choice=choice,
        expressions=expressions,
        controller=controller,
        model=model,
    )


@pytest.mark.parametrize("mode", ["info", "lcs"])
@pytest.mark.parametrize("phase", ["current", "wrong-workspace", "held-open", "held-capture", "wrong-context"])
def test_actual_panel_resolver_requires_specific_current_display_phase(mode, phase):
    c = panel_context(mode)
    resolver = c.namespace["current_panel_items"]
    if phase == "wrong-workspace":
        c.pane.workspace = Item()
    elif phase == "held-open":
        (c.editor if mode == "info" else c.popup).properties["opened"] = False
    elif phase == "held-capture":
        c.scope.properties["geometryActive"] = False
    elif phase == "wrong-context":
        c.pane.input_state["chooser" if mode == "info" else "lcs"] = False
    result = resolver(c.pane, c.workspace)
    assert (result is not None) == (phase == "current")
    if phase in {"held-open", "held-capture"}:
        c.editor.properties["opened"] = c.popup.properties["opened"] = True
        c.scope.properties["geometryActive"] = True
        assert resolver(c.pane, c.workspace) is not None


@pytest.mark.parametrize("defect", ["scope", "id", "record", "model", "owner", "field"])
def test_actual_info_view_cannot_acknowledge_stale_record_or_other_editor(defect):
    from pytrain.protocol.constants import CommandScope

    c = panel_context("info")
    if defect == "scope":
        c.controller._scope = CommandScope.ACC
    elif defect == "id":
        c.controller._id = 2
    elif defect == "record":
        c.controller._record_state = object()
    elif defect == "model":
        c.expressions["window.controllerInfo.record"] = {"identity": []}
    elif defect == "owner":
        c.info.properties["controller"] = object()
    else:
        c.editor.properties["field"] = {"key": "name"}
    assert c.namespace["current_panel_items"](c.pane, c.workspace) is None


def test_actual_lcs_view_requires_current_choice_and_bound_highlight():
    c = panel_context("lcs")
    resolver = c.namespace["current_panel_items"]
    c.popup.properties["controllerHighlight"] = Item()
    assert resolver(c.pane, c.workspace) is None
    c.popup.properties["controllerHighlight"] = c.choice
    border = c.popup.named.pop("lcsControllerHighlight")
    assert resolver(c.pane, c.workspace) is None
    c.popup.named["lcsControllerHighlight"] = border
    assert resolver(c.pane, c.workspace)[-1] is border
    c.expressions["window.controllerLcs.controllerChoices()"] = []
    assert resolver(c.pane, c.workspace) is None


@pytest.mark.parametrize("mode", ["info", "lcs"])
def test_actual_panel_observation_orders_display_before_independent_layout(mode):
    c = panel_context(mode)
    events = []
    c.namespace.update(window=object(), valid_panel_item=lambda _: True)

    def display(_window, resolve):
        events.append("layout.begin")
        c.scope.properties["geometryActive"] = False
        assert resolve() is None
        events.append("capture.release")
        c.scope.properties["geometryActive"] = True
        result = resolve()
        assert result is not None
        events.append("fresh.paint")
        return tuple(result)

    c.namespace["observe_panel_layout"] = display
    observe = actual(PANEL_CHILD, "observe_panel", c.namespace)
    assert observe(c.pane)
    assert events == ["layout.begin", "capture.release", "fresh.paint"]


def qml_braced(source, anchor):
    begin = source.index("{", source.index(anchor))
    depth = 1
    index = begin + 1
    while depth:
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
        index += 1
    return source[begin + 1 : index - 1]


@pytest.mark.parametrize("state", ["held", "canceled", "disabled", "hidden", "released", "not-deferred"])
def test_actual_admin_hold_gate_never_admits_canceled_or_ineligible_command(state: str):
    import json
    from pathlib import Path
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtQml import QJSEngine, QJSValue

    # PySide6 installs its matching shiboken6 binding dependency.
    # noinspection PyPackageRequirements
    from shiboken6 import isValid
    from tests.ui.test_haptic_display_sequences import qml_function

    application = QCoreApplication.instance() or QCoreApplication([])
    engine = QJSEngine(application)
    directory = Path(__file__).resolve().parents[2] / "src/pytrain_ui/qt/qml"
    button = (directory / "FunctionButton.qml").read_text()
    manage = (directory / "ManagePanel.qml").read_text()
    trigger = qml_braced(button[button.index("id: holdTimer") :], "onTriggered:")
    held = next(line.split("onHeld:", 1)[1].strip() for line in manage.splitlines() if "onHeld:" in line)
    script = """
var events=[], root={destroying:false, interactionCanceled:false, enabled:true, visible:true,
 pressed:true, deferForHold:true, commandPressed:false, keyboardPressed:false, allNodes:true,
 admin:{run:function(command,all){events.push(['run',command,all]);}}};
var command='RESTART';
var buttonFeedback={cancel:function(){events.push('feedback.cancel');},
 commit:function(){events.push('feedback.commit');}};
var holdTimer={stop:function(){events.push('hold.stop');}};
var doubleTapTimer={stop:function(){events.push('double.stop');}};
var pressGuard={cancel:function(){events.push('guard.cancel');}};
"""
    script += (
        "root.cancelInteraction=(function(){with(root){return ("
        + qml_function(button, "cancelInteraction")
        + ");}})();"
    )
    script += "root.held=function(){" + held + "};function trigger(){" + trigger + "}"
    setup = {
        "held": "",
        "canceled": "root.cancelInteraction();",
        "disabled": "root.enabled=false;",
        "hidden": "root.visible=false;",
        "released": "root.pressed=false;",
        "not-deferred": "root.deferForHold=false;",
    }[state]
    try:
        result = engine.evaluate(script + setup + "trigger();JSON.stringify(events)")
        assert isinstance(result, QJSValue)
        assert not result.isError(), result.toString()
        events = json.loads(result.toString())
        assert (["run", "RESTART", True] in events) == (state == "held")
        if state == "held":
            assert events == ["feedback.commit", ["run", "RESTART", True]]
        elif state == "canceled":
            assert events == ["feedback.cancel", "hold.stop", "double.stop", "guard.cancel"]
        else:
            assert events == []
    finally:
        engine.deleteLater()
        QCoreApplication.sendPostedEvents(engine, QEvent.Type.DeferredDelete)
        assert not isValid(engine)


# Directional pad action names are exact router protocol keys.
# noinspection SpellCheckingInspection
@pytest.mark.parametrize("side", ["left", "right"])
def test_closed_route_picker_still_routes_back_in_blocked_builder(side: Literal["left", "right"]):
    from pytrain_ui.controls.steam_deck_input import DeckAction

    c = routed_context("routeBuilder", side)
    for down in (True, False):
        c.router.handle(DeckAction("dpad_left", side, float(down), "pressed" if down else "released"))
    assert c.ledger == [(side, "editRoute", ("select", -1))]
    c.admissions[side].assert_not_called()


def test_actual_lcs_review_has_no_choices_and_is_not_a_missing_view():
    c = panel_context("lcs")
    c.popup.properties.update(page=3, controllerHighlight=None)
    c.popup.named["lcsDeviceReviewScroll"] = Item()
    c.expressions["window.controllerLcs.controllerChoices()"] = []
    resolver = c.namespace["current_panel_items"]
    assert resolver(c.pane, c.workspace)[-1] is c.popup.named["lcsDeviceReviewScroll"]
    c.popup.named["lcsDeviceReviewScroll"].visible = False
    assert resolver(c.pane, c.workspace) is None


# Directional pad action names are exact router protocol keys.
# noinspection SpellCheckingInspection
@pytest.mark.parametrize("failure", [None, "no-input", "stale", "wrong-method", "held-display", "cancel"])
def test_actual_named_invocation_and_current_display_are_separate_receipts(failure):
    from contextlib import ExitStack
    from unittest.mock import Mock, patch
    from pytrain_ui.controls.steam_deck_input import DeckAction
    from pytrain_ui.qt.cab_commands import QueuedCabCommands

    c = routed_context("chooser", "left")
    deck = SimpleNamespace(_router=c.router, left=c.panes["left"], right=c.panes["right"])
    display = Mock()
    namespace = dict(
        deck=deck,
        DeckAction=DeckAction,
        ExitStack=ExitStack,
        patch=patch,
        Mock=Mock,
        QueuedCabCommands=QueuedCabCommands,
        observe_panel=display,
    )
    actual(PANEL_CHILD, "expected_panel_call", namespace)
    command = actual(PANEL_CHILD, "command", namespace)
    origin = c.panes["left"]
    original_call = origin._input.call
    if failure in {"no-input", "stale"}:
        if failure == "stale":
            original_call("moveChooser", 1)
        c.router.handle = Mock()
    elif failure == "wrong-method":
        c.router.handle = lambda action: origin._input.call("cancelChooser")
    elif failure == "held-display":
        display.side_effect = AssertionError("Current display is still held")
    elif failure == "cancel":
        display.side_effect = KeyboardInterrupt("cancel")
    if failure is None:
        command("dpad_down", "left")
        assert c.ledger == [("left", "moveChooser", (1,))]
        display.assert_called_once_with(origin)
    else:
        expected = KeyboardInterrupt if failure == "cancel" else AssertionError
        with pytest.raises(expected):
            command("dpad_down", "left")
        if failure in {"no-input", "stale", "wrong-method"}:
            display.assert_not_called()
    assert origin._input.call is original_call
    assert not any(name == "right" for name, _method, _arguments in c.ledger)
    for admission in c.admissions.values():
        admission.assert_not_called()


@pytest.mark.parametrize(
    "phase",
    [
        "current",
        "held-status",
        "held-update",
        "held-network",
        "old-network",
        "wrong-controller",
        "old-revision",
        "held-update-binding",
        "held-network-binding",
    ],
)
def test_admin_publication_requires_actual_owner_data_and_independent_binding_paths(phase):
    c = admin_context()
    receipts = c.namespace["admin_publications"][id(c.controller)]
    if phase == "held-status":
        receipts.pop("status")
    elif phase == "held-update":
        receipts.pop("update")
    elif phase == "held-network":
        c.namespace["network_publications"].clear()
    elif phase == "old-network":
        c.network._generation += 1
    elif phase == "wrong-controller":
        c.namespace["admin_publications"] = {id(object()): receipts}
    elif phase == "old-revision":
        c.panel.properties["revision"] = 0
    elif phase == "held-update-binding":
        c.update.properties["text"] = "previous status"
    elif phase == "held-network-binding":
        c.network_card.properties["reading"] = {"address": "old network"}
    result = c.namespace["current_admin_publication"](c.pane, c.workspace, c.controller)
    assert (result is not None) == (phase == "current")


def test_admin_publication_release_and_binding_precede_display_and_single_scroll():
    c = admin_context()
    ledger = []
    receipts = c.namespace["admin_publications"][id(c.controller)]
    receipts.pop("update")

    def current():
        return c.namespace["current_admin_publication"](c.pane, c.workspace, c.controller)

    assert current() is None
    ledger.append("producer-apply")
    receipts["update"] = "current update"
    c.update.properties["text"] = "held QML binding"
    assert current() is None
    ledger.append("originating-binding")
    c.update.properties["text"] = "current update"
    assert current() is not None
    original_set = c.flick.setProperty

    def set_once(name, value):
        ledger.append("one-original-scroll")
        original_set(name, value)

    c.flick.setProperty = set_once
    c.namespace["wait_until"] = lambda predicate, _message: predicate() or pytest.fail("No scroll receipt")

    def display(_window, resolver):
        ledger.append("display")
        assert c.body in resolver()

    c.namespace["observe_admin_layout"] = display
    c.namespace["position_admin"](c.pane, c.workspace, c.controller, c.flick, 400)
    assert ledger == ["producer-apply", "originating-binding", "one-original-scroll", "display"]


@pytest.mark.parametrize("change", ["extent", "revision", "network-generation", "range-mismatch"])
def test_admin_single_scroll_rejects_content_changes_without_retargeting(change):
    c = admin_context()
    actions = []
    original_set = c.flick.setProperty

    def set_once(name, value):
        actions.append((name, value))
        original_set(name, value)

    def display(_window, resolver):
        assert c.body in resolver()
        if change == "extent":
            c.flick.properties["contentHeight"] = c.scroll.properties["contentHeight"] = 550
            c.body.properties["implicitHeight"] = 550
        elif change == "revision":
            c.panel.properties["revision"] += 1
        elif change == "network-generation":
            c.network._generation += 1
        else:
            c.scroll.properties["availableHeight"] = 90

    c.flick.setProperty = set_once
    c.namespace.update(wait_until=lambda predicate, _message: predicate(), observe_admin_layout=display)
    with pytest.raises(AssertionError):
        c.namespace["position_admin"](c.pane, c.workspace, c.controller, c.flick, 400)
    assert actions == [("contentY", 400)]
    assert not c.flick.contentYChanged.callbacks


def original_admin_bottom_assertion():
    candidates: list[ast.stmt] = []
    for node in ast.walk(ast.parse(ADMIN_SCROLL_CHILD)):
        if not isinstance(node, ast.Assert):
            continue
        assert isinstance(node, ast.stmt)
        if ast.unparse(node.test) == "hint.property('text') == '▲ More above'":
            candidates.append(node)
    assert len(candidates) == 1
    return compile(ast.Module(body=candidates, type_ignores=[]), "unchanged Admin bottom hint assertion", "exec")


def test_stable_bad_hint_reaches_original_assertion_after_current_publication_and_display():
    c = admin_context()
    c.hint.properties["text"] = "More below ▼"
    c.namespace.update(
        wait_until=lambda predicate, _message: predicate(),
        observe_admin_layout=lambda _window, resolver: tuple(resolver()),
    )
    c.namespace["position_admin"](c.pane, c.workspace, c.controller, c.flick, 400)
    with pytest.raises(AssertionError):
        exec(original_admin_bottom_assertion(), {"hint": c.hint})


def test_old_position_helper_accepts_stale_extent_then_original_hint_assertion_fails():
    c = admin_context()
    # Remove only the added extent checks from the actual helper AST.
    function = next(
        node
        for node in ast.walk(ast.parse(ADMIN_SCROLL_CHILD))
        if isinstance(node, ast.FunctionDef) and node.name == "position_admin"
    )

    class OldFence(ast.NodeTransformer):
        def visit_Assign(self, node):
            if any(isinstance(target, ast.Name) and target.id == "extent" for target in node.targets):
                return None
            return self.generic_visit(node)

        def visit_Assert(self, node):
            if any(isinstance(part, ast.Name) and part.id == "admin_extent" for part in ast.walk(node.test)):
                return None
            return node

    exec(
        compile(
            ast.fix_missing_locations(ast.Module(body=[OldFence().visit(function)], type_ignores=[])),
            "old extent-unobserving Admin helper",
            "exec",
        ),
        c.namespace,
    )

    def display(_window, resolver):
        assert c.flick in resolver()
        c.flick.properties["contentHeight"] = c.scroll.properties["contentHeight"] = 550
        c.hint.properties["text"] = "More below ▼"

    c.namespace.update(wait_until=lambda predicate, _message: predicate(), observe_admin_layout=display)
    c.namespace["position_admin"](c.pane, c.workspace, c.controller, c.flick, 400)
    assert c.flick.property("contentY") == 400
    with pytest.raises(AssertionError):
        exec(original_admin_bottom_assertion(), {"hint": c.hint})


# Qt class names below are literal namespace keys for extracted code.
# noinspection SpellCheckingInspection
@pytest.mark.parametrize("kind", ["status", "update", "network"])
def test_admin_receipt_wrappers_record_only_actual_applied_results(kind: str):
    expected = SimpleNamespace(as_map=lambda: {"address": "current"})
    owner = SimpleNamespace(_closed=False, _reading=("old",), updateStatus="old")
    gui_thread = object()
    namespace: dict[str, Any] = {
        "admin_publications": {},
        "network_publications": {},
        "Slot": lambda *args: lambda function: function,
        "QThread": SimpleNamespace(currentThread=lambda: gui_thread),
    }
    if kind == "status":
        name, arguments = "apply_admin_status", (("new",),)
        namespace["original_status_apply"] = lambda target, value: setattr(target, "_reading", value)
    elif kind == "update":
        name, arguments = "apply_admin_update", ("new", None)
        namespace["original_update_apply"] = lambda target, value, error: setattr(target, "updateStatus", value)
    else:
        name, arguments = "apply_admin_network", (7, expected)
        owner = SimpleNamespace(
            _closed=SimpleNamespace(is_set=lambda: False), _owners={1}, _generation=7, reading={"address": "old"}
        )
        namespace["original_network_apply"] = lambda target, generation, value: setattr(
            target, "reading", value.as_map()
        )
    owner.thread = lambda: gui_thread
    callback = actual(ADMIN_SCROLL_CHILD, name, namespace)
    # No-op apply cannot acknowledge the new result simply because it was delivered.
    original_key = "original_" + ("network_apply" if kind == "network" else kind + "_apply")
    original = namespace[original_key]
    namespace[original_key] = lambda *args: None
    callback(owner, *arguments)
    assert not namespace["admin_publications"] and not namespace["network_publications"]
    namespace[original_key] = original
    callback(owner, *arguments)
    assert namespace["network_publications"] if kind == "network" else namespace["admin_publications"]


@pytest.mark.parametrize("projection", ["dict", "js-map", "invalid"])
def test_actual_admin_network_map_accepts_only_map_projections(projection):
    c = admin_context()
    value = {"address": "192.0.2.10"}
    if projection != "dict":
        value = SimpleNamespace(toVariant=lambda: {"address": "192.0.2.10"} if projection == "js-map" else "not a map")
    if projection == "invalid":
        with pytest.raises(AssertionError, match="actual map"):
            c.namespace["admin_map"](value)
    else:
        assert c.namespace["admin_map"](value) == {"address": "192.0.2.10"}


# Qt class names below are literal namespace keys for extracted code.
# noinspection SpellCheckingInspection
@pytest.mark.parametrize(
    "name, arguments",
    [
        ("apply_admin_status", (("new",),)),
        ("apply_admin_update", ("new", None)),
        ("apply_admin_network", (7, object())),
    ],
)
def test_admin_queued_apply_receipt_refuses_wrong_thread(name, arguments):
    called = []
    namespace = {
        "Slot": lambda *args: lambda function: function,
        "QThread": SimpleNamespace(currentThread=lambda: "worker"),
        "original_status_apply": lambda *args: called.append(args),
        "original_update_apply": lambda *args: called.append(args),
        "original_network_apply": lambda *args: called.append(args),
    }
    callback = actual(ADMIN_SCROLL_CHILD, name, namespace)
    with pytest.raises(AssertionError, match="GUI owner thread"):
        callback(SimpleNamespace(thread=lambda: "GUI"), *arguments)
    assert called == []


@pytest.mark.parametrize("kind", ["status", "update", "network"])
def test_registered_admin_override_receives_actual_queued_result_on_owner_thread(kind: str):
    from threading import Event, Thread
    from PySide6.QtCore import QCoreApplication, QEvent, QObject, QThread, Qt, Signal, Slot

    # PySide6 installs its matching shiboken6 binding dependency.
    # noinspection PyPackageRequirements
    from shiboken6 import isValid

    application = QCoreApplication.instance() or QCoreApplication([])

    class ProducerOwner(QObject):
        statusReady = Signal(object)
        updateReady = Signal(object, object)
        networkReady = Signal(int, object)

        def __init__(self):
            super().__init__()
            self._closed = Event() if kind == "network" else False
            self._owners, self._generation = {1}, 7
            self._update_check = lambda: "current"
            self._reading, self.updateStatus, self.reading = (), "old", {}
            if kind == "status":
                self.statusReady.connect(getattr(self, "_apply_status"), Qt.ConnectionType.QueuedConnection)
            elif kind == "update":
                self.updateReady.connect(getattr(self, "_apply_update_status"), Qt.ConnectionType.QueuedConnection)
            else:
                self.networkReady.connect(getattr(self, "_apply"), Qt.ConnectionType.QueuedConnection)

    namespace = dict(
        Slot=Slot,
        Event=Event,
        admin_update_gates={},
        QThread=QThread,
        admin_publications={},
        network_publications={},
        admin_module=SimpleNamespace(AdminController=ProducerOwner),
        network_module=SimpleNamespace(NetworkMonitor=ProducerOwner),
        original_status_apply=lambda target, value: setattr(target, "_reading", value),
        original_update_apply=lambda target, value, error: setattr(target, "updateStatus", value),
        original_network_apply=lambda target, generation, value: setattr(target, "reading", value.as_map()),
    )
    for name in ("held_admin_update", "apply_admin_status", "apply_admin_update", "apply_admin_network"):
        actual(ADMIN_SCROLL_CHILD, name, namespace)
    class_name = "ObservedNetworkMonitor" if kind == "network" else "ObservedAdminController"
    definition = [
        node
        for node in ast.parse(ADMIN_SCROLL_CHILD).body
        if isinstance(node, ast.ClassDef) and node.name == class_name
    ]
    assert len(definition) == 1
    exec(compile(ast.Module(body=definition, type_ignores=[]), "actual registered Admin observer", "exec"), namespace)
    owner = namespace[class_name]()
    assert isinstance(owner, ProducerOwner)
    reading = SimpleNamespace(as_map=lambda: {"address": "current"})

    def publish():
        assert isinstance(owner, ProducerOwner)
        if kind == "status":
            owner.statusReady.emit(("current",))
        elif kind == "update":
            owner.updateReady.emit("current", None)
        else:
            owner.networkReady.emit(7, reading)

    worker = Thread(target=publish)
    worker.start()
    worker.join(1)
    assert not worker.is_alive()
    assert not namespace["admin_publications"] and not namespace["network_publications"]
    try:
        QCoreApplication.sendPostedEvents(owner, QEvent.Type.MetaCall)
        assert namespace["network_publications"] if kind == "network" else namespace["admin_publications"]
        assert owner.thread() is application.thread()
    finally:
        owner.deleteLater()
        QCoreApplication.sendPostedEvents(owner, QEvent.Type.DeferredDelete)
        assert not isValid(owner)


@pytest.mark.parametrize("publication", ["before-measurement", "after-measurement"])
def test_actual_hint_binding_observes_status_publication_without_retarget(publication: str):
    from pathlib import Path
    from PySide6.QtCore import QCoreApplication, QEvent, QThread, QUrl, Slot
    from PySide6.QtQml import QQmlComponent, QQmlEngine

    # PySide6 installs its matching shiboken6 binding dependency.
    # noinspection PyPackageRequirements
    from shiboken6 import isValid
    from pytrain_ui.qt.admin_controller import AdminController

    application = QCoreApplication.instance() or QCoreApplication([])
    source = (Path(__file__).resolve().parents[2] / "src/pytrain_ui/qt/qml/ManagePanel.qml").read_text()
    anchor = 'objectName: "managePyTrainScrollHint"'
    assert source.count(anchor) == 1
    hint = source.split(anchor, 1)[1]
    more_below = hint.split("readonly property bool moreBelow:", 1)[1].split("\n            visible:", 1)[0].strip()
    text = hint.split("\n            text:", 1)[1].splitlines()[0].strip()
    # Mock only display sizing; the hint expressions are exact production source and remain live QML bindings.
    program = """import QtQml
QtObject {
    id: root
    property string updateStatus: ""
    property real currentY: 0
    readonly property real extent: updateStatus.length > 0 ? 550 : 500
    property QtObject scroll: QtObject {
        property QtObject contentItem: QtObject { property real contentY: root.currentY }
        property real contentHeight: root.extent
        property real availableHeight: 100
    }
    readonly property bool moreBelow: MORE_BELOW
    readonly property string text: TEXT
}""".replace("MORE_BELOW", more_below).replace("TEXT", text)
    engine = QQmlEngine(application)
    component = QQmlComponent(engine, engine)
    component.setData(program.encode(), QUrl())
    root = component.create()
    assert root is not None, [error.toString() for error in component.errors()]
    c = admin_context()
    ledger = []

    class UpdateOwner(SimpleNamespace):
        # Match the actual Qt property API.
        # noinspection PyPep8Naming
        @property
        def updateStatus(self):
            return self._update_status

    owner = UpdateOwner(
        **vars(c.controller),
        _closed=False,
        _flatpak_tag=None,
        _update_status="old",
        thread=lambda: application.thread(),
    )
    c.panel.properties["admin"] = owner
    c.namespace["admin_publications"][id(owner)] = c.namespace["admin_publications"].pop(id(c.controller))
    c.controller = owner
    c.namespace.update(Slot=Slot, QThread=QThread, original_update_apply=AdminController._apply_update_status)
    apply = actual(ADMIN_SCROLL_CHILD, "apply_admin_update", c.namespace)

    def display_publication():
        ledger.append("actual-apply-notify")
        root.setProperty("updateStatus", owner.updateStatus)
        c.update.properties["text"] = owner.updateStatus
        extent = root.property("extent")
        c.flick.properties["contentHeight"] = c.scroll.properties["contentHeight"] = extent
        c.body.properties["implicitHeight"] = extent
        c.panel.properties["revision"] += 1

    owner.changed = SimpleNamespace(emit=display_publication)
    actions = []
    original_set = c.flick.setProperty

    def scroll_once(name, value):
        actions.append((name, value))
        original_set(name, value)
        root.setProperty("currentY", value)

    c.flick.setProperty = scroll_once
    c.namespace["wait_until"] = lambda predicate, _message: predicate() or pytest.fail("Missing input admission")

    def display(_window, resolver):
        assert c.body in resolver()
        if publication == "after-measurement":
            assert root.property("text") == "▲ More above"
            apply(owner, "current update", None)
            assert root.property("text") == "More below ▼"

    c.namespace["observe_admin_layout"] = display
    try:
        if publication == "before-measurement":
            apply(owner, "current update", None)
            assert c.namespace["current_admin_publication"](c.pane, c.workspace, owner) is not None
            c.namespace["position_admin"](c.pane, c.workspace, owner, c.flick, 450)
            assert root.property("text") == "▲ More above"
            c.hint.properties["text"] = root.property("text")
            exec(original_admin_bottom_assertion(), {"hint": c.hint})
            assert actions == [("contentY", 450)]
        else:
            with pytest.raises(AssertionError, match="content changed"):
                c.namespace["position_admin"](c.pane, c.workspace, owner, c.flick, 400)
            assert actions == [("contentY", 400)]
            c.hint.properties["text"] = root.property("text")
            with pytest.raises(AssertionError):
                exec(original_admin_bottom_assertion(), {"hint": c.hint})
        assert ledger == ["actual-apply-notify"]
    finally:
        root.deleteLater()
        QCoreApplication.sendPostedEvents(root, QEvent.Type.DeferredDelete)
        assert not isValid(root)
        engine.deleteLater()
        QCoreApplication.sendPostedEvents(engine, QEvent.Type.DeferredDelete)
        assert not isValid(engine)


def test_owned_admin_worker_gate_holds_detached_result_until_initial_display_release():
    from threading import Event, Thread

    gate, entered, completed = Event(), Event(), []
    worker = actual(ADMIN_SCROLL_CHILD, "held_admin_update", {})

    def work():
        completed.append("actual producer value")
        return "controlled status"

    def run():
        entered.set()
        completed.append(worker(gate, 17, work))

    thread = Thread(target=run)
    thread.start()
    assert entered.wait(1)
    try:
        assert completed == []
        gate.set()
    finally:
        gate.set()
        thread.join(1)
    assert not thread.is_alive()
    assert completed == ["actual producer value", "controlled status"]


def test_expired_owned_admin_gate_does_not_execute_external_work():
    calls = []
    worker = actual(ADMIN_SCROLL_CHILD, "held_admin_update", {})
    with pytest.raises(AssertionError, match="initial panel layout"):
        worker(SimpleNamespace(wait=lambda timeout: False), 17, lambda: calls.append("work"))
    assert calls == []


@pytest.mark.parametrize("phase", ["healthy", "initial-display-fails", "application-fails"])
def test_all_owned_admin_gates_release_on_normal_return_or_original_failure(phase):
    from threading import Event

    gates = {1: Event(), 2: Event()}
    release = actual(ADMIN_SCROLL_CHILD, "release_admin_updates", {"admin_update_gates": gates})
    primary = KeyboardInterrupt("original cancellation")
    try:
        try:
            if phase != "healthy":
                raise primary
        finally:
            release()
    except KeyboardInterrupt as error:
        assert phase != "healthy" and error is primary
    assert all(gate.is_set() for gate in gates.values())


@pytest.mark.parametrize("phase", ["current", "initial-held", "old-owner", "old-revision", "apply-held"])
def test_actual_admin_initial_display_release_apply_binding_then_second_display(phase):
    from threading import Event

    c = admin_context()
    gate, ledger = Event(), []
    c.namespace["admin_publications"][id(c.controller)].pop("update")
    c.namespace["admin_update_gates"] = {id(c.controller): gate}
    c.namespace["admin_layout_items"] = actual(ADMIN_SCROLL_CHILD, "admin_layout_items", c.namespace)
    publish = actual(ADMIN_SCROLL_CHILD, "publish_after_admin_layout", c.namespace)

    def display(_window, resolver):
        assert c.body in resolver()
        ledger.append("initial-display" if not gate.is_set() else "published-display")
        if phase == "initial-held" and not gate.is_set():
            raise AssertionError("Held initial display")
        if phase == "old-owner" and not gate.is_set():
            c.pane.workspace = object()

    def wait(predicate, message):
        assert gate.is_set()
        ledger.append("released-once")
        if phase != "apply-held":
            c.namespace["admin_publications"][id(c.controller)]["update"] = "current update"
            c.update.properties["text"] = "current update"
            if phase != "old-revision":
                c.panel.properties["revision"] += 1
            c.body.properties["implicitHeight"] += 40
            c.flick.properties["contentHeight"] += 40
            c.scroll.properties["contentHeight"] += 40
        assert predicate(), message

    c.namespace.update(observe_admin_layout=display, wait_until=wait)
    if phase == "current":
        publish(c.pane, c.workspace, c.controller)
        assert ledger == ["initial-display", "released-once", "published-display"]
    else:
        with pytest.raises(AssertionError):
            publish(c.pane, c.workspace, c.controller)
        if phase == "initial-held":
            assert not gate.is_set()
